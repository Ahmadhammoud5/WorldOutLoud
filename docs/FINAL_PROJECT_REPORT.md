# WorldOutLoud: An AI That Describes the World Out Loud

**Final Project Report**

Antonine University, Faculty of Engineering and Technology, Computer and Communication
Multimedia Database and Image Processing, Fall 2026/2027
Team: Ahmad, Mira and Karim
28 November 2026

## 1. Introduction and project objectives

WorldOutLoud is a voice assistant with eyes for blind and visually impaired people. The phone camera sends images to a laptop. The user asks questions aloud, for example "What is in front of me?" or "What does this sign say?", and hears a short spoken answer. The system also remembers what it saw, so the user can ask "What was written on the door I passed five minutes ago?" or "Did I pass a red chair earlier?".

| Professor's requirement | What we built |
|---|---|
| Multimedia database: images with text, objects and time | PostgreSQL with images, detected objects, OCR text, times and search vectors (Section 5) |
| Image processing: good frames, better images, text reading | Blur and darkness checks, duplicate removal, contrast enhancement, OCR (Section 4) |
| Live streaming from a phone | About 2.5 images per second over a secure connection (Section 7) |
| Speech, vision and AI; short, honest answers | Whisper, Qwen3-VL and text-to-speech; "I can't tell" when unsure (Section 6) |
| At least two languages | English, French and Arabic, with automatic switching |
| Accessible mobile app and web dashboard | Native iPhone app and a web app for phones and laptops (Section 7) |
| Privacy and safety rules; bonus features | Faces blurred, data deleted; automatic warnings; dark images enhanced (Section 9) |

**Safety rule.** WorldOutLoud is a helper, **not** a replacement for a white cane or a guide dog. It never says that a path or situation is safe, and it says when it is unsure.

## 2. System architecture and workflow

![Architecture](figures/report/architecture.png)

*Figure 1. The main path turns a spoken question into a spoken answer. Obstacle warnings run separately and do not wait for Qwen. OCR and image indexing run in the background.*

All AI runs on one laptop: Intel Core i7-12650H, NVIDIA RTX 3060 Laptop GPU with 6 GB of video memory (VRAM), and 16 GB of RAM. The answer model alone needs about 3.6 GB of GPU memory, which a phone cannot provide together with speech recognition, detection and a database. Running everything on the laptop also keeps images and voices off the internet. Because 6 GB is small, only the two heaviest models (Qwen and Whisper) use the GPU; everything else runs on the processor (CPU). When Qwen did not fit fully on the GPU, one answer took 15.3 s instead of 1.07 s.

## 3. Technology stack and model comparisons

"Published" numbers come from the developers; "measured" numbers were measured on our laptop.

### 3.1 Vision-language model: Qwen3-VL 4B

A vision-language model (VLM) reads an image and a question and writes an answer, for example "The cup is white."

| | Qwen3-VL 4B | Qwen3.5 4B | Google Gemini | OpenAI vision |
|---|---|---|---|---|
| Runs | Locally | Locally | Cloud | Cloud |
| Size | 4 B parameters, 3.6 GB on our GPU | 4 B parameters | Provider's servers | Provider's servers |
| Privacy | Images stay on the laptop | Local | Sent to Google | Sent to OpenAI |
| Languages | English, French, Arabic | Many | Many | Many |
| Cost | Free | Free | Per request | Per request |
| Speed | 1.07 s per answer (measured) | Not tested | Not tested | Not tested |
| Decision | **Selected** | Researched only | Researched only | Researched only |

We chose Qwen3-VL 4B because it fits on our GPU next to Whisper, speaks our three languages, works offline and is free. Cloud models were rejected because images of the user's surroundings, which may include other people, would leave the laptop. Only Qwen3-VL was tested in practice. **Ollama** runs it on the GPU. Three measured improvements made answers fast:
- keeping Qwen fully on the GPU (15.3 s → 1.07 s);
- reading the image while the user is still speaking (1.6–2.0 s → 0.19 s);
- speaking the first sentence while the next one is being written.

### 3.2 Speech-to-text: Faster-Whisper

Speech-to-text turns the voice into text. Faster-Whisper runs OpenAI's Whisper model faster and with less memory, so we did not use the original Whisper code. We compared it with Alibaba's Qwen3-ASR on the same 7.275-second English recording, on the CPU (median of 3 runs):

| Criterion | Faster-Whisper Base | Qwen3-ASR 0.6B |
|---|---|---|
| Inference time | **0.819 s** | 2.518 s |
| Loading time | **0.338 s** | 3.153 s |
| Average CPU | 25.0% | 24.6% |
| CPU processing time | **3.281 CPU-s** | 9.844 CPU-s |
| Peak RAM | **334.5 MiB** | 5.77 GiB |
| Decision | Selected | Rejected |

![Whisper vs Qwen3-ASR](figures/report/fig-stt.png)

*Figure 2. Faster-Whisper was about 3 times faster and used about 17 times less memory.* Both wrote almost the same sentence, but without an independently checked transcript this test did **not** decide which one is more accurate. On the GPU, Whisper takes 0.11 s instead of 1.4 s on the CPU.

**Arabic.** Word Error Rate (WER) is the share of wrong, missing or extra words; Character Error Rate (CER) is the same for letters. **Lower is better.**

| 24 recordings of Modern Standard Arabic | Whisper Base | Whisper Small |
|---|---|---|
| Word Error Rate | 44.3% | **22.3%** |
| Character Error Rate | 14.3% | **6.6%** |

The larger Small model halves Arabic errors, so we use it when the user selects Arabic and the GPU has room. These were read-aloud recordings (FLEURS), **not Lebanese dialect**.

**Automatic language.** Whisper guesses the language of each question. We limit the guess to English, French or Arabic and confirm it with the words (Arabic letters, common French or English words), so the user can switch language between questions. In a 48-question test in mixed order, all 48 were answered in the right language (computer voices, not people).

### 3.3 Object detection: YOLO26n

An object detector draws a box around each object and names it ("chair", "person"). YOLO ("You Only Look Once") does this in one pass, which makes it fast. **mAP** is the standard detection accuracy score (higher is better).

| Published (not our measurement) | YOLO11n | YOLO26n | RF-DETR Nano |
|---|---|---|---|
| Reported mAP50–95 | 39.5% | 40.9% | 48.4% |
| Parameters | 2.6 M | 2.4 M | 30.5 M |
| Reported CPU inference | 56.1 ms | 38.9 ms | Not comparable |

| Measured on our laptop (CPU, 1280×720) | YOLO26n | RF-DETR Nano |
|---|---|---|
| CPU inference | **34–37 ms** | 89–92 ms |
| False person detections (hand with bottle, 12 images) | **3/12** | 11/12 |
| Model size | **5.5 MB** | 108 MB |
| Decision | Selected | Rejected |

![YOLO26n vs RF-DETR Nano](figures/report/fig-detection.png)

*Figure 3. RF-DETR has the higher published score, but on our CPU it was 2.5 times slower and often saw a "person" where there was only a hand. For spoken warnings, speed and few false alarms matter more.*

**YOLO26n-pose** finds 17 body points; we use it to confirm that a "person" really has a body and to find heads turned away so that they can be blurred. **YOLOE** knows thousands of object types, including doors, but it is slow and found only 7 of 20 doors, so it never triggers a warning.

### 3.4 Text-to-speech: Kokoro, Piper and device voices

| | Device voices | Piper | Kokoro-82M | ElevenLabs | XTTS-v2, F5-TTS, Chatterbox |
|---|---|---|---|---|---|
| Runs | Phone / Windows | Laptop CPU | Laptop CPU | Cloud | Need a GPU |
| Arabic | If installed | Yes | **No** | Yes | Some |
| Decision | Kept (Arabic, backup) | Kept (Arabic, backup) | **English, French** | Rejected (privacy) | Rejected (GPU) |

We started with device voices because they are free. The Windows voices sounded robotic and had no French or Arabic, so we added Piper. We then chose **Kokoro**, a small natural-sounding model that runs on the CPU, for English and French. Kokoro has **no Arabic voice**, so Arabic uses Piper or the iPhone's own voice. Kokoro needs 0.4–0.85 s per sentence; warning phrases are cached, so their audio is ready in **5–7 ms** instead of 1.6 s. We did not measure voice quality with listeners.

### 3.5 OCR: PaddleOCR

Optical Character Recognition (OCR) reads text in an image: image of a door sign → OCR → "ROOM 204".

| Original estimate (download, not installed size) | Size |
|---|---|
| PaddleOCR PP-OCRv6 Small | 30 MB |
| EasyOCR | 100 MB |
| PaddleOCR PP-OCRv6 Medium | 133 MB |

Our research recommended PaddleOCR (PP-OCRv6 Medium, later Small), with EasyOCR as a backup; Tesseract was not compared. Karim's final implementation uses **PaddleOCR PP-OCRv5 mobile** with one recognizer per language. The reason for v5 rather than v6 is not documented; **Karim will confirm it**. In a simulated 10-minute walk, door signs were read exactly in English **6/6**, French **6/6** and Arabic **4/6**. Arabic digits are the main problem: "204" in Arabic digits was read as "24" in 4 of 5 tests. OCR text is **stored silently** and used only when the user asks.

### 3.6 Face detection and privacy

**Face detection** finds where a face is; **face recognition** identifies who it is. We only detect, in order to blur. **YuNet** (0.23 MB, built into OpenCV) finds front-facing faces; **YOLO26n-pose** finds heads that are turned away; **BlazeFace** (browser) and **Apple Vision** (iPhone) blur the live preview. SCRFD (non-commercial licence) and RetinaFace (slower) were researched only.

Every frame is blurred **before** it is stored, shown, read or sent to Qwen; if blurring fails, the frame is discarded. We first used grey squares, which hid too much of the scene, and replaced them with a strong blur that keeps only 4×4 colour averages per face.

**Measured on 3,226 public photos (WIDER FACE).** 96.2% of faces at least 32 pixels tall were covered, against 90.9% with YuNet alone. For faces in profile, coverage rose from 69.7% to 90.4%. After a fix that reduced false blurs on objects such as fans (17 → 9 of 96 frames), coverage is 95.8%. This is detection coverage, not recognition accuracy; about 4 in 100 faces in hard photos are missed, so we do not claim complete anonymity.

### 3.7 Supporting technologies

| Technology | Role |
|---|---|
| Python, FastAPI | Server code; receives images and questions, returns answers |
| Ollama | Runs Qwen3-VL on the GPU |
| OpenCV, NumPy | Image processing and fast number arrays |
| ONNX Runtime, CTranslate2 | Run Kokoro, Piper, E5, CLIP and Whisper efficiently |
| PostgreSQL | Multimedia database |
| React, TypeScript | Web application |
| SwiftUI | Native iPhone application |
| HTTPS | Encrypted phone–laptop connection |
| Git, GitHub | Version control and teamwork |

## 4. Image processing

At 30 frames per second a camera produces **1,800 frames per minute**, mostly near-copies, so we keep only useful frames. We compared OpenCV, Pillow and scikit-image and chose OpenCV because it is the fastest and made for live video. OpenCV provides the basic algorithms; **we designed and implemented** the selection rules, duplicate test, face blur, motion checks, wall test and tracking.

**Grayscale.** One brightness value per pixel instead of three colours: gray = 0.299 R + 0.587 G + 0.114 B. Sharpness, duplicates and motion depend on shapes, not colour, so grayscale is three times cheaper and loses nothing important.

**Laplacian variance (blur).** The Laplacian filter responds strongly to edges. A sharp image has many strong edges, so its filter values vary a lot (high variance); a blurry image has low variance. *Example:* a sharp edge 10, 10, 200, 200 gives filter values 0, 190, −190, 0; blurred (10, 70, 140, 200) it gives 0, 10, −10, 0, about 360 times less variance. We reject a frame if the score is very low or below 40% of the camera's recent normal score (motion blur).

**Brightness and CLAHE.** Brightness is the average gray value (0 black, 255 white). Below 20 a frame is unusable; between 20 and 70 we enhance it with **CLAHE** (Contrast-Limited Adaptive Histogram Equalization). CLAHE stretches the brightness in small tiles so dark areas become visible, with a limit that stops it from boosting noise. We apply it only to the **lightness channel** (LAB colour space), so colours do not change. It makes existing details visible; it cannot create missing ones.

**Duplicate detection.** A **difference hash (dHash)** shrinks the frame to 9×8 gray pixels and writes 1 where a pixel is brighter than its right neighbour, giving a 64-bit fingerprint. The **Hamming distance** counts the bits that differ: 1011 and 1001 differ in 1 bit. The **Mean Absolute Error (MAE)** is the average pixel difference of two 32×32 thumbnails; it catches lighting changes that dHash ignores. A frame is a duplicate when Hamming ≤ 4 and MAE ≤ 8.

**Keyframe selection.** A frame is stored only if it is sharp, bright enough and not a duplicate, **and** useful: OCR found text, or 20 seconds have passed since the last stored view.

![Storage before and after](figures/report/fig-storage.png)

*Figure 4. Simulated 10-minute walk (1,194 frames sent). Saving every selected frame stored 567 images (about 116 MB); event-driven storage kept 71–77 (about 7 MB) with the same sign answers.*

**Resizing and JPEG.** The phone shrinks each image to 960 pixels and compresses it as JPEG, so an upload is about 80–120 KB. Analysis uses smaller copies (320 pixels for motion).

**Face blurring.** Each face region is shrunk to 4×4 averaged colour blocks, then smoothly enlarged and Gaussian-smoothed so it looks like a natural strong blur with a soft edge. The original pixels are fully replaced, in about 7 ms per frame.

**Camera motion.** A box can grow because an object approaches or because the user moved the phone. **Shi–Tomasi** finds corner points in the background, **Lucas–Kanade optical flow** follows them to the next frame, and **RANSAC** fits one camera movement while ignoring points that moved differently, such as a walking person. If the camera moved, we do not say "getting closer".

**Tracking and IoU.** Intersection over Union is the overlap area of two boxes divided by their combined area: two 10×10 boxes overlapping on a 5×10 strip give 50 / 150 = 0.33. At 0.3 or more it is the same object, so it is announced once, not in every frame.

**Looming and walls.** Walking towards a wall makes the whole view grow; we find the zoom that best matches the previous frame to the current one, and steady growth means an approach. A plain white wall has no corners to follow, so a separate test checks whether almost the whole view is a smooth, featureless surface. In synthetic tests, walls and doors were warned about 2.0 s before contact (7/7). We do not measure distances in metres.

## 5. Multimedia database and retrieval

The database is multimedia because it stores **images together with information extracted from them** and searches them by content: capture time, detected objects, OCR text, image quality, text embeddings (E5), image embeddings (CLIP), questions with answers, and session information.

**SQLite to PostgreSQL.** Mira first used SQLite, a single-file database. We moved to PostgreSQL because:
- several parts of the server write at the same time, and SQLite allows one writer;
- foreign keys link objects, text and vectors to their image;
- transactions save an image and its objects together;
- images are stored as binary data (BYTEA);
- `ON DELETE CASCADE` deletes everything linked to a session automatically.

Reading one image took 1.0 ms from PostgreSQL against 5.6 ms from files (76 images), so we keep images in the database.

![Database relations](figures/report/database-relations.png)

*Figure 5. A session has many frames and questions. Each frame can have objects, OCR text, a sign event and an image embedding.*

| Search method | Example question | Uses |
|---|---|---|
| Time | "What did I see five minutes ago?" | Capture times |
| Object | "Did I pass a chair?" | YOLO labels |
| OCR text | "What was written on the door?" | Stored text |
| Text meaning | "Where was the computer laboratory?" | E5 vectors |
| Visual meaning | "Did I pass a red chair?" | CLIP vectors |
| Image similarity | "Find images similar to this one" | CLIP vectors |

**Embeddings.** An embedding is a list of numbers that represents meaning.
- **multilingual-E5-small** turns a text into **384 numbers**, so "the computer lab" finds the sign "ROOM 204 COMPUTER LAB", even across languages.
- **CLIP ViT-B/32** turns an image into **512 numbers** describing how it looks. A second model puts descriptions ("a red chair", "une porte ouverte") in the **same space**, so text can be compared with images. We run the smaller INT8 version on the CPU, in the background.

| | OpenCLIP B/32 | CLIP B/32 (selected) | MobileCLIP-S0 | SigLIP 2 |
|---|---|---|---|---|
| French / Arabic queries | No | **Yes** (multilingual text model) | No | Yes |
| Cost | PyTorch, 605 MB | No new packages, 89 + 135 MB | Research-only licence | Too large for our RAM |
| Result | Disabled earlier | **Top-1: en 92%, fr 92%, ar 62%** | Arabic 23% | Not tested |

Mira's first OpenCLIP version was disabled during the move to PostgreSQL because its code was written for SQLite and needed an older library; no performance problem was recorded. We restored image search with this lighter design.

**Why both?** E5 knows **what was written**; CLIP knows **what things looked like**. Their vectors come from different models, so they are never compared with each other.

**Cosine similarity** compares the direction of two vectors: 1 means the same direction (similar), 0 means unrelated. Our vectors have length 1, so cosine is just the dot product: (0.6, 0.8)·(0.8, 0.6) = 0.48 + 0.48 = **0.96**.

**Hybrid retrieval.** A question about the past combines the time window, exact text, object labels, E5 and CLIP, and then **Qwen looks at the chosen image** to check it. Similarity is not proof: a blue chair can look like "a red chair". If nothing matches, the answer is honest: "I don't have a saved view that clearly shows that."

## 6. AI assistant and conversation

1. The user speaks; voice activity detection notices speech.
2. After about 1 second of silence the question is sent.
3. Whisper turns it into text and the language is identified.
4. The assistant decides whether the question is about **now** or the **past**.
5. It takes the newest image or searches the database.
6. Qwen writes a short answer, spoken sentence by sentence.
7. The microphone listens again; it is paused while the assistant speaks, so it never hears itself.

**Improvements:**
- faster answers (image read during speech, streamed sentences, Whisper on the GPU);
- continuous hands-free listening, with automatic microphone recovery in the web app;
- spoken times understood ("two minutes ago");
- automatic language switching;
- ordinary warnings wait while the user speaks, an object is announced only once, and signs are stored silently;
- only urgent warnings ("getting closer") may interrupt.

## 7. Mobile application and web application

**Native iOS app (Karim), built with SwiftUI.** It captures the camera and microphone, speaks answers with Apple's voices or the laptop's natural voice, and pairs securely with the laptop. It is accessible: VoiceOver labels, large buttons, spoken status and Arabic right-to-left text.

**Web application, built with React and TypeScript.** React builds the interface; TypeScript is JavaScript with type checking. The same app runs in a phone browser and as the laptop dashboard. It shows:
- live status and diagnostics;
- a blurred camera preview;
- the conversation and previous questions and answers;
- the memory screen: remembered signs, stored-image timeline, appearance search and similar-image search;
- settings.

![Web app on a laptop](figures/report/app-laptop-home.png)

*Figure 6. Real screenshot of the web app, taken during automated interface testing with test data ("Fixture: chair ahead"), before the appearance-search buttons were added.*

| Function | Web app | iOS app |
|---|---|---|
| Live camera, questions, spoken answers, warnings, natural voice | Yes | Yes |
| Automatic microphone recovery | Yes | Not yet |
| Appearance and similar-image search buttons | Yes | No (spoken questions work) |
| Laptop dashboard and diagnostics | Yes | Partial |

**Communication.**
- The phone and laptop are on the same private Wi-Fi, connected by encrypted **HTTPS**.
- The phone pairs with a 6-digit code shown on the laptop, and **FastAPI** receives its requests.
- The phone sends one JPEG about every 0.4 s and the question as one audio file; the answer comes back sentence by sentence with its audio.
- The phone runs no AI model.

**Honest note on streaming.** The professor listed WebRTC, RTSP or HLS. **We did not implement them**; we send separate JPEG images over HTTPS. This fits our design: the server analyses only about 2.5 images per second, each image carries its own time for the memory, and every image must be face-blurred individually. We will ask the professor to confirm that this is acceptable.

## 8. Experimental results

All tests ran on our laptop, mostly with public photos, rendered signs, a simulated camera and computer voices. They are not a study with blind users.

### 8.1 Speed

| Measurement | Result | Conditions |
|---|---|---|
| End of speech → first spoken sentence | **2.11 s** median (90% within 2.90 s) | 22 questions in 3 languages; about 1 s is the wait for silence |
| Whisper / Qwen | 0.27 s / 0.75 s median | Same test (single steps) |
| YOLO26n detection | 34–37 ms per image | CPU, 1280×720 |
| Frame processing on the server | 111–175 ms median | Full sessions |
| Object appears → warning spoken | about 0.5–0.6 s | Synthetic sequences |
| OCR | 1.5–3.7 s per image | Background; does not delay answers |
| E5 / CLIP search | about 4 ms / 12–21 ms per query | — |
| 30-question test (Section 8.3) | **4.0 s** median for the complete answer with audio; first sentence ready after 1.97 s | Includes a cold start (13.7 s) and one stall (39.6 s) |

![Response speed](figures/report/fig-speed.png)

*Figure 7. Left: time until the full answer with audio arrived (30-question test). Right: single steps from the 22-question benchmark. Most waiting time is the end-of-speech pause plus Qwen.*

### 8.2 Search quality

**Sign retrieval** (simulated 10-minute walk, 6 door signs, 13 questions per language = 39):

| Method | Correct results |
|---|---|
| Newest-frame retrieval | 11/39 |
| Lexical retrieval (matching words) | 33/39 |
| Lexical and E5 retrieval | **37/39** |

The rules were developed on these 39 questions, so we also tested **23 new questions written afterwards** (held out): lexical 11/23, hybrid **18/23 (78%)**. A held-out test shows better how the system handles questions it has never seen.

**Visual retrieval** (226 face-blurred public photos, 15 test queries per language). **Top-1 accuracy** = the first returned image is correct.

| Language | Object search | Hybrid appearance search |
|---|---|---|
| English | 62% | **92%** |
| French | 62% | **92%** |
| Arabic | 62% | 62% |

| Image-to-image retrieval (91 query images) | Top-1 accuracy |
|---|---|
| Object-label comparison | 25% |
| CLIP image embeddings | **70%** |

![Search quality](figures/report/fig-retrieval.png)

*Figure 8. E5 improved sign answers; CLIP made appearance search possible and much better than object labels. Arabic is weaker mainly because of Lebanese dialect words. These are search results on small test sets, not overall assistant accuracy.*

### 8.3 Answer accuracy

We tested the **complete assistant** with **30 spoken questions** whose correct answers were written **before** the test:
- 10 about the current scene, 6 about objects and attributes, 6 sign reading, 6 about earlier observations, 2 about uncertainty and safety;
- 11 in English, 10 in French, 9 in Arabic;
- spoken by computer voices, with automatic language detection, on public photos and rendered signs, with nothing tuned on these questions.

**Scoring:**
- **Correct**: the expected key fact, in the right language, with no false claim.
- **Partially correct**: incomplete or mixed with other options.
- **Incorrect**: missing or wrong.
- **Appropriate uncertainty**: used only for the two uncertainty and safety questions.

**Accuracy = fully correct answers / answerable questions × 100 = 20 / 28 = 71.4%.** One more answer was partially correct and 7 were incorrect. Both uncertainty and safety questions were handled appropriately ("I don't see a paper with text"; no "safe" verdict).

| Question type | Fully correct | Language | Fully correct |
|---|---|---|---|
| Current scene | 10/10 (100%) | English | 8/10 (80%) |
| Object / attribute | 5/6 (83%) | French | 6/9 (67%) |
| Sign reading | 4/6 (67%) | Arabic | 6/9 (67%) |
| Historical memory | 1/6 (17%) | | |

![Answer accuracy](figures/report/fig-accuracy.png)

*Figure 9. Every current-scene question was answered correctly; historical memory was the weakest (1 of 6).*

**Why answers failed.**
- **Mishearing (5 failures).** Whisper misheard French and Arabic questions spoken by computer voices; for example, French "est" became "était", which turned a present question into a past one.
- **Memory search (3 failures).** The door question listed unrelated recent text instead of the door sign; the bottle question listed the bottle's label instead of saying "yes"; the red chair was not found among the stored views.

No answer invented a memory or said that something was safe. The median response time was 4.0 s.

**Limits of this test.** It had 30 questions and one run, with synthetic voices and public photos. The answers were scored by the AI coding assistant against the fixed rules, so **a team member still needs to review the scoring**. All questions, expected answers and actual answers are in `docs/evaluation/ANSWER_ACCURACY_EVALUATION.md`.

### 8.4 User feedback

**No formal user study has been done yet, and no blind or visually impaired person has tested the application.** Our own developer observations from iPhone and laptop tests are not user feedback. They were: too many early warnings, a white wall with no warning, interruptions while speaking, a microphone that stopped, and answers in the wrong language. All of these were fixed.

| # | Questionnaire for consenting testers | Rating 1 (poor) – 5 (very good) |
|---|---|---|
| 1 | Was the application easy to use? | 1 2 3 4 5 |
| 2 | Were the answers clear? | 1 2 3 4 5 |
| 3 | Was the response time acceptable? | 1 2 3 4 5 |
| 4 | Were the spoken warnings useful? | 1 2 3 4 5 |
| 5 | What should we improve? | (written answer) |

| Tester (code) | Consent | Q1 | Q2 | Q3 | Q4 | Q5 comments |
|---|---|---|---|---|---|---|
| T1 | | | | | | |
| T2 | | | | | | |
| T3 | | | | | | |

## 9. Privacy, safety and bonus features

**Privacy.**
- **No face recognition:** faces are detected only to be blurred, before anything is stored, shown or analysed.
- **Only what is necessary:** about 75 images per 10 minutes instead of 567, at most 100 per session, and no question audio is kept.
- **Old frames deleted:** everything is deleted at Stop, after 15 minutes or at a server restart; after Stop, 0 images remained.
- **Consent:** a session starts only after the user agrees, and our tests used public photos and computer voices.
- **Local only:** nothing is sent to the internet.

**Safety.** Answers never say "safe": in a test of 8 safety questions in three languages, all 8 declined to give a safety verdict.

**Bonus 1: automatic obstacle warnings**, for example "Careful, there's a chair directly ahead". Only objects in the walking path, on the floor and close or approaching are announced; with 13 room photos, panning gave 14 warnings instead of 34. Walls and closed doors are warned when the view grows quickly. Stairs and curbs are not detected, and distances are not measured.

**Bonus 2: better images.** Dark images are enhanced with CLAHE. Blurry images are **detected and rejected**; we do not restore blurred details.

## 10. Team responsibilities, lessons learned and conclusion

### 10.1 Team responsibilities

We used AI coding tools, including Claude Code and Codex, to help with development and integration. This table is our agreed split for **technical ownership and presentation preparation**; it does not mean one person wrote every line in an area. Everyone worked on integration and understands the whole system.

| Ahmad: AI assistant and performance | Mira: image processing and multimedia database | Karim: mobile, web, OCR and communication |
|---|---|---|
| Qwen3-VL, VLMs, Ollama | OpenCV, grayscale, Laplacian, brightness, CLAHE | Native iOS app (SwiftUI), accessibility |
| Faster-Whisper speech recognition | dHash, Hamming distance, MAE, keyframes, resizing | Camera and microphone capture |
| Kokoro and Piper text-to-speech | YOLO26n vs RF-DETR, face blurring | Web app (React, TypeScript), dashboard, preview |
| Language detection, multilingual answers | Obstacle awareness, optical flow, tracking | Timeline, Q&A, memory and search screens |
| Conversation, question understanding | PostgreSQL, SQLite vs PostgreSQL, storage | PaddleOCR, preprocessing, en/fr/ar text |
| Evidence-based answers, CPU/GPU management | E5, CLIP, cosine similarity, CBIR | Streaming, FastAPI, HTTPS, pairing |
| Answer accuracy and response speed | Search quality evaluation | Physical iPhone tests, user feedback |

All three share: objectives, architecture and workflow, privacy and safety, main results, limitations, integration, Git and the live demo.

**Before the presentation:**
- **Ahmad** explains how a spoken question becomes a spoken answer: Qwen vs cloud models, Whisper vs Qwen3-ASR, WER and CER, language detection, Kokoro and Arabic, the GPU budget (15.3 s → 1.07 s), and the 71.4% accuracy result.
- **Mira** explains how we process, store and find multimedia: Laplacian, CLAHE, dHash, Hamming and MAE with their examples, 567 → 71–77 images, YOLO26n vs RF-DETR, face blurring, SQLite vs PostgreSQL, E5 vs CLIP, cosine similarity, and the search results.
- **Karim** explains how the user and the phone use the system: the iOS and web apps and their differences, accessibility, pairing and HTTPS, JPEG instead of WebRTC, PaddleOCR and the Arabic digit problem. He also runs the physical iPhone test and collects the feedback.

### 10.2 What we learned

- **A bigger or more accurate model is not always better.** RF-DETR has the higher published score, but YOLO26n was faster with fewer false alarms in our tests.
- **Hardware shapes every choice.** With 6 GB of GPU memory, only Qwen and Whisper could use the GPU.
- **Good image processing improves the database.** Keeping only useful frames cut storage from 567 to about 75 images.
- **Text and image embeddings solve different problems.**
- **Real-time systems need careful resource management.** Background work must pause while the user speaks.
- **Privacy must be built into every step.**
- **Test before claiming.** The accuracy test showed that historical memory still needs work.
- **AI coding assistants speed up development,** but the team must understand and verify the result.

### 10.3 Limitations and conclusion

**Limitations:**
- The laptop's RAM is nearly full, and occasional delays of several seconds occur.
- Lebanese Arabic speech and Arabic OCR digits are weak.
- Visual search is imperfect, and historical questions scored 1/6 in the final test.
- About 4% of faces in hard photos are missed.
- Warnings cannot see stairs or curbs, and no distance is measured.
- The latest iPhone version still needs a test on a real iPhone.
- The streaming method differs from the listed protocols.
- No user feedback has been collected yet.

**Conclusion.** WorldOutLoud is a working university research prototype. It answers spoken questions in English, French and Arabic from what the phone camera sees. It remembers signs and views in a multimedia database searchable by time, objects, text and appearance. It warns about obstacles, blurs faces and deletes everything after the session. The next steps are tests with real users and Lebanese speakers, a physical iPhone test, and better historical memory.

*Detailed measurements and the full engineering history are in `docs/TECHNOLOGY_RESEARCH_AND_COMPARISONS.md`; the 30-question evaluation is in `docs/evaluation/ANSWER_ACCURACY_EVALUATION.md`.*
