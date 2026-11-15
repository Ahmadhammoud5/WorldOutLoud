"""Local, lazy CPU speech for languages missing from native browser voices."""
from io import BytesIO
import importlib.util
import json
from pathlib import Path
import wave

from fastapi import HTTPException

ROOT=Path(__file__).resolve().parents[2]/'models/tts'
VOICES={'fr':'fr_FR-siwis-medium','ar':'ar_JO-kareem-medium'}
MAX_WAV=8*1024*1024


def available_voices():
    if importlib.util.find_spec('piper') is None:return {}
    return {language:name for language,name in VOICES.items()
            if all((ROOT/language/(name+suffix)).is_file() for suffix in ('.onnx','.onnx.json'))}


class BoundedAudio(BytesIO):
    def write(self,value):
        if self.tell()+len(value)>MAX_WAV:
            raise HTTPException(413,'Generated speech exceeded the playback limit.')
        return super().write(value)


class LocalSpeech:
    """Owned by the existing serialized worker; only one voice model stays loaded."""
    def __init__(self):self.language=None;self.voice=None

    def synthesize(self,text,language):
        if language not in available_voices():
            raise HTTPException(503,'No provisioned offline voice for this language. Install a matching Windows voice or provision the documented local speech voice.')
        if not isinstance(text,str) or not text.strip() or len(text)>2000:
            raise HTTPException(422,'The stored answer is not suitable for speech.')
        if self.language!=language:
            self.voice=None;self.language=None
            import onnxruntime as ort
            from piper import PiperVoice
            from piper.config import PiperConfig
            name=VOICES[language];path=ROOT/language/(name+'.onnx')
            config=json.loads(path.with_suffix('.onnx.json').read_text(encoding='utf-8'))
            options=ort.SessionOptions();options.intra_op_num_threads=2;options.inter_op_num_threads=1
            if language=='ar':
                bundled=Path(importlib.util.find_spec('piper').origin).parent/'tashkeel/model.onnx'
                if not bundled.is_file():raise HTTPException(503,'The bundled local Arabic diacritizer is missing. Restore the pinned Piper package.')
            self.voice=PiperVoice(session=ort.InferenceSession(str(path),sess_options=options,providers=['CPUExecutionProvider']),
                config=PiperConfig.from_dict(config),use_tashkeel=language=='ar')
            # Piper1.8 bundles the 4.8MB Arabic diacritizer. No downloader is used.
            self.language=language
        output=BoundedAudio()
        with wave.open(output,'wb') as wav:self.voice.synthesize_wav(text,wav)
        return output.getvalue(),VOICES[language]
