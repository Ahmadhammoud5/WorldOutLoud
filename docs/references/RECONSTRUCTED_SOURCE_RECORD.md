# Reconstructed source record

**What this is.** This is reconstructed source material. The team reproduced the content below from the professor's assignment and from our original research documents, so that it is preserved in the repository. It is **not** the original professor PDF or the original Word or text files, which are not stored here:
- `Project Multimedia Database and Image Processing 2026 - 2027.pdf`
- `NotesMulti.docx`
- `NotesMulti_STT_Comparison_Updated.docx`
- `AI Model Research Plan.txt`

Reconstructed on 2026-11-28. Figures are historical research figures: they were not measured by us unless stated, and they may have been rounded in the original notes. The research report ([TECHNOLOGY_RESEARCH_AND_COMPARISONS.md](../TECHNOLOGY_RESEARCH_AND_COMPARISONS.md)) verifies the main specifications against official sources and records what we later measured.

## 1. Professor requirements (reconstructed)

**Institution.** Antonine University, Faculty of Engineering and Technology, Computer and Communication. Course: Multimedia Database and Image Processing, Fall 2026/2027. Title: *An AI That Describes the World Out Loud*. Application: WorldOutLoud. Team: Ahmad, Mira and Karim.

**Project description.**
- Build a voice assistant with eyes for blind and visually impaired people.
- A phone camera streams live video. The user asks questions aloud, such as "What's in front of me?" or "What did that sign say?", and the assistant answers aloud.
- The system remembers recent observations, so the user can ask historical questions such as "What was written on the door I just passed?"
- The project combines AI, mobile development, web development, multimedia databases, image processing and live streaming.

**Mandatory safety rule.** This is a helper, not a replacement for a white cane or guide dog. The assistant must never say that something is safe and must admit when it is unsure. It must not be presented as a certified navigation system.

**Key objectives.**
- A multimedia database storing and searching images together with text, objects and time.
- Image processing to select good frames, improve poor ones and read text through OCR.
- Live video streaming from a phone.
- Speech, vision and generative AI combined to give short, honest, spoken answers.
- An accessible mobile application and web dashboard.

**Required components.**
- **Mobile application:**
  - stream the phone camera to the server using WebRTC, RTSP or HLS;
  - listen to spoken questions;
  - speak answers aloud.
- **Images and multimedia database:**
  - keep only useful, sharp, new and informative frames;
  - read signs and labels using OCR;
  - detect objects;
  - store frames with text, objects and timestamps;
  - retrieve stored images by time or meaning.
- **AI assistant:**
  - convert speech into text;
  - retrieve relevant frames;
  - use a vision-language model to give short answers based only on available visual evidence;
  - admit uncertainty when evidence is weak;
  - support at least two of English, French and Arabic.
- **Web dashboard:**
  - live system status;
  - timeline of stored frames;
  - previous questions and answers;
  - live stream from the device.

**Mandatory ground rules.** No face recognition. Keep only what is necessary. Delete old frames. Test only with people who agree.

**Required workflow.**

| Stage | Requirement |
|---|---|
| Stream | Phone sends live video to the server |
| Remember | Server selects useful frames, reads text, detects objects and saves information |
| Ask | User asks a spoken question |
| Answer | Retrieve relevant frames, generate a short answer and speak it |

**Required deliverables.**
- Git repository with README.
- Short presentation covering design, technology stack, what was built and what was learned.
- Test results covering speed, search quality, answer accuracy and feedback.
- Live demonstration followed by questions for each team member.
- Team responsibilities explaining each person's contribution.

**Bonus features.**
- Automatic warnings without being asked, such as a closed door ahead.
- Image preprocessing to improve blurry or dark images before analysis.

## 2. Original research extracts (reconstructed)

### 2.1 Initial technology plan

| Component | Responsibility | Original candidate |
|---|---|---|
| VLM | Understand scenes and answer questions | Qwen3-VL 4B |
| STT | Convert speech to text | Whisper |
| TTS | Speak answers | Native TTS / Piper |
| Object detection | Identify and locate objects | YOLO |
| OCR | Read written content | PaddleOCR |
| Image embeddings | Search images by meaning | CLIP |
| Image processing | Select and improve frames | OpenCV |

### 2.2 VLM research

- Local candidates: Qwen3-VL 4B and Qwen3.5 4B, run with Ollama.
- Cloud alternatives: Google Gemini vision API and OpenAI vision API.
- Initial preference: Qwen locally, with Gemini as an optional alternative. Gemini was never implemented.

### 2.3 Speech-to-text comparison

**Plan.** Compare OpenAI Whisper and Alibaba Qwen3-ASR in English, French and Lebanese Arabic, including long sentences, background noise, resources, latency and integration.

**Actual initial benchmark.**

| Criterion | Faster-Whisper Base | Qwen3-ASR 0.6B |
|---|---|---|
| English accuracy | Not scored | Not scored |
| French accuracy | Not tested | Not tested |
| Arabic accuracy | Lebanese dialect informally weak; unscored | Not tested |
| Background noise | Not tested | Not tested |
| Long sentences | Not tested | Not tested |
| Warm inference | 0.819 s | 2.518 s |
| Model loading | 0.338 s | 3.153 s |
| Average CPU | 25.0% | 24.6% |
| CPU processing time | 3.281 CPU-s | 9.844 CPU-s |
| Peak RAM | 334.5 MiB | 5.77 GiB |
| GPU | None | None |
| Streaming | Not evaluated | Not evaluated |
| Integration | FastAPI /transcribe | Separate environment and offline script |
| Decision | Selected | Rejected |

**Conditions:** the same 7.275 s English recording; offline CPU execution; four threads; median of three warm inference runs; loading time excludes imports; peak RAM is Python process memory.

**Outputs** (both models consistent across runs; no independently verified reference transcript exists):
- Faster-Whisper: "What is in front of me? Can you describe the objects around me?"
- Qwen3-ASR: "What is in front of me? Then describe the objects around me."

**Result:** Faster-Whisper was about 3.07 times faster and used substantially less RAM. The full measured report is `docs/STT_COMPARISON.md`, with the raw JSON in `docs/stt-comparison/2026-11-05/`.

### 2.4 TTS research

**Original choice:** native TTS, because it is simple, free, uses no additional server model resources and leaves resources for the other AI models.

| Platform | Native TTS |
|---|---|
| Windows | Microsoft built-in speech synthesis |
| Android | Android TextToSpeech |
| iPhone | AVSpeechSynthesizer |
| Web | JavaScript speechSynthesis |

Android is listed as available technology; no Android app was built.

### 2.5 Object detection research

| Criterion | YOLO11n | YOLO26n | RF-DETR Nano |
|---|---|---|---|
| Reported mAP50–95 | 39.5% | 40.9% | 48.4% |
| Parameters | 2.6M | 2.4M | 30.5M |
| Reported CPU inference | 56.1 ms | 38.9 ms | Not comparable |
| Real-time detection | Yes | Yes | Yes |
| Resource requirements | Low | Low | Higher |
| Python integration | Easy | Easy | Moderate |
| Pretrained model | Yes | Yes | Yes |
| Custom training | Supported | Supported | Supported |
| RTX 3060 suitability | Yes | Yes | Yes, heavier |

- **Shortlist:** YOLO26n and RF-DETR Nano.
- **Practical criteria:** detection quality; FPS and latency; CPU, GPU, RAM and VRAM; performance alongside Qwen; small objects; low lighting; false detections; integration.
- **Reported results:** YOLO26n 34–37 ms vs RF-DETR Nano 89–92 ms; false person detections on hand-and-bottle images 3/12 vs 11/12.

### 2.6 OCR research

OCR converts text inside images into machine-readable text.
- One document preferred PaddleOCR PP-OCRv6 Medium for expected accuracy.
- A later note recommended starting with PP-OCRv6 Small for efficiency.

| Model | Download size |
|---|---:|
| PaddleOCR PP-OCRv6 Small | 30 MB |
| EasyOCR | 100 MB |
| PaddleOCR PP-OCRv6 Medium | 133 MB |

- The PaddleOCR estimates included the detection and recognition models; EasyOCR included its detector and Latin recognition model.
- Dependencies add more: the Windows CPU PaddlePaddle package was estimated at about 102 MB.
- These are historical estimates, not measured installed sizes.
- Recommendation: begin with PaddleOCR; test EasyOCR only if necessary.

| Criterion | PaddleOCR PP-OCRv5 Arabic | EasyOCR |
|---|---|---|
| English | Yes | Yes |
| Arabic | Yes | Yes |
| Mixed Arabic/English | Yes | Yes |
| Offline | Yes | Yes |
| Python integration | Good | Very easy |
| Windows | Yes | Yes |
| CPU execution | Yes | Yes |
| Arabic accuracy | Needs testing | Needs testing |
| Original decision | First choice | Backup |

### 2.7 Image-embedding research

- An image embedding is a numerical vector representing an image's visual meaning.
- Initial example: "Where did I see something I could sit on?", with a hypothetical database of 100 images from the previous 30 minutes.
- Object labels, OCR and timestamps can answer many questions without image embeddings (for example "What was written on the door five minutes ago?"). Visual semantic questions benefit from image embeddings, because object labels do not capture every visual attribute or semantic relationship.
- **Initial decision:** postpone image embeddings until basic metadata retrieval was implemented.

### 2.8 Image-processing research

A 30 FPS camera generates 1,800 frames per minute. We did not want to store every frame or send every frame to Qwen.

**Objectives:**
- detect blurry frames and avoid storing poor images;
- remove duplicates;
- improve dark images and adjust brightness and contrast;
- select useful frames;
- resize and prepare images for YOLO, OCR and Qwen.

| Criterion | OpenCV | Pillow | Scikit-image |
|---|---|---|---|
| Image processing | Excellent | Good | Excellent |
| Video processing | Excellent | Limited | Requires other tools |
| Blur detection | Yes | Possible | Yes |
| Brightness correction | Yes | Yes | Yes |
| Frame comparison | Yes | Possible | Yes |
| Python support | Yes | Yes | Yes |
| Real-time suitability | Very suitable | Less suitable | Suitable for selected operations |
| Requires ML training | No | No | No |

These were qualitative research assessments, not measured benchmarks. OpenCV was selected because it is fast, free and suitable for live video processing without another AI model.
