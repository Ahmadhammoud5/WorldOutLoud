"use strict";

// This page only coordinates the existing APIs; it contains no model logic.
const byId = (id) => document.getElementById(id);
const ui = Object.fromEntries([
  "status", "error", "image-placeholder", "image-preview", "camera-preview", "image-name",
  "image-file", "camera-start", "camera-capture", "camera-close", "record", "record-stop",
  "record-clock", "auto-ask", "audio-file", "question", "detected-language", "raw-transcript",
  "ask", "answer", "transcription-time", "ai-time", "voice-language", "voice", "speak",
  "speech-stop", "auto-speak", "voice-status",
].map((id) => [id, byId(id)]));

const MAX_BYTES = 10 * 1024 * 1024;
const RECORD_SECONDS = 55; // Leave a margin below the backend's 60-second limit.
const state = {
  phase: "idle", image: null, imageURL: null, camera: null, recording: null,
  detectedLanguage: null, answer: "", utterance: null, closing: false,
};
const synthesis = window.speechSynthesis;

function status(message) { ui.status.textContent = message; }
function clearError() { ui.error.hidden = true; ui.error.textContent = ""; }
function showError(error) { ui.error.textContent = error.message || String(error); ui.error.hidden = false; }
function setPhase(phase) { state.phase = phase; updateControls(); }
function updateControls() {
  const busy = state.phase !== "idle";
  const cameraOpen = Boolean(state.camera);
  ui["image-file"].disabled = busy || cameraOpen;
  ui["camera-start"].disabled = busy || cameraOpen;
  ui["camera-capture"].disabled = busy || !cameraOpen || ui["camera-preview"].readyState < 2;
  ui["camera-close"].disabled = busy || !cameraOpen;
  ui.record.disabled = busy || cameraOpen || !state.image;
  ui["record-stop"].disabled = state.phase !== "recording";
  ui["audio-file"].disabled = busy || cameraOpen || !state.image;
  ui.question.disabled = busy;
  ui.ask.disabled = busy || cameraOpen || !state.image || !ui.question.value.trim();
  ui.speak.disabled = !synthesis || !state.answer || ["mic-permission", "recording", "stopping"].includes(state.phase);
  ui["speech-stop"].disabled = !state.utterance;
}

function requireMedia() {
  if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia) {
    throw new Error("Camera/microphone access requires a supported browser on http://127.0.0.1:8000/test or http://localhost:8000/test.");
  }
}
function mediaError(error, device) {
  const messages = {
    NotAllowedError: `${device} permission was denied. Allow it in the browser's site settings and Windows privacy settings, then retry.`,
    NotFoundError: `No ${device.toLowerCase()} was found. Connect one or use a file upload.`,
    NotReadableError: `${device} is unavailable or in use by another application. Close that application and retry.`,
    OverconstrainedError: `${device} settings are unavailable. Try another device or upload a file.`,
    SecurityError: `${device} access is blocked. Use the localhost URL and check your browser permissions.`,
  };
  return new Error(messages[error.name] || error.message || `Could not access the ${device.toLowerCase()}.`);
}
function stopTracks(stream) { stream?.getTracks().forEach((track) => track.stop()); }

function stopSpeech() {
  state.utterance = null;
  synthesis?.cancel();
  updateControls();
}
function clearAnswer() {
  stopSpeech();
  state.answer = "";
  ui.answer.textContent = "Your answer will appear here.";
  ui["ai-time"].textContent = "—";
  updateControls();
}
function clearQuestion() {
  clearAnswer();
  state.detectedLanguage = null;
  ui.question.value = "";
  ui["detected-language"].textContent = "—";
  ui["raw-transcript"].textContent = "No transcription yet.";
  ui["transcription-time"].textContent = "—";
}

function closeCamera() {
  const stream = state.camera;
  state.camera = null;
  stopTracks(stream);
  ui["camera-preview"].srcObject = null;
  ui["camera-preview"].hidden = true;
  ui["image-preview"].hidden = !state.image;
  ui["image-placeholder"].hidden = Boolean(state.image);
  updateControls();
}
async function openCamera() {
  if (state.phase !== "idle") return;
  clearError();
  setPhase("camera-permission");
  status("Waiting for camera permission…");
  let stream;
  try {
    requireMedia();
    stream = await navigator.mediaDevices.getUserMedia({ video: { width: { ideal: 1280 } }, audio: false });
    if (state.closing) { stopTracks(stream); return; }
    state.camera = stream;
    ui["image-preview"].hidden = true;
    ui["image-placeholder"].hidden = true;
    ui["camera-preview"].hidden = false;
    ui["camera-preview"].srcObject = stream;
    await ui["camera-preview"].play();
    stream.getVideoTracks()[0].onended = () => {
      if (state.camera === stream) {
        closeCamera();
        showError(new Error("Camera disconnected. Reopen it or upload an image."));
      }
    };
    status("Camera ready. Capture a photo to use it for your question.");
  } catch (error) {
    stopTracks(stream);
    closeCamera();
    showError(mediaError(error, "Camera"));
    status("Camera unavailable. You can still upload an image.");
  } finally { setPhase("idle"); }
}

async function selectImage(file) {
  clearError();
  setPhase("image");
  let url;
  try {
    if (!["image/jpeg", "image/png", "image/webp"].includes(file.type)) {
      throw new Error("Choose a JPEG, PNG, or WebP image. Convert HEIC photos to JPEG first.");
    }
    if (!file.size || file.size > MAX_BYTES) throw new Error("Image must be nonempty and at most 10 MiB.");
    url = URL.createObjectURL(file);
    const image = new Image();
    image.src = url;
    await image.decode();
    if (image.naturalWidth * image.naturalHeight > 20_000_000) throw new Error("Image must be at most 20 megapixels.");
    closeCamera();
    if (state.imageURL) URL.revokeObjectURL(state.imageURL);
    state.image = file;
    state.imageURL = url;
    ui["image-preview"].src = url;
    ui["image-preview"].hidden = false;
    ui["image-placeholder"].hidden = true;
    ui["image-name"].textContent = `${file.name || "Camera photo"} · ${image.naturalWidth} × ${image.naturalHeight}`;
    clearAnswer();
    status("Image ready. Record a question, upload audio, or type a question.");
  } catch (error) {
    if (url) URL.revokeObjectURL(url);
    showError(new Error(error.name === "EncodingError" ? "This image could not be decoded. Choose another file." : error.message));
  } finally { setPhase("idle"); }
}

async function capturePhoto() {
  if (!state.camera || state.phase !== "idle") return;
  clearError();
  setPhase("capture");
  try {
    const video = ui["camera-preview"];
    if (!video.videoWidth) throw new Error("The camera is not ready yet. Wait a moment and retry.");
    const scale = Math.min(1, 1280 / Math.max(video.videoWidth, video.videoHeight));
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(video.videoWidth * scale);
    canvas.height = Math.round(video.videoHeight * scale);
    canvas.getContext("2d").drawImage(video, 0, 0, canvas.width, canvas.height);
    const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.85));
    if (!blob) throw new Error("Could not capture the photo. Try uploading an image.");
    await selectImage(new File([blob], "camera.jpg", { type: "image/jpeg" }));
  } catch (error) { showError(error); }
  finally { setPhase("idle"); }
}

async function requestJSON(path, body, timeoutMilliseconds) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMilliseconds);
  try {
    const response = await fetch(path, { method: "POST", body, signal: controller.signal });
    const data = await response.json().catch(() => null);
    if (!response.ok) {
      const detail = Array.isArray(data?.detail)
        ? data.detail.map((entry) => entry.msg).join("; ") : data?.detail;
      throw new Error(`${path} (${response.status}): ${detail || "Request failed. Check the backend console."}`);
    }
    if (!data) throw new Error(`${path} returned an invalid JSON response.`);
    return data;
  } catch (error) {
    if (error.name === "AbortError") throw new Error(`${path} timed out. Check the backend console before retrying.`);
    if (error instanceof TypeError) throw new Error("Cannot reach the local backend. Check that FastAPI is running, then retry.");
    throw error;
  } finally { clearTimeout(timer); }
}

async function askQuestion() {
  if (state.phase !== "idle") return;
  const question = ui.question.value.trim();
  if (!state.image || !question) { showError(new Error("Choose an image and enter a question first.")); return; }
  clearError();
  clearAnswer();
  setPhase("asking");
  status("Qwen3-VL is looking at your image… The first request may take longer.");
  const started = performance.now();
  try {
    const body = new FormData();
    body.append("image", state.image, state.image.name || "scene.jpg");
    body.append("question", question);
    const data = await requestJSON("/ask", body, 300_000);
    if (typeof data.answer !== "string" || !data.answer.trim()) throw new Error("Qwen returned no answer. Retry the question.");
    state.answer = data.answer;
    ui.answer.textContent = data.answer;
    status("Answer ready. You can edit and resend, or record another question with this image.");
    if (ui["auto-speak"].checked) speakAnswer();
  } catch (error) {
    showError(error);
    status("Answer request failed. Your image and question are preserved for a retry.");
  } finally {
    ui["ai-time"].textContent = `${((performance.now() - started) / 1000).toFixed(2)} s`;
    setPhase("idle");
  }
}

async function transcribeAudio(blob, filename) {
  clearError();
  clearQuestion();
  setPhase("transcribing");
  status("Whisper is transcribing on CPU…");
  try {
    if (!blob.size || blob.size > MAX_BYTES) throw new Error("Audio must be nonempty and at most 10 MiB.");
    const body = new FormData();
    body.append("audio", blob, filename);
    const data = await requestJSON("/transcribe", body, 120_000);
    if (typeof data.text !== "string") throw new Error("Whisper returned an invalid transcription response.");
    ui.question.value = data.text;
    ui["raw-transcript"].textContent = data.text || "No speech recognized.";
    state.detectedLanguage = data.language;
    ui["detected-language"].textContent = data.language || "Not detected";
    ui["transcription-time"].textContent = Number.isFinite(data.transcription_seconds)
      ? `${data.transcription_seconds.toFixed(3)} s` : "—";
    setPhase("idle");
    if (!data.text.trim()) {
      status("No speech was recognized. Record again, or type a question.");
    } else if (ui["auto-ask"].checked) {
      await askQuestion();
    } else {
      status("Transcription ready. Edit it if needed, then click Ask with this question.");
      ui.question.focus();
    }
  } catch (error) {
    showError(error);
    status("Transcription failed. Try another recording or type a question.");
  } finally {
    if (state.phase === "transcribing") setPhase("idle");
  }
}

function clearRecordingTimers(session) {
  clearTimeout(session.timeout);
  clearInterval(session.ticker);
}
function stopRecording() {
  const session = state.recording;
  if (!session || session.recorder.state === "inactive") return;
  clearRecordingTimers(session);
  setPhase("stopping");
  status("Finishing the recording…");
  session.recorder.stop();
}
async function finishRecording(session) {
  if (state.recording !== session || state.closing) return;
  clearRecordingTimers(session);
  stopTracks(session.stream);
  state.recording = null;
  if (session.error) { setPhase("idle"); showError(session.error); status("Recording failed. You can retry or upload audio."); return; }
  const mime = session.recorder.mimeType || session.chunks[0]?.type || "";
  const extensions = { "audio/webm": "webm", "audio/ogg": "ogg", "audio/mp4": "m4a", "audio/wav": "wav", "audio/mpeg": "mp3", "audio/aac": "aac" };
  const extension = extensions[mime.split(";")[0]];
  if (!extension) {
    setPhase("idle");
    showError(new Error(`Unsupported browser recording format: ${mime || "unknown"}. Use Chrome/Edge or upload a WAV/M4A recording.`));
    return;
  }
  await transcribeAudio(new Blob(session.chunks, { type: mime }), `question.${extension}`);
}

async function recordQuestion() {
  if (state.phase !== "idle" || !state.image) return;
  clearError();
  clearQuestion();
  setPhase("mic-permission");
  status("Waiting for microphone permission…");
  let stream;
  try {
    requireMedia();
    if (!window.MediaRecorder) throw new Error("This browser cannot record audio. Use Chrome/Edge or upload an existing recording.");
    stream = await navigator.mediaDevices.getUserMedia({ audio: true, video: false });
    if (state.closing) { stopTracks(stream); return; }
    const mime = ["audio/webm;codecs=opus", "audio/ogg;codecs=opus", "audio/mp4"]
      .find((type) => MediaRecorder.isTypeSupported(type));
    const recorder = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined);
    const session = { recorder, stream, chunks: [], bytes: 0, error: null };
    state.recording = session;
    recorder.ondataavailable = (event) => {
      if (event.data.size) { session.chunks.push(event.data); session.bytes += event.data.size; }
      if (session.bytes > MAX_BYTES) {
        session.error = new Error("Recording exceeded 10 MiB. Record a shorter question.");
        stopRecording();
      }
    };
    recorder.onerror = () => { session.error = new Error("The browser could not finish recording. Check the microphone and retry."); stopRecording(); };
    recorder.onstop = () => void finishRecording(session);
    recorder.start(250);
    const started = performance.now();
    ui["record-clock"].textContent = "00:00 / 00:55";
    session.ticker = setInterval(() => {
      const seconds = Math.min(RECORD_SECONDS, Math.floor((performance.now() - started) / 1000));
      ui["record-clock"].textContent = `00:${String(seconds).padStart(2, "0")} / 00:55`;
    }, 250);
    session.timeout = setTimeout(stopRecording, RECORD_SECONDS * 1000);
    stream.getAudioTracks()[0].onended = () => {
      if (state.recording === session && state.phase === "recording") {
        session.error = new Error("Microphone disconnected during recording. Retry or upload audio.");
        stopRecording();
      }
    };
    setPhase("recording");
    status("Recording. Ask your question, then click Stop recording. Stops automatically after 55 seconds.");
    ui["record-stop"].focus();
  } catch (error) {
    if (state.recording) clearRecordingTimers(state.recording);
    state.recording = null;
    stopTracks(stream);
    setPhase("idle");
    showError(mediaError(error, "Microphone"));
    status("Microphone unavailable. You can upload audio or type a question.");
  }
}

function playbackLanguage() {
  if (ui["voice-language"].value !== "auto") return ui["voice-language"].value;
  if (/[\u0600-\u06ff]/.test(ui.question.value)) return "ar-LB";
  return { fr: "fr-FR", ar: "ar-LB", en: "en-US" }[state.detectedLanguage] || "en-US";
}
function populateVoices() {
  const selected = ui.voice.value;
  const voices = synthesis?.getVoices().filter((voice) => voice.localService) || [];
  ui.voice.replaceChildren(new Option("Automatic installed voice", ""));
  voices.forEach((voice) => ui.voice.add(new Option(`${voice.name} (${voice.lang})`, voice.voiceURI)));
  if (voices.some((voice) => voice.voiceURI === selected)) ui.voice.value = selected;
  ui["voice-status"].textContent = !synthesis ? "Browser text-to-speech is unavailable. The answer will still be displayed."
    : voices.length ? `${voices.length} local browser voices available. Playback language does not change Whisper's automatic detection.`
      : "No local voices reported yet. Try Speak answer after voices load. No voice packs will be downloaded.";
}
function speakAnswer() {
  if (!state.answer) return;
  stopSpeech();
  if (!synthesis) { ui["voice-status"].textContent = "This browser does not provide text-to-speech."; return; }
  const language = playbackLanguage();
  const voices = synthesis.getVoices().filter((voice) => voice.localService);
  const voice = voices.find((entry) => entry.voiceURI === ui.voice.value)
    || voices.find((entry) => entry.lang.toLowerCase() === language.toLowerCase())
    || voices.find((entry) => entry.lang.split("-")[0] === language.split("-")[0]);
  if (!voice) {
    ui["voice-status"].textContent = `No installed local voice for ${language} is available. The answer is visible; you may select another installed voice for playback.`;
    return;
  }
  const utterance = new SpeechSynthesisUtterance(state.answer);
  utterance.voice = voice;
  utterance.lang = voice.lang;
  state.utterance = utterance;
  utterance.onend = () => {
    if (state.utterance !== utterance) return;
    state.utterance = null;
    ui["voice-status"].textContent = "Playback finished.";
    updateControls();
  };
  utterance.onerror = (event) => {
    if (state.utterance !== utterance) return;
    state.utterance = null;
    ui["voice-status"].textContent = `Playback failed (${event.error}). Click Speak answer to retry; the browser may require a direct click.`;
    updateControls();
  };
  try {
    ui["voice-status"].textContent = `Speaking with ${voice.name} (${voice.lang}).`;
    synthesis.speak(utterance);
  } catch (error) {
    state.utterance = null;
    ui["voice-status"].textContent = `Playback unavailable: ${error.message}. Click Speak answer to retry.`;
  }
  updateControls();
}

ui["image-file"].addEventListener("change", (event) => {
  const file = event.target.files[0]; event.target.value = "";
  if (file) void selectImage(file);
});
ui["audio-file"].addEventListener("change", (event) => {
  const file = event.target.files[0]; event.target.value = "";
  if (file) void transcribeAudio(file, file.name);
});
ui["camera-start"].addEventListener("click", () => void openCamera());
ui["camera-preview"].addEventListener("loadeddata", updateControls);
ui["camera-capture"].addEventListener("click", () => void capturePhoto());
ui["camera-close"].addEventListener("click", () => { closeCamera(); status("Camera closed. Your selected image is preserved."); });
ui.record.addEventListener("click", () => void recordQuestion());
ui["record-stop"].addEventListener("click", stopRecording);
ui.ask.addEventListener("click", () => void askQuestion());
ui.question.addEventListener("input", () => { clearAnswer(); status("Question edited. Click Ask with this question when ready."); });
ui.speak.addEventListener("click", speakAnswer);
ui["speech-stop"].addEventListener("click", () => { stopSpeech(); ui["voice-status"].textContent = "Playback stopped."; });
synthesis?.addEventListener("voiceschanged", populateVoices);
window.addEventListener("pagehide", () => {
  state.closing = true;
  const session = state.recording;
  state.recording = null;
  if (session) {
    clearRecordingTimers(session);
    if (session.recorder.state !== "inactive") session.recorder.stop();
    stopTracks(session.stream);
  }
  closeCamera();
  stopSpeech();
  if (state.imageURL) URL.revokeObjectURL(state.imageURL);
});
populateVoices();
updateControls();
