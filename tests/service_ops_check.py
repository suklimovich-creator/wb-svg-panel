"""No live service changes. Exercise socket framing, authorization, dispatch and installer rollback."""
import contextlib
import io
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import manage_ops as setup
from wbpanel import service_ops as ops


def send(data, uid=0):
    log = io.StringIO()
    with contextlib.redirect_stderr(log), patch.object(ops, "peer", return_value=uid):
        a, b = socket.socketpair()
        with a, b:
            a.sendall(data)
            a.shutdown(socket.SHUT_WR)
            ops.handle(b)
            b.shutdown(socket.SHUT_WR)
            assert "private" not in log.getvalue()
            return ops.receive(a)


with patch.object(subprocess, "run") as call:
    command = b"restart wb-tv.service"
    for bad in (b"stop ssh.service", b"start wb-tv.service\nprivate", b"start " + b"x"*70,
                b"enable go2rtc.service", command+b"\x00", b""):
        assert send(bad) == b"denied"
    assert send(command, 1000) == b"denied"
    call.assert_not_called()
    call.return_value.returncode = 0
    assert send(b"tls setup-172.24.99.10-24-9443") == b"ok"
    assert call.call_args.args[0][-1] == "wb-panel-https@" + "setup-172.24.99.10-24-9443.service"
    for invalid in (b"tls setup-172.24.99.10-24-80", b"tls reissue;private", b"tls disable extra"):
        assert send(invalid) == b"denied"
    assert send(b"pkg tv-update-" + b"a"*32) == b"ok"
    assert send(b"pkg tv-edit-" + b"b"*32) == b"ok"
    assert send(b"pkg tv-shell-" + b"a"*32) == b"denied"
    for cmd, (action, unit) in ops.COMMANDS.items():
        assert send(cmd) == b"ok"
        assert call.call_args.args[0] == ["/bin/systemctl", "--no-ask-password", action, unit]
    call.return_value.returncode = 1
    with patch.object(subprocess, "check_output", return_value=b"42\n"):
        assert send(b"tls setup-172.24.99.10-24-9443") == b"tls_other"
    assert send(command) == b"failed"
    call.side_effect = subprocess.TimeoutExpired("private", 18)
    assert send(command) == b"timeout"
    with patch.object(ops.fcntl, "flock", side_effect=BlockingIOError):
        assert send(command) == b"busy"

with tempfile.TemporaryDirectory() as d:
    setup.SYSTEM = Path(d)
    setup.FILES = {Path(d)/p.name:v for p,v in setup.FILES.items()}
    active = enabled = fail = False

    def fake(op, *args, **kwargs):
        global active, enabled, fail
        if op == "is-active":
            return active
        if op == "is-enabled":
            return enabled
        if op == "enable":
            if fail:
                fail = False
                raise OSError("failed activation")
            enabled = True
            active = "--now" in args
        elif op == "disable":
            enabled = active = False
        elif op == "start":
            active = True
        else:
            assert op == "daemon-reload"
        return True

    setup.ctl = fake
    for present in (False, True):
        previous = {p:p.read_bytes() for p in Path(d).iterdir()}
        fail = True
        try:
            setup.manage("enable")
            raise AssertionError("activation failure ignored")
        except OSError:
            pass
        assert {p:p.read_bytes() for p in Path(d).iterdir()} == previous
        assert active == enabled == present
        setup.manage("enable")
        setup.manage("check")
    setup.manage("disable")
    assert not list(Path(d).iterdir()) and not active and not enabled
    (Path(d)/setup.SOCKET).write_text("foreign")
    try:
        setup.manage("enable")
        raise AssertionError("overwrote unrelated unit")
    except ValueError:
        pass
    assert (Path(d)/setup.SOCKET).read_text() == "foreign"
print("Socket requests, rights, audit, timeout, rollback OK")
