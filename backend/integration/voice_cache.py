"""Natural-voice audio for fixed, server-owned phrases: obstacle warnings and notices (never answers).

Warnings must not wait for synthesis. Three layers make the natural voice (Kokoro) as fast as the old one:
* a disk cache (ignored data/runtime/voice-cache): every warning/notice template is synthesized once, ever. The texts
  are built from fixed templates (object name x position, awareness.py; notices) and contain no user data;
* a priority queue on one background thread: a NEW warning is synthesized the moment the alert is created (on the
  frame worker it is only enqueued), ahead of any background pre-generation, so it is usually ready while the client
  still plays the warning tone;
* background pre-generation of the whole warning/notice set of a language when a session starts in it, paused while
  the user is asking or an answer is being spoken (``idle``).

``wait`` returns the audio as soon as it exists (or None after ``timeout``); the caller never blocks the frame worker.
"""
from collections import OrderedDict
import hashlib
from itertools import count
from pathlib import Path
import queue
import threading
import time

ROOT = Path(__file__).resolve().parents[2]
CACHE_DIR = ROOT / 'data/runtime/voice-cache'
MEMORY = 48              # WAVs kept in RAM (~0.1-0.2 MB each); everything else is read from disk in milliseconds
URGENT, BACKGROUND = 0, 1


def warning_phrases(language):
    """Every fixed warning and notice text of ``language``, most frequently heard first."""
    from backend.integration.awareness import FLOOR_WORDING, LABELS, NEAR_PHRASES, NOTICES, SURFACE_PHRASES, phrase
    texts = [NOTICES[key][language] for key in ('ready', 'restored', 'limited_blur', 'limited_plain', 'limited_dark')
             if language in NOTICES.get(key, {})]
    texts += [NEAR_PHRASES[language][True], NEAR_PHRASES[language][False]]
    texts += [values[language] for values in SURFACE_PHRASES.values() if language in values]
    for where in ('center', 'left', 'right'):
        texts += [phrase(label, where, language, True) for label in LABELS]
    texts += [phrase(label, 'center', language, True, closer=True) for label in LABELS]
    texts += [phrase(label, where, language, True, floor=True) for label in sorted(FLOOR_WORDING)
              for where in ('center', 'left', 'right')]
    texts += [values[language] for values in NOTICES.values() if language in values]
    seen, ordered = set(), []
    for text in texts:
        if text not in seen:
            seen.add(text); ordered.append(text)
    return ordered


class NaturalPhrases:
    def __init__(self, synthesize, voice_name, idle=lambda: True, cache_dir=CACHE_DIR):
        """``synthesize(text, language)`` -> (wav, name), thread-safe; ``voice_name(language)`` -> str or None
        (None: no natural voice for that language); ``idle()`` -> True when background work may run."""
        self.synthesize, self.voice_name, self.idle, self.cache_dir = synthesize, voice_name, idle, Path(cache_dir)
        self.memory, self.lock, self.pending = OrderedDict(), threading.Lock(), {}
        self.jobs, self.order = queue.PriorityQueue(), count()
        self.stats = {'synthesized': 0, 'disk_hits': 0, 'memory_hits': 0, 'last_ms': None}
        threading.Thread(target=self._run, name='wol-natural-phrases', daemon=True).start()

    def _key(self, text, language):
        voice = self.voice_name(language)
        return None if voice is None else f'{voice}-{hashlib.sha1(f"{language}|{text}".encode()).hexdigest()[:20]}'

    def get(self, text, language):
        """Cached WAV bytes, or None."""
        key = self._key(text, language)
        if key is None:
            return None
        with self.lock:
            if key in self.memory:
                self.memory.move_to_end(key); self.stats['memory_hits'] += 1
                return self.memory[key]
        path = self.cache_dir / f'{key}.wav'
        try:
            data = path.read_bytes()
        except OSError:
            return None
        self._remember(key, data); self.stats['disk_hits'] += 1
        return data

    def request(self, text, language, urgent=True):
        """Make sure this phrase will be ready; returns at once (never synthesizes on the caller's thread)."""
        key = self._key(text, language)
        if key is None or self.get(text, language) is not None:
            return
        with self.lock:
            event = self.pending.get(key)
            if event is not None and not urgent:
                return
            if event is None:
                self.pending[key] = event = threading.Event()
        self.jobs.put((URGENT if urgent else BACKGROUND, next(self.order), text, language))

    def wait(self, text, language, timeout):
        """WAV bytes as soon as they exist (urgent), or None after ``timeout`` seconds."""
        data = self.get(text, language)
        if data is not None:
            return data
        self.request(text, language, urgent=True)
        key = self._key(text, language)
        with self.lock:
            event = self.pending.get(key)
        if event is not None:
            event.wait(timeout)
        return self.get(text, language)

    def prefetch(self, language):
        """Background pre-generation of the language's whole fixed set (skips what is already on disk)."""
        if self.voice_name(language) is None:
            return 0
        missing = [text for text in warning_phrases(language) if self.get(text, language) is None]
        for text in missing:
            self.request(text, language, urgent=False)
        return len(missing)

    def _remember(self, key, data):
        with self.lock:
            self.memory[key] = data; self.memory.move_to_end(key)
            while len(self.memory) > MEMORY:
                self.memory.popitem(last=False)

    def _run(self):
        while True:
            priority, _, text, language = self.jobs.get()
            if priority == BACKGROUND:
                while not self.idle():              # never compete with a question or an answer being spoken
                    time.sleep(0.25)
                if not self.jobs.empty() and self.jobs.queue[0][0] == URGENT:
                    self.jobs.put((priority, next(self.order), text, language))   # an urgent warning goes first
                    continue
            self._make(text, language)

    def _make(self, text, language):
        key = self._key(text, language)
        try:
            if key is None or self.get(text, language) is not None:
                return
            started = time.perf_counter()
            data, _ = self.synthesize(text, language)
            self.stats['last_ms'] = round((time.perf_counter() - started) * 1000)
            self.stats['synthesized'] += 1
            self._remember(key, data)
            try:
                self.cache_dir.mkdir(parents=True, exist_ok=True)
                temporary = self.cache_dir / f'{key}.tmp'
                temporary.write_bytes(data); temporary.replace(self.cache_dir / f'{key}.wav')
            except OSError:
                pass   # the memory cache still serves this session
        except Exception:  # a failed phrase is retried on its next request; waiters get None (the tone was played)
            pass
        finally:
            if key is not None:
                with self.lock:
                    event = self.pending.pop(key, None)
                if event is not None:
                    event.set()
