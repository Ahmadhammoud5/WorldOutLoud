"""Explicit provisioning of only missing local speech voices: Piper (French, Arabic) and the natural voice
(Kokoro-82M int8 for English and French, Apache-2.0 weights via kokoro-onnx, MIT; ~118 MB). Run once, by hand;
the backend never downloads. ``--skip-kokoro`` keeps only the Piper voices."""
import json
from pathlib import Path

from tools.integration.provision_models import fetch, metadata

ROOT=Path(__file__).resolve().parents[2]
VOICES={'fr':('fr/fr_FR/siwis/medium','fr_FR-siwis-medium'),
        'ar':('ar/ar_JO/kareem/medium','ar_JO-kareem-medium')}
KOKORO_RELEASE='https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/'
KOKORO={'kokoro-v1.0.int8.onnx':'6e742170d309016e5891a994e1ce1559c702a2ccd0075e67ef7157974f6406cb',
        'voices-v1.0.bin':'bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d'}
# Phoneme vocabulary from the official model card repository (validated by content, not pinned bytes).
KOKORO_CONFIG='https://huggingface.co/hexgrad/Kokoro-82M/resolve/main/config.json'


def provision_kokoro(records):
    target=ROOT/'models/tts/kokoro'
    for filename,digest in KOKORO.items():
        source=KOKORO_RELEASE+filename
        fetch(source,target/filename,digest)
        records.append({'language':'en+fr','source':source,'sha256':digest,'bytes':(target/filename).stat().st_size})
    digest=fetch(KOKORO_CONFIG,target/'config.json')
    if len(json.loads((target/'config.json').read_text(encoding='utf-8')).get('vocab',{}))<100:
        raise RuntimeError('Kokoro config.json has no phoneme vocabulary; preserved for inspection.')
    records.append({'language':'en+fr','source':KOKORO_CONFIG,'sha256':digest,'bytes':(target/'config.json').stat().st_size})
    print('Natural voice (Kokoro-82M int8: English af_heart, French ff_siwis) ready.')


def main():
    import sys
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
    if '--skip-kokoro' not in sys.argv:provision_kokoro(records)
    destination=ROOT/'data/runtime/speech-sources.json';destination.parent.mkdir(parents=True,exist_ok=True)
    destination.write_text(json.dumps(records,indent=2),encoding='utf-8')


if __name__=='__main__':main()
