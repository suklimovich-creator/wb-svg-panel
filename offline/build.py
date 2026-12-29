"""Reproduce the exact WB 2.15.0 offline ZIP, including fixed ZIP/GZip timestamps."""
import hashlib
from pathlib import Path
import shutil
import sys
import tempfile
from types import SimpleNamespace
import zipfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(Path.cwd()))
from wbpanel import vosk_lab as lab

DIGEST = '0ac1deb9cebbffd44c143a53e015f059143de571c3c67a49de04fd13c319e3ad'
CHECKED = {
    lab.ENGINE[0]: [lab.ENGINE[0], 'https://registry.yarnpkg.com/vosk-browser/-/vosk-browser-0.0.8.tgz'],
    lab.MODEL[0]: [lab.MODEL[0], 'https://huggingface.co/rhasspy/vosk-models/resolve/e7ac2109d134b5f2404ba95389b2fb51916d4cab/ru/vosk-model-small-ru-0.22.zip',
        'https://huggingface.co/localstack/vosk-models/resolve/main/vosk-model-small-ru-0.22.zip']
}
download = lab.download
def via_mirrors(spec, path):
    for url in CHECKED[spec[0]]:
        try:
            return download((url, *spec[1:]), path)
        except (OSError, ValueError):
            path.unlink(missing_ok=True)
    raise RuntimeError('No verified download available')

def build(bundle):
    target = Path('vosk-ru.zip')
    with zipfile.ZipFile(target,'w') as archive:
        def add(name, data, stamp, compress=True):
            info = zipfile.ZipInfo(name, (2026,12,30,0,*stamp))
            info.external_attr = 0o100644 << 16
            archive.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED if compress else zipfile.ZIP_STORED)
        for name in ['README.txt','LICENSE','NOTICE.txt','SHA256SUMS','__main__.py']:
            add(name, (HERE/name).read_bytes(), (43,30 if name=='SHA256SUMS' else 28))
        model = bytearray((bundle/'ru-022.tar.gz').read_bytes())
        model[4:8] = (1798580552).to_bytes(4, 'little')
        prefix='data/'+lab.BUNDLE+'/'
        add(prefix+'ru-022.tar.gz',model,(42,36),False)
        add(prefix+'vosk.js',(bundle/'vosk.js').read_bytes(),(42,22))
    if hashlib.sha256(target.read_bytes()).hexdigest()!=DIGEST:
        raise ValueError('Package differs from approved ZIP')
    print(DIGEST, target)

if __name__=='__main__':
    with tempfile.TemporaryDirectory() as tmp:
        lab.download = via_mirrors
        cfg = SimpleNamespace(path=Path(tmp)/'config.yaml')
        lab.prepare(cfg)
        build(Path(tmp)/'data'/lab.BUNDLE)
