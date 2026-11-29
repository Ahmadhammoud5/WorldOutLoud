"""Reuse an existing Mac installation; launch this source tree without reinstalling.

Run with the existing backend interpreter. Refuses an occupied backend port. Does
not change the existing installation. Credentials stay in environment memory.
"""
import argparse
import os
from pathlib import Path
import secrets
import shutil
import socket
import sys

ROOT = Path(__file__).resolve().parents[1]

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    # Defaults are relative to this checkout (sibling folders), never a personal absolute path.
    parser.add_argument('--installation',type=Path,
        default=Path(os.environ.get('WOL_INSTALLATION',ROOT.parent/'WorldOutLoud-Integration-New')),
        help='Provisioned checkout holding .env, models, yolo26n.pt, data/tls and data/runtime/detection (env WOL_INSTALLATION).')
    parser.add_argument('--ocr-python',type=Path,default=os.environ.get('WOL_OCR_PYTHON'),
        help='Separate PaddleOCR interpreter (env WOL_OCR_PYTHON). Default: <installation>/.venv-ocr, then ../WorldOutLoud/.venv-ocr.')
    parser.add_argument('--port',type=int,default=8443)
    parser.add_argument('--lan-ip')
    parser.add_argument('--lan-hostname')
    parser.add_argument('--check',action='store_true')
    parser.add_argument('--no-browser',action='store_true')
    args=parser.parse_args()
    installation=args.installation.expanduser().resolve()
    if not args.check:
        with socket.socket() as probe:
            if probe.connect_ex(('127.0.0.1',args.port)) == 0:
                parser.error('Backend port is occupied. Stop the existing backend in its Terminal before switching source trees. No process was changed.')
    if not (installation/'.env').is_file():parser.error('Existing private .env not found. Specify --installation.')
    for line in (installation/'.env').read_text().splitlines():
        if line.strip() and not line.lstrip().startswith('#') and '=' in line:
            name,value=line.split('=',1)
            if name.strip().startswith('POSTGRES_'):os.environ[name.strip()]=value.strip()
    detection=installation/'data/runtime/detection'
    candidates=[args.ocr_python] if args.ocr_python else [installation/'.venv-ocr/bin/python',ROOT.parent/'WorldOutLoud/.venv-ocr/bin/python']
    ocr=next((Path(c).expanduser() for c in candidates if Path(c).expanduser().is_file()),Path(candidates[0]).expanduser())
    if not detection.is_dir() or not ocr.is_file():parser.error('Existing detector runtime or separate OCR interpreter is missing.')
    models=ROOT/'models'
    if not models.exists():models.symlink_to(installation/'models',target_is_directory=True)
    weights=ROOT/'yolo26n.pt'
    if not weights.exists():weights.symlink_to(installation/'yolo26n.pt')
    tls=ROOT/'data/tls';tls.mkdir(parents=True,exist_ok=True)
    for name in ('desktop-cert.pem','desktop-key.pem','lan-cert.pem','lan-key.pem','lan-ca.pem'):
        source=installation/'data/tls'/name;target=tls/name
        if not target.exists() and source.is_file():
            shutil.copyfile(source,target);target.chmod(0o600 if 'key' in name else 0o644)
    # Preserve browser parity as well: native itself never loads WASM/MediaPipe.
    browser_source=installation/'web/dashboard/public/models/mediapipe'
    browser_target=ROOT/'web/dashboard/public/models/mediapipe'
    if browser_source.is_dir():
        browser_target.mkdir(parents=True,exist_ok=True)
        for source in browser_source.iterdir():
            target=browser_target/source.name
            if source.is_file() and not target.exists():shutil.copyfile(source,target)
    os.environ.update(HF_HUB_OFFLINE='1',HF_DATASETS_OFFLINE='1',TRANSFORMERS_OFFLINE='1',
        PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK='True',PADDLE_PDX_ENABLE_MKLDNN_BYDEFAULT='False',
        OMP_NUM_THREADS='1',PYTHONUTF8='1',PYTHONDONTWRITEBYTECODE='1',YOLO_OFFLINE='1',YOLO_AUTOINSTALL='False',
        YOLO_CONFIG_DIR=str(ROOT/'data/runtime/ultralytics'),WOL_INTEGRATION_ENABLED='1',
        WOL_WHISPER_DEVICE='cpu',WOL_WHISPER_MODEL='base',WOL_ARABIC_WHISPER='base',
        WOL_DETECTOR='yolo26n',WOL_OCR_ENABLED='1',WOL_OCR_PYTHON=str(ocr),
        WOL_API_KEY=secrets.token_urlsafe(32),OLLAMA_HOST='http://127.0.0.1:11434')
    # Piper/espeak-ng runtime (French/Arabic voices, Kokoro phonemes, the isolated speech helper): this checkout's
    # data/runtime/tts, else the installation's. Without it speech falls back to the device voices.
    tts=next((p for p in (ROOT/'data/runtime/tts',installation/'data/runtime/tts') if p.is_dir()),None)
    os.environ['PYTHONPATH']=os.pathsep.join([str(ROOT),str(detection)]+([str(tts)] if tts else []))
    os.chdir(ROOT)
    command=[sys.executable,'-m','tools.local_app','--lan','--port',str(args.port)]
    if args.lan_ip:command+=['--lan-ip',args.lan_ip]
    if args.lan_hostname:command+=['--lan-hostname',args.lan_hostname]
    if args.check:command+=['--check']
    if args.no_browser:command+=['--no-browser']
    os.execve(sys.executable,command,os.environ)

if __name__=='__main__':main()
