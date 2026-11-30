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


def isolated():
    """espeak-ng (Piper, Kokoro phonemes) runs in the speech helper process unless WOL_SPEECH_PROCESS=0."""
    import os
    return os.environ.get('WOL_SPEECH_PROCESS','1')!='0'


UNAVAILABLE='The offline voice is temporarily unavailable; the device voice is used.'


class SpeechProcess:
    """The isolated speech helper (speech_process.py), started on first use and restarted after a crash.

    2026-11-29: espeak-ng (espeakbridge.pyd) crashed the whole backend during a session. Here a crash, a hang or a
    malformed reply only fails the current sentence (503: the app speaks it with the device voice) and the next request
    starts a new helper. More than MAX_CRASHES failures within CRASH_WINDOW seconds pause the helper for COOLDOWN seconds
    (requests fail at once), so a repeating crash can never become a restart loop. Each call is bounded by a timeout.
    """
    MAX_CRASHES,CRASH_WINDOW,COOLDOWN=3,60.0,60.0
    START_TIMEOUT,PIPER_TIMEOUT,PHONEME_TIMEOUT=30.0,20.0,5.0

    def __init__(self,command=None):
        import threading
        self.command=command
        self.process=None;self.executor=None
        self.lock=threading.Lock()
        self.failures=[];self.paused_until=0.0
        self.restarts=0

    def _start(self):
        import os,subprocess,sys
        from concurrent.futures import ThreadPoolExecutor
        env=os.environ.copy()
        # The helper needs no database or HTTP credentials (same rule as the OCR process).
        for name in list(env):
            if name.startswith('POSTGRES_') or name in {'WOL_API_KEY','WOL_LOCAL_ORIGIN','WOL_SESSION_TOKEN','DATABASE_URL'}:
                env.pop(name)
        flags=getattr(subprocess,'CREATE_NO_WINDOW',0) if os.name=='nt' else 0
        self.process=subprocess.Popen(self.command or [sys.executable,'-u','-m','backend.integration.speech_process'],
            cwd=str(ROOT.parents[1]),env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
            creationflags=flags)
        self.executor=ThreadPoolExecutor(max_workers=1,thread_name_prefix='wol-speech-pipe')
        self._exchange({'command':'ping'},self.START_TIMEOUT)

    def _exchange(self,header,timeout):
        def run():
            process=self.process
            process.stdin.write(json.dumps(header,ensure_ascii=False).encode()+b'\n');process.stdin.flush()
            line=process.stdout.readline(64*1024+1)
            if not line.endswith(b'\n'):
                raise ConnectionError('speech helper stopped')   # empty: the process died (e.g. a native crash)
            reply=json.loads(line)
            size=int(reply.get('size') or 0)
            if size<0 or size>MAX_WAV:raise ValueError('invalid speech reply')
            data=process.stdout.read(size) if size else b''
            if len(data)!=size:raise ConnectionError('speech helper stopped')
            return reply,data
        return self.executor.submit(run).result(timeout=timeout)

    def close(self):
        from contextlib import suppress
        process,self.process=self.process,None
        if process is not None:
            if process.poll() is None:process.kill()
            with suppress(Exception):process.wait(timeout=5)
            for stream in (process.stdin,process.stdout):
                with suppress(OSError):stream.close()
        if self.executor is not None:
            self.executor.shutdown(wait=False,cancel_futures=True);self.executor=None

    def _failed(self,reason):
        import logging,time
        self.close()
        now=time.monotonic()
        self.failures=[t for t in self.failures if now-t<self.CRASH_WINDOW]+[now]
        if len(self.failures)>=self.MAX_CRASHES:
            self.paused_until=now+self.COOLDOWN;self.failures=[]
            logging.getLogger(__name__).error('Speech helper failed %d times in %.0f s (%s); paused for %.0f s',
                                              self.MAX_CRASHES,self.CRASH_WINDOW,reason,self.COOLDOWN)
        else:
            logging.getLogger(__name__).error('Speech helper failed (%s); it restarts on the next request',reason)

    def call(self,header,timeout):
        """(reply, data) from the helper; HTTPException(503) when it crashed, hung or is paused."""
        import time
        with self.lock:
            if time.monotonic()<self.paused_until:
                raise HTTPException(503,UNAVAILABLE)
            try:
                if self.process is None or self.process.poll() is not None:
                    if self.process is not None:self.close()
                    self._start();self.restarts+=1
                reply,data=self._exchange(header,timeout)
            except Exception as exc:   # crash, hang (timeout), broken pipe or malformed reply
                self._failed(type(exc).__name__)
                raise HTTPException(503,UNAVAILABLE) from None
        if reply.get('status')!='ok':   # an ordinary, reported error (e.g. no voice for the language)
            raise HTTPException(int(reply.get('code') or 503),reply.get('detail') or UNAVAILABLE)
        return reply,data

    def piper(self,text,language):
        reply,data=self.call({'command':'piper','text':text,'language':language},self.PIPER_TIMEOUT)
        return data,reply['voice']

    def phonemes(self,text,language):
        return self.call({'command':'phonemes','text':text,'language':language},self.PHONEME_TIMEOUT)[0]['phonemes']

    def status(self):
        import time
        return {'running':self.process is not None and self.process.poll() is None,'restarts':max(0,self.restarts-1),
                'paused':time.monotonic()<self.paused_until}


_PROCESS=None


def speech_process():
    """The backend's one speech helper (created lazily; closed with the process)."""
    global _PROCESS
    if _PROCESS is None:
        import atexit
        _PROCESS=SpeechProcess()
        atexit.register(_PROCESS.close)
    return _PROCESS


class LocalSpeech:
    """Owned by the existing serialized worker; only one voice model stays loaded. ``isolated`` (default: unless
    WOL_SPEECH_PROCESS=0): Piper runs in the speech helper process (SpeechProcess), so an espeak-ng crash cannot stop
    the backend; the helper itself uses LocalSpeech(isolated=False)."""
    def __init__(self,isolated=None):
        self.language=None;self.voice=None;self.kokoro=None
        self.isolated=globals()['isolated']() if isolated is None else isolated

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
        if self.isolated:
            return speech_process().piper(text,language)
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
