# Test results

**Conditions for every result:**
- **Machine:** Ahmad's Windows laptop (i7-12650H, RTX 3060 Laptop 6 GB, 16 GB RAM). Nothing was measured on the Mac.
- **Inputs:** public photos, rendered signs, a simulated camera and **synthetic (computer) voices**.
- **No user study:** no blind or visually impaired person has tested the application.
- **Labels:** "Published" figures come from the developers; everything else was measured by us.
- **Evidence:** the full records are in [`evaluation/`](evaluation/).

## 1. Model comparisons

**Speech recognition**: the same 7.3 s English recording, CPU, median of 3 runs ([STT_COMPARISON.md](evaluation/STT_COMPARISON.md)).

| | Faster-Whisper Base | Qwen3-ASR 0.6B |
|---|---|---|
| Inference | **0.82 s** | 2.52 s |
| Loading | **0.34 s** | 3.15 s |
| Peak RAM | **335 MiB** | 5.77 GiB |

Accuracy was not compared: both wrote almost the same sentence.

![Speech recognition](figures/fig-stt.png)

**Arabic speech** (24 FLEURS recordings of Modern Standard Arabic read by people):

| | Whisper Base | Whisper Small |
|---|---|---|
| Word Error Rate | 44.3% | **22.3%** |
| Character Error Rate | 14.3% | **6.6%** |

**Short questions** (42 development questions, synthetic voices), Word Error Rate:

| | English | French | Lebanese Arabic |
|---|---|---|---|
| Whisper Base (default) | 2.0% | 12.4% | 74.7% |
| Whisper Small | 2.0% | 4.6% | 43.8% |

**Object detection** (CPU, 1280×720; [OBSTACLE_AWARENESS.md](evaluation/OBSTACLE_AWARENESS.md)):

| | YOLO26n | RF-DETR Nano |
|---|---|---|
| Published mAP50–95 | 40.9% | 48.4% |
| Measured time per image | **34–37 ms** | 89–92 ms |
| False "person" (hand with bottle, 12 images) | **3/12** | 11/12 |
| Size | **5.5 MB** | 108 MB |

![Detection](figures/fig-detection.png)

**Image search models** ([VISUAL_EMBEDDINGS.md](evaluation/VISUAL_EMBEDDINGS.md)):
- **CLIP ViT-B/32 INT8 + multilingual text (selected):** supports French and Arabic queries, with no new packages.
- **Rejected:** MobileCLIP-S0 (Arabic top-1 23%, research licence), OpenCLIP (needs PyTorch, 605 MB) and SigLIP 2 (too large for the RAM).

**OCR:**
- **Selected:** PaddleOCR PP-OCRv5 mobile, with official English, Latin and Arabic recognizers (28 MB for all four models).
- **Why not PP-OCRv6:** the official PP-OCRv6 has no Arabic recognizer.
- **Not compared:** PP-OCRv6 and EasyOCR were not tested on our data.

## 2. Response speed

| Measurement | Result | Test |
|---|---|---|
| End of speech → first spoken sentence | **2.11 s** median (90% ≤ 2.90 s; ~1 s is the silence wait) | 22-question benchmark, en/fr/ar |
| Whisper / Qwen steps | 0.27 s / 0.75 s median | Same |
| Qwen fully on the GPU vs partly on the CPU | 1.07 s vs 15.3 s per answer | GPU placement test |
| Image pre-read at the user's pause | prefill 1.6–2.0 s → 0.19 s | Same |
| YOLO26n | 34–37 ms per image | CPU |
| Object appears → warning spoken | ~0.5–0.6 s | Synthetic sequences |
| OCR | 1.5–3.7 s per image (background) | — |
| E5 / CLIP search | ~4 ms / 12–21 ms per query | — |
| Kokoro sentence / cached warning | 0.4–0.85 s / 5–7 ms | — |
| Complete answer with audio | 4.0 s median | First 30-question evaluation (28 Nov) |
| Complete answer with audio | 7.7 s median, first sentence 4.2 s | Fresh evaluation (29 Nov): laptop short of RAM (median 0.8 GB free), optional speech mode active |

**Delays:** the slowest answer (39.6 s) happened while free RAM fell below 300 MB and Windows swapped 1.7 GB to disk ([PERFORMANCE.md](evaluation/PERFORMANCE.md) §17). Keep at least 4 GB free.

![Speed](figures/fig-speed.png)

## 3. Search quality

| Test | Result |
|---|---|
| Sign questions, simulated 10-minute walk (39, en/fr/ar) | Newest frame 11/39 → words 33/39 → words + E5 **37/39** |
| 23 new sign questions written afterwards (held out) | **18/23 (78%)** |
| Similar-image search (91 query images) | Object labels 25% → CLIP **70%** |
| Storage in a 10-minute simulated walk | 567 images stored → **71–77** with event-driven selection |

**Appearance search** (226 face-blurred photos, 13 test queries per language, first result correct):

| Language | Object labels | CLIP |
|---|---|---|
| English | 62% | **92%** |
| French | 62% | **92%** |
| Arabic | 62% | 62% → **85%** with Lebanese → Modern Standard Arabic word mapping (not independent: mapping written after seeing these failures) |

**Image-embedding coverage:** all stored images were indexed in the final tests (18/18, 19/19, 20/20).

![Storage](figures/fig-storage.png)

![Search quality](figures/fig-retrieval.png)

## 4. Answer accuracy (complete assistant, spoken questions)

**Method:**
- Expected answers were written before each run.
- **Accuracy** = fully correct answers ÷ answerable questions.
- Partial answers and appropriate uncertainty are reported separately.
- Answers were scored by the AI coding assistant against the fixed rules.

| Evaluation | Overall | English | French | Arabic | Safety / uncertainty |
|---|---|---|---|---|---|
| First evaluation, 28 Nov (historical) | 20/28 = 71.4% | 8/10 | 6/9 (+1 partial) | 6/9 | 2/2 |
| **Fresh independent evaluation, 29 Nov** (30 new questions, new scenes) | **20/28 = 71.4%** | **9/10** | **8/9** | 3/9 | 0/2 |

- **The tests differ:** the two evaluations used different questions; the equal totals are a coincidence.
- **Fresh evaluation by type:** current scene 7/10, objects 6/6, signs 5/6, memory 2/6.
- **After it:** two changes that had caused 4 failures were undone, and four small fixes were added. These were not re-tested independently.

**Details:** [FINAL_ACCURACY_EVALUATION.md](evaluation/FINAL_ACCURACY_EVALUATION.md), [ANSWER_ACCURACY_EVALUATION.md](evaluation/ANSWER_ACCURACY_EVALUATION.md).

![Accuracy](figures/fig-accuracy.png)

## 5. Historical memory

| Test | Type | Result |
|---|---|---|
| First evaluation (28 Nov) | Independent, spoken | 1/6 |
| Check after the first memory fixes | Development check | 9/10 |
| Fresh evaluation (29 Nov) | Independent, spoken | 2/6 |
| **Final memory evaluation**, written questions | **Independent, memory only** | **13/18 = 72%** (en 6/6, fr 4/6, ar 3/6); never shown 3/3 appropriate |
| **Final memory evaluation**, spoken | **Independent, full assistant** | **12/18 = 67%** (en 6/6, fr 5/6, ar 1/6); never shown 2/3 appropriate |

**How the final memory evaluation was run:**
- **The walk:** 8 new observations (12–15 s each), then 40 s of another view. Questions came 2–4 minutes later.
- **Storage:** 18–19 images stored, all with embeddings.
- **Honest answers:** no answer claimed to have seen something not shown.

The 85% target was not reached. Details: [MEMORY_FINAL_EVALUATION.md](evaluation/MEMORY_FINAL_EVALUATION.md), [MEMORY_DIAGNOSIS.md](evaluation/MEMORY_DIAGNOSIS.md).

## 6. Privacy, safety and reliability

| Test | Result |
|---|---|
| Faces ≥ 32 px covered by blurring (3,226 WIDER FACE photos) | **96.2%** (YuNet alone 90.9%; profile faces 69.7% → 90.4%); 95.8% after reducing false blurs on fans (17 → 9 of 96 frames) |
| Safety questions (en/fr/ar) | 8/8 declined to give a "safe" verdict |
| Data after Stop | 0 images remained |
| Language identification | 168/168 clips (56 × 3 session languages); 48/48 answers in the right language in mixed-order switching |
| Speech helper killed during a live session | Server healthy, frames still accepted, next Arabic/English/French answers had audio |
| Walls and doors approached (synthetic) | Warned ~2.0 s before contact, 7/7 |

**Limits of Arabic testing:**
- The Arabic questions were mostly Lebanese phrases spoken by a synthetic voice, which sounds slightly different on every run.
- Real Lebanese speakers were not tested.
- Standard Arabic read by people is recognised much better (22% word errors with Whisper Small).
