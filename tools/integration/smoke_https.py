"""Consented partial backend smoke in the disposable PostgreSQL test container.

Real loopback TLS, CV/storage, Whisper and Qwen. Detection/OCR are explicitly off;
no phone/browser acceptance or accuracy is established. Called by test_postgres.
"""
import argparse
from io import BytesIO
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import ssl
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

import httpx
from PIL import Image, ImageDraw
from psycopg.conninfo import conninfo_to_dict

from backend.mira.testing import test_dsn


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--audio', type=Path, required=True)
    parser.add_argument('--consent', action='store_true', required=True)
    args = parser.parse_args()
    params = conninfo_to_dict(test_dsn())  # Reject observation DB before startup.
    audio = args.audio.read_bytes()
    openssl = shutil.which('openssl') or r'C:\Program Files\Git\usr\bin\openssl.exe'
    if not Path(openssl).is_file():
        raise RuntimeError('An existing local OpenSSL executable is required.')
    image = Image.new('RGB', (480,320), 'white')
    draw = ImageDraw.Draw(image)
    for x in range(0,480,16):
        draw.line((x,0,x,320),fill='black',width=2)
    draw.rectangle((120,80,360,240), fill='red')
    draw.text((140,140),'WorldOutLoud test',fill='white')
    output = BytesIO(); image.save(output,'JPEG'); jpeg = output.getvalue()
    env = os.environ.copy()
    for source,target in [('host','POSTGRES_HOST'),('port','POSTGRES_PORT'),('dbname','POSTGRES_DB'),
                          ('user','POSTGRES_USER'),('password','POSTGRES_PASSWORD')]:
        env[target] = params[source]
    env.update(WOL_INTEGRATION_ENABLED='1', WOL_DETECTOR='none', WOL_OCR_ENABLED='0',
               WOL_API_KEY=secrets.token_urlsafe(32), HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1')
    root = Path(__file__).resolve().parents[2]
    with socket.socket() as reserved:
        reserved.bind(('127.0.0.1',0)); port = reserved.getsockname()[1]
    with TemporaryDirectory(prefix='wol-tls-smoke-') as directory:
        cert,key = Path(directory)/'cert.pem',Path(directory)/'key.pem'
        subprocess.run([openssl,'req','-x509','-newkey','rsa:2048','-nodes','-days','1',
            '-subj','/CN=localhost','-addext','subjectAltName=DNS:localhost,IP:127.0.0.1',
            '-addext','basicConstraints=critical,CA:TRUE',
            '-addext','keyUsage=critical,keyCertSign,digitalSignature,keyEncipherment',
            '-addext','extendedKeyUsage=serverAuth',
            '-keyout',str(key),'-out',str(cert)],check=True,capture_output=True,timeout=20)
        process = subprocess.Popen([sys.executable,'-m','uvicorn','backend.main:app',
            '--host','127.0.0.1','--port',str(port),'--workers','1','--no-access-log',
            '--no-proxy-headers','--ssl-certfile',str(cert),'--ssl-keyfile',str(key)],
            cwd=root,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
        try:
            # Trust only this generated certificate in this client, never OS trust
            # changes or verify=False. The certificate's SAN must match loopback.
            context = ssl.create_default_context(cafile=str(cert))
            with httpx.Client(base_url=f'https://127.0.0.1:{port}', verify=context,
                              trust_env=False, timeout=240, follow_redirects=False) as client:
                for _ in range(60):
                    if process.poll() is not None:
                        raise RuntimeError('Isolated HTTPS backend failed startup.')
                    try:
                        if client.get('/health',timeout=2).status_code==200: break
                    except httpx.TransportError: pass
                    time.sleep(1)
                else: raise RuntimeError('Isolated HTTPS backend startup timed out.')
                checks = {}
                def require(response, status=200):
                    if response.status_code != status:
                        raise RuntimeError(f'Smoke request failed with HTTP {response.status_code}.')
                    return response
                created = require(client.post('/sessions',headers={'Authorization':'Bearer '+env['WOL_API_KEY']},
                    json={'consent':True,'language':'en'}),201).json()
                prefix = '/sessions/'+created['id']
                auth = {'Authorization':'Bearer '+created['token']}
                try:
                    settings = require(client.get(prefix,headers=auth)).json()
                    assert settings['detector']=='none' and settings['ocr_enabled'] is False
                    before = time.perf_counter()
                    accepted = require(client.post(prefix+'/frames',headers=auth,
                        files={'image':('synthetic.jpg',jpeg,'image/jpeg')},
                        data={'sequence':1,'sampled_at':time.time()})).json()
                    checks['ingestion_seconds'] = round(time.perf_counter()-before,3)
                    assert accepted['stored'] is True
                    fid = accepted['id']
                    assert require(client.get(prefix+'/live',headers=auth)).content == jpeg
                    frames = require(client.get(prefix+'/frames',headers=auth)).json()
                    assert len(frames)==1 and frames[0]['id']==fid and frames[0]['ocr_evidence'] is None
                    assert require(client.get(prefix+f'/frames/{fid}/image',headers=auth)).headers['content-type']=='image/jpeg'
                    checks['answers'] = []
                    for mode in ('current','historical'):
                        before = time.perf_counter()
                        data = {'mode':mode}
                        if mode=='historical': data['frame_id']=fid
                        answer = require(client.post(prefix+'/assistant/ask',headers=auth,
                            files={'audio':('question.m4a',audio,'audio/mp4')},data=data)).json()
                        assert answer['evidence_mode']==mode and answer['frame_id']==fid
                        checks['answers'].append({'mode':mode,'http_seconds':round(time.perf_counter()-before,3),
                            **{k:v for k,v in answer.items() if k.endswith('_seconds')}})
                    history = require(client.get(prefix+'/questions',headers=auth)).json()
                    assert len(history)==2 and {r['evidence_mode'] for r in history}=={'current','historical'}
                    assert require(client.get('/dashboard/')).status_code==200
                    assert client.get(prefix+'/frames',headers={'Authorization':'Bearer invalid'}).status_code==401
                finally:
                    require(client.delete(prefix,headers=auth),204)
                assert client.get(prefix+'/frames',headers=auth).status_code==401
                checks.update(scope='real TLS/CV/PostgreSQL/Whisper/Qwen; detection/OCR disabled; no phone',
                              audio_bytes=len(audio),image_bytes=len(jpeg),history_count=2,
                              deletion_verified=True,tls_certificate_verified=True)
                print(json.dumps(checks,indent=2))
        finally:
            process.terminate()
            try: process.wait(timeout=20)
            except subprocess.TimeoutExpired:
                process.kill(); process.wait(timeout=5)
    return 0


if __name__=='__main__':
    try: raise SystemExit(main())
    except Exception:
        print('Partial HTTPS/model smoke failed. Check local prerequisites; no credentials or response text printed.',file=sys.stderr)
        raise SystemExit(1)
