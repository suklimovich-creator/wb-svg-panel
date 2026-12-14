"""Передача V2, восстановление SVG и пропуск кэша."""
import gzip
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).parent / "fixtures"))
import env

web, _, cfg, _ = env.setup("tests/fixtures/pilot.yaml")
from wbpanel import web_live
from wbpanel.frame_delta import MARK, _frames

client = web.app.test_client()
first = client.get("/pilot.svg?delta=1")
assert first.status_code == 200 and first.mimetype == "image/svg+xml"
head = first.headers["X-Panel-Head"]
base = first.headers["X-Panel-Frame"]
parts = first.get_data(as_text=True).split(web_live.MAIN_MARK, 1)[1]
blocks = (web_live.MAIN_MARK + parts).split(MARK)
web.state.on_message("/devices/sw/controls/K1", "0")
web_live._RENDERED.clear()
url = "/pilot.svg?have=" + head
lean = client.get(url)
assert "X-Panel-Frame" not in lean.headers and lean.get_data(as_text=True) != web_live.MAIN_MARK + parts
url += "&delta=1&base=" + base
delta = client.get(url)
assert delta.headers["X-Panel-Delta"] == base
assert MARK.join(blocks[i] if isinstance(i, int) else i for i in delta.json) == lean.get_data(as_text=True)
sizes = [len(gzip.compress(r.data, 4)) for r in (lean, delta)]
print("gzip 4, lean → delta", sizes)
assert sizes[1] < sizes[0]
_frames.clear()
assert client.get(url).data == lean.data
assert client.get(url.replace(head, "old")).get_data(as_text=True).startswith(first.get_data(as_text=True)[:40])
print("OK delta")
