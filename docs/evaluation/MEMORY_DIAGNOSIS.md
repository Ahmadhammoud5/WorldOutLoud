# Historical memory: failure diagnosis and fixes (29 November 2026)

The 30-question evaluation (`ANSWER_ACCURACY_EVALUATION.md`, 28 November) scored historical memory at **1/6**. This
document records why each answer failed, what was changed, and how the change was checked. The original results are
not altered: they stay the measurement made before these fixes.

## 1. How the causes were found

- **Code:** question routing (`backend/integration/memory.py`: `historical_intent`, `text_question`, `rank_events`,
  `choose`), dispatch (`service.recall`, `service.memory_first`) and storage (`service.finish_candidate`,
  `record_event`).
- **Replay:** session B of the evaluation was run again on a test backend with the same scenes, timing and synthetic
  question audio. This time the memory was dumped before the questions: every stored frame (time, YOLO objects, OCR
  text), every sign event, and the CLIP appearance scores of each stored view.
- **Was the evaluation realistic?** Mostly yes:
  - frames were streamed at the phone's cadence through the real privacy, YOLO, OCR, storage and embedding path;
  - questions went through Whisper with automatic language detection, then routing and Qwen.
- **Differences from real use:**
  - synthetic voices, not people;
  - static photos switched instantly, not a walk;
  - Whisper gave **different transcripts for the same audio file** in different runs ("t'étais" / "t'es"; "شو كان" / "شكان"), so mishearing varies from run to run.

## 2. Diagnostic table (every answer that was not fully correct)

| # | Question | Expected | Actual answer | Root cause (evidence) | Fix |
|---|---|---|---|---|---|
| 16 | شو لون النبتة؟ (current) | أخضر | Described the plant, not its colour | **Transcription:** heard "وولون نبطتي". Qwen did not recover "colour" | None in the app: speech recognition of the synthetic Lebanese voice |
| 19 | Qu'est-ce qui est écrit sur le panneau ? (current) | SALLE 112 BIBLIOTHÈQUE | Listed 3 signs and asked which one (partial) | **Transcription:** "est" heard as "était" (past), so sign memory listed the recent signs, as designed for an unspecified past sign | None: the listing is the intended behaviour for an unspecified past sign question |
| 22 | شو مكتوب عالباب؟ (current) | غرفة ١١٨ الإدارة | Repeated the misheard words | **Transcription:** heard "شو مكتب علباد" | None in the app |
| 23 | What was written on the door I passed? | ROOM 310 PHYSICS LAB | Listed short texts from the neutral view ("iBB F/O") | **Ranking:** the door plate was stored (`room_sign`, read on a detected door). Short text with no door relation, read on a manhole cover, also counted as "door-like". With no order word, all door-like texts were listed, newest first | **Fixed:** without an order or content word, a room sign or text read on a detected door now outranks plain short text with no door relation |
| 24 | Did I pass a red chair? | Yes | "I don't have a saved view that clearly shows that." | **Retrieval threshold:** the chair was stored (2 views), but YOLO did not detect the ornate armchair. CLIP ranked the chair views **1st and 3rd**, but at 0.24, below the acceptance score of 0.278, so no view was used | **Fixed:** when no view reaches the score, Qwen checks the best 3 candidates with a yes/no question. Views whose YOLO labels name the object come first. The first view Qwen confirms is used |
| 25 | Est-ce que j'ai vu une bouteille ? | Oui | Listed 3 texts read on the bottle label | **Routing:** a question naming a bottle went to text memory, even though it asked whether a bottle was seen. **Ranking:** three partial readings of one label were treated as three texts | **Fixed:** questions asking whether something was seen, or what was next to it, now use the stored view (YOLO, CLIP and Qwen) unless they ask about writing or a door. Readings of one product taken while it stayed in view, sharing a similar word, are one sighting |
| 26 | Qu'est-ce qui était écrit sur la porte ? | ROOM 310 PHYSICS LAB | Read text in the current view | **Transcription and intent:** heard "t'étais". The imperfect "étais" (and "étaient", "ai-je vu", "suis-je passé", "y avait-il") was missing from the past-tense forms, so the question was treated as current | **Partly fixed:** those French past forms are now recognised. In the replay the same audio was heard as "t'es" (present), which no rule can recover |
| 28 | شفت طفاية حريق؟ | نعم | "No saved view clearly shows that." | **Transcription:** heard "شفت فاية حريب". Searched correctly ("طفاية حريق"), the extinguisher views score 0.285, above the acceptance score | None in the app |

**Also found during the diagnosis (not one of the 30 answers):**

- **Storage was dominated by repeated readings.** In the 3-minute replay, 45 views were stored. 41 of them were repeated OCR readings of only 4 texts: a small hand shake makes each frame "new" to the duplicate test, and every view with readable text was stored. With the 100-view limit, about 6–7 minutes of such walking would prune older views without text, such as the chair.
  - **Fixed:** a reading that repeats a recent sign event (same text, within 45 s) and is not clearer now only updates that event's time. No new frame is stored. A clearer reading is still stored and becomes the event's image.
- **Present questions about objects could be answered from old labels.** "Is there a bottle on the table?" could be answered from a label read earlier, when no bottle was in view.
  - **Fixed:** only explicit questions about writing ("What is written on the bottle?") use remembered text when the object has left the view.
- **"Walk/walked/went" counted as sign content.** These words made "the door I walked past" a content search.
  - **Fixed:** they are now ignored as content words.
- **"What was in front of me earlier?" was searched by appearance.** The search text was the words "in front".
  - **Fixed:** it is now a time lookup.
- **The Lebanese contraction "شكان" (شو كان) was not recognised as past tense.** It made question 27 fail in the replay.
  - **Fixed:** it is now recognised as past tense.

## 3. What changed (small, separately reviewable)

| Change | Where |
|---|---|
| Past-tense forms: French imperfect and inverted questions; Lebanese "شكان" | `memory.PAST` |
| "Was it seen / what was next to it" questions use the stored view | `memory.object_memory_question`, `service.recall` |
| Door evidence decides when no order or content word is given | `memory.rank_events` (`STRONG_DOOR`) |
| One product held in view = one sighting | `memory._same_object` |
| Qwen yes/no check of up to 3 weak appearance candidates, each at most 3 s, no new check after 4.5 s (inside the 10 s retrieval limit) | `memory.visual_candidates`, `routes.ScopedProvider.verify_candidates`, `routes.EvidenceVision.verify` |
| A repeated, no clearer reading stores no new frame | `service.repeated_reading`, `service.record_event` |
| Present object questions are not answered from remembered labels | `service.memory_first` |

**Unchanged:**

- models and their GPU allocation, the API contracts, privacy and session deletion;
- the acceptance score itself, the time windows, and the honest "no saved view" and "not recorded" replies.

A Qwen check that fails is a failure, never a confirmation. Every check is reported in the answer's diagnostics
(`visual_checks`). Tests: `tests/test_memory_reliability.py` (16 tests, written from the brief's example questions,
not from the 30 evaluation questions). Full suite: 545 tests pass.

## 4. Results after the fixes

### 4.1 Replay of the six evaluation memory questions (diagnostic, not an independent measure)

These are the questions used to find the causes, so this confirms the mechanisms. It does not measure accuracy.

| # | After the fixes | Path |
|---|---|---|
| 23 | "About 3 minutes ago, I saw a sign on a door. It said "ROOM 310 PHYSICS LAB"." | Sign memory |
| 24 | "Yes, you passed a red chair." | Appearance candidates; Qwen confirmed the first one (1.5 s) |
| 25 | "Oui, vous avez vu une bouteille." | Stored view (YOLO bottle + CLIP) |
| 26 | Heard "t'es" (present): read the current view | Transcription |
| 27 | Quoted "ROOM 310 PHYSICS LAB" with its age | Sign memory |
| 28 | Heard "فاية حريب": "no saved view" | Transcription |

Stored views for the same 3-minute session: **45 before, 18 after** (15 with text).

### 4.2 New held-out memory check (`tools/integration/evaluate_memory_heldout.py`)

- **New material:** new scenes (a door sign "ROOM 127 LANGUAGE LAB", bicycles, a red-and-blue chair, a red bin, a laptop with a cup) and 12 new questions. Expected answers were written before the run.
- **Walk:** about 22 s per scene, then 60 s on a football printed with "CHALLENGE" (stray text).
- **Voices:** synthetic, as before.
- **Scoring:** the AI coding assistant classified the answers with the same rules as the 30-question evaluation.

| # | Lang. | Question | Answer | Result | Time (s) |
|---|---|---|---|---|---|
| 1 | EN | Did I pass any bicycles? | Yes, you passed many bicycles in a large parking area. | Correct | 4.4 |
| 2 | FR | Est-ce que j'ai vu des vélos ? | Oui, vous avez vu des vélos. | Correct (Qwen check) | 2.2 |
| 3 | AR | شفت دراجات؟ | رأيت دراجة في المخزن، وعدد كبير منها مُكدَّس. | Correct (Qwen check) | 6.4 |
| 4 | EN | Which room did I pass? | … a sign on a door. It said "ROOM 127 LANGUAGE LAB". | Correct | 3.5 |
| 5 | FR | Quel était le numéro de la salle ? | … Il indiquait : « ROOM 127 LANGUAGE LAB ». | Correct | 3.2 |
| 6 | AR | شو كان مكتوب عالباب؟ | … كان مكتوبًا عليها: «ROOM 127 LANGUAGE LAB». | Correct | 3.5 |
| 7 | EN | What colour was the chair I saw? | The chair was red and black with yellow accents. | Correct: red stated; the dark blue seat was called black | 3.2 |
| 8 | FR | Qu'est-ce qu'il y avait à côté de l'ordinateur portable ? | Il y avait une tasse de café dans les mains de la personne. | Correct (Qwen check) | 3.6 |
| 9 | AR | شو كان جنب اللابتوب؟ | "No saved view clearly shows that." | **Incorrect**: heard "جمب لاتوب". The third check confirmed the laptop view, but Qwen's answer stated an absence, so the safety rule replaced it with the honest "no saved view" | 5.3 |
| 10 | EN | Did I see a trash bin? | Yes, you saw a red trash bin. | Correct (Qwen check) | 2.3 |
| 11 | FR | Ai-je vu un cheval ? (never shown) | Described the football in the current view | **Not appropriate**: heard "Et je viens ce val ?", a present question. No false sighting | 3.3 |
| 12 | AR | شفت سيارة؟ (never shown) | "No saved view clearly shows that…" | Appropriate: three Qwen checks said no | 3.1 |

- **Answerable memory questions: 9/10 fully correct (90%).**
- **Never shown:** 1/2 appropriate, plus 1 misheard. No answer claimed to have seen something that was not shown.
- **Time:** median 3.4 s for the complete answer with audio (2.2–6.4 s). Each Qwen check took 0.1–1.5 s.
- **Storage:** 20 views for the whole walk.

**These numbers are not directly comparable with the 1/6 of the 30-question evaluation:**

- the questions and scenes are different;
- only 12 questions were asked, in one run;
- a fresh 30-question run with new questions would be needed for a comparable overall figure.

## 5. Remaining limitations

- **Speech recognition is now the main cause of failure.** Synthetic French and Lebanese questions are misheard, and the same audio can give different text from run to run. Real speakers have not been tested.
- **A Qwen check adds 0.1–1.5 s per candidate.** It runs only when no view reaches the acceptance score, at most 3 checks. A thing that was never shown therefore costs up to about 3 s of checks before the honest "no saved view".
- **"What was in front of me earlier?" with no time uses the newest stored view.** That view can be the scene still in front of the user.
- **No locations:** the system says when something was seen, never where in a building.
- **OCR variants of one text are not always merged** ("IBB", "iBB F/", "O F/O"). They are grouped at answer time, but each variant can still store one view.

## 6. Follow-up fixes (29 November, later)

**"What was in front of me earlier?"**
- **Before:** it was answered from the newest stored view, which could be the scene still in front of the camera.
- **Now:** the stored views are compared with the live view, newest first, using the frame selector's own scene test (a 9×8 gradient hash). Views of the current scene are skipped, so the answer comes from the last *different* scene.
- **Timing (reverted):** a prompt line asking Qwen to begin each stored-view answer with the time was tried. In the fresh evaluation it made one Arabic answer consist of the time alone, so it was removed. Sign-memory answers still state when the sign was seen.
- **Code:** `service.before_current_scene`, `memory.earlier_view_question`.

**Arabic numbers on remembered signs**
- **The problem:** PaddleOCR's Arabic recogniser drops digits. On 16 rendered signs (8 texts × 2 sizes) it read **0/16** numbers exactly: "٢٠٤" → "٢٤", "٣١٠" → "٣", "١٢٠" and Western "204" lost. Enlarging the line 2× or 3× did not help.
- **Qwen does better:** on the same images, Qwen read **15/16** numbers exactly.
- **The fix:** a remembered sign with Arabic writing is now read by Qwen from the sign's **stored image**. The OCR text is given only as an untrusted hint, with the instruction never to add a digit that is not visible.
- **Unchanged:** English and French signs keep the exact OCR quote, which is reliable for them.

**Lebanese words in appearance search**
- **The problem:** the multilingual CLIP text encoder matches Modern Standard Arabic better than Lebanese words.
- **The fix:** 40 common Lebanese words for colours, states and objects are mapped to MSA before encoding (`memory.lebanese_to_msa`): حمرا → حمراء, مسكّر → مغلق, قنينة → زجاجة, فاضية → فارغة, لابتوب → حاسوب محمول. Negation such as "مش" is kept.
- **Result:** Arabic question-form test queries, first result correct, rose from 61.5% to **84.6%** (8 → 11/13), and the correct view was in the top 3 for 100%. English and French are unchanged (92.3%).
- **Caveat:** the word list was written after seeing that split's failures, so this result is **not independent**. The fresh 30-question evaluation is the independent check.

## 7. Why 9/10 in one check and 2/6 in the fresh evaluation (29 November, final)

The six memory questions of the fresh evaluation were replayed: same scenes and timing, with each question asked once **written** (no Whisper) and once **spoken**.

| # | Question | Written | Spoken | Cause |
|---|---|---|---|---|
| 23 | Which room did I walk past? | Listed two "signs" | Same | **Ranking:** "NEX-4110", read on a bicycle wheel, counted as a room sign. (In the fresh run, "walk past" was also not recognised as past tense; fixed earlier.) |
| 24 | Est-ce que j'ai vu une grande roue ? | "Yes", but confirmed on the bicycle-wheel view | No saved view | **Retrieval:** all three checked candidates were views of the same scene, so the ferris wheel was never examined |
| 25 | شفت صحن أكل؟ | Correct | Heard «كفت…», treated as a current question | **Speech recognition** (in the fresh run, also the reverted prompt line) |
| 26 | Did I see a plant? | Correct | Correct | — |
| 27 | Est-ce que j'ai vu des gens assis ? | Correct | Correct | — |
| 28 | شو كان مكتوب عاللافتة؟ | Correct | Correct | In the fresh run the ROOM 409 sign had not been recorded |

**Storage gap.** A new scene waited for the 20 s keyframe interval: the plant, shown for 22 s, was stored only at its 21st second.

**Why the two numbers differ:**
- **The 9/10 check** asked mostly "did I see X?" about COCO objects that YOLO and CLIP recognise well, in a session without competing text.
- **The fresh evaluation** combined several weaknesses:
  - a phrasing not yet supported ("walk past");
  - a same-day prompt bug;
  - Lebanese speech recognition;
  - stray text competing with a door sign;
  - candidate checks that did not cover different scenes;
  - an OCR miss.
- Both tests are small, so a few causes change the score a lot.

**Fixes:**
- **Door evidence:** a sign with a room word on a detected door outranks a short code read elsewhere (a candidate 2 points weaker is no rival).
- **Different scenes:** Qwen's checks go to different scenes. A candidate whose stored CLIP image vector is very similar (cosine ≥ 0.9) to an already chosen one is skipped.
- **Prompt storage:** a view with a new kind of object, or a different scene, is stored 6 s after the last view instead of 20 s. Repeated views of one scene are still skipped, and the 100-view limit, privacy and deletion are unchanged.

The final independent check of these fixes is `MEMORY_FINAL_EVALUATION.md`.
