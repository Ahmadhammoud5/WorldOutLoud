"""Kokoro-82M natural voice (English, French) on the laptop CPU, as WAV for the web and iPhone apps.

Kokoro-82M (hexgrad, Apache-2.0) is an 82 M-parameter neural TTS; voices graded by its authors: af_heart "A" (the
best English voice), ff_siwis "B-" (the only French voice). It has no Arabic voice; Arabic stays with Piper.
Files (provisioned separately, never downloaded by the backend): models/tts/kokoro/kokoro-v1.0.int8.onnx (88 MB,
int8 build of kokoro-onnx, MIT) and voices-v1.0.bin; config.json holds the phoneme vocabulary.

No extra packages: phonemes come from the espeak-ng bridge bundled with Piper (data/runtime/tts), mapped to Kokoro's
symbols as Kokoro's own front end (misaki EspeakFallback / EspeakG2P) does; ONNX Runtime runs on the CPU with 4
threads (Piper uses 2), so the GPU stays with Qwen and Whisper. Phonemization needs the speech lock (espeak-ng is
process-global); inference (`render`) runs outside it, so a Piper warning never waits behind an answer sentence.
"""
from io import BytesIO
import json
from pathlib import Path
import re
import wave

import numpy as np

ROOT = Path(__file__).resolve().parents[2] / 'models/tts/kokoro'
MODEL, VOICES_FILE, CONFIG = ROOT / 'kokoro-v1.0.int8.onnx', ROOT / 'voices-v1.0.bin', ROOT / 'config.json'
SAMPLE_RATE = 24000
MAX_PHONEMES = 510
# language -> (Kokoro voice, espeak-ng voice)
VOICES = {'en': ('af_heart', 'en-us'), 'fr': ('ff_siwis', 'fr')}
SPEED = 1.0
# espeak IPA -> Kokoro symbols (misaki espeak.py; espeak's tie marks are absent here, so sequences are matched).
_ENGLISH = sorted({
    'ʔˌn̩': 'tn', 'ʔn̩': 'tn', 'ʔn': 'tn', 'ʔ': 't', 'aɪ': 'I', 'aʊ': 'W', 'dʒ': 'ʤ', 'eɪ': 'A', 'e': 'A', 'tʃ': 'ʧ',
    'ɔɪ': 'Y', 'əl': 'ᵊl', 'ʲo': 'jo', 'ʲə': 'jə', 'ʲ': '', 'ɚ': 'əɹ', 'r': 'ɹ', 'x': 'k', 'ç': 'k', 'ɐ': 'ə', 'ɬ': 'l',
    '̃': '', 'oʊ': 'O', 'ɜːɹ': 'ɜɹ', 'ɜː': 'ɜɹ', 'ɪə': 'iə', 'ː': ''}.items(), key=lambda kv: -len(kv[0]))
_OTHER = sorted({'aɪ': 'I', 'aʊ': 'W', 'dʒ': 'ʤ', 'eɪ': 'A', 'oʊ': 'O', 'əʊ': 'Q', 'tʃ': 'ʧ', 'ɔɪ': 'Y'}.items(),
                key=lambda kv: -len(kv[0]))


def available():
    """Languages Kokoro can speak here (files provisioned and the espeak-ng bridge importable)."""
    import importlib.util
    if not all(path.is_file() for path in (MODEL, VOICES_FILE, CONFIG)) or importlib.util.find_spec('piper') is None:
        return {}
    return {language: f'kokoro-{voice}' for language, (voice, _) in VOICES.items()}


def to_kokoro(ipa, language):
    """Kokoro symbols for espeak IPA (stress marks kept)."""
    for old, new in (_ENGLISH if language == 'en' else _OTHER):
        ipa = ipa.replace(old, new)
    if language == 'en':
        ipa = ipa.replace('o', 'ɔ')
    return ipa.replace('-', '')


class KokoroVoice:
    def __init__(self):
        import onnxruntime as ort
        options = ort.SessionOptions()
        # 4 threads: ~0.85 s per 3.5 s sentence vs ~1.1 s with 2 (measured 2026-11-26); fp32 was not faster than int8.
        options.intra_op_num_threads, options.inter_op_num_threads = 4, 1
        self.session = ort.InferenceSession(str(MODEL), sess_options=options, providers=['CPUExecutionProvider'])
        self.inputs = {i.name: i for i in self.session.get_inputs()}
        self.voices = np.load(VOICES_FILE)
        self.vocab = json.loads(CONFIG.read_text(encoding='utf-8'))['vocab']
        self.espeak = None   # espeak-ng runs in the speech helper process (speech.SpeechProcess), never here

    def phonemes(self, text, language):
        """Kokoro phoneme string; punctuation kept for prosody (pauses, questions). espeak-ng (native code that once
        crashed the backend) runs in the isolated speech helper; WOL_SPEECH_PROCESS=0 keeps it in this process."""
        from backend.integration.speech import isolated, speech_process
        if isolated():
            return speech_process().phonemes(text, language)
        if self.espeak is None:
            from piper.phonemize_espeak import ESPEAK_DATA_DIR
            from piper import espeakbridge
            espeakbridge.initialize(str(ESPEAK_DATA_DIR))
            self.espeak = espeakbridge
        return espeak_phonemes(self.espeak, text, language)

    def tokens(self, phonemes):
        return [self.vocab[p] for p in phonemes if p in self.vocab]

    def synthesize(self, text, language, speed=SPEED):
        """16-bit mono WAV bytes and the voice name."""
        return self.render(self.phonemes(text, language), language, speed)

    def render(self, phonemes, language, speed=SPEED):
        """Inference only (thread-safe, no espeak-ng): the caller may phonemize under a lock and render outside it."""
        voice_name = VOICES[language][0]
        style_table = self.voices[voice_name]
        chunks = []
        for piece in _batches(self.tokens(phonemes), self.vocab):
            style = style_table[min(len(piece), len(style_table)) - 1]
            feed = {('input_ids' if 'input_ids' in self.inputs else 'tokens'): np.array([[0, *piece, 0]], dtype=np.int64),
                    'style': np.asarray(style, dtype=np.float32),
                    'speed': np.array([speed], dtype=np.int32 if 'int' in self.inputs['speed'].type else np.float32)}
            chunks.append(np.asarray(self.session.run(None, feed)[0], dtype=np.float32).ravel())
        if not chunks:
            raise ValueError('nothing to say')
        audio = np.concatenate(chunks)
        output = BytesIO()
        with wave.open(output, 'wb') as target:
            target.setnchannels(1); target.setsampwidth(2); target.setframerate(SAMPLE_RATE)
            target.writeframes((np.clip(audio, -1, 1) * 32767).astype(np.int16).tobytes())
        return output.getvalue(), f'kokoro-{voice_name}'


def espeak_phonemes(espeak, text, language):
    """Kokoro phonemes from an initialized espeak-ng bridge (in the speech helper process, or here when not isolated)."""
    espeak.set_voice(VOICES[language][1])
    parts = []
    for clause, terminator, _ in espeak.get_phonemes(text):
        clause = re.sub(r'\([^)]+\)', '', clause)          # language-switch flags around foreign words
        parts.append(to_kokoro(clause, language) + terminator)
    return ''.join(p if p.endswith(' ') else p + ' ' for p in parts).strip()


def _batches(tokens, vocab):
    """At most MAX_PHONEMES tokens per model call, split after a sentence mark or a space."""
    stops = {vocab[m] for m in '.!?;:,' if m in vocab}
    space = vocab.get(' ')
    while len(tokens) > MAX_PHONEMES:
        window = tokens[:MAX_PHONEMES]
        cut = max((i for i, t in enumerate(window) if t in stops), default=-1)
        if cut < MAX_PHONEMES // 2:
            cut = max((i for i, t in enumerate(window) if t == space), default=MAX_PHONEMES - 1)
        yield tokens[:cut + 1]
        tokens = tokens[cut + 1:]
    if tokens:
        yield tokens
