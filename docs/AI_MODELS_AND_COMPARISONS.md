# WorldOutLoud — AI models, comparisons and architecture

Status: 2026-11-15, branch `integration/full-system`.

> **Update 2026-11-27:** since this report, English and French answers and warnings use **Kokoro-82M** (the natural
> voice), the masks are an irreversible **blur** instead of grey boxes, and the language choice is limited to en/fr/ar.
> The complete, current reference is [WORLDOUTLOUD_TECHNICAL_REFERENCE.md](WORLDOUTLOUD_TECHNICAL_REFERENCE.md).
> **Update 2026-11-28:** CLIP ViT-B/32 int8 image embeddings (plus a multilingual CLIP text encoder) now index stored
> keyframes for search by appearance; research, evaluation and measurements: [VISUAL_EMBEDDINGS.md](VISUAL_EMBEDDINGS.md).

This report summarizes the measurements already recorded in this repository. No
model was re-run to write it. Every number names its source document.

## How to read this report

- **Measured.** Numbers measured by our team on our hardware. The main machine is
  an i7-12650H laptop (16 threads) with an RTX 3060 Laptop GPU (6 GB) and 16 GB
  of RAM, running Windows 11. The real models, backend and browser were used,
  unless the text says otherwise.
- **Developer-reported.** Facts taken from the model card or the vendor.
- **Not measured.** Marked as such. No number has been estimated or invented.
- **Material.** Most accuracy results use public benchmark images (WIDER FACE,
  COCO, Wikimedia Commons, FLEURS) or synthetic camera and microphone files.
  These results do **not** prove real-world accuracy for blind users in their own
  surroundings. Physical tests with a person are recorded separately in
  `PRODUCT_ACCEPTANCE.md`.

Main sources:
- `PRIVACY.md`, `PERFORMANCE.md`, `VISUAL_MEMORY.md`, `OBSTACLE_AWARENESS.md`;
- `LOCAL_SPEECH.md`, `STT_COMPARISON.md`;
- `LOCAL_INTEGRATION_CHECKPOINT.md`, `PRODUCT_ACCEPTANCE.md`;
- the `ocr/` documentation;
- the evaluation tools in `tools/integration/`.

---

## 1. Architecture: how the models cooperate

```
Camera (browser getUserMedia 1280x720, or the iPhone app)
  │
  ├─► Browser preview (display only, never stored)
  │     draw frame → camera-motion match (80x45 thumbnail) → BlazeFace (≥0.75, alternate frames)
  │     + server face regions moved with the camera → grey masks → paint
  │
  └─► Sampled upload, about 2.5 frames/s, one in flight (HTTPS multipart)
        │
        Backend worker (FastAPI, one process)
        ├─ in parallel: YOLO26n (objects) · YuNet (faces) · YOLO26n-pose (heads/people)
        ├─ face protection: grey masks over faces and heads ── fail closed: nothing kept on error
        ├─ obstacle awareness: confirmed objects in the walking area, pose-verified people,
        │     "something very close", camera-motion-aware "getting closer" ─► spoken warnings
        ├─ current view: the newest REDACTED frame, kept at most 3 s as "current evidence"
        └─ memory candidate (new scene) ─► background OCR (PaddleOCR, separate process,
              below-normal priority) ─► if text: YOLOE door relation + E5 vector ─► PostgreSQL
              (otherwise a keyframe at most every 20 s)

Question (hands-free voice activity detection in the browser, or tap to ask)
  └─► Whisper (Base; Small for selected Arabic) ─► mode: current view or memory
        ├─ current: newest redacted frame ─► Qwen3-VL 4B (Ollama, GPU) ─► answer
        └─ memory: sign events (lexical + E5 + time/object) ─► quoted from memory or Qwen
  └─► Speech: the browser's local voice (English) or Piper (French, Arabic) ─► audio
```

### Five paths that are easy to confuse

| Path | Models | Runs on | Purpose | Kept? |
| --- | --- | --- | --- | --- |
| **Browser face detection** | MediaPipe BlazeFace short-range | Browser (WebGL/WASM) | Masks the supervisor's live preview at camera rate, between server analyses | Never sent or stored |
| **Backend face detection** | YuNet + YOLO26n-pose | Server CPU | The authoritative redaction. Every stored, served or Qwen image is redacted here first; fail closed | Only box positions, plus the redacted JPEG when memory saves it |
| **Real-time obstacle detection** | YOLO26n (+ pose to verify people) | Server CPU | Proactive spoken warnings, about 2.5 analyses/s | Labels and positions only |
| **Historical visual memory** | PaddleOCR, YOLOE (doors), multilingual-E5, PostgreSQL | Server CPU (OCR in a separate process) | "Where was room 204?" — signs, objects and time | Redacted frames with text or keyframes; deleted at Stop |
| **Current-scene visual reasoning** | Qwen3-VL 4B Instruct | GPU (Ollama) | Answers the question about the newest redacted frame (at most 3 s old) | Answer text only |

---

## 2. Models currently used by the application

Model weights are never committed. Section 6 lists how each one is provisioned.

### 2.1 Qwen3-VL 4B Instruct — visual question answering

| Item | Details |
| --- | --- |
| Name and version | `qwen3-vl:4b-instruct` (Ollama library tag) |
| Developer | Qwen team, Alibaba Cloud. Packaged by Ollama. |
| Purpose | Answers the spoken question about the current redacted frame, in the question's language, with the shared safety prompt (`backend/ai/ollama_client.py`): no safety verdicts, no distances, no identity |
| Input / output | One JPEG plus the question text → a short answer (`num_predict` 160, `num_ctx` 4096, temperature 0.2) |
| Size | Measured: 3.57 GB resident in `ollama ps` |
| Execution | GPU through Ollama (llama.cpp CUDA); kept loaded for 30 minutes |
| Memory | The whole system uses 5.0–5.4 GB of the 6 GB card during a live session (measured, `PERFORMANCE.md` §7) |
| Latency (measured) | 1.07 s per answer fully on the GPU, and **15.3 s when Ollama loaded it 22% on the CPU**. In the app: 1.2–1.9 s; 10-minute session median 1.59 s, p95 2.33 s (after the OCR priority fix). Cold call after unloading: 6–9 s. |
| Quality (measured, small sets) | Arabic: 6/6 correct on a rendered sign. Qualitative answer checks are in `PRODUCT_ACCEPTANCE.md`. There is no large accuracy benchmark. |
| Weaknesses | Splits onto the CPU when VRAM is short at load time (now guarded by `gpu_budget.py`). Can still hallucinate. Cannot measure distance. Answer quality is limited by the 4B size. |
| Where the time goes (2026-11-22) | **Encoding a new camera frame costs 1.6–2.0 s of prefill**; a frame Ollama has already encoded costs 0.03–0.12 s. Ollama normalises the image size (the same ~1,500 prompt tokens at 640, 960 and 1280 px), so sending smaller frames does not help. The app now **pre-encodes the view when the user pauses in a question** (`/prefetch`) and answers from that frame. Generation adds 0.2–0.5 s for short answers (≈ 1 s for long Arabic answers). On battery power the card is throttled about tenfold (`PERFORMANCE.md` §8). |
| Why chosen | Best quality that fits fully in 6 GB next to Whisper; multilingual (en/fr/ar); local and offline. |
| Code | `backend/ai/ollama_client.py`, `backend/integration/gpu_budget.py`, `backend/config.py` |
| Install | `ollama pull qwen3-vl:4b-instruct` (manual; the backend never pulls models) |
| License | Developer-reported: Apache-2.0 for Qwen3-VL. Check the Ollama model page before redistributing. |

### 2.2 YOLO26n — object detection for obstacle awareness and memory objects

| Item | Details |
| --- | --- |
| Name and version | Ultralytics YOLO26n, `yolo26n.pt` (assets release v8.4.0), with `ultralytics==8.4.212` and CPU `torch==2.14.0` |
| Developer | Ultralytics |
| Purpose | 80 COCO classes on every analysed frame: chairs, tables, couches, people and so on, for warnings and object history |
| Input / output | BGR frame → boxes, labels, confidences |
| Size | 5.5 MB (measured file) |
| Execution | CPU (`device="cpu"`), in parallel with YuNet and pose |
| Latency (measured) | 34–37 ms per 1280×720 frame (47 ms on a busier machine). Whole server frame on the obstacle video: 69 / 79 / 155 ms median / p95 / worst. |
| Accuracy | 10-sequence COCO awareness benchmark: 0 false "person", 0 false "closer", 0 missed person in v3 (synthetic sequences, `OBSTACLE_AWARENESS.md`). Known misclassification: a plaid couch read as a bed. |
| Weaknesses | No doors, stairs, steps, curbs, walls or drop-offs (no such COCO classes). Close-up hands can look like people (now verified with pose). |
| Why chosen | About 2.5× faster than RF-DETR Nano on this CPU, with fewer false close-up people (§3.1) |
| Code | `backend/mira/detectors.py` (Mira), `backend/integration/service.py`, `awareness.py` |
| Install | `tools/integration/provision_models.py` (to the repository root `yolo26n.pt`); Python runtime under `data/runtime/detection` |
| License | Developer-reported: AGPL-3.0, or an Ultralytics Enterprise license for closed or commercial use |

### 2.3 YOLO26n-pose — head masks and person verification

| Item | Details |
| --- | --- |
| Name and version | `yolo26n-pose.pt`, Ultralytics assets v8.4.0 (SHA-256 `eb3bb826…`) |
| Purpose | (a) Masks heads that YuNet misses: profiles, occlusion, blur. (b) Confirms that a "person" has body structure before a warning. |
| Input / output | Frame → person boxes plus 17 keypoints |
| Size | 7.9 MB (measured file) |
| Execution | CPU, on every analysed frame |
| Latency (measured) | Detector + YuNet + pose: 95 ms median, 142 ms p95 (WIDER images, `PRIVACY.md` §3) |
| Accuracy | Raises faces ≥ 32 px protected from 94.4% (YuNet alone) to 96.2%, and profile faces from 81.0% to 90.4% (§2.4) |
| Weaknesses | Stray keypoints on objects (now require ≥ 2 facial points, or 1 facial point plus a shoulder) |
| Code | `backend/integration/privacy.py`, `awareness.py` |
| Install | `tools/integration/provision_assistive_models.py` |
| License | Developer-reported: AGPL-3.0 (as YOLO26n) |

### 2.4 OpenCV YuNet 2023mar — backend face privacy

| Item | Details |
| --- | --- |
| Name and version | `face_detection_yunet_2023mar.onnx` (opencv_zoo) |
| Developer | OpenCV (Shiqi Yu's group, opencv_zoo) |
| Purpose | The authoritative face detector before anything is stored, served or sent to Qwen |
| Input / output | Frame (analysed at up to 960 px) → face boxes with scores, widened by 25% |
| Size | 0.23 MB |
| Execution | CPU, inside OpenCV (`cv2.FaceDetectorYN`); no extra package |
| Latency (measured) | 58 ms median on WIDER images about 1024 px wide. 960 px analysis is about 40% faster than 1280 px for the same coverage. |
| Accuracy (measured, WIDER FACE val, 3,226 images) | Final rule (YuNet 0.3 + pose + small-person bands): **96.2%** of faces ≥ 32 px, 90.4% profile, 84.0% heavy occlusion, 89.6% at 16–31 px, 66.0% under 16 px |
| Precision (measured) | After the precision rule (score ≥ 0.6 alone; weaker detections need a person unless small), 30/135 object photos had a false mask (1.21% of their area), down from 47/135 (3.85%). Faces ≥ 32 px stayed at 96.0%. |
| Weaknesses | Round, face-like textures (sockets, pizza, clocks); heavily occluded or turned-away faces |
| Why chosen | Strong accuracy per millisecond; MIT license; built into OpenCV |
| Code | `backend/integration/privacy.py` (`select_faces`, `FaceRedactor`) |
| Install | `provision_assistive_models.py` |
| License | MIT |

### 2.5 MediaPipe BlazeFace short-range — browser preview only

| Item | Details |
| --- | --- |
| Name and version | `blaze_face_short_range.tflite` (float16, v1), `@mediapipe/tasks-vision@1.1.1` |
| Developer | Google |
| Purpose | Masks faces in the supervisor's on-device preview between server analyses. A display aid only. |
| Input / output | The displayed canvas frame → face boxes and scores |
| Size | 0.23 MB model + 13.5 MB WASM runtime (measured files) |
| Execution | Browser: WebGL GPU delegate, falling back to CPU |
| Latency (measured) | 7–21 ms per detection, run on alternate frames. Preview 19 fps median (real GPU Chrome, 30 fps camera). |
| Accuracy (measured) | Poor at webcam distance. All its detections on hard negatives scored 0.41–0.64, and at 0.4 it masked 6.4% of views without faces. It is now used at ≥ 0.75 and contributes little beyond the server regions on our test video (`PRIVACY.md` §8). |
| Weaknesses | Built for faces within about 2 m (selfie distance). Earlier it read stale `<video>` frames, which misplaced its boxes (fixed: it now runs on the displayed canvas). |
| Why kept | A fast, on-device safety net for close faces during the 0.4–0.8 s between server checks |
| Code | `web/dashboard/src/services/smoothPreview.ts` |
| Install | `provision_assistive_models.py` (to `web/dashboard/public/models/mediapipe`, ignored) and npm |
| License | Apache-2.0 |

### 2.6 PaddleOCR PP-OCRv5 mobile — sign and text reading

| Item | Details |
| --- | --- |
| Name and version | PaddleOCR 3.7.0 / PaddleX 3.7.2 / PaddlePaddle 3.3.0, with `PP-OCRv5_mobile_det` plus language recognizers: `en_PP-OCRv5_mobile_rec` (English), `latin_PP-OCRv5_mobile_rec` (French), `arabic_PP-OCRv5_mobile_rec` (Arabic) |
| Developer | Baidu PaddlePaddle. Integration by Karim (`ocr/`). |
| Purpose | Reads signs and room numbers in candidate memory frames |
| Input / output | Redacted frame → text lines with polygons and confidences → evidence JSON |
| Size | 28 MB for all four models (measured) |
| Execution | CPU, in a separate process (`.venv-ocr`, own pinned NumPy/OpenCV), at below-normal priority on Windows |
| Latency | Developer comment in code, measured during integration: 1.5–3.7 s CPU per frame. In a scene that keeps changing, the OCR process used about 30% of all 16 threads (measured). |
| Accuracy (measured, synthetic) | Arabic signs under 5 simulated degradations: words exact in 29/30. Memory retrieval end to end: 38/39 questions (§2.7). |
| Weaknesses | Slow on CPU. On Windows x86 it needs `PADDLE_PDX_ENABLE_MKLDNN_BYDEFAULT=False` (a oneDNN bug). Small or angled text. Its pinned dependencies conflict with the backend environment. |
| Code | `ocr/` (Karim), `backend/integration/ocr_bridge.py`, `ocr_process.py`, `service.py` (`run_ocr`) |
| Install | `provision_models.py` (to `models/ocr/*`); runtime from `ocr/requirements.txt` in `.venv-ocr` |
| License | Developer-reported: Apache-2.0 |

### 2.7 multilingual-E5-small (int8 ONNX) — semantic memory search

| Item | Details |
| --- | --- |
| Name and version | `intfloat/multilingual-e5-small`, revision `614241f6`, `model_qint8_avx512_vnni.onnx` plus tokenizer |
| Developer | Microsoft Research (intfloat) |
| Purpose | Matches the question to stored sign text across en/fr/ar and paraphrases |
| Size | 118 MB file plus tokenizer (130 MB folder, measured) |
| Execution | CPU through ONNX Runtime 1.31.1; loaded lazily on the first sign |
| Latency (measured) | About 4 ms per text; first load about 1 s |
| Quality (measured, synthetic signs and speech) | Event memory 33/39 lexical only, **37/39 hybrid with E5**, 38/39 after tuning (`VISUAL_MEMORY.md`) |
| Weaknesses | Compressed cosine range (0.75–0.85), so scores are rescaled. The tuning was done on the evaluation questions (documented). |
| Code | `backend/integration/embeddings.py`, `memory.py`, `events.py` |
| Install | `provision_assistive_models.py` (optional; without it, search is lexical only) |
| License | MIT |

### 2.8 Faster-Whisper Base — speech recognition (en, fr, default)

| Item | Details |
| --- | --- |
| Name and version | `Systran/faster-whisper-base` (CTranslate2 conversion of OpenAI Whisper Base); `faster-whisper==1.2.1`, `ctranslate2==4.8.4` |
| Developer | OpenAI (model), SYSTRAN (CTranslate2 conversion) |
| Purpose | Transcribes the question (automatic language or the selected hint) |
| Size | 142 MB folder (measured) |
| Execution | GPU `int8_float16` when CUDA 12 cuBLAS is loadable (reusing Ollama's copy) and at least 600 MB of VRAM is free; otherwise CPU `int8` with 4 threads |
| Latency (measured) | 0.11 s GPU vs 1.4 s CPU on the same clip. In the app: 0.1–0.4 s on the GPU (10-minute median 0.33 s, p95 0.38 s). In the CPU-only comparison (`STT_COMPARISON.md`): 0.82 s warm, 334 MiB peak RAM. |
| Accuracy (measured) | Synthetic English/French: exact transcripts. Human Arabic (24 FLEURS MSA clips): WER 44.3%, CER 14.3%. |
| Weaknesses | Weak Arabic; dialects not evaluated; very short utterances are ambiguous for language detection |
| Code | `backend/speech/transcriber.py` |
| Install | `hf download Systran/faster-whisper-base … --local-dir models/whisper-base` (README) |
| License | MIT |

### 2.9 Faster-Whisper Small — Arabic speech recognition

| Item | Details |
| --- | --- |
| Name and version | `Systran/faster-whisper-small`, revision `536b0662`, `model.bin` 483.5 MB |
| Purpose | Used when Arabic is selected (`WOL_ARABIC_WHISPER`, default `small`). Only one Whisper model is resident at a time. |
| Accuracy (measured, 24 human FLEURS MSA clips) | **WER 22.3%, CER 6.6%**, against 44.3% / 14.3% for Base |
| Execution | GPU when at least 900 MB of VRAM is free. Otherwise Arabic falls back to Base and says so ("Heard by …"). |
| Measured behaviour | With Qwen fully on the GPU and GPU Chrome open, Small usually does not fit, so Arabic uses Base. A bug that unloaded and reloaded Base on every Arabic question (+1 s) is fixed: the decision is cached for 30 s. |
| Code / install / license | `transcriber.py`; recorded in `data/runtime/whisper-small-source.json`; MIT |

### 2.10 Piper TTS — French and Arabic voices (English uses the browser)

| Item | Details |
| --- | --- |
| Name and version | `piper-tts==1.8.0`, voices `fr_FR-siwis-medium` and `ar_JO-kareem-medium` (`rhasspy/piper-voices` rev `6b9cfaac`) |
| Developer | Open Home Foundation / Rhasspy (Piper). SIWIS dataset (French); Arabic dataset per its model card. |
| Purpose | Speaks answers and warnings in French and Arabic when the browser has no local voice for them. **English uses the browser's local voice** (Windows/macOS speech); there is no English Piper voice. |
| Size | About 63 MB per voice (121 MB both, measured); Arabic includes a 4.8 MB diacritizer |
| Execution | Server CPU (ONNX Runtime) |
| Latency (measured) | Answer → audio start: French 0.13–0.28 s, Arabic about 0.7 s |
| Quality (measured, proxy) | Arabic round trip through Whisper: 28.6% WER with the diacritizer vs 61.2% without. No listening study; Karim reports Arabic sounds "somewhat unnatural" on iPhone. |
| Code | `backend/integration/speech.py` (`LocalSpeech`) |
| Install | `pip install --target data/runtime/tts piper-tts==1.8.0 pathvalidate==3.3.1` plus `tools/integration/provision_speech.py` |
| License | Developer-reported: Piper 1.x is GPL-3.0; the voices follow their model cards (SIWIS CC-BY 4.0). Keep the MODEL_CARD files. |

### 2.11 YOLOE-26n-seg prompt-free — door relation in memory; naming and floor checks for warnings

| Item | Details |
| --- | --- |
| Name and version | `yoloe-26n-seg-pf.pt`, Ultralytics assets v8.4.0 (4,585 classes) |
| Purpose | (1) Memory path, on frames whose OCR found text: records "text on a detected door". (2) Since 2026-11-22, **conditionally** in the warning path, never as a trigger: once the view is measured to loom, it names what fills the centre (wall / door, never door state); before saying a bag is "on the floor", its segmentation must show floor at the bag's base. One pass per frame at most, only when one of these checks is needed (OBSTACLE_AWARENESS §9). |
| Size | 16 MB |
| Latency (measured) | 159–166 ms per frame on CPU |
| Accuracy (measured, 62 Commons photos) | Doors 7/20 (conf 0.25), 0/12 false doors; stairs **1/17**; boxes 2/3; odd labels ("orangutan", "dragon") indoors |
| Code / install / license | `backend/integration/doors.py`; `provision_assistive_models.py` (optional); AGPL-3.0 (developer-reported) |

### 2.12 Classical (non-learned) components

These are not neural models, but they shape quality:
- OpenCV sharpness and brightness checks, deduplication, and CLAHE for dark
  frames (Mira).
- Camera-motion estimation:
  - server: `motion.py`;
  - browser: thumbnail matching in `smoothPreview.ts`.
- Browser voice-activity detection: energy based, 0.8 s end-of-speech silence
  (`voiceActivity.ts`).

---

## 3. Models compared or rejected

Legend:
- **B** — downloaded and benchmarked by us.
- **R** — researched only (not downloaded).
- **E** — run in an earlier experiment and then removed.

### 3.1 Object detection

| Model | Status | Task | Accuracy / quality | Latency (CPU, 1280×720) | Memory | Pros | Cons | Decision |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **YOLO26n** | B, in use | 80-class detection | Frames with a false close-up "person": hands + camera 12/12, hand + bottle **3/12** | **34–37 ms** | ~5 MB weights | Fast; mature | No hazard classes | **Selected** |
| RF-DETR Nano (ONNX, `onnx-community/rfdetr_nano-ONNX`) | B | 80-class detection | Hand + bottle **11/12** false person; more spurious chairs in awareness | 89–92 ms | 108 MB | Apache-2.0 license | 2.5× slower; more false people | **Rejected (latency + accuracy)** |
| YOLOE-26n-seg-pf | B | Open vocabulary | Doors 7/20, stairs 1/17 | 159–166 ms | 16 MB | Door/box classes | Unreliable as a hazard trigger; slow | **Memory; and since 2026-11-22 only to name a looming surface and check floor under a bag (never a trigger)** |
| YOLO-World / text-prompted YOLOE | R | Prompted detection | — | — | Needs a CLIP text encoder of several hundred MB | Could target "stairs" | Not evaluated | Future work |
| Depth Anything V2 Small | R | Relative monocular depth | — | — | Extra GPU/CPU | Distance cues | Relative only, not metric | Future work |

### 3.2 Face privacy

| Model | Status | Faces ≥ 32 px | Other results | Latency | Decision |
| --- | --- | --- | --- | --- | --- |
| YuNet 0.5 alone | B | 90.9% | Profile 69.7% | — | Insufficient |
| YuNet 0.3 alone | B | 94.4% | Profile 81.0% | 58 ms | Base of the final rule |
| **YuNet 0.3 + YOLO26n-pose + small-person bands** | B, in use | **96.2%** | Profile 90.4%, occlusion 84.0% | 95 ms median (with detector) | **Selected (backend)** |
| + precision rule (weak needs a person unless small) | B, in use | 96.0% | False-mask object photos 47 → 30 | same | **Selected** |
| BlazeFace short-range | B (browser) | Not a backend candidate | Negatives scored ≤ 0.64; at 0.4 it masked 6.4% of views without faces | 7–21 ms (browser) | **Preview only, ≥ 0.75** |
| SCRFD (InsightFace) | R | — | Strong on small faces (developer-reported) | — | **Rejected (license)**: weights for non-commercial research only; only unofficial ONNX mirrors |
| RetinaFace-MobileNet | R | — | Similar accuracy to YuNet (literature) | Higher CPU cost | **Rejected (latency)** |
| Ultra-Light-Fast | R | — | Weak on small faces | — | **Rejected (accuracy)** |
| One detector for browser and backend | Considered | — | YuNet in the browser would need OpenCV.js (several MB) | — | Not done. The preview instead reuses the backend's YuNet + pose regions, moved with the camera. |

**Preview improvements, measured** (real GPU Chrome and backend, frame-numbered
video, `PRIVACY.md` §8):

| Measure | Before | After |
| --- | --- | --- |
| Views without faces: area falsely masked | 7.96% | 1.29% |
| Faces ≥ 32 px covered | 59% | 85% |
| Faces < 32 px covered | 35% | 49% |
| Preview frame rate | 16 fps | 19 fps |

### 3.3 Speech recognition

| Model | Status | Accuracy | Latency | Memory | Decision |
| --- | --- | --- | --- | --- | --- |
| **faster-whisper Base** | B, in use | en/fr exact on synthetic speech; Arabic WER 44.3% | 0.82 s CPU warm; 0.11 s GPU | 334 MiB RAM peak | **Selected (default)** |
| **faster-whisper Small** | B, in use for Arabic | Arabic WER **22.3%**, CER 6.6% | Slower than Base; GPU needs about 900 MB free | 483 MB weights | **Selected for Arabic when it fits** |
| Base with beam 5 | B | Arabic 42.5% / 12.9% | Slower | — | Rejected (small gain) |
| Qwen3-ASR 0.6B | E (removed) | Same English sentence, slightly different wording | 2.52 s warm (3.1× Base) | **5.77 GiB peak RAM** | **Rejected (latency + hardware)** |

### 3.4 Text-to-speech

| Option | Status | Notes | Decision |
| --- | --- | --- | --- |
| Browser / OS local voices | In use | English local voices on Windows; French/Arabic were missing on the test laptop | Preferred when a matching local voice exists |
| **Piper 1.8** (siwis, kareem) | B, in use | Real local synthesis; Arabic diacritizer improves the round-trip WER from 61.2% to 28.6%. 0.12–0.5 s per sentence. The only free offline Arabic voice that fits the laptop | **Kept: Arabic, and the "classic" choice**; fallback when a device has no voice |
| **Apple on-device voices, Enhanced/Premium** (iPhone app, 2026-11-26) | In use | Apple's neural voices for en/fr/ar: free, offline once downloaded in iOS Settings, no account, nothing sent anywhere, zero laptop CPU/GPU, already behind `AVSpeechSynthesizer`. The app used to take the *first* installed voice (could be Compact, Novelty or Eloquence = robotic); it now ranks Premium > Enhanced > Compact, never picks Novelty/Eloquence/Personal Voice automatically, prefers the user's region, and keeps the audio session between streamed sentences. Not listened to on a device in this session. | **Selected for the iPhone**; Piper only when no iOS voice exists for the language |
| **Kokoro-82M int8** (af_heart, ff_siwis; 2026-11-26) | B, in use | Apache-2.0 weights, kokoro-onnx int8 export (MIT), 88 MB + 27 MB voices; no new Python packages (Piper's espeak-ng + ONNX Runtime). Authors' grades: af_heart **A** (best English voice), ff_siwis **B-** (only French voice); **no Arabic**. Laptop CPU, 4 threads: 0.4 s (short) to 0.85 s per 3.5 s sentence (int8 was as fast as fp32 at a third of the size); +~200 MB RAM; 0 GPU. End to end its first sentence started at 1.44–1.63 s vs 1.56 s with the device voice (later sentences are made while the first plays). Whisper round trip: same word error as the old voices. `tools/integration/make_voice_samples.py`. | **Selected "natural voice" for English and French answers** (web default; iPhone option) |
| Chatterbox Multilingual (Resemble, MIT), Voxtral TTS (Mistral), Magpie TTS 357M (NVIDIA) | R (not installed) | Cover Arabic, but are GPU-class models: next to Qwen (4.7 GB) and Whisper on the 6 GB card they would push Qwen to the CPU (§7: a split Qwen took 15 s per answer); Chatterbox also watermarks output | Rejected (hardware) |
| XTTS-v2 / F5-TTS (neural, GPU) | R (not installed) | Same GPU problem; released weights are for non-commercial use | Rejected |
| ElevenLabs free tier | R | 10,000 credits/month (roughly 10 minutes of speech), no commercial licence, attribution required; cloud: answer text (which can contain read signs) leaves the laptop; account and API key | Rejected (privacy, quota, cost); not implemented |
| Remote/cloud voices | — | — | Excluded (privacy, offline requirement) |

### 3.5 OCR

| Option | Status | Notes | Decision |
| --- | --- | --- | --- |
| **PaddleOCR PP-OCRv5 mobile** (en / latin / arabic) | B, in use (Karim) | Arabic 29/30 words exact on synthetic degraded signs; 1.5–3.7 s CPU | **Selected** |
| Other OCR engines (Tesseract, EasyOCR, Apple Vision, …) | Not documented as benchmarked in this repository | — | No comparison recorded. Karim's `ocr/` evaluation covers PaddleOCR only. |

### 3.6 Vision-language model

| Option | Status | Notes | Decision |
| --- | --- | --- | --- |
| **Qwen3-VL 4B Instruct** (Ollama) | B, in use | 1.07 s fully on the GPU; fits 6 GB with Whisper | **Selected** |
| Larger or smaller VLMs (e.g. other Qwen3-VL sizes) | Not benchmarked | The fixed cost is image encoding (1.6–2.0 s per new frame on the RTX 3060); a smaller vision encoder would cut it, but answer accuracy and Arabic/French quality would need re-evaluation on the same cases (`tools/integration/evaluate_answers.py`, `profile_vlm.py`). Not replaced in 2026-11-22: pre-encoding and streaming were tried first because they keep accuracy. | Open decision (`PERFORMANCE.md` §8) |

**Face detectors (2026-11-22).** No replacement. The remaining server false masks were traced to
YuNet on objects; a same-frame object check removed 10% of them with no face lost
(`PRIVACY.md` §9). SCRFD remains excluded by its non-commercial weights; no other candidate
was downloaded or benchmarked this session.

### 3.7 Embeddings

Only multilingual-E5-small was benchmarked, and it is in use (§2.7). A larger
embedding model was not evaluated.

---

## 4. Measured improvements across sessions (summary)

| Area | Before | After | Source |
| --- | --- | --- | --- |
| Faces ≥ 32 px protected (backend, WIDER) | 90.9% (YuNet 0.5) | 96.2% | PRIVACY §3 |
| Object photos with false face masks (backend) | 47/135 | 30/135 | PRIVACY §6 |
| Preview: views without faces falsely masked | 7.96% | 1.29% | PRIVACY §8 |
| Preview frame rate | ≈ 2.5 fps (server frames) | 19 fps (on-device masked) | PERFORMANCE §5, PRIVACY §8 |
| False "person" warnings (awareness benchmark) | 2 | 0 | OBSTACLE_AWARENESS |
| Images saved in a 10-minute walk | 567 (≈ 111 MiB) | 71–77 (≈ 7 MB) | PERFORMANCE §5 |
| Memory questions answered correctly | 33/39 (lexical) | 38/39 | VISUAL_MEMORY |
| Qwen answer when split CPU/GPU vs fixed | 15.3 s | 1.07–1.9 s | PERFORMANCE §7 |
| 10-minute p95 request time | 4.54 s | 2.70 s | PERFORMANCE §7 |
| Arabic STT WER (human FLEURS) | 44.3% (Base) | 22.3% (Small, when it fits) | PRODUCT_ACCEPTANCE |
| Warnings, 13 room photos held / panned (synthetic) | 25 / 34 | 12 / 14 | OBSTACLE_AWARENESS §9.3 |
| Walls and doors warned before contact (synthetic approach) | 0/7 | 7/7 at 2.0 s | OBSTACLE_AWARENESS §9.3 |
| Sign-memory questions, 10-minute walk (en+fr+ar) | 37/39 (2026-11-15 set) | 41/42 (set with lists and Levantine Arabic) | VISUAL_MEMORY §9.1 |

---

## 5. Limitations (honest status)

- **Faces.**
  - Backend: about 4 in 100 identifiable-size faces in hard public photos are not
    fully covered; heavily occluded and turned-away faces are the hardest.
  - Preview: a face entering between server checks (0.4–0.8 s) relies on
    BlazeFace.
  - Remaining false masks: about 1.3% of views without faces, from YuNet on
    sockets, pizza and similar textures. Face-like artworks are also masked.
- **Objects.** COCO classes only for named warnings. Walls, doors and anything filling the
  view are warned from looming (time to contact, not class), named "wall"/"door" by YOLOE in
  about 1 of 7 cases. Stairs, steps, curbs and drop-offs are **not detected**. "On the floor"
  needs YOLOE floor segmentation (about 1 in 5 floor bags). Misclassifications occur.
- **Preview vs analysis.**
  - The preview is about 19 fps, but AI analysis is about 2.5 frames/s.
  - Warnings and answers come from the analysed frames, not the preview.
  - During fast turns, the preview briefly holds the last masked frame.
- **Speech latency.** The perceived wait (end of speech → first sound) is a
  2.5–3.3 s median.
  - Floor: 0.8 s end-of-speech silence + about 0.3 s Whisper + about 1.3 s Qwen.
  - The 1.4 s goal would need accuracy trade-offs; not decided.
  - Answers wait behind a warning that is being spoken (by design).
- **Languages.**
  - English and French transcribe best.
  - Arabic uses Base (WER 44%) whenever Small does not fit in VRAM.
  - Arabic TTS sounds less natural.
  - Dialects are not evaluated.
- **GPU memory.** 5.0–5.4 GB of 6 GB is used. Other GPU programs can push Qwen
  partly onto the CPU; `gpu_budget.py` detects this and reloads Qwen, but it
  costs a few seconds once.
- **CPU.** About 95% total CPU during live sessions on the test laptop; OCR is
  now lower priority.
- **Depth.** No metric distance. The camera is monocular, and "getting closer"
  is inferred from box growth plus a lower floor contact while the camera is steady; looming
  gives a time to contact, which equals distance only at a known walking speed. iPhone LiDAR and
  monocular depth models are only researched.
- **Not a safety device.** WorldOutLoud never says a path is safe. It does not
  replace a white cane or a guide dog, and it is not certified. Most accuracy
  numbers come from public or synthetic material; physical testing with users is
  still limited.

---

## 6. Where models live and how they are provisioned

Nothing below is committed to Git; all paths are ignored.

| Model | Path | Provisioned by |
| --- | --- | --- |
| Qwen3-VL 4B | Ollama's store | `ollama pull qwen3-vl:4b-instruct` |
| YOLO26n | `yolo26n.pt` (repository root) | `python -m tools.integration.provision_models` |
| PaddleOCR det + en/latin/arabic rec | `models/ocr/*_infer` | `provision_models` |
| YuNet, YOLO26n-pose, YOLOE, E5, BlazeFace | `models/privacy`, `models/detection`, `models/embeddings`, `web/dashboard/public/models/mediapipe` | `python -m tools.integration.provision_assistive_models` |
| Whisper Base / Small | `models/whisper-base`, `models/whisper-small` | `hf download Systran/faster-whisper-…` (README / whisper-small record) |
| Piper fr/ar | `models/tts/fr`, `models/tts/ar` | `python -m tools.integration.provision_speech` |
| RF-DETR Nano | `models/detection/rfdetr-nano` | Benchmark only. **Not needed to run the app.** |

Each provisioning tool:
- records its source URLs and SHA-256 under `data/runtime/*.json`;
- verifies files that already exist and never overwrites them;
- runs only when called explicitly.

The backend never downloads models.
