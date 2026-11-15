"""Explicit one-time provisioning from official model owners, never backend startup.

Only missing files are fetched. Existing checkpoints are never replaced. Records
immutable revisions and SHA256 under ignored data/. No executable remote code.
"""
import hashlib
import json
from pathlib import Path
import urllib.request
from urllib.error import HTTPError

ROOT=Path(__file__).resolve().parents[2]


def metadata(url):
    with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'WorldOutLoud-local-provisioning'}),timeout=30) as response:
        return json.load(response)


def fetch(url,path,expected=None):
    path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists():
        digest=hashlib.sha256(path.read_bytes()).hexdigest()
        if expected and digest!=expected:raise RuntimeError(f'Existing model checksum differs: {path.name}; preserved, no overwrite.')
        return digest
    temporary=path.with_suffix(path.suffix+'.download')
    digest=hashlib.sha256()
    try:
        with urllib.request.urlopen(url,timeout=60) as response,temporary.open('xb') as destination:
            while chunk:=response.read(1024*1024):
                digest.update(chunk);destination.write(chunk)
        if expected and digest.hexdigest()!=expected:raise RuntimeError('Official model checksum mismatch')
        temporary.rename(path)
    finally:
        temporary.unlink(missing_ok=True)
    return digest.hexdigest()


def main():
    records=[]
    try:
        release=metadata('https://api.github.com/repos/ultralytics/assets/releases/tags/v8.4.0')
        asset=next(row for row in release['assets'] if row['name']=='yolo26n.pt')
    except HTTPError as error:
        if error.code!=403:raise
        # Public API metadata may be rate limited. Same official versioned asset,
        # HTTPS verified; record its actual digest, don't invent an expected hash.
        asset={'browser_download_url':'https://github.com/ultralytics/assets/releases/download/v8.4.0/yolo26n.pt'}
    expected=(asset.get('digest') or '').removeprefix('sha256:') or None
    digest=fetch(asset['browser_download_url'],ROOT/'yolo26n.pt',expected)
    records.append({'source':asset['browser_download_url'],'sha256':digest,'owner':'ultralytics/assets'})
    print('Official YOLO26n checkpoint ready; existing checkpoints preserved.')
    for model in ('PP-OCRv5_mobile_det','en_PP-OCRv5_mobile_rec','latin_PP-OCRv5_mobile_rec','arabic_PP-OCRv5_mobile_rec'):
        repository='PaddlePaddle/'+model
        revision=metadata('https://huggingface.co/api/models/'+repository)['sha']
        files=metadata(f'https://huggingface.co/api/models/{repository}/tree/{revision}')
        for name in ('inference.json','inference.pdiparams','inference.yml'):
            entry=next(row for row in files if row['path']==name)
            expected=entry.get('lfs',{}).get('oid')
            source=f'https://huggingface.co/{repository}/resolve/{revision}/{name}'
            digest=fetch(source,ROOT/'models/ocr'/(model+'_infer')/name,expected)
            records.append({'source':source,'sha256':digest,'revision':revision})
        print(f'Official {model} local export ready.')
    destination=ROOT/'data/runtime/model-sources.json';destination.parent.mkdir(parents=True,exist_ok=True)
    destination.write_text(json.dumps(records,indent=2),encoding='utf-8')


if __name__=='__main__':main()
