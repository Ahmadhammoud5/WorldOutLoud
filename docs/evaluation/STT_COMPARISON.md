# Offline CPU comparison: english.m4a

Measured November 5, 2026 on `feature/ahmad-ai-backend` using the existing local
environments and checkpoints. No packages or models were downloaded. No
application endpoints, model weights or existing environments were changed.

## Milestone 2 decision

Keep faster-whisper Base as the backend's speech-to-text model. Qwen3-ASR 0.6B
required substantially more RAM and approximately three times the CPU inference
time on this recording. Its experimental environment, checkpoint, setup files
and benchmark scripts were removed after preserving this report and the raw
measurements. No accuracy advantage was established by this test.

The image-question model remains `qwen3-vl:4b-instruct` through Ollama. The local
image/camera, microphone, editable transcription and spoken-answer testing page
is retained at `/test`; it uses Whisper for speech and Qwen3-VL for images.

## Input and method

- Original: `tests/audio/english.m4a`, 185,616 bytes, AAC stereo at 48 kHz.
- Original SHA-256: `07144b1b3e9c7e1e4bf16d4f467ce916af009787f8dcc0ca4013d88336436d3f`.
- Full recording decoded once with existing PyAV to 116,394 float32 samples,
  mono 16 kHz, lasting 7.274625 seconds. No trimming, VAD or synthetic noise.
  Both engines received the identical waveform; original and waveform hashes
  were checked in both processes. Preparation took 0.043 seconds.
- Separate processes ran sequentially with four model CPU threads, automatic
  language detection and local-file-only loading. Whisper used the existing
  backend's decoding settings: beam/best-of 1, temperature 0, no previous-text
  conditioning, no VAD. Resolved compute type was `int8_float32`. Qwen used the
  official qwen-asr Transformers backend, float32, SDPA, batch size 1, maximum
  256 generated tokens, and no forced aligner.
- Offline environment flags and a Python audit hook blocking socket connections,
  DNS lookups and datagram sends were active before third-party imports. Both
  processes completed with zero network attempts.
- Each model was loaded once in a fresh process, followed by first inference and
  three warm repeats. Timings exclude audio preparation, library imports, Python
  startup and HTTP/UI overhead. OS file caches were not cleared, so these are
  not guaranteed cold-disk loading times.

## Results

| Measurement | faster-whisper Base (`.venv`) | Qwen3-ASR 0.6B (`.venv-qwen3-asr`) |
| --- | --- | --- |
| Text, identical across all four runs | What is in front of me? Can you describe the objects around me? | What is in front of me? Then describe the objects around me. |
| Detected language | `en` | `English` |
| Library imports + shared waveform read | 0.262 s | 7.433 s |
| Model loading | 0.338 s | 3.153 s |
| First transcription | 0.800 s | 2.620 s |
| Warm transcription trials | 0.756 / 0.819 / 0.997 s | 2.526 / 2.518 / 2.457 s |
| Warm median transcription | 0.819 s | 2.518 s |
| Warm median process CPU time | 3.281 CPU s | 9.844 CPU s |
| Mean warm CPU, share of whole laptop | 25.0% | 24.6% |
| Peak process resident RAM, including loading | 334.5 MiB | 5,907.5 MiB (5.77 GiB) |
| Sampled peak RAM during transcription | 318.3 MiB | 4,265.7 MiB (4.17 GiB) |

CPU time sums work across threads; four occupied logical processors correspond
to approximately 25% of this machine's 16 logical processors. The percentage is
process CPU time divided by warm wall time and processor count. The sampler's
small overhead is included. RAM includes Python, libraries and model, rather
than weights alone. Transcription RAM was sampled every 20 ms and may miss very
brief peaks; the overall RAM peak comes from Windows process memory counters.

Whisper was approximately 3.07 times faster on warm inference for this clip.
These measurements compare the installed configurations, including Whisper's
int8 computation and Qwen's float32 computation. They do not isolate model
architecture from precision or runtime. Background load, filesystem caching and
memory paging can affect future measurements.

## Text differences and limits

The outputs agree through "What is in front of me?". Whisper continues with
"Can you describe", while Qwen continues with "Then describe". Whisper ends the
second sentence with a question mark; Qwen uses a period. The remaining words
agree. Both engines produced stable text across all four runs.

The exact spoken words have not been independently supplied or confirmed.
No accuracy score, word error rate or accuracy winner is assigned. Agreement
with the earlier Whisper result is not an independent reference transcript.

Neither model had a loading or inference error. Qwen emitted the previously
observed harmless Transformers warnings about an ignored temperature parameter
and an automatic padding token. The official checkpoint was not edited.

## Next tests

1. Have a listener confirm this clip's exact words independently, particularly
   "Can you" versus "Then", before scoring either output.
2. When recordings are available, use the existing evaluation plan for English,
   French and Lebanese Arabic, with independently verified transcripts and
   paired clean/noisy conditions. Check meaning-critical words such as numbers,
   directions, objects and negation separately from punctuation.
3. Add silence/background-only and longer recordings. Repeat timings in
   alternating model order, with several fresh-process loads and warm trials,
   before drawing a broader performance conclusion.

Whisper remains a practical CPU baseline for this laptop based on this clip's
speed and memory results. These results do not establish which model is more
accurate across languages or noise conditions.

## Archived measurements

The original measurements are preserved in versioned documentation:

- [Input metadata and hashes](stt-comparison/2026-11-05/input.json)
- [Whisper trials and resource measurements](stt-comparison/2026-11-05/whisper.json)
- [Qwen-ASR trials and resource measurements](stt-comparison/2026-11-05/qwen.json)
- [Comparison summary](stt-comparison/2026-11-05/comparison.json)

Paths and environment names inside those JSON files describe the original test
machine at measurement time. The audio, shared waveform, model weights and
environments are not versioned. Original local comparison artifacts remain in
the Git-ignored `tests/audio/evaluation/stt-comparison-2026-11-05/` directory.
The final comparison audit verified 25 backend/model files and the original
FastAPI package set unchanged before the later Qwen-ASR cleanup.

The cross-model benchmark commands have been retired with the experiment. To
repeat Whisper evaluation with the retained backend, follow
[the speech evaluation plan](../../backend/speech/EVALUATION.md).

## 2026-11-29: Whisper Small writes, Base detects (automatic mode on the GPU)

**Why.** After the memory fixes, misheard questions were the main cause of wrong answers in the 30-question test
(`docs/evaluation/MEMORY_DIAGNOSIS.md`).

**Was Whisper inconsistent?** No. The same audio bytes gave the same text every time: decoding is greedy at
temperature 0. The differences between runs came from the test voice. Piper samples randomly, so each synthesis of
the same sentence is different audio (3 of 3 different MD5 hashes in French and in Arabic). Whisper Base is sensitive
to these small differences: "était" / "t'étais" / "t'es".

**Development set.** 42 short synthetic questions: 16 French, 16 Lebanese Arabic, 10 English. They are not the
evaluation questions. Laptop: i7-12650H, RTX 3060 Laptop 6 GB, Qwen resident. Word error rate after normalisation:

| Decoder (language from Base's detection) | English | French | Lebanese Arabic | Time per question |
|---|---|---|---|---|
| Base, greedy (before) | 2.0% | 12.4% (9/16 exact) | 74.7% (1/16 exact) | 0.27–0.38 s |
| Base, beam 5 | 2.0% | 14.4% | 57.7% | +0.4 s |
| **Small, beam 5** | 2.0% | **4.6% (14/16 exact)** | **43.8% (5/16 exact)** | see below |

Small cannot replace Base for **detection**: it labelled the user's consented English recording as Arabic (p = 0.82,
`LOCAL_SPEECH.md`). Base and Small do not both fit next to Qwen in 6 GB of video memory: 160 MB would be left.
Swapping them for every question took about 1.5 s.

**Implemented as an opt-in mode** (`WOL_SPLIT_WHISPER=1`; `backend/speech/transcriber.py`, `_split_transcribe`):

- Base runs on the **CPU** for language detection only. It agreed with Base on the GPU on 41/42 clips.
- Small on the **GPU** writes the question in that language, with beam 5.
- The existing language rules (`choose_language`) are applied unchanged.
- While the CPU detects the language, Small already writes in the session's current language. When the guess is right, the two run at the same time.

**Measured cost:**
- transcription 0.6 s median when the language stays the same, 0.83 s when it changes on every question (Base alone: 0.27–0.38 s);
- about 230 MB more RAM for the CPU detector.

**Language decisions:** 168/168 correct, with and without the change (56 clips × 3 session languages: Lebanese, French,
FLEURS Arabic and English).

**When it does not apply:**
- a CPU-only machine (e.g. a Mac): Base alone, as before, because Small on a CPU adds about 1.4 s;
- an explicit language hint;
- Small not fitting in video memory (the existing memory guard);
- `WOL_SPLIT_WHISPER=0`.

A failure falls back to Base alone and is reported in `speech_language_detection`.

**Why it is off by default.** In the fresh 30-question evaluation (`docs/evaluation/FINAL_ACCURACY_EVALUATION.md`):
- **Slower under load:** with the laptop short of memory, transcription took 1.6 s median.
- **Wrong language:** Base on the CPU (int8) named three short Lebanese questions as Italian, while Base on the GPU, the default path, heard them as Arabic. Small then wrote them in French.

Automatic mode therefore uses Base on the GPU, as before, and Small only when Arabic is selected explicitly. Afterwards, the default path heard a fresh synthesis of "شو في قدامي؟" as Arabic 5/5 times.

**Limits:**
- synthetic voices, not real speakers;
- Lebanese Arabic is still often misheard (44% word error rate on this set).
