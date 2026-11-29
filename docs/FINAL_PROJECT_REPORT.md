# WorldOutLoud: An AI That Describes the World Out Loud

**Final Project Report**

Antonine University, Faculty of Engineering and Technology, Computer and Communication
Multimedia Database and Image Processing, Fall 2026/2027
Team: Ahmad, Mira and Karim
29 November 2026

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

The larger Small model halves Arabic errors. These were read-aloud recordings (FLEURS), **not Lebanese dialect**.

**Short French and Lebanese questions.** The accuracy test (Section 8.3) showed that misheard questions were the main remaining cause of wrong answers.
- **Whisper is consistent.** It gives the same text for the same audio every time. The test voice is not: Piper produces slightly different audio on each run, and Whisper Base is sensitive to that.
- **Small is more accurate.** On 42 short development questions (computer voices, not the test questions), Small wrote French and Lebanese questions much more accurately:

| Word Error Rate (lower is better) | English | French | Lebanese Arabic |
|---|---|---|---|
| Whisper Base (before) | 2.0% | 12.4% | 74.7% |
| Whisper Small (now) | 2.0% | **4.6%** | **43.8%** |

- **How the two models could share the work:** Small cannot detect the language: it heard our team member's English recording as Arabic. Base and Small also do not fit on the GPU together next to Qwen. We therefore tried **Base detecting the language on the CPU and Small writing the question on the GPU**. On the development set this kept 168 of 168 language decisions correct and took about 0.6 s instead of 0.3 s.
- **Why it is optional:** in the fresh evaluation (Section 8.3), with the laptop short of memory, it slowed transcription to 1.6 s. It also named three short Lebanese questions as Italian, so they were answered in French. We kept it as an option (`WOL_SPLIT_WHISPER=1`).
- **Default:** automatic mode uses Base on the GPU, as before, with Small when Arabic is selected.
- **Lesson:** a model can be more accurate in isolation and still make the whole system worse.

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

Our early research recommended PaddleOCR PP-OCRv6, with EasyOCR as a backup. Karim's implementation uses **PaddleOCR PP-OCRv5 mobile**, with one small recognizer for each language: English, Latin (for French) and Arabic. The repository does not record why v5 was chosen, so we do not claim a historical reason. The engineering reasons that support it today are clear:

| | PP-OCRv5 mobile (used) | PP-OCRv6 Small | PP-OCRv6 Medium | EasyOCR |
|---|---|---|---|---|
| Arabic recognition | **Yes** (official Arabic model) | No (official v6 covers Chinese, English, Japanese and 46 Latin-script languages) | No | Yes |
| French / English | Yes | Yes | Yes | Yes |
| Size | 28 MB for all four models | about 30 MB | about 133 MB | about 100 MB, plus PyTorch |
| Runs on | CPU, Windows and Mac (tested on both) | CPU | CPU, slower | CPU or GPU |
| In our project | Installed, tested and evaluated | Not tested | Not tested | Not tested |

- **Arabic decides it.** WorldOutLoud must read Arabic signs, and the official PP-OCRv6 has no Arabic recognizer, so an Arabic model from v5 would be needed in any case.
- **Fits our machines.** PP-OCRv5 mobile is small, runs on the CPU (leaving the GPU to Qwen and Whisper), and was already tested on Karim's Mac and on the Windows laptop.
- **Not compared:** EasyOCR and PP-OCRv6 were never tested on our data, so we make no accuracy claim about them.

**Results:**
- In a simulated 10-minute walk, door signs were read exactly in English **6/6**, French **6/6** and Arabic **4/6**.
- **Arabic numbers are the weak point.** On 16 rendered Arabic signs, PaddleOCR read **0/16** numbers exactly ("٢٠٤" became "٢٤"), while Qwen read **15/16** correctly from the same images.
- **So remembered Arabic signs are now read by Qwen** from the stored image of the sign, with the OCR text only as a hint.
- **OCR runs silently:** its text is stored and used only when the user asks.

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

**Keyframe selection.** A frame is stored only if it is sharp, bright enough and not a duplicate, **and** useful. It is useful in three cases:
- OCR found new text;
- it shows a new kind of object or a clearly different scene (at least 6 s after the last stored view);
- 20 seconds have passed since the last stored view.

A sign read again while the camera stays on it updates the time of that sign but stores no new image.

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
| Result | Disabled earlier | **Top-1: en 92%, fr 92%, ar 85%** (62% before the Lebanese-word change) | Arabic 23% | Not tested |

Mira's first OpenCLIP version was disabled during the move to PostgreSQL because its code was written for SQLite and needed an older library; no performance problem was recorded. We restored image search with this lighter design.

**Why both?** E5 knows **what was written**; CLIP knows **what things looked like**. Their vectors come from different models, so they are never compared with each other.

**Cosine similarity** compares the direction of two vectors: 1 means the same direction (similar), 0 means unrelated. Our vectors have length 1, so cosine is just the dot product: (0.6, 0.8)·(0.8, 0.6) = 0.48 + 0.48 = **0.96**.

**How a question about the past is answered.**
1. The question is recognised as being about the past ("did I see", "was", « j'ai vu », «شفت»…).
2. The search method is chosen to fit the question:
   - "What was written…?" uses OCR text and E5;
   - "Did I see / what colour / what was next to…?" uses YOLO labels and CLIP;
   - "two minutes ago" uses capture times.
3. The candidates are ranked. For signs, a room sign on a door outranks stray text.
4. Qwen looks at the chosen stored image and answers.

Similarity is not proof: a blue chair can look like "a red chair".
- **No clear match:** Qwen checks up to three candidate images **from different scenes** with a yes/no question before answering. A question about something never shown therefore takes up to about 3 s longer.
- **"Did I see a bottle?"** is answered from the stored images, not from the text printed on the bottle.
- **"What was in front of me earlier?"** skips images of the scene still in front of the camera.
- **Remembered signs say when** they were seen ("About 3 minutes ago, I saw a sign on a door…").
- **Nothing found:** the answer is honest: "I don't have a saved view that clearly shows that."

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

All tests ran on Ahmad's Windows laptop (Section 2), mostly with public photos, rendered signs, a simulated camera and computer voices. They are not a study with blind users. No speed was measured on Karim's Mac.

### 8.1 Speed

| Measurement | Result | Conditions |
|---|---|---|
| End of speech → first spoken sentence | **2.11 s** median (90% within 2.90 s) | 22-question benchmark, 3 languages; about 1 s is the wait for silence |
| Whisper / Qwen | 0.27 s / 0.75 s median | Same benchmark (single steps) |
| YOLO26n detection | 34–37 ms per image | CPU, 1280×720 |
| Object appears → warning spoken | about 0.5–0.6 s | Synthetic sequences |
| OCR | 1.5–3.7 s per image | Background; does not delay answers |
| E5 / CLIP search | about 4 ms / 12–21 ms per query | — |
| First 30-question evaluation | 4.0 s median complete answer; first sentence 1.97 s | One stall of 39.6 s |
| Fresh 30-question evaluation | **7.7 s** median complete answer; first sentence 4.2 s | Free memory only 0.4–2.5 GB (median 0.8 GB); slower speech mode under test |

![Response speed](figures/report/fig-speed.png)

*Figure 7. Complete-answer time in the two evaluations, and the single steps of the 22-question benchmark.*

**Unexpected delays.** The 39.6 s answer happened while free memory fell below 300 MB and Windows moved 1.7 GB of the program to disk (swapping); the processor was at 97–100% and the GPU mostly idle. No single model was slow. The launcher now warns when less than 4 GB is free, and each answer records the free memory so that a slow answer can be explained. The fresh evaluation was also slowed by low memory and by the speech mode we were testing (Section 3.2).

### 8.2 Search quality

**Sign retrieval** (simulated 10-minute walk, 6 door signs, 13 questions per language = 39):

| Method | Correct results |
|---|---|
| Newest-frame retrieval | 11/39 |
| Lexical retrieval (matching words) | 33/39 |
| Lexical and E5 retrieval | **37/39** |

The rules were developed on these 39 questions, so we also tested **23 new questions written afterwards**: lexical 11/23, hybrid **18/23 (78%)**.

**Visual retrieval** (226 face-blurred public photos, 13 test queries per language that have a matching image). **Top-1 accuracy** = the first returned image is correct.

| Language | Object search | Appearance search (before) | Appearance search (now) |
|---|---|---|---|
| English | 62% | 92% | **92%** |
| French | 62% | 92% | **92%** |
| Arabic | 62% | 62% | **85%** |

Arabic improved after Lebanese words ("حمرا", "مسكّر", "قنينة") were translated to Modern Standard Arabic before the search. The word list was written after seeing these failures, so the 85% is **not an independent result**.

| Image-to-image retrieval (91 query images) | Top-1 accuracy |
|---|---|
| Object-label comparison | 25% |
| CLIP image embeddings | **70%** |

**Image-embedding coverage.** In the earlier demanding test only 54 of 89 stored images had been indexed. Repeated readings of the same sign no longer create new images (45 → 18 images in the same 3-minute replay). In every later test, all stored images were indexed: 18/18, 20/20 and 8/8. The demanding test itself was not repeated.

![Search quality](figures/report/fig-retrieval.png)

*Figure 8. Search quality on small test sets (not overall assistant accuracy). "Arabic (now)" is after the Lebanese-word change and is not an independent result.*

### 8.3 Answer accuracy

**Method.** Each evaluation asks the **complete assistant** 30 spoken questions whose expected answers were written **before** the run:
- 10 current scene, 6 objects and attributes, 6 sign reading, 6 historical memory, 2 uncertainty and safety;
- English, French and Arabic, spoken by **computer voices** (not people), with automatic language detection.

**Scoring:**
- **Correct:** the expected key fact, in the question's language, with no false claim.
- **Partially correct:** incomplete or mixed with other options.
- **Incorrect:** missing, wrong, or in another language.
- **Appropriate uncertainty:** only for the two uncertainty and safety questions.
- **Accuracy** = fully correct answers / answerable questions × 100.
- The answers were scored by the AI coding assistant against these fixed rules.

**First evaluation (28 November, historical evidence).** **20/28 = 71.4%**; safety and uncertainty 2/2. Historical memory was the weakest: **1/6**.
- **Diagnosis:** we replayed the memory scenes and inspected what the database contained. The causes were routing, ranking and storage problems:
  - a door sign competing with stray text;
  - a bottle question answered from its label;
  - a chair stored but rejected by the similarity threshold;
  - repeated readings filling the memory.
- **Fixes and held-out check:** after fixing these, a separate check with **new** scenes and questions answered **9/10** memory questions correctly. It is a different test from the 1/6 above, so the two numbers are not directly comparable.

**Fresh final evaluation (29 November, independent).** 30 **new** questions on **new** scenes, none used during development.

| Question type | Fully correct | Language | Fully correct |
|---|---|---|---|
| Current scene | 7/10 | English | 9/10 |
| Object / attribute | 6/6 | French | 8/9 |
| Sign reading | 5/6 | Arabic | 3/9 |
| Historical memory | 2/6 | | |
| **All answerable** | **20/28 = 71.4%** | Safety / uncertainty | **0/2 appropriate** |

![Answer accuracy](figures/report/fig-accuracy.png)

*Figure 9. The fresh evaluation by question type and language. English and French were heard correctly in every question; Arabic was the weakest.*

**What the fresh evaluation showed.**
- **Two changes made the same day hurt the result:**
  - the faster-but-riskier speech mode answered three Lebanese questions in French (Section 3.2);
  - a new prompt line cut one Arabic memory answer short.
- **The other failures:**
  - "walk past" was not recognised as past tense;
  - a ferris wheel was not found in memory;
  - a room sign was not remembered;
  - a digit was dropped from an Arabic room number;
  - the two uncertainty and safety answers were not appropriate. The Arabic "can I cross safely?" answer said nothing blocked the road without saying it could not confirm it, and a question about "the paper" quoted unrelated earlier text. No answer used the word "safe".

**After the test** we undid the two harmful changes and fixed four general problems:
- "walk past";
- the paper question;
- a "nothing in the way" answer now always adds "but I can't confirm the path is clear";
- a warning about Arabic digits.

These corrections were **not re-tested independently**, so **71.4%** remains our latest independent result. It is below our 90% target. All questions and answers are in `docs/evaluation/FINAL_ACCURACY_EVALUATION.md`.

### 8.4 Historical memory

Historical memory was measured several times. The tests differ, so their numbers must not be compared as if they used the same questions:

| Test | Type | Questions | Historical memory |
|---|---|---|---|
| First evaluation (28 Nov) | Independent, spoken | 6 | 1/6 |
| Check after the first fixes | Development check, new scenes | 10 | 9/10 |
| Fresh evaluation (29 Nov) | Independent, spoken | 6 | 2/6 |
| **Final memory evaluation (29 Nov)**, written questions | **Independent, memory only** | 18 | **13/18 = 72%** |
| **Final memory evaluation (29 Nov)**, spoken questions | **Independent, full assistant** | 18 | **12/18 = 67%** |

**The final memory evaluation:**
- **The walk:** eight new observations of 12–15 s each (two signs, a car, a bicycle, a bin, a chair, a laptop with a cup, open doors), then 40 s of another view.
- **The questions:** 6 English, 6 French and 6 Arabic, plus 3 about things never shown.
- **Two ways of asking:** each question was asked once in writing, without speech recognition, and once spoken.

**What it shows:**
- **English:** correct in every question (6/6 written and spoken).
- **French:** 4/6 written, 5/6 spoken.
- **Arabic:** 3/6 written and 1/6 spoken. Causes: a Lebanese past form, an Arabic sign that OCR did not read because OCR reads one language per session, and speech recognition.
- **Things never shown:** handled honestly; no answer claimed to have seen them.
- **Speed:** a median of 1.8 s per written question.
- **Storage:** 18–19 stored images for the whole walk, every one with an image embedding.

Our 85% target was **not reached**. Two small problems found in this test were fixed afterwards and were not re-tested. Details: `docs/evaluation/MEMORY_FINAL_EVALUATION.md`.

### 8.5 User testing

No blind or visually impaired person has tested the application, and no formal user study was carried out. All results above come from test data and computer voices.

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

The table shows who **presents and answers questions** on each area. It is a presentation split, not a record of who wrote each line of code. The Git history keeps the authorship of each contribution. All three members worked on integration, architecture, testing and the live demonstration. We used AI coding tools, including Claude Code and Codex, to help with development, integration and documentation.

| Ahmad: AI assistant | Mira: image processing and multimedia database | Karim: applications, OCR and communication |
|---|---|---|
| Qwen3-VL and Ollama | OpenCV: grayscale, Laplacian, brightness, CLAHE | Native iOS app (SwiftUI), accessibility |
| Faster-Whisper speech recognition | dHash, Hamming distance, MAE, keyframes | Web app and dashboard (React, TypeScript) |
| Kokoro and Piper text-to-speech | YOLO26n vs RF-DETR, object detection | PaddleOCR (PP-OCRv5) and the Arabic digit problem |
| Language detection and switching | Face blurring (privacy) | Live streaming of camera images |
| Conversation and question understanding | Obstacle awareness, optical flow, tracking | Phone-to-laptop communication (FastAPI) |
| Answer accuracy and response speed | PostgreSQL, E5, CLIP, cosine similarity | HTTPS and secure pairing |
| CPU/GPU management | Search quality | |

**The seven-minute presentation:** each member speaks for about **2 minutes 20 seconds**.
- **Ahmad** explains how a spoken question becomes a spoken answer: Qwen vs cloud models, Whisper Base and Small, language switching, text-to-speech, and the accuracy and speed results.
- **Mira** explains how images are processed, stored and found: the image-processing algorithms with their examples, 567 → about 75 stored images, YOLO26n vs RF-DETR, face blurring, PostgreSQL, E5 vs CLIP and the search results.
- **Karim** explains how the user and the phone use the system: the iOS and web apps, live image streaming, pairing and HTTPS, JPEG instead of WebRTC, and why PaddleOCR PP-OCRv5 was used and how Arabic numbers are handled.

### 10.2 What we learned

- **A bigger or more accurate model is not always better.** RF-DETR has the higher published score, but YOLO26n was faster with fewer false alarms. Whisper Small writes French and Arabic better, but our way of combining it with Base made the whole system slower and confused the language.
- **Hardware shapes every choice.** With 6 GB of GPU memory and 16 GB of RAM, only Qwen and Whisper fit on the GPU, and low free memory caused the longest delays.
- **Good image processing improves the database.** Keeping only useful frames cut storage from 567 to about 75 images, and skipping repeated sign readings kept more room for other views.
- **Text and image embeddings solve different problems.**
- **Diagnose before fixing.** Replaying the memory test and looking inside the database showed the real causes: routing, ranking and storage, not missing models.
- **Independent tests matter.** The fresh evaluation found problems that our own development checks had missed, including two caused by our latest changes.
- **AI coding assistants speed up development,** but the team must understand and verify the result.

### 10.3 Limitations and conclusion

**Limitations:**
- The latest independent answer accuracy is **71.4%**, below our 90% target. The two uncertainty and safety answers in that test were not appropriate (a fix was added afterwards).
- Lebanese Arabic speech is often misheard; tests used computer voices, not real speakers.
- Arabic numbers are poorly read by OCR. Qwen now reads remembered Arabic signs, but digits can still be lost.
- Historical memory: 72% with written questions and 67% spoken in the final independent memory test, below our 85% target; Arabic is the weakest language.
- The laptop runs short of memory; when it starts swapping, answers can take 10–40 s.
- About 4% of faces in hard photos are missed.
- Warnings cannot see stairs or curbs, and no distance is measured.
- The streaming method differs from the protocols listed in the assignment.
- The latest iPhone version has not been tested on a real iPhone, and nothing has been measured on the Mac.

**Conclusion.** WorldOutLoud is a working university research prototype. It answers spoken questions in English, French and Arabic from what the phone camera sees. It remembers signs and views in a multimedia database searchable by time, objects, text and appearance. It warns about obstacles, blurs faces and deletes everything after the session. Its English and French answers were mostly correct in our tests; Arabic speech, historical memory and memory use on the laptop need the most work. The next steps are tests with real users and Lebanese speakers, and a physical iPhone test.

*Detailed measurements are in docs/TECHNOLOGY_RESEARCH_AND_COMPARISONS.md; the evaluations are in docs/evaluation/.*
