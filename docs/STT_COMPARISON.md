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
[the speech evaluation plan](../backend/speech/EVALUATION.md).
