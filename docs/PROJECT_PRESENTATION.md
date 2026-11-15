# WorldOutLoud — presentation draft

## 1. Problem and constraints

A consenting user points a camera, asks aloud and hears a short answer grounded
in visual evidence. Recent useful scenes form a searchable visual memory.
This helper never establishes navigation safety, recognizes faces or replaces a
white cane/guide dog. The official PDF requires mobile + dashboard + evaluated demo.

---

## 2. Design and technology

The existing single FastAPI backend coordinates live sampled JPEG ingestion,
OpenCV selection, CPU YOLO26n, isolated PaddleOCR, PostgreSQL and scoped retrieval.
Whisper Base (CPU INT8) handles automatic/English/French; Whisper Small handles
explicitly selected Arabic (human-speech WER 44% → 22%), one model resident, with
a reported low-memory fallback. Installed Qwen3-VL4B uses Ollama. React provides the
Windows application; Karim's native SwiftUI app is preserved. Native browser
speech is preferred, with local Piper for missing French/Arabic voices.

Current pixels and historical stored evidence have separate provenance. One
serialized CV/DB worker, bounded controls and dropped busy samples avoid an
unbounded media queue. No paid AI service or hidden cloud voice is required.

---

## 3. User experience

Launch → consent → Start Live → camera and microphone permission → ask naturally
→ actual transcript/answer → local speech → listening resumes. Mic input pauses
during thinking/speech/replay. Visual memory, Q&A and advanced diagnostics are
optional expandable panels. Stop releases devices and deletes local session data.

---

## 4. What was integrated

| Member | Original responsibility preserved |
| --- | --- |
| Ahmad | FastAPI, Whisper, Qwen, orchestration, retrieval integration and backend performance |
| Mira | Frame processing/selection/enhancement, object-detector comparison, multimedia DB/search |
| Karim | Native iPhone capture/voice/speech, PaddleOCR/evidence, React dashboard and transport |
| Integration work | Local secure launcher/bootstrap, shared adapters/provenance, hands-free desktop, calibrated quality, local multilingual speech and focused verification |

Original feature history and algorithms remain. All current work awaits user
review on `integration/full-system`; no publishing/merge is implied.

---

## 5. Evidence, not claimed accuracy

Real component diagnostics used generated signs/geometric images and explicitly
synthetic speech. Whisper/Qwen handled short en/fr/ar questions; OCR read one
correctly rendered sign per language. English/French raw CER/WER were0 on those
small fixtures; Arabic short-speech words were correct but punctuation differed.
Blank OCR checks produced no false lines on those three blank images. This is not
a real-world accuracy score or user study. See the results/checkpoint for exact
timings and integration checks; do not use these fixtures as the live demo.

---

## 6. What we learned

Native browser fetch must be invoked with a valid receiver; otherwise healthy
HTTPS looked unreachable. Absolute blur thresholds depend on analysis resolution
and actual camera characteristics. Current questions must not depend on storing
every duplicate. Local voice availability differs by browser/OS. Arabic rendering
and pronunciation require correct shaping/diacritization; nonempty OCR does not
prove recognition. Passing mocked contracts does not prove physical acceptance.

---

## 7. Remaining gates and demo

Physical microphone/speaker feedback, real signs/objects, multilingual accents,
human feedback and native iPhone/Xcode acceptance remain explicit gates. The PDF
lists WebRTC/RTSP/HLS; the approved sampled-HTTPS transport needs professor/team
resolution before full compliance is claimed. Unsolicited warnings are bonus.

Use `docs/PRODUCT_ACCEPTANCE.md` for the five-minute demo and per-member questions.
Replace this draft's measured-results slide only with actually recorded results;
do not invent search quality, answer accuracy, user feedback or a completed event.
