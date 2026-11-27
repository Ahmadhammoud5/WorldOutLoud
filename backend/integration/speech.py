"""Local, lazy CPU speech made on the laptop (WAV), for the web and iPhone apps.

Two engines, both offline, free and on the CPU (the GPU stays with Qwen and Whisper):
* ``piper``   — the original voices (French siwis, Arabic kareem): fast, but robotic.
* ``natural`` — Kokoro-82M for English (af_heart) and French (ff_siwis). Kokoro has no Arabic: Arabic keeps the
  device's own voice (Apple's on an iPhone), else Piper; see docs/AI_MODELS_AND_COMPARISONS.md §3.4.
"""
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
    """Piper voices by language (the ``piper`` engine)."""
    if importlib.util.find_spec('piper') is None:return {}
    return {language:name for language,name in VOICES.items()
            if all((ROOT/language/(name+suffix)).is_file() for suffix in ('.onnx','.onnx.json'))}


def natural_voices():
    """Languages the ``natural`` engine speaks itself (Kokoro: English, French). Clients choose it per language; for
    other languages they keep their own voice or Piper (an iPhone's Arabic voice is better than Piper's)."""
    from backend.integration import kokoro
    return kokoro.available()


class BoundedAudio(BytesIO):
    def write(self,value):
        if self.tell()+len(value)>MAX_WAV:
            raise HTTPException(413,'Generated speech exceeded the playback limit.')
        return super().write(value)


class LocalSpeech:
    """Owned by the existing serialized worker; only one voice model stays loaded."""
    def __init__(self):self.language=None;self.voice=None;self.kokoro=None

    def synthesize(self,text,language,engine='piper'):
        """(WAV bytes, voice name). ``engine`` 'natural' uses Kokoro for English/French, Piper otherwise."""
        if not isinstance(text,str) or not text.strip() or len(text)>2000:
            raise HTTPException(422,'The stored answer is not suitable for speech.')
        if engine=='natural' and self.kokoro_voice(language) is not None:
            return self.kokoro.synthesize(text,language)
        return self.piper(text,language)

    def kokoro_voice(self,language):
        """The loaded Kokoro voice (kept: ~0.1-0.3 GB RAM) when it speaks ``language``, else None."""
        from backend.integration import kokoro
        if language not in kokoro.available():return None
        if self.kokoro is None:self.kokoro=kokoro.KokoroVoice()
        return self.kokoro

    def piper(self,text,language):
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
