# Visual memory by appearance: image embeddings in the multimedia database

Status: 2026-11-28, branch `feature/ios-privacy-voice-performance`.
Code:
- `backend/integration/image_embeddings.py`;
- `service.py` (indexer, storage and ranking);
- `memory.py` (`choose`, `visual_query`, `visual_scores`);
- `routes.py` (search endpoints);
- `web/dashboard/src/components/MemoryView.tsx`.

Evaluation:
- `tools/integration/evaluate_visual_retrieval.py`, with `visual_retrieval_queries.json` and
  `visual_retrieval_labels.json`;
- `tools/integration/benchmark_spoken_latency.py --scene-period`.

**Evidence labels** (as in the technical reference):
- **[Measured]** our runs on the development laptop (i7-12650H, RTX 3060 6 GB, 16 GB RAM).
- **[Published]** quoted from the developer's model card or paper; not verified by us.
- **[Code]** what the implementation does.

## 1. Audit: what existed before this change

| Question | Answer and evidence |
|---|---|
| Were image embeddings generated? | **No.** No code path produced image vectors. |
| Were they stored? | **No.** Mira's `embeddings` table (`frame_id` PK/FK, `model`, `vector BYTEA`, `dimensions`) existed but stayed empty. |
| Were they used in retrieval? | **No.** `backend/mira/semantic.py` raised `NotImplementedError` ("Semantic retrieval is disabled…"), and the CLI rejected `semantic-*` commands. |
| Which model was implemented before? | Mira's first commit (`71a9e96`, 2026-11-09): **OpenCLIP ViT-B-32, `laion2b_s34b_b79k`**, loaded with `open_clip` + PyTorch. Text→image search with cosine similarity, SQLite SQL (`?` placeholders, `INSERT OR REPLACE`). |
| Why was it disabled? | **Implementation compatibility, not performance.** When Mira migrated to PostgreSQL (`e806658`, 2026-11-12; `a5b7405`, 2026-11-13), the semantic module was not ported: "The previous implementation used SQLite SQL and has not been ported or evaluated" (`semantic.py`). `requirements/mira/semantic.txt` also pinned `Pillow<13`, which conflicts with the backend's Pillow 13.0.0 ("No conflicting Pillow constraint is added"). **No performance measurement of OpenCLIP exists in the repository.** |
| Could it be restored as it was? | Not efficiently. It needs `open_clip_torch` and PyTorch in the backend process, 605 MB fp32 weights, an older Pillow, and its text side is English only. |
| What retrieval existed? | **Time** (`frames_time`), **objects** (`objects_label_frame`, YOLO labels), **OCR text** (substring), and **sign events with E5 text embeddings** (`wol_events`, hybrid lexical + semantic, `VISUAL_MEMORY.md`). |
| What was missing? | Any search by **appearance**: colours, states (open/closed), things YOLO's 80 COCO classes do not name (fire extinguisher, bin, stairs), whole-scene similarity, and image→image search. Non-sign memory questions used `memory.choose`: requested COCO label, else the **newest** stored view. |

**Baseline of the working system:**
- 489 backend tests and 136 web tests passed at commit `01fde8a`.
- Full-system performance was measured before any change (§7).

## 2. Retrieval methods of the final database

| Method | Data | Used for | Status |
|---|---|---|---|
| Temporal | `frames.captured_at`, `wol_events.first_seen/last_seen` (indexed) | "3 minutes ago", "between 3 and 5 minutes" | existing |
| Object | `objects` (YOLO26n label, confidence, box) | "Was there a chair?" | existing |
| OCR text | `frames.ocr_text`, `wol_ocr.payload`, `wol_events.text` | "What was written on the door?", room numbers | existing |
| Text semantic | `wol_events.vector` (multilingual-E5-small, 384-d) | Sign meaning across languages ("the computer lab") | existing |
| **Visual semantic** | `embeddings.vector` (CLIP ViT-B/32, 512-d) + multilingual CLIP text student | "Did I pass a red chair?", "une porte ouverte", "طفاية حريق" | **new** |
| **Image → image** | `embeddings.vector` | "Similar views" of a stored view, or of the current camera view | **new** |
| Hybrid | CLIP similarity + YOLO label bonus + time window, then Qwen examines the chosen view | Spoken memory questions | **new rule in `memory.choose`** |

- **E5 and CLIP coexist** and are never compared with each other. E5 vectors (384-d) live in `wol_events`;
  CLIP vectors (512-d) live in `embeddings`.
- **Sign questions** still use events, OCR and E5.
- **Appearance questions** use CLIP.
- **Current-view questions** keep their fast path and never touch either.

## 3. Research: which image-embedding model fits this laptop

### 3.1 Candidates (published specifications)

Sources: Hugging Face model cards and APIs, read 2026-11-28; ONNX sizes are the listed file sizes.

| Criterion | OpenCLIP ViT-B/32 LAION-2B (Mira's) | OpenAI CLIP ViT-B/32 | OpenAI CLIP ViT-B/16 | MobileCLIP-S0 | SigLIP base p16-224 | SigLIP 2 base p16-224 | CLIP-B/32 multilingual student |
|---|---|---|---|---|---|---|---|
| Parameters | 151.3 M [Published, safetensors] | ≈151 M (same architecture) | ≈150 M | 11.4 M image + 42.4 M text [Published] | 203.2 M [Published] | 375.2 M [Published] | 134.7 M text only [Published] |
| Embedding dimensions | 512 | 512 | 512 | 512 | 768 | 768 | 512 (CLIP B/32 space) |
| Image encoder | ViT-B/32 | ViT-B/32 | ViT-B/16 (4× more image tokens) | MCi0 hybrid conv/attention [Published] | ViT-B/16 | ViT-B/16 | — (uses CLIP B/32's) |
| Text encoder | CLIP transformer (English) | CLIP transformer (English) | same | MobileCLIP text (English) | SigLIP text (English) | Gemma tokenizer, multilingual | DistilBERT-multilingual, 50+ languages |
| Ready ONNX export | **No** (needs `open_clip` + PyTorch) | Yes (Xenova): vision int8 89 MB, fp32 352 MB; text int8 65 MB | Yes: vision int8 88 MB | Yes: vision fp32 46 MB / int8 12 MB; text int8 43 MB | Yes: vision int8 100 MB, text int8 112 MB | Yes: vision int8 95 MB, text int8 283 MB | Yes: quint8 135 MB |
| Published zero-shot ImageNet-1k | **66.6%** [Published] | ≈63% [Published, CLIP paper (Radford et al. 2021); not re-read for this document] | ≈68% [same source] | **67.8%** [Published] | higher (not quoted) | higher (not quoted) | n/a (text side only) |
| French / Arabic text | No | No | No | No | No | **Yes** (multilingual training) [Published] | **Yes**, 50+ languages [Published] |
| Licence | MIT | MIT weights; card: research use, "any deployed use case … out of scope" | same as B/32 | **apple-amlr** (research licence) | Apache-2.0 | Apache-2.0 | Apache-2.0 |

### 3.2 Eliminated by research, not downloaded

| Model | Reason |
|---|---|
| **Mira's OpenCLIP LAION ViT-B/32** | Needs `open_clip` + PyTorch inside the backend process (a new major dependency; PyTorch exists only in the separate CPU detection runtime) and 605 MB fp32 weights. Its text side is English only, and no multilingual student is aligned to the LAION weights. Its published ImageNet advantage (66.6% vs ≈63%) does not fix Arabic/French. |
| OpenAI CLIP ViT-B/16 | Same text limits as B/32, about 4× the image compute (196 vs 49 patch tokens), and no multilingual student for its space. |
| SigLIP base | English text only; larger than B/32 (203 M). |
| SigLIP 2 base | Multilingual, but 375 M parameters and a 283 MB int8 text encoder (+378 MB to download). RAM is the laptop's tightest resource (§7). It would be tested only if B/32 + the multilingual student failed in Arabic/French; it did not fail outright (§5). |
| OpenCLIP xlm-roberta-base ViT-B/32 (LAION-5B) | Multilingual, but no ONNX export; needs `open_clip`/PyTorch. Published ImageNet 62.3%. |
| jina-clip-v2 | 865 M parameters; CC BY-NC 4.0 licence. |
| pgvector / FAISS / Milvus / Chroma | Not models: see §6.3. |

### 3.3 Shortlist that could change the decision (downloaded and measured)

1. **OpenAI CLIP ViT-B/32 image encoder (int8 and fp32)** + **multilingual student** (one embedding space for
   en/fr/ar), and CLIP's own English text tower for comparison.
2. **MobileCLIP-S0** (int8 and fp32 vision): the efficiency alternative, published 67.8% with a 12–46 MB image
   encoder. Its text side is English only.

**Downloaded for this research:**
- CLIP B/32 vision int8 89 MB, fp32 352 MB (quantization check only), text int8 65 MB (comparison only);
- multilingual student 138 MB;
- MobileCLIP-S0 vision int8 12 MB, fp32 46 MB, text int8 43 MB.

All files are in ignored `models/embeddings/`, with revisions and SHA-256 in ignored
`data/runtime/visual-embedding-candidates.json`.

## 4. Final technology

| Item | Value |
|---|---|
| Image encoder | OpenAI CLIP **ViT-B/32** vision tower: 12-layer vision transformer on 32×32 patches of a 224×224 image, projection to 512-d. **int8 ONNX** export `Xenova/clip-vit-base-patch32` @ `6b7c5237`, file `vision_model_quantized.onnx`, 89.1 MB (SHA-256 `583fd111…`) |
| Text encoder (all languages) | `sentence-transformers/clip-ViT-B-32-multilingual-v1` @ `58edf8ca`: DistilBERT-multilingual (134.7 M parameters, 50+ languages) distilled to reproduce CLIP B/32's text embeddings. **quint8 ONNX for AVX2** (135.4 MB) + mean pooling + 768→512 linear layer (1.6 MB safetensors, read with NumPy) |
| Vector | 512 float32, **L2-normalized**; stored as `BYTEA` (2,048 bytes) in `embeddings`, with `model = openai-clip-vit-b32-int8`, `revision = xenova-6b7c5237`, `normalization = l2` |
| Similarity | Cosine = dot product of normalized vectors (NumPy), per session (≤ 100 stored views) |
| Image preprocessing | Two overlapping **square views** covering the whole 16:9 frame (one for near-square frames), area-interpolated to 224×224, RGB, CLIP mean/std. The frame vector is the normalized mean of the view vectors |
| Runtime | ONNX Runtime 1.31.1 CPU, **1 intra-op thread**, thread priority **lowest** (Windows), **memory arena off** |
| RAM [Measured] | image model **+84 MB**, multilingual text **+128 MB**; both fully returned when released |
| GPU | **none** (no CUDA runtime added; Qwen and Whisper keep the GPU) |
| New Python packages | **none** (ONNX Runtime, `tokenizers`, NumPy and OpenCV were already dependencies) |
| Licences | CLIP weights MIT (OpenAI's model card limits the *intended use* to research; see §9), multilingual student Apache-2.0, Xenova ONNX export MIT |

## 5. Retrieval quality [Measured]

### 5.1 Method

**Collection: 226 images**, every one face-redacted by the production `FaceRedactor` before embedding (as stored
keyframes are).
- **126 Commons photos** fetched for this test (`fetch_commons_samples --set visual-retrieval`): coloured chairs,
  white/black cars, open/closed doors, bottles on tables, empty tables, fire extinguishers, bins, plants, laptops
  with cups, bicycles.
- **100 distractors:** the existing face-privacy hard negatives (fans, clocks, plates, pizza, manholes, lamps,
  mirrors, sockets, balls, buttons).
- **Exclusions:** 9 close-up texture shots and duplicate files.

**Labels:**
- Every image was tagged **by eye on contact sheets before any retrieval run**
  (`visual_retrieval_labels.json`).
- Compound tags name an object with an attribute (`red_chair`, `open_door`, `white_car`).
- Commons search results are noisy: a "black car" search returned two empty roads, so labels, not search terms,
  define relevance.

**Queries:**
- **21 queries**, written before any result (`visual_retrieval_queries.json`), each in **English, French and
  Arabic** and in two forms:
  - a description ("a red chair");
  - a spoken question ("Did I pass a red chair?", "هل مررت بكرسي أحمر؟"; the question words are removed by
    `visual_query`).
- **Tune split, 6 queries:** used only to set the acceptance threshold. One query is about something absent
  ("a piano").
- **Test split, 15 queries:** reported, never tuned on. Two are absent ("a horse", "a swimming pool"); one is a
  rare attribute ("a red car", 2 images).

**Metrics:**
- **Top-1:** the first result is relevant.
- **Hit@k** (reported as Recall@k): at least one relevant image in the top k.
- **MRR:** mean reciprocal rank.
- **Abstention:** the best score of an absent query is below the acceptance threshold.

**Methods compared on the same collection:**
- **object:** YOLO26n labels ≥ 0.5, query → COCO label.
- **text semantic:** E5 between the query and a text description of each image's YOLO labels. That is what the
  existing text search can do on frames without signs.
- **image:** CLIP text→image.
- **hybrid:** CLIP + YOLO label bonus, the production rule.

### 5.2 Text → image, test split, spoken-question form (13 present + 2 absent queries per language)

| Metric | Object search | Text semantic (E5) | Image (CLIP) | **Hybrid (production)** |
|---|---|---|---|---|
| Top-1, English | 0.62 | 0.46 | 0.85 | **0.92** |
| Top-1, French | 0.62 | 0.31 | 0.85 | **0.92** |
| Top-1, Arabic | 0.62 | 0.23 | 0.62 | **0.62** |
| Recall@3 (en / fr / ar) | 0.69 / 0.69 / 0.69 | 0.69 / 0.69 / 0.54 | 0.92 / 0.92 / 0.77 | **1.00 / 0.92 / 0.85** |
| Recall@5 (en / fr / ar) | 0.77 / 0.77 / 0.77 | 0.85 / 0.85 / 0.77 | 1.00 / 0.92 / 0.92 | **1.00 / 1.00 / 0.92** |
| Absent things correctly not answered (en / fr / ar) | 2/2 each (no COCO label) | — (always answers) | 1/2, 1/2, 2/2 | **1/2, 1/2, 2/2** |
| Visual attributes (colour/state queries) | not possible (no colours/states) | not possible | yes | yes |
| Objects outside COCO (bin, extinguisher) | not possible | not possible | yes | yes |
| Query latency (encode + rank 226 vectors) | < 1 ms | ≈ 4 ms (E5) | ≈ 4 ms + 0.02 ms | same as image |

Object search answers the same in every language only because its words were hand-mapped (`COCO_WORDS`).
It cannot express "red", "open", "empty", "bin" or "fire extinguisher".

**Failures (hybrid, test split):**
- English and French miss only "an empty table": a fully set dining table ranks first.
- Arabic misses five:
  - Lebanese dialect words: "باب **مسكّر**" (closed), "طاولة **فاضية**" (empty), "سيارة **حمرا**" (red);
  - "قنينة على طاولة" (bottle on a table) and "لابتوب وكوب" (laptop and cup).

  The multilingual student was distilled mostly on Modern Standard forms. Arabic is the weakest language here,
  as in speech recognition.

### 5.3 Model and preprocessing choices (same test queries; top-1 en / fr / ar, hybrid)

| Variant | Top-1 en / fr / ar | Image→image top-1 / hit@5 | Embedding time per frame* | Decision |
|---|---|---|---|---|
| **CLIP int8, two views + multilingual text** | **0.92 / 0.92 / 0.62** | **0.70 / 0.90** | 261 ms median (2 views) | **selected** |
| CLIP int8, centre crop + multilingual | 0.92 / 1.00 / 0.62 | 0.69 / 0.87 | 111 ms | rejected: misses objects at the frame sides (44% of a 16:9 frame is cropped away) |
| CLIP int8, squashed + multilingual | 0.92 / 1.00 / 0.69 | 0.68 / 0.92 | 96 ms | rejected: distorts shapes; no measured advantage |
| CLIP **fp32**, two views + multilingual | 0.92 / 0.92 / 0.69 | 0.69 / 0.91 | 233 ms | rejected: same quality, 4× the file (352 MB) |
| CLIP int8 + CLIP's own **English** text tower | 0.92 / 0.46 / 0.38 | — | — | rejected: English only (extra +52 MB RAM for no English gain) |
| **MobileCLIP-S0 fp32** + its text tower | 0.92 / 0.69 / 0.23 | **0.77 / 0.93** | 153 ms | rejected: English-only text (Arabic fails), research-only licence |
| MobileCLIP-S0 int8 | 0.08 / 0.23 / 0.31 | 0.11 / 0.33 | 287 ms | rejected: the int8 vision export is broken (its own config marks the vision tower fp32-only) |

\* Evaluation timings: one thread, while the evaluation also ran detection and redaction. In the live system the
job runs at the lowest thread priority (§7).

### 5.4 Image → image (91 query images, label-based relevance)

| Method | Top-1 | Recall@3 | Recall@5 | MRR |
|---|---|---|---|---|
| Objects in common (Jaccard of YOLO labels) | 0.25 | 0.36 | 0.45 | 0.34 |
| **CLIP int8, two views** | **0.70** | **0.84** | **0.90** | **0.79** |

### 5.5 Thresholds (set on the tune split only)

- **Acceptance score `VISUAL_ACCEPT['multilingual']` = 0.278.** On the tune queries, absent scenes scored at most
  0.274 and correct matches at least 0.283. On the test split it rejected 4 of 6 absent queries (all languages)
  and wrongly rejected 2 present Arabic queries.
- **Label bonus `LABEL_BONUS` = 0.03**, chosen a priori. The tune queries did not discriminate (top-1 0.733 for
  every bonus from 0 to 0.08). On the test split, any bonus ≥ 0.01 raised top-1 from 0.78 to 0.85.
  **Reported as a post-hoc observation, not a tuned result.**
- Similarity is **never** the answer. A spoken question sends the chosen stored view to Qwen, with the
  instruction that similarity is not proof and that it must say when the image does not show what was asked
  (§6.2).

## 6. Architecture and database integration

```mermaid
flowchart LR
  F[Live frame] --> P[Face privacy: blur, fail closed]
  P --> S[Mira selection: sharp, new, not duplicate]
  S -->|stored keyframe: text or 20 s keyframe| DB[(frames + objects + OCR)]
  S -.->|redacted pixels, 2 squares 224 px| Q[Bounded queue, max 24]
  Q -->|one job at a time, when idle| E[CLIP ViT-B/32 int8, ONNX CPU, 1 thread, lowest priority]
  E -->|vector| W[Session worker writes it, only if the frame still exists]
  W --> EMB[(embeddings: frame_id, model, revision, vector 512 x float32)]
  U[Question / Memory screen] --> T[visual_query: description only]
  T --> M[Multilingual text student, ONNX CPU]
  M --> R[Cosine vs this session's vectors + YOLO label bonus + time window]
  EMB --> R
  R -->|best view >= 0.278| Qwen[Qwen3-VL examines the stored view]
  R -->|nothing| No[Honest answer: no saved view clearly shows it]
```

### 6.1 Background work (never on the live path)

- **Queued:** only frames that `save_candidate` actually stored (text frames, keyframes, object reads), after
  privacy redaction and Mira's selection. The queue holds the two 224-px views (≈ 300 KB), not the frame.
- **One job at a time** on its own thread (`wol-image-embedding`), thread priority *lowest*, 1 ONNX thread.
  A job takes 0.1–0.3 s and is never interrupted.
- **A job starts only when `visual_wait()` is `None`.** It waits when:
  - the user is speaking (`/prepare` in the last 8 s);
  - a question is open or an answer was spoken in the last 3 s;
  - an urgent warning (approach/looming/near field) was raised in the last 3 s;
  - the median of the last 5 live frames is above 500 ms;
  - whole-machine CPU is above 97% (the job thread already runs at the lowest priority; the first gates, 85% CPU
    and one slow frame over 300 ms, let the indexer run almost never on this laptop: §7.3);
  - free RAM is below 500 MB. Under memory pressure it also releases the image model at once.
- **Bounded:** a queue of 24, oldest dropped when full. A **backfill** looks for stored frames without a current
  vector at most every 5 s while idle, one per pass, one attempt per frame.
- **Coverage is reported**, never assumed: `GET /sessions/{id}/memory/visual/status` gives stored views,
  embedded views, waiting jobs, deferral reasons and job times.
- **Models load lazily:**
  - the image model on the first job;
  - the text encoder only when an appearance question arrives (`routes._load_appearance_search`, outside the
    session worker, about 1 s once).

  They are released after 60 s (image) and 300 s (text) without use.
- **Off switch:** `WOL_IMAGE_EMBEDDINGS=0`. A missing model, a load failure or a job failure only reduces coverage;
  startup never depends on it.

### 6.2 Search

| Interface | What it does |
|---|---|
| Spoken memory question (`mode=auto`, past tense: "Did I pass a red chair?", "Est-ce que j'ai vu…", "شفت…") | `recall` → `visual_similarities` (only if the question still has descriptive words after `visual_query`) → `choose(visual=…)`. Best hybrid score ≥ 0.278 → that stored view goes to Qwen with the prompt: "selected because it LOOKS similar… similarity is not proof… if it does not clearly show what the user asked about, say so; never claim it was seen without visible evidence". Nothing ≥ 0.278 → spoken: "I don't have a saved view that clearly shows that. I only keep some views, so it may still have been there." A view not embedded yet is used only if its stored YOLO labels name the asked object, never the newest view by default. Any saved-view answer that claims absence ("you did not see…") is replaced by the same honest sentence (`intent.guard(stored=True)`). |
| `GET /sessions/{id}/memory/visual?q=…&language=…` | Text → image ranking for the Memory screen (frame ids, similarity, time, YOLO labels, OCR text; never pixels or vectors) |
| `GET /sessions/{id}/frames/{frame_id}/similar` | Image → image from a stored view's vector (409 if not embedded yet) |
| `GET /sessions/{id}/memory/similar-to-current` | Image → image from the newest **privacy-checked** live view; embedded outside the session worker, never stored |
| `GET /sessions/{id}/memory/visual/status` | Coverage and indexer state (counts only) |

**Never touched:** current-view questions ("What's in front of me?") keep their fast path, and sign/text
questions keep event memory (OCR + E5).

### 6.3 PostgreSQL

Mira's **reserved `embeddings` table is reused and only extended** (`backend/integration/schema.sql`,
`ALTER TABLE … ADD COLUMN IF NOT EXISTS`). No table, column or row is dropped. Mira's own four-column insert still
works (tested).

| Column | Meaning |
|---|---|
| `frame_id` BIGINT PK, FK → `frames(id)` **ON DELETE CASCADE** | one vector per stored view |
| `model` TEXT | `openai-clip-vit-b32-int8` |
| `revision` TEXT (new) | `xenova-6b7c5237` |
| `normalization` TEXT (new) | `l2` |
| `vector` BYTEA | 512 × float32 = 2,048 bytes |
| `dimensions` INTEGER | 512 |
| index `embeddings_model(model, revision)` (new) | searches only compare vectors of the running model and revision |

**Lifecycle:**
- A pruned frame, Stop Live, session expiry or server start deletes the frames, and the cascade deletes their
  vectors (tested).
- A job finishing after its frame or session was deleted writes nothing: the insert is
  `… SELECT … WHERE EXISTS (frame of this session)`, and the worker also checks that the session is alive
  (tested).
- Writes happen on the session worker thread only, on its single connection.

**Why no pgvector, FAISS, Milvus or Chroma:**
- A session holds at most 100 stored views. Ranking all of them is a 100 × 512 matrix-vector product: **0.02 ms**
  measured in the evaluation (226 vectors).
- Sessions are isolated, and everything is deleted after 15 minutes.
- An approximate-nearest-neighbour index helps only at tens of thousands of vectors. It would add an extension or
  a service, and a second store to keep consistent with deletion.
- Revisit if memory ever spans days or users.

## 7. Performance and resource evaluation [Measured]

### 7.1 Method

**Harness:** `tools/integration/benchmark_spoken_latency.py`, a replay of the phone app with real requests against
an isolated test backend with every model. Each run asks 22 spoken questions (en, fr, ar; Windows/Piper voices)
while frames stream at about 2.5/s.

**Resources:** a sampler records once per second:
- whole-machine CPU, free RAM and page-file use;
- backend memory (working set);
- VRAM;
- Qwen's placement (`ollama ps`).

**Workloads:**

| Workload | Keyframe interval | Scene changes | Purpose |
|---|---|---|---|
| **Ordinary** | 20 s (default) | Before each question | Normal use |
| **Demanding** | 2 s (`WOL_KEYFRAME_INTERVAL=2`) | Every 2 s (`--scene-period 2`) | Storage, OCR and embedding work never stop while questions are answered |

**Comparison method:**
- "Before" is `WOL_IMAGE_EMBEDDINGS=0` on the same code (the indexer is never created), alternated with
  feature-on runs, with a 30 s pause after each backend stops.
- One true original-code run per workload was also made first ("base", commit `01fde8a`).

**Machine state, the same for every run (the user's own programs open):**
- VS Code 2.7 GB, Chrome 1.9 GB.
- Ollama's runner 4.4 GB.
- About 1.0–1.2 GB RAM free at idle; the page file grew to 7–10 GB in every run, with or without the feature.

**This laptop is RAM-saturated by the existing system.** One original-code run lost its connection when free RAM
reached 39 MB.

### 7.2 Results (clean pairs; series 2 and 5)

| Metric | Ordinary off | Ordinary **on** | Demanding off | Demanding **on** |
|---|---|---|---|---|
| Questions answered | 22/22, 22/22 | 22/22, 22/22 | 22/22, 22/22 | 22/22, 22/22 |
| First spoken sentence, median (s) | 2.39, 2.02 | **1.92, 1.90** | 2.51, 1.92 | **2.04, 2.04** |
| First spoken sentence, p90 (s) | 5.10, 4.76 | **3.96, 2.69** | 8.66, 2.57 | **4.20, 3.88** |
| Whisper, median (s) | 0.34, 0.33 | 0.28, 0.25 | 0.36, 0.25 | 0.29, 0.25 |
| Qwen answer, median (s) | 1.03, 0.60 | 0.68, 0.59 | 0.93, 0.54 | 0.68, 0.63 |
| Frames analysed per second | 1.61, 1.89 | 1.75, 1.92 | 1.68, 1.61 | 1.79, 1.61 |
| Server time per frame, median (ms) (warnings are computed here) | 135, 157 | **117, 114** | 271, 117 | **175, 127** |
| … p95 (ms) | 251, 270 | 223, 190 | 477, 236 | 392, **288** |
| … p99 (ms) | 649, 888 | 283, 362 | 2779, 656 | 633, **1091** |
| … max (ms) | 1654, 4508 | 1266, 643 | 4611, 830 | 926, **2117** |
| Whole-machine CPU, median (%) | 72, 79 | 76, 77 | 93, 78 | 90, 75 |
| Free RAM, median (MB) | 1186, 1061 | 1057, 1044 | 926, 1115 | 1060, 1150 |
| Free RAM, minimum (MB) | 62, 155 | 175, 242 | 181, 98 | **1**, 96 |
| VRAM, median (MB) | 5110, 5111 | 5110, 5113 | 5098, 5077 | 5103, 5112 |
| Qwen placement | 100% GPU in every run | 100% GPU | 100% GPU | 100% GPU |
| Stored views embedded at the end | — | 10/13, 10/12 | — | 14/92 (old gates), **54/89** (final gates) |
| Embedding job, median (ms) | — | 239, 231 | — | 201, 232 |

**Reading the table honestly:**
- **Medians:** no measured regression; every on-run median is equal or lower than its off pair. The differences
  in favour of "on" are run-to-run noise, not a speed-up.
- **Tails:** inconsistent. In series 2 the demanding p99 was 2779 ms off vs 633 ms on. In series 5 it was 656 ms
  off vs 1091 ms on (p95 +22%).
  - In series 5 the slow frames (> 1 s) were dominated by the `prepare` stage (saving OCR'd candidates to
    PostgreSQL), which also produced a 4.3 s stall with the feature **off** (ordinary off, series 5).
  - Earlier on-runs had single 11.3 s and 13.3 s frame stalls. Measured: the ONNX model load and inference do not
    block other Python threads (longest pause 2 ms while loading or running), and the stall was inside the timed
    frame stages, which do not include the indexer's bookkeeping.
  - **We could not attribute or exclude these tail events with the runs available.** They are listed as an open
    risk (§11).
- **RAM:**
  - Free RAM medians are unchanged within noise.
  - The backend working set varied by run (+0 to +350 MB); Windows trims working sets under pressure, so it is a
    noisy measure.
  - Measured in isolation: image model +84 MB, text encoder +128 MB, both fully released.
  - After the first two series the text encoder was made load-on-demand (`routes._load_appearance_search`), so it
    costs nothing until an appearance question is asked.
- **GPU:** nothing changes; no CUDA, and Qwen stays 100% on the GPU.
- **Storage:** 2,048 bytes per stored view (≤ 100 per session: ≤ 200 KB per session).

**Earlier runs, not used as evidence** (kept in `data/audit/latency/`):
- **Series 1:** one demanding on-run started with Qwen 22% on the CPU and a 38.5 s reload. The previous run's
  backend had not yet released its GPU memory, so a 30 s pause between runs was added. The other run in that
  series ran while the test suite executed.
- **The original-code "base" runs:** first sentence 2.36 / 2.47 s median; frame server 197 / 191 ms. Same order as
  the off-runs.


### 7.3 End to end with the real models (`check_visual_memory_e2e.py`)

**Setup:**
- A real backend with all models (YOLO26n, privacy, OCR, Whisper, Qwen3-VL, CLIP), started with
  `WOL_KEYFRAME_INTERVAL=2` so that every scene is stored.
- 9 scenes held to the "camera" for 3.2 s each, at the phone's frame rate.
- Then searches, image → image from different photos held to the camera, and 4 spoken questions (Windows English
  voice, Piper French/Arabic).
- **Functional check, not an accuracy benchmark:** the scenes come from the evaluation photos.

**Run 1 (initial gates, 2026-11-28 09:32), failed:**
- Coverage: **1 of 41** stored views embedded in 2.5 minutes. The CPU gate (85%) and the single-slow-frame gate
  (300 ms) were almost always true on this laptop.
- Searches: 6/15.
- Spoken memory questions fell back to the newest saved view, and Qwen answered **"No, you did not pass a fire
  extinguisher"**: an absence claimed from one unrelated view.

**Changes made because of run 1:**
1. **Gates:** CPU 85% → 97%, because the job thread already runs at the lowest priority. Camera check: median of
   the last 5 frames over 500 ms, instead of one frame over 300 ms.
2. **Chooser:** an appearance question with no confident match never falls back to the newest view. Only a view
   not yet embedded whose YOLO labels name the object may be used.
3. **Deterministic guard** (`intent.guard(stored=True)`): an answer about one saved view that claims absence
   ("you did not see", "vous n'avez pas vu", "لم أرَ") is replaced by "I don't have a saved view that clearly
   shows that. I only keep some views, so it may still have been there."
4. **Prompt:** every saved-view answer is told that one view cannot prove absence.
5. **Provenance:** only a confident appearance match is labelled `visual memory`.

**Run 3 (final code):**

| Check | Result |
|---|---|
| Coverage while the camera kept streaming | **12/12** stored views embedded; median job 151 ms; waited 16× for urgent warnings, 1× for CPU |
| Description search, 15 queries (en/fr/ar) | **12/15** correct. The 3 misses ("un extincteur", "طفاية حريق", "سلة مهملات") scored below 0.278 and returned **no answer, never a wrong view**. All 3 absent things correctly unanswered |
| Search latency through HTTPS | 12–21 ms (416 ms for the first query, which loads the text encoder) |
| Image → image from a **different** photo held to the camera | **3/3** (red chair, white car, fire extinguisher); responses contain no vectors |
| "Did I pass a fire extinguisher?" | Stored extinguisher view retrieved (similarity 0.314, rank 1) → Qwen: "Yes, you passed a fire extinguisher." (2.1 s) |
| "Est-ce que j'ai vu un vélo ?" | Bicycle view (0.303) → "Oui, vous avez vu un vélo bleu." (1.7 s) |
| "شفت سيارة بيضاء؟" | Whisper heard "سيارة بيدوة"; the white-car view still won (0.269 + YOLO "car" bonus) → "رأيت سيارة بيضاء من نوع أودي." (1.7 s) |
| "Did I see a horse?" | No view ≥ 0.278 → "I don't have a saved view that clearly shows that. I only keep some views, so it may still have been there." (0.13 s, no Qwen call) |

### 7.4 Text memory (OCR + E5 sign events): regression check

**Setup:** `tools/integration/evaluate_memory.py --languages en`, the existing 10-minute simulated corridor walk.
- 1,194 frames, 6 rendered door signs, 14 questions.
- Real privacy, YOLO26n, PaddleOCR subprocess, E5 and PostgreSQL, in-process.
- Run twice per setting, in alternating order (off, on, then on, off).

| Run | Sign questions (hybrid) | Signs read exactly | Ingest median / p95 (ms) | Save step median / max (ms) | Frames kept |
|---|---|---|---|---|---|
| Off (1st) | 14/14 | 6/6 | 153 / 203 | 13.7 / 66 | 63 |
| **On** (2nd) | **14/14** | 6/6 | 176 / 230 | 23.8 / 728 | 59 |
| **On** (3rd) | **13/14** | 6/6 | 160 / 206 | 19.0 / 30 | 62 |
| Off (4th) | 14/14 | 6/6 | 150 / 199 | 12.9 / 27 | 63 |

**Findings:**
- OCR quality is unchanged: 6/6 signs read exactly in every run.
- Sign-question accuracy was 14/14 in three runs and 13/14 in one feature-on run. That run also stored different
  frames (OCR scheduling varies), and its lexical and frame-lookup scores were also lower. **The difference is not
  attributable with two runs per setting** and is reported, not dismissed.
- With the feature on, the save step costs a consistent **+6 to +10 ms (median)**:
  - preparing the two views takes 2.5 ms (measured, with or without a running job);
  - the rest is unattributed.
- Ingest medians: +4% to +15%.

### 7.5 Charts

Charts from the measured files (`tools/integration/plot_visual_embeddings.py`):

![Retrieval quality](images/visual-retrieval-quality.svg)

![Image to image](images/visual-image-to-image.svg)

![Embedding time per stored frame](images/visual-embedding-latency.svg)

![Full system before/after](images/visual-system-before-after.svg)

### 7.6 Acceptance against the targets

| Criterion | Result |
|---|---|
| No crashes, freezes or out-of-memory errors | **Met** in all feature-on runs. One original-code run (feature absent) lost its connection when free RAM reached 39 MB |
| No sustained excessive paging | **Not met by the machine itself:** the page file grows to 7–10 GB in every run, with or without the feature. No feature-specific increase measured |
| No extra GPU requirement; no Qwen CPU offload | **Met**: 0 GPU use; Qwen 100% GPU in every clean run |
| Urgent warnings not missed or meaningfully delayed | Frame-time **medians** equal or better, so warnings are not delayed in the typical case. **Tails inconsistent** across pairs (one demanding pair p95 +22%, another −18%); isolated multi-second frame stalls occurred with and without the feature. **Open risk, not proven either way** |
| Conversation responsiveness | **Met**: first-sentence medians equal or better in every pair |
| Frame-processing rate | **Met**: 1.6–1.9 frames/s in all runs |
| OCR / text memory not broken | OCR **met** (6/6 every run). Sign questions 14/14, 14/14, 13/14 (on) vs 14/14, 14/14 (off): see §7.4 |
| No uncontrolled storage growth or queue growth | **Met**: ≤ 2 KB per stored view; queue bounded at 24 (oldest dropped, re-found by the backfill) |
| Meaningful improvement in visual retrieval | **Met**: appearance questions answerable at all (impossible before); top-1 en/fr 0.92, ar 0.62 vs 0.62 for object search |
| Live regressions < 10% | Medians: yes. Save step and ingest: +4% to +15% in the in-process memory walk. Tails: see above |

**Decision:** enabled by default (`WOL_IMAGE_EMBEDDINGS=1`), because:
- medians, responsiveness and GPU placement show no regression;
- the feature defers itself under load and releases its memory;
- the measured retrieval gain is large.

**Open items:** tail stalls and the one 13/14 run remain uncertain. To switch the feature off:
`WOL_IMAGE_EMBEDDINGS=0`. Everything else keeps working (tested).

## 8. Privacy and security

- **Redacted pixels only.** Only frames that already passed the fail-closed face blur and were stored are embedded.
  The "similar to my current view" search embeds the newest *redacted* live view in memory and never stores it.
  A frame refused by privacy is never stored, so it is never embedded.
- **No identity.** CLIP vectors describe whole views. They are never computed on face crops, never compared with
  faces, and never used to recognise people. Faces are blurred before embedding.
- **Embeddings are treated as private data.**
  - They are scoped to the session (every query joins `frames.stream = session id`).
  - They are deleted with their frame and session (`ON DELETE CASCADE`).
  - They are never returned by any API: results carry frame ids, scores, times and labels only.
  - They are never logged; errors log exception types only.
- **Local only.** No image, query or vector leaves the laptop. Models are provisioned once
  (`provision_assistive_models.py`, pinned revisions and SHA-256) and never downloaded at runtime.
- **Unchanged:** authentication, HTTPS, pairing, consent, the 15-minute retention and session deletion. The new
  endpoints use the same per-session bearer authorization as every other session route.

## 9. Licence and intended-use caveat (read before any deployment)

- The OpenAI CLIP **model card** describes the models as a research output:
  > "Any deployed use case of the model — whether commercial or not — is currently out of scope. Non-deployed use
  > cases such as image search in a constrained environment, are also not recommended unless there is thorough
  > in-domain testing of the model with a specific, fixed class taxonomy."
- WorldOutLoud is a university research prototype, and this document records its in-domain test (§5). That test
  is small, and its photos are public Commons images, not real walks with a phone.
- **A deployment beyond research would need:**
  - a larger in-domain evaluation;
  - a review of this guidance;
  - or another model whose card permits deployment. SigLIP 2 (Apache-2.0, multilingual) is the documented
    alternative to test.
- The weights' licence is MIT. The multilingual student is Apache-2.0.

## 10. Native iOS (Karim's SwiftUI app)

| Question | Answer |
|---|---|
| SwiftUI files modified? | **No.** `git diff` of this change touches no file under `mobile/`. |
| API contract changed? | **Additive only:** four new GET endpoints, two new diagnostic fields in the answer (`visual_evidence`, `retrieval_method`), a new `answer_source` value (`memory_no_matching_view`), and a new spoken reply for "no matching view". No field, route or error format was removed or renamed. |
| Can the existing app use it? | **Yes, for spoken questions**, with no rebuild. The app sends audio with `mode=auto`. A past-tense appearance question ("Did I pass a red chair?") is answered from the matching stored view, examined by Qwen, and the app speaks the answer as usual. The Memory-screen buttons (search by appearance, similar views) exist only in the web app; the native app has no UI for the new GET endpoints. |
| Rebuild or reinstall needed? | **No** for this change. (Karim still needs to rebuild for the earlier Swift changes of this branch: [KARIM_IOS_HANDOVER.md](KARIM_IOS_HANDOVER.md).) |
| Models on the Mac/iPhone? | **None.** CLIP runs only on the Windows laptop. |
| Needs physical iPhone verification | Spoken appearance questions in English/French/Lebanese Arabic from the native app; the honest "no matching view" reply spoken by the iPhone voices. **Not verified:** nothing native was compiled or run here. |

## 11. Limitations (measured or known)

1. **Coverage depends on what was stored.**
   - Only keyframes are embedded: a text frame, or a new scene at most every 20 s. Something seen between
     keyframes may never be searchable, so a miss is phrased "I don't have a saved view…", never "it was not
     there".
   - In the demanding test (a new stored view every 2 s and a question every few seconds), 54 of 89 stored views
     (61%) were embedded by the end of the run; with the first, stricter gates only 14 of 92. In ordinary use
     10–13 of 12–14. Coverage is reported by `/memory/visual/status`.
2. **Arabic.**
   - Top-1 0.62 vs 0.92 for English/French.
   - Lebanese dialect words ("مسكّر", "فاضية", "حمرا") are poorly understood by the multilingual student.
   - Searching in Modern Standard Arabic works better.
3. **Similarity is not evidence.** A blue chair can rank first for "red chair". Qwen examines the view and is
   instructed to say so; prompts are not a verified safety filter.
4. **Absent things.** Two of six absent test queries still crossed the threshold (English and French). Then
   Qwen's examination and the absence guard are the second line of defence. Both were checked only in the small
   end-to-end run (§7.3), where the first run, before the guard, produced "No, you did not pass a fire
   extinguisher".
5. **Small evaluation.**
   - 226 public photos and 21 queries; labels by one annotator.
   - Not real walks, not a phone camera, not representative of a blind user's environment.
   - The label bonus was not discriminated by the tune split (§5.5).
6. **Hardware.** The laptop is RAM-saturated even without this feature (§7). The feature adds up to about 210 MB
   while its models are loaded and releases them under pressure; it cannot create RAM that is not there.
7. **Tail latency.** Inconsistent across pairs, and isolated multi-second frame stalls (11–13 s twice in
   feature-on runs, up to 4.6 s with the feature off). Not attributed (§7.2). Watch Diagnostics → Frame timing
   on the physical setup, and switch the feature off (`WOL_IMAGE_EMBEDDINGS=0`) if stalls appear.
8. **Save step** +6 to +10 ms per stored view (§7.4).
9. **Model caveat.** CLIP's intended-use guidance (§9).

## 12. How this strengthens the Multimedia Databases project

**What the database now does:**
- **Content-based image retrieval (CBIR):** a learned global descriptor (512-d CLIP embedding) is extracted from
  each stored keyframe, stored with the image, and used for query-by-description and query-by-example
  (image → image).
- **Cross-modal retrieval:** text queries in three languages and images share one embedding space.
  - **Multilingual CLIP** compares text with images.
  - **E5** compares text with text.

  The two spaces are never mixed.
- **Hybrid multimedia retrieval:** low-level learned features (CLIP), semantic labels (YOLO), OCR text, time and
  verification by a vision-language model, combined by an interpretable rule.
- **Feature extraction under resource constraints:**
  - keyframe selection (sharpness, brightness, dHash) reduces what is indexed;
  - quantization (int8) and lazy, releasable models keep the footprint small;
  - a bounded, priority-aware background indexer keeps the live system first.

**What we measured:**
- an evaluation with relevance judgments made in advance, a tune/test split, and top-1, Recall@k and MRR, against
  the existing object and text methods;
- full-system before/after resource measurements.

**Database design:**
- the reserved table is reused and extended non-destructively;
- vectors are tied to their image by a cascading foreign key, and to their model by model and revision columns;
- exact NumPy search is justified by the measured scale, instead of an unnecessary vector database.

## Appendix: reproduce

```powershell
# models (once): CLIP image int8 + multilingual text student, pinned revisions and SHA-256
.\.venv\Scripts\python.exe -m tools.integration.provision_assistive_models
# evaluation material (openly licensed Commons photos, ignored) and retrieval evaluation
.\.venv\Scripts\python.exe -m tools.integration.fetch_commons_samples --set visual-retrieval --per-query 5 --out data/audit/visual-retrieval
.\.venv\Scripts\python.exe -m tools.integration.evaluate_visual_retrieval --sheets   # contact sheets for checking labels
.\.venv\Scripts\python.exe -m tools.integration.evaluate_visual_retrieval
# full system (test backend with a throwaway key on port 8453, see PERFORMANCE.md §10)
.\.venv\Scripts\python.exe -m tools.integration.benchmark_spoken_latency --rounds 2 --pause-policy every --tick 0.02 --label on --scene-period 2
.\.venv\Scripts\python.exe -m tools.integration.check_visual_memory_e2e     # backend started with WOL_KEYFRAME_INTERVAL=2
.\.venv\Scripts\python.exe -m tools.integration.plot_visual_embeddings --labels off on --resources <sampler folder>
```
