"""Explicit provisioning of only missing French/Arabic local speech voices."""
import json
from pathlib import Path

from tools.integration.provision_models import fetch, metadata

ROOT=Path(__file__).resolve().parents[2]
VOICES={'fr':('fr/fr_FR/siwis/medium','fr_FR-siwis-medium'),
        'ar':('ar/ar_JO/kareem/medium','ar_JO-kareem-medium')}


def main():
    repository='rhasspy/piper-voices'
    revision=metadata(f'https://huggingface.co/api/models/{repository}?expand[]=sha')['sha']
    records=[]
    for language,(directory,name) in VOICES.items():
        entries=metadata(f'https://huggingface.co/api/models/{repository}/tree/{revision}/{directory}')
        for filename in (name+'.onnx',name+'.onnx.json','MODEL_CARD'):
            entry=next(row for row in entries if row['path']==directory+'/'+filename)
            source=f'https://huggingface.co/{repository}/resolve/{revision}/{directory}/{filename}'
            target=ROOT/'models/tts'/language/filename
            digest=fetch(source,target,entry.get('lfs',{}).get('oid'))
            records.append({'language':language,'source':source,'revision':revision,'sha256':digest,'bytes':target.stat().st_size})
        print(f'Local {language} Piper voice and model card ready.')
    destination=ROOT/'data/runtime/speech-sources.json';destination.parent.mkdir(parents=True,exist_ok=True)
    destination.write_text(json.dumps(records,indent=2),encoding='utf-8')


if __name__=='__main__':main()
