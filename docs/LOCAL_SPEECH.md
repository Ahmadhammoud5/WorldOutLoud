# Local multilingual speech and language setup

WorldOutLoud uses the installed Whisper Base CPU INT8 and Qwen3-VL. English,
French and Arabic are supported configurations; actual room noise, accents,
Arabic dialects and audible voice quality still need the acceptance procedure.

## What was measured on this Windows laptop

Chrome's actual `speechSynthesis.getVoices()` exposed local English voices only.
Its French Google voice had `localService=false`; no Arabic voice was present.
Windows SAPI also listed English only. Remote browser voices are never selected.
Missing French speech was a voice-availability problem, independent of French
transcription. Do not pronounce French/Arabic with an English voice.

In **Speech language**, choose English, Français or العربية when automatic
recognition is ambiguous, especially for short questions. This supplies a hint
to the existing Whisper model and switches the session's OCR configuration to
the same language. The camera keeps running. Automatic retains language detection
for speech and keeps the currently selected OCR language. Existing saved evidence
retains its original language/polygons. A failed OCR switch is reported separately.

Answers request the recognized/selected language explicitly from the VLM. Playback
prefers a matching **local** browser voice; otherwise it uses the provisioned
French/Arabic Piper voice on the same authenticated backend. The visible voice
name identifies which path actually played. Text remains available on failure.

## Windows native voice setup (optional alternative)

Open Windows **Settings → Time & language → Speech → Manage voices / Add voices**.
Add French and Arabic text-to-speech voices offered for your Windows installation.
Restart Chrome/Edge, then check the voice list again. Narrator's “natural voices”
and Web Speech voice availability can differ; installation alone is not proof
that a voice is exposed as local to the browser. Do not edit voice registry keys.
Microsoft lists French voices and Arabic Hoda in its
[supported languages and voices](https://support.microsoft.com/en-au/accessibility/windows/narrator/appendix-a-supported-languages-and-voices).
The agent has not installed OS voice packs or changed machine settings.

## Offline option researched and selected

| Option | Language/quality considerations | Size/resources | Decision |
| --- | --- | --- | --- |
| Existing Windows/Web Speech | English local voices verified. French/Arabic missing here; perceptual quality depends on installed voice. | Existing OS resources; no new model. | Preferred when a correct local voice exists. |
| Piper1.8 | Dedicated French siwis and Arabic kareem neural voices. Actual local synthesis verified; human intelligibility not scored. Arabic uses the wheel's bundled 4.8MB diacritizer. | Two ~63.2MB ONNX voices; ~34.1MB compressed Windows wheel; existing ONNX Runtime reused. CPU only, one voice model cached, two synthesis threads. | Selected missing-language fallback. |
| Kokoro82M | Official language list includes French, not Arabic. Would require additional language work and another Torch inference path. | Additional 82M model/runtime; not benchmarked/downloaded here. | Does not resolve both missing languages in the required scope. |

Sources: [Piper Python API](https://github.com/OHF-Voice/piper1-gpl/blob/main/docs/API_PYTHON.md),
[official voice list](https://github.com/rhasspy/piper/blob/master/VOICES.md),
[Kokoro language list](https://github.com/hexgrad/kokoro/blob/main/README.md).
The table does not claim a listening study or comparative benchmark.

French voice: `fr_FR-siwis-medium`, SIWIS dataset CC-BY4.0; its model card also
credits the Hi-Fi TTS base. Arabic: `ar_JO-kareem-medium`; its model card refers to
the [Arabic training dataset](https://github.com/AliMokhammad/arabicttstrain/) for
license information. Preserve those model cards and Piper's GPL license when
redistributing. Exact model revisions/checksums are recorded privately under
ignored `data/runtime/speech-sources.json` by the explicit provisioning tool.

The required resources are already provisioned on this laptop. For a different
checkout, provision explicitly, outside normal startup:

```powershell
.\.venv\Scripts\python.exe -m pip install --target data/runtime/tts --no-deps --only-binary=:all: piper-tts==1.8.0 pathvalidate==3.3.1
.\.venv\Scripts\python.exe -m tools.integration.provision_speech
```

The existing backend must already contain its declared ONNX Runtime dependency.
The launcher adds these project package paths. No second backend, paid API,
GPU speech model or automatic voice download is introduced.

## Playback and privacy

The scoped speech route receives only a stored question ID, never arbitrary
frontend text. It retrieves that session's actual generated answer and language,
checks authorization again after synthesis, and returns bounded in-memory WAV.
Raw microphone recordings are not stored. Generated playback URLs are revoked
after completion/cancel/Stop. Listening and the native microphone track pause
during thinking, speech generation, playback **and replay**, then resume after
a short guard. Playback timeout cancels speech instead of claiming completion.
Only one voice model stays cached; model/language changes do not allocate GPU.

## Measured limitations

The first synthetic short-question diagnostic found correct en/fr/ar language
transcription and image answers. Synthetic Piper speech is not a valid basis for
Arabic STT tuning, so Arabic was re-measured on **human** speech (2026-11-14):

**Material.** 24 clips from the public Google FLEURS `ar_eg` test split
(CC-BY-4.0, volunteers recorded for ASR evaluation). That is 4.6 minutes, 6–24 s
per clip, read Modern Standard Arabic. The clips are stored under ignored
`data/audit/fleurs-ar`, never committed.

**Scoring.** Standard Arabic normalisation (`tools/integration/evaluate_stt.py`):
diacritics and tatweel removed, alef/yā/tā-marbūṭa forms unified, punctuation
removed.

| Whisper Base CPU INT8, 4 threads | WER | CER | Median s/clip |
| --- | --- | --- | --- |
| Production: automatic language, beam 1 | 44.3% | 14.3% | 1.28 (incl. detection) |
| Arabic hint, beam 1 | 44.3% | 14.3% | 0.74 |
| Arabic hint, beam 5 | 42.5% | 12.9% | 0.95 |
| Arabic hint, beam 5 + temperature fallback | 42.5% | 12.9% | 0.91 |

Language detection was correct on 24/24 of these long clips. Short questions are
still where the **Speech language** hint matters. Errors are mostly spelling
level: CER is about 14%, so meaning is often recoverable, but whole words are
frequently wrong. **No decoding setting fixes this; it is Whisper Base's Arabic
capacity.**

**Whisper Small comparison.** `Systran/faster-whisper-small` (MIT) is pinned to
revision `536b0662…` with SHA-256 verified. It is provisioned under ignored
`models/whisper-small` with its source record in ignored `data/runtime/`.
Evaluated with user approval; **not switched**.

| Same 24 human Arabic clips | WER | CER | Median s/clip (11 s audio) |
| --- | --- | --- | --- |
| Base, production (automatic) | 44.3% | 14.3% | 1.28 |
| Small, automatic | 22.3% | 6.6% | 5.13 |
| Small, Arabic hint | 22.3% | 6.6% | 2.87 |
| Small, Arabic hint, beam 5 | 21.9% | 6.5% | 3.51 |

Regression checks (beam 1, automatic language):

| Input | Base | Small |
| --- | --- | --- |
| Synthetic French questions (Piper, 5) | 2 wrong, one detected as Italian | 0 errors |
| Synthetic English question (Windows voice) | Exact | Exact |
| **The user's consented human English recording** | Detected English (p = 0.67; Arabic 0.16) | **Detected Arabic (p = 0.82)**; correct only with the English hint |
| Time per short question | ~1.5 s | ~4.5 s |
| Working set after load | 227 MB | 407 MB |

### Implemented: Whisper Small for explicitly selected Arabic only (approved 2026-11-14)

**Routing.** Speech language **العربية** transcribes with Small and
`language="ar"`. Automatic, English and French use Base. The interface and API
show which model transcribed each question ("Heard by Whisper Small").
`WOL_ARABIC_WHISPER=base` reverts. `WOL_WHISPER_MODEL=small` (whole-process) is
**not** suitable for automatic mode with this speaker.

**One model in RAM.** Both wrappers are built lazily, at most once, and switched
with CTranslate2 `unload_model()`/`load_model()`. Destroying and recreating the
model leaked about 128 MB of committed memory per switch (8 English↔Arabic
cycles: 1.7 → 2.6 GB). With unload/load it stays flat for 8 cycles: Base
≈ 1.80 GB committed / 305 MB working set, Small ≈ 3.01 GB / 510 MB.

**Memory guard.** Measured while loading Small: working set peaks 923 MB above
baseline, and process commit rises about 2.4 GB. Small loads only if available
physical RAM ≥ file size + 512 MiB **and** Windows commit headroom ≥ 3 GiB.
Otherwise, or if loading fails, Base transcribes in Arabic and the response
carries `speech_model_note`, shown on screen. Each Arabic question re-checks, so
Small returns once memory is free.

The guard was needed. An earlier version checked only physical RAM; on this
laptop, with Ollama's runner committing 13 GB plus Oracle, WSL, VS Code and
three WorldOutLoud backends, a real load then failed with `mkl_malloc: failed to
allocate memory`. It was caught and fell back to Base. However, the PaddleOCR
process then died, and a single 503 stopped the camera. Both are now handled:
1. The commit gate prevents the risky load.
2. The live client tolerates two consecutive 503 frame analyses and stops on the
   third.

**Measured switching (real backend, YOLO26n + OCR + Qwen + Piper, isolated
PostgreSQL schema):**

| Run | Result |
| --- | --- |
| API en → ar → fr → ar → ar(memory) → automatic, ×2 | Every answer reported the expected model. Arabic transcription: 2.1 s with Small resident, 3.2–3.5 s including a switch, 24.6 s once on a cold first load under memory pressure. |
| Same sequence later, with free RAM 0.7–1.5 GB | First Arabic used Small; later Arabic fell back to Base with the note. No errors. |
| Chrome hands-free en → ar → fr → ar, 3 automatic questions each | First sequence: Arabic 3/3 Small. Final sequence: 12/12 answered (all 200, max 1 in flight, correct voices, listening resumed); Arabic fell back to Base with the visible notice because memory was low. |

**For demos:** close idle backends and unneeded memory-heavy applications.
Otherwise Arabic questions will honestly report Base instead of Small.

The material has limits. FLEURS is read MSA. It measures neither Levantine or
other dialect speech, nor room noise, the laptop microphone or spontaneous
questions; those stay in the manual acceptance procedure.

**Diacritization.** The pinned Piper wheel bundles its Arabic diacritizer (no
extra download). Whisper Base can only stand in for a listener, so
intelligibility was proxied by round-tripping Piper output through it:

| Text spoken | Diacritizer on | Diacritizer off |
| --- | --- | --- |
| 10 answer-style sentences | WER 28.6% | WER 61.2% |
| 24 FLEURS sentences | WER 44.1% | WER 54.8% |

Diacritization stays **on**. This is a proxy only; no human listening study was
done.

**Qwen3-VL in Arabic.** Answers were checked on a rendered Arabic sign plus a red
disc, using questions both correctly spelled and with Whisper-like spelling
errors (for example `الافتى`, `ما لو ندائرة`). All answers were in Arabic, the sign
was read exactly, and the colour was answered correctly.

Pillow on this Windows build lacks libraqm. Its initial Arabic sign was not
correctly shaped and therefore invalid for OCR scoring. The corrected sign uses
native Windows GDI+ RTL shaping; that single synthetic sign was read exactly.
Real printed signs, glare, distance and motion remain separate acceptance tests.
