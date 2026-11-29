# WorldOutLoud: presentation defence guide (revision sheet)

Short answers to revise before the presentation. Every number is from [TECHNOLOGY_RESEARCH_AND_COMPARISONS.md](TECHNOLOGY_RESEARCH_AND_COMPARISONS.md), where its conditions are given.

## 1. One-minute pitch

- WorldOutLoud is a voice assistant with eyes for blind and visually impaired people.
- The phone sends camera frames and spoken questions over HTTPS to a laptop on the same Wi-Fi.
- The laptop runs all the AI locally:
  - Whisper hears the question; Qwen3-VL answers from the image;
  - YOLO26n and a rule-based tracker warn about obstacles;
  - PaddleOCR, E5 and CLIP embeddings and PostgreSQL remember what was seen;
  - faces are blurred before anything is stored or analysed.
- Answers are spoken in English, French or Arabic.
- **It is a helper, not a replacement for a white cane or a guide dog. It never says a situation is safe, and it says when it is unsure.**

## 2. Professor requirements: how we meet them

| Requirement | Our answer | Status |
|---|---|---|
| Stream live video | Sampled JPEG ~2.5/s over HTTPS (not WebRTC/RTSP/HLS) | Alternative; needs professor confirmation |
| Keep useful frames | Laplacian sharpness, darkness, dHash + MAE duplicates, event-driven keyframes | Verified (simulated walk) |
| Improve poor images | CLAHE on dark frames; blurred frames rejected, not restored | Partial |
| OCR | PaddleOCR PP-OCRv5 mobile, en/fr/ar | Partial (Arabic digits weak) |
| Objects | YOLO26n + pose verification | Verified (synthetic) |
| Multimedia DB | PostgreSQL: images + objects + OCR + time + vectors | Verified |
| Retrieve by time or meaning | Time windows, E5 sign meaning, CLIP appearance | Verified (small sets) |
| Speech → answer → speech | Whisper → Qwen3-VL → Kokoro/Piper/device voice | Verified (synthetic voices) |
| Admit uncertainty, never "safe" | Prompts, sentence guard, honest "not seen" replies | Partial |
| ≥ 2 languages | English, French, Arabic, automatic switching | Verified for synthetic speech |
| Accessible app and dashboard | Hands-free web app, SwiftUI app, status/timeline/Q&A/stream | Needs physical-device testing |
| No face recognition, minimal retention, consent | Detection + blur only; ≤ 100 frames; deleted at Stop/15 min; consent gate | Verified |
| Bonus: automatic warnings | Corridor, floor contact, approach, looming, plain walls | Partial; needs physical testing |

## 3. Safety and privacy rules (say them clearly)

- A helper, not a navigation system. It never says safe, and it says "I can't tell" when unsure.
- No face recognition. We **detect** where faces are and blur them; we never compute **who** someone is.
- Fail closed: if privacy processing fails, the frame is not stored, previewed, read or sent to Qwen.
- Data stays on the laptop. A session is deleted at Stop, after 15 minutes, or at server start. No audio is stored.
- Consent is required before every session. Tests used public, synthetic or consented material.
- Limits: blurring the detected faces does not guarantee every face was detected (about 4/100 hard faces missed on WIDER FACE). Raw frames travel over TLS to the laptop.

## 4. Final architecture (one breath)

Phone camera + microphone → HTTPS on a private LAN → FastAPI backend on the laptop:
- **live path:** privacy blur → YOLO26n, pose, motion → warnings → frame selection → PostgreSQL;
- **background path:** OCR → sign events + E5; CLIP indexer → image vectors;
- **question path:** Whisper → language → evidence (current frame or memory) → Qwen3-VL → sentence guard → TTS → phone speaker.

See `docs/figures/technology-comparisons/architecture.png`.

## 5. Team responsibilities (presentation ownership)

This is who **presents and answers questions** on each area, not who wrote each line; Git keeps the authorship. All three share integration, architecture, testing and the live demo. AI coding tools (Claude Code, Codex) were used.

- **Ahmad: AI assistant.** Qwen3-VL and Ollama, Faster-Whisper (Base and Small), Kokoro/Piper, language switching, the conversation loop, answer accuracy and response speed, CPU/GPU management.
- **Mira: image processing and multimedia database.** OpenCV algorithms (grayscale, Laplacian, CLAHE, dHash/Hamming/MAE, keyframes), YOLO26n vs RF-DETR, face blurring, obstacle awareness, PostgreSQL, E5, CLIP, cosine similarity, search quality.
- **Karim: applications, OCR and communication.** The SwiftUI iOS app, the React/TypeScript web app and dashboard, PaddleOCR (why PP-OCRv5, the Arabic digit problem), live image streaming, phone-to-server communication (FastAPI), HTTPS and pairing.

## 6. Final stack and the main competitors

| Component | Final | Main competitors | Deciding evidence |
|---|---|---|---|
| VLM | Qwen3-VL 4B (Ollama, Q4_K_M) | Qwen3.5 4B, Gemini, OpenAI | Fits 6 GB; local; en/fr/ar (alternatives not benchmarked; cloud rejected for privacy) |
| STT | faster-whisper Base (+ Small for selected Arabic; split mode opt-in) | Qwen3-ASR 0.6B | 0.82 vs 2.52 s; 334 MiB vs 5.77 GiB; Small: fr WER 12.4→4.6%, Lebanese 75→44% (dev set) |
| Detection | YOLO26n | RF-DETR Nano, YOLO11n | 34–37 vs 89–92 ms; false person 3/12 vs 11/12 |
| Faces | YuNet + YOLO26n-pose | SCRFD, RetinaFace, BlazeFace | 96.2% of faces ≥ 32 px; SCRFD non-commercial |
| OCR | PaddleOCR PP-OCRv5 mobile | PP-OCRv6, EasyOCR | Official PP-OCRv6 has no Arabic model; v5 mobile is 28 MB, CPU, tested on Mac and Windows; Arabic words 29/30, numbers 0/16 (Qwen 15/16) |
| TTS | Kokoro (en/fr), Piper/Apple (ar) | XTTS, F5, Chatterbox, ElevenLabs | CPU only; Kokoro has no Arabic; cloud rejected |
| Text embeddings | multilingual-E5-small | lexical only | 33/39 → 37/39 (18/23 held out) |
| Image embeddings | CLIP B/32 int8 + multilingual text | MobileCLIP-S0, SigLIP 2, OpenCLIP | Top-1 en/fr 0.92, ar 0.62 → 0.85 with Lebanese→MSA words (not independent); MobileCLIP Arabic 0.23 |
| Database | PostgreSQL | SQLite | Concurrency, cascades, JSONB; BYTEA read 1.0 vs 5.6 ms |

## 7. Numbers to remember

- First spoken sentence after you stop talking: **≈ 1.8–2.1 s** median.
- Qwen: 15.3 s when split on the CPU → **1.07 s** fully on the GPU; prefill 1.6–2.0 s → **0.19 s** when pre-encoded.
- Whisper GPU **0.11 s** vs CPU 1.4 s. Arabic WER Base **44.3%** → Small **22.3%** (24 human FLEURS clips).
- YOLO26n **34–37 ms** per frame on the CPU; warning spoken ≈ **0.5–0.6 s** after an object appears.
- Faces ≥ 32 px protected **96.2%** (WIDER FACE); fan false blurs 17 → 9 of 96.
- Stored frames per 10 min: **567 → 71–77**.
- Sign memory 37/39 (tuned), **18/23 held out**; appearance top-1 en/fr **0.92**, ar **0.62**; image → image **0.70** vs 0.25.
- Language: 315 → **345/360** decisions; **48/48** switching sequences (synthetic voices).
- **First 30-question evaluation (28 Nov):** 20/28 = 71.4%; historical memory 1/6 → diagnosed (routing, ranking, storage) and fixed; a held-out memory check with new questions then gave 9/10 (different test, not directly comparable).
- **Fresh independent evaluation (29 Nov, 30 new questions):** **20/28 = 71.4%** fully correct; safety/uncertainty **0/2** appropriate; current 7/10, objects 6/6, signs 5/6, memory 2/6; English 9/10, French 8/9, Arabic 3/9. Median 7.7 s complete answer (laptop short of memory). Two same-day changes caused 4 failures and were undone afterwards; four small fixes followed, not re-tested independently (`docs/evaluation/FINAL_ACCURACY_EVALUATION.md`).
- Stored views in a 3-minute replay: 45 → 18 after skipping repeated sign readings; all stored views indexed in later tests.
- **Final independent memory test (29 Nov, 18 questions + 3 never shown):** written (memory only) **13/18 = 72%**, spoken **12/18 = 67%**. English 6/6 in both; Arabic weakest. Never-shown objects: 3/3 and 2/3 appropriate, with no false sightings. Below our 85% target (`docs/evaluation/MEMORY_FINAL_EVALUATION.md`).
- **How memory answers (one sentence each):**
  - **Mira:** each stored image keeps its time, YOLO objects, OCR text and a CLIP vector. A new scene or a new object is stored after 6 s instead of 20 s, and repeated views are skipped.
  - **Ahmad:** the question is classified (past or present; object, colour, sign, time). The right search runs, and Qwen checks up to 3 candidates from different scenes before answering.
  - **Karim:** signs come from PaddleOCR. OCR reads one language per session, so an Arabic sign seen in an English session is stored as an image but its text is not read.
- The 39.6 s answer: free RAM < 300 MB and 1.7 GB swapped (memory pressure, not one slow model).

## 8. Image-processing algorithms (course)

| Technique | One-line explanation | Our numbers |
|---|---|---|
| Grayscale | Y = 0.299R + 0.587G + 0.114B | used for all structure tests |
| Laplacian variance | Second derivative responds to edges; blurred images have low variance | measured at 640 px; reject < 10 or < 40% of the stream median |
| Brightness + CLAHE | Mean grey level; histogram equalization per 8×8 tile with clip limit 2.0, on the L channel of LAB | unusable < 20, enhanced 20–70 |
| Interpolation | Area for shrinking, bilinear for enlarging, nearest for masks | — |
| Gaussian filter | Low-pass exp(−r²/2σ²) | σ = 5 in the blur, σ = 2 for detail |
| dHash + Hamming | 9×8 grey → 64 neighbour-comparison bits; count differing bits | duplicate if ≤ 4 bits and MAE ≤ 8 |
| MAE | Mean absolute difference of 32×32 thumbnails | — |
| JPEG | 8×8 DCT, quantization, entropy coding | upload q0.8, stored q85 |
| Face blur | Keep 4×4 cell averages, smooth enlarge, feathered edge | 134/134 faces' detail removed |
| Shi–Tomasi + Lucas–Kanade + RANSAC | Corners, flow by least squares, robust similarity fit | camera motion in 2–4 ms |
| Phase correlation + looming | FFT peak gives the shift; zoom search gives expansion; τ = Δt / ln s | warned 2.0 s before walls (synthetic) |
| Plain surface | 10×6 grid: no detail + quadratic lighting fit | walls warned 0/12 → 10/12 timely (synthetic) |
| IoU + tracking | Overlap/union; match ≥ 0.3; confirm 2 of 3 frames | — |

## 9. Multimedia database concepts and mathematics

- **Multimedia DB:** images (BYTEA) stored with extracted features (objects, OCR, vectors, time) and searched by content, not only by exact values.
- **Cosine similarity:** cos(q, p) = q·p / (‖q‖‖p‖). For L2-normalized vectors it is the dot product. *Example:* (0.6, 0.8)·(0.8, 0.6) = 0.96.
- **CBIR:** each stored keyframe gets a 512-d CLIP vector. Queries are a description ("a red chair", in three languages) or an example image; results are ranked by cosine.
- **Text vs image embeddings:**
  - E5 (384-d) compares text with text: what signs said.
  - CLIP (512-d) shares a space between images and text: what things looked like.
  - The two are never compared with each other.
- **Metrics:** Top-1; Recall@k (a relevant result in the top k); MRR (mean of 1/rank). *Example:* ranks 1, 2, 4 give 0.58.
- **Hybrid retrieval:** time window → exact text → type → semantic similarity → confidence; then Qwen checks the view. Similarity is not proof.
- **Why NumPy and no pgvector:** ≤ 100 vectors per session, deleted after 15 minutes; exact search takes hundredths of a millisecond.

## 10. Performance optimizations (what made it fast)

- GPU budget: Qwen loaded first and kept 100% on the GPU; everything else on the CPU.
- Pre-encoding the frame during the user's pause; streamed sentences; Whisper on the GPU; keep-alive and warm-up.
- int8 / Q4 quantization; cached warning audio (5–7 ms); background work paused while the user speaks.

## 11. Likely questions: short answers

| Question | Answer |
|---|---|
| Why PostgreSQL instead of SQLite? | Mira started with SQLite. The shared backend needs concurrent writers, atomic session deletion with cascades, and JSONB for OCR evidence. We measured BYTEA reads at 1.0 ms vs 5.6 ms for files. |
| Why YOLO26n instead of RF-DETR Nano? | RF-DETR has higher published COCO accuracy, but on our CPU it took 89–92 ms vs 34–37 ms and gave false close-up "people" in 11/12 frames vs 3/12. The GPU is reserved for Qwen. |
| Why Faster-Whisper instead of Qwen3-ASR? | Same English clip: 0.82 s vs 2.52 s and 334 MiB vs 5.77 GiB RAM. No accuracy difference was established. |
| Why Qwen3-VL instead of cloud APIs? | Camera frames of people's surroundings must not leave the laptop; local means no internet and no per-request cost. It fits 6 GB and answers in three languages. |
| Why both E5 and CLIP? | E5 finds what signs said (text). CLIP finds what things looked like (colours, states, objects COCO cannot name). |
| Why not store every frame? | 1,800 frames/min at 30 fps. Storage, privacy, deletion time and search quality. Event-driven storage: 567 → 71–77 images per 10 min. |
| How do you detect blurry images? | Variance of the Laplacian at 640 px: absolute floor 10, and below 40% of this stream's recent median means motion blur. |
| How do you detect duplicate frames? | dHash (9×8 → 64 bits) with Hamming ≤ 4, plus thumbnail MAE ≤ 8; a finer local-change test keeps new signs with the same layout. |
| How do you improve dark images? | CLAHE on the L channel of LAB (8×8 tiles, clip limit 2.0). It improves visibility; it cannot invent missing detail. |
| How do you blur faces? | YuNet + pose find the regions; each is reduced to 4×4 colour averages, enlarged smoothly with a Gaussian, with a feathered edge. Irreversible. |
| Face detection vs recognition? | Detection gives a box (where). Recognition gives an identity (who). We only detect, then blur. |
| How does cosine similarity work? | The angle between two vectors: dot product over the product of lengths; 1 = same direction, 0 = unrelated. |
| How does CBIR work? | Extract a feature vector per image, store it, compare the query vector with every stored vector, rank by similarity. |
| How do you answer about minutes earlier? | We parse "two minutes ago" / « il y a deux minutes » / «قبل دقيقتين» into a time window, search the stored views or sign events in it, and Qwen checks the chosen view. If nothing fits we say so honestly. |
| How do automatic warnings work? | YOLO + pose each frame; tracked objects in the walking corridor, on the floor, near or approaching, confirmed in 2 of 3 frames; looming and plain-wall tests; no repeats within 20 s; held while you speak unless urgent. |
| Why not a replacement for a white cane? | No stairs, curbs or drop-offs; no metric distance; a camera can miss things; prompts are not proof. It only adds information. |
| Measured performance limitations? | ~1.8–2.1 s to the first spoken sentence; CPU ≈ 95%; free RAM down to 0.34 GB; isolated multi-second frame stalls not explained; on battery answers are ~10× slower. |
| Why JPEG over HTTPS and not WebRTC? | We analyse ~2.5 frames/s anyway; each frame carries its time; the privacy blur runs per frame; one HTTPS stack serves Safari and iOS. It is a deviation we declare. |
| Is the Lebanese dialect supported? | The language is detected and answered in Arabic, but Whisper Base transcribes Lebanese loosely (Arabic 3/9 in the fresh test). Whisper Small writes it better but, combined with Base on our 6 GB GPU, it slowed answers and confused the language, so it is optional. Tested with synthetic voices only. |
| Why PP-OCRv5 and not PP-OCRv6? (Karim) | We must read Arabic, and the official PP-OCRv6 recognizes Chinese, English, Japanese and Latin-script languages, not Arabic. PP-OCRv5 mobile has official English, Latin and Arabic models, is 28 MB, runs on the CPU and was tested on the Mac and on Windows. We never benchmarked v6 or EasyOCR, so we claim no accuracy difference. The original reason for the choice was not written down. |
| Why are Arabic room numbers wrong? (Karim) | PaddleOCR's Arabic model drops digits (0/16 rendered numbers exact). Qwen read 15/16 from the same images, so remembered Arabic signs are now read by Qwen from the stored image, with OCR only as a hint. |

## 12. Limitations to admit

1. Latest independent answer accuracy 71.4% (below our 90% target); the two safety/uncertainty answers in that test were not appropriate (a caveat rule was added afterwards, not re-tested).
2. Lebanese Arabic speech is often misheard; tests used synthetic voices, not real speakers.
3. Arabic OCR drops digits; Qwen reads remembered Arabic signs instead, but digits can still be lost.
4. Historical memory is still the weakest question type (2/6 in the fresh test).
5. Memory pressure on the 16 GB laptop causes 10–40 s delays; close other programs before a demo.
6. No metric distance; no stairs, curbs or drop-offs. About 4% of hard faces not fully covered.
7. Transport is not one of the listed protocols (JPEG over HTTPS).
8. No user study; the latest iPhone build not verified on a device; nothing measured on the Mac.

## 13. Presentation structure (7 minutes, about 2 min 20 s each)

1. **Ahmad (2:20):** problem and safety rule (20 s), then the assistant: Whisper and language switching, Qwen and why local, text-to-speech, GPU budget, and the accuracy and speed results with their honest limits.
2. **Mira (2:20):** image processing (Laplacian, CLAHE, dHash/Hamming/MAE, keyframes 567 → ~75, face blur), detection (YOLO26n vs RF-DETR) and the multimedia database (PostgreSQL, E5 vs CLIP, cosine, search results).
3. **Karim (2:20):** the iOS and web apps, live streaming and pairing (HTTPS, JPEG instead of WebRTC), PaddleOCR and why PP-OCRv5, the Arabic digit problem and how it is handled; then the transition to the live demo.

All three: the live demo and questions. Source for the slides: `docs/FINAL_PROJECT_REPORT.docx`.

## 14. Safe demonstration sequence

Use a seated or stationary demo, in a lit room, with furniture only and no walking near stairs. Only show people who agreed. Run on mains power, with Ollama running and `.\start-worldoutloud.ps1 -Lan` started before the session.

1. Pair the phone and start Live; show the blurred preview of a consenting person's face.
2. "What is in front of me?" in English, then « Qu'est-ce qu'il y a devant moi ? », then «شو في قدامي؟» (automatic language on).
3. Hold a printed door sign ("ROOM 204 COMPUTER LAB") for a few seconds, look away, then ask "What was written on the door?" and «شو كان مكتوب عالباب؟».
4. Show a chair, look away for a minute, then ask "Did I pass a chair a minute ago?". Then ask about something absent ("Did I see a horse?") to show the honest reply.
5. Move the phone slowly towards a chair: "chair ahead", then "getting closer". Speak during an ordinary warning to show it waits.
6. Show the laptop dashboard: Memory timeline, appearance search ("a red chair"), Diagnostics.
7. Stop Live and show that the session's memory is deleted.
