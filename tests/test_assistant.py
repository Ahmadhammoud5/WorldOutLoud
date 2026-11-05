"""Unified endpoint contracts; real image validation and Ollama SDK, mocked models."""

import base64
import json
import unittest
import wave
from io import BytesIO
from threading import current_thread
from unittest.mock import AsyncMock, Mock, patch

import httpx
from fastapi.testclient import TestClient
from ollama import AsyncClient
from PIL import Image

from backend.ai.ollama_client import SYSTEM_PROMPT
from backend.assistant.frames import FrameRequest, VisualFrame
from backend.images import MAX_IMAGE_BYTES
from backend.main import app, get_frame_provider
from backend.schemas import TranscriptionResponse
from backend.speech.transcriber import MAX_AUDIO_BYTES, SpeechTranscriber, TranscriptionError


def image_bytes(color="red", format="PNG"):
    output = BytesIO()
    Image.new("RGB", (8, 8), color).save(output, format=format)
    return output.getvalue()


def silence():
    output = BytesIO()
    with wave.open(output, "wb") as recording:
        recording.setnchannels(1)
        recording.setsampwidth(2)
        recording.setframerate(16000)
        recording.writeframes(b"\0\0" * 4000)
    return output.getvalue()


class AssistantTests(unittest.TestCase):
    def setUp(self):
        self.transcriber = Mock(spec=SpeechTranscriber)
        self.transcriber.model_name = SpeechTranscriber.model_name
        self.transcriber.transcribe.return_value = TranscriptionResponse(
            text=" What is in front of me? ", language="en", transcription_seconds=0.25
        )
        self.stt_factory = self.enterContext(
            patch("backend.main.SpeechTranscriber", return_value=self.transcriber)
        )
        self.requests = []
        self.upstream_error = None
        self.upstream_response = httpx.Response(
            200, json={"message": {"role": "assistant", "content": " A red square. "}}
        )

        async def respond(request):
            self.requests.append(request)
            if self.upstream_error:
                raise self.upstream_error
            return self.upstream_response

        sdk = AsyncClient(host="http://ollama.test", transport=httpx.MockTransport(respond))
        self.enterContext(patch("backend.main.AsyncClient", return_value=sdk))
        self.client = self.enterContext(TestClient(app))
        self.addCleanup(app.dependency_overrides.clear)
        self.image = image_bytes()
        self.audio = b"mock audio handled by the mocked existing STT service"

    def ask(self, audio=None, image=None, content_type="image/png", audio_type="audio/mp4"):
        return self.client.post("/assistant/ask", files={
            "audio": ("question.m4a", self.audio if audio is None else audio, audio_type),
            "image": ("scene.png", self.image if image is None else image, content_type),
        })

    def provider(self, result=None):
        provider = Mock()
        provider.retrieve = AsyncMock(return_value=result)
        app.dependency_overrides[get_frame_provider] = lambda: provider
        return provider

    def test_complete_response_and_separate_timings(self):
        with patch("backend.assistant.orchestrator.perf_counter", side_effect=[10, 12, 15]):
            response = self.ask()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {
            "question": "What is in front of me?", "language": "en", "answer": "A red square.",
            "speech_model": "faster-whisper-base", "vision_model": "qwen3-vl:4b-instruct",
            "transcription_seconds": 0.25, "answering_seconds": 3.0, "total_seconds": 5.0,
        })
        self.transcriber.transcribe.assert_called_once_with(self.audio)
        payload = json.loads(self.requests[0].content)
        self.assertEqual(payload["messages"][1]["content"], "What is in front of me?")
        self.assertEqual(base64.b64decode(payload["messages"][1]["images"][0]), self.image)
        self.assertEqual(payload["model"], "qwen3-vl:4b-instruct")
        self.assertFalse(payload["stream"])

    def test_reuses_existing_safety_and_language_prompt(self):
        self.assertEqual(self.ask().status_code, 200)
        prompt = json.loads(self.requests[0].content)["messages"][0]["content"]
        self.assertEqual(prompt, SYSTEM_PROMPT)
        for instruction in ("visible evidence", "language of the question", "one to three sentences",
                            "not sure", "do not invent", "unseen surroundings", "outside",
                            "Never claim", "face recognition"):
            self.assertIn(instruction, prompt)

    def test_missing_uploads(self):
        for field, value in (("audio", self.audio), ("image", self.image)):
            with self.subTest(supplied_field=field):
                self.assertEqual(self.client.post("/assistant/ask", files={field: ("file", value)}).status_code, 422)
        self.transcriber.transcribe.assert_not_called()
        self.assertEqual(self.requests, [])

    def test_json_and_text_fields_cannot_replace_files(self):
        self.assertEqual(self.client.post("/assistant/ask", json={"audio": "x", "image": "y"}).status_code, 422)
        self.assertEqual(self.client.post("/assistant/ask", data={"audio": "x", "image": "y"}).status_code, 422)
        self.transcriber.transcribe.assert_not_called()

    def test_invalid_image_rejected_before_stt(self):
        for contents in (b"", b"fake image", self.image[:24], image_bytes(format="GIF")):
            with self.subTest(size=len(contents)):
                self.assertEqual(self.ask(image=contents).status_code, 400)
        self.transcriber.transcribe.assert_not_called()
        self.assertEqual(self.requests, [])

    def test_unsupported_image_mime_type(self):
        self.assertEqual(self.ask(content_type="text/plain").status_code, 415)
        self.transcriber.transcribe.assert_not_called()

    def test_image_byte_and_pixel_limits(self):
        self.assertEqual(self.ask(image=b"x" * (MAX_IMAGE_BYTES + 1)).status_code, 413)
        with patch("backend.images.MAX_IMAGE_PIXELS", 4):
            self.assertEqual(self.ask().status_code, 413)
        self.transcriber.transcribe.assert_not_called()

    def test_invalid_audio_uses_existing_decoder(self):
        self.transcriber.transcribe.side_effect = SpeechTranscriber().transcribe
        for audio in (b"", b"not audio"):
            with self.subTest(size=len(audio)):
                self.assertEqual(self.ask(audio=audio).status_code, 400)
        self.assertEqual(self.requests, [])

    def test_audio_byte_and_duration_limits(self):
        self.transcriber.transcribe.side_effect = SpeechTranscriber().transcribe
        self.assertEqual(self.ask(audio=b"x" * (MAX_AUDIO_BYTES + 1)).status_code, 413)
        with patch("backend.speech.transcriber.MAX_AUDIO_SECONDS", 0.1):
            self.assertEqual(self.ask(audio=silence()).status_code, 413)
        self.assertEqual(self.requests, [])

    def test_digital_silence_does_not_call_qwen(self):
        self.transcriber.transcribe.side_effect = SpeechTranscriber().transcribe
        response = self.ask(audio=silence())
        self.assertEqual(response.status_code, 422)
        self.assertIn("No speech", response.json()["detail"])
        self.assertEqual(self.requests, [])

    def test_empty_or_blank_transcript_stops_before_retrieval(self):
        provider = self.provider()
        for text in ("", " \n\t "):
            self.transcriber.transcribe.return_value = TranscriptionResponse(
                text=text, language=None, transcription_seconds=0.1
            )
            self.assertEqual(self.ask().status_code, 422)
        provider.retrieve.assert_not_called()
        self.assertEqual(self.requests, [])

    def test_overlong_transcript_stops_before_retrieval(self):
        provider = self.provider()
        self.transcriber.transcribe.return_value.text = "x" * 2001
        self.assertEqual(self.ask().status_code, 422)
        provider.retrieve.assert_not_called()
        self.assertEqual(self.requests, [])

    def test_stt_errors_preserve_existing_status_codes(self):
        for status in (400, 413, 500, 503):
            with self.subTest(status=status):
                self.transcriber.transcribe.side_effect = TranscriptionError(status, "Existing speech error")
                response = self.ask()
                self.assertEqual(response.status_code, status)
                self.assertEqual(response.json(), {"detail": "Existing speech error"})
        self.assertEqual(self.requests, [])

    def test_audio_mime_is_not_trusted_for_decoding(self):
        self.assertEqual(self.ask(audio_type="application/octet-stream").status_code, 200)
        self.transcriber.transcribe.assert_called_once_with(self.audio)

    def test_question_language_is_preserved(self):
        for text, language in (("Qu'est-ce qu'il y a devant moi ?", "fr"), ("شو في قدامي؟", "ar")):
            with self.subTest(language=language):
                self.transcriber.transcribe.return_value = TranscriptionResponse(
                    text=text, language=language, transcription_seconds=0.1
                )
                response = self.ask()
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()["question"], text)
                self.assertEqual(response.json()["language"], language)
                self.assertEqual(json.loads(self.requests[-1].content)["messages"][1]["content"], text)

    def test_unknown_language_is_nullable(self):
        self.transcriber.transcribe.return_value.language = None
        self.assertIsNone(self.ask().json()["language"])

    def test_cpu_stt_runs_in_worker_thread(self):
        threads = []
        transcript = self.transcriber.transcribe.return_value

        def record_thread(audio):
            threads.append(current_thread().name)
            return transcript

        self.transcriber.transcribe.side_effect = record_thread
        self.assertEqual(self.ask().status_code, 200)
        self.assertIn("worker", threads[0].lower())

    def test_standalone_and_unified_routes_share_transcriber(self):
        self.assertEqual(self.ask().status_code, 200)
        self.assertEqual(self.client.post("/transcribe", files={"audio": ("a.m4a", self.audio)}).status_code, 200)
        self.stt_factory.assert_called_once()
        self.assertEqual(self.transcriber.transcribe.call_count, 2)

    def test_frame_provider_receives_question_language_and_supplied_frame(self):
        chosen = VisualFrame(image_bytes("green"), "image/png")
        provider = self.provider(chosen)
        self.assertEqual(self.ask().status_code, 200)
        provider.retrieve.assert_awaited_once_with(FrameRequest(
            "What is in front of me?", "en", VisualFrame(self.image, "image/png")
        ))
        self.assertEqual(base64.b64decode(json.loads(self.requests[0].content)["messages"][1]["images"][0]), chosen.image)

    def test_no_retrieved_frame_does_not_fabricate_evidence(self):
        self.provider(None)
        response = self.ask()
        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.requests, [])

    def test_retrieval_error_is_sanitized(self):
        self.provider().retrieve.side_effect = RuntimeError("private database credentials")
        with self.assertLogs("backend.assistant.orchestrator", level="ERROR"):
            response = self.ask()
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("credentials", response.text)
        self.assertEqual(self.requests, [])

    def test_retrieved_frame_is_validated_before_qwen(self):
        for frame, status in ((VisualFrame(b"bad image", "image/png"), 400),
                              (VisualFrame(self.image, "image/gif"), 415)):
            with self.subTest(status=status):
                self.provider(frame)
                self.assertEqual(self.ask().status_code, status)
        self.assertEqual(self.requests, [])

    def test_qwen_transport_failures(self):
        for error, status in ((httpx.ConnectError("private host"), 503), (httpx.ReadTimeout("private host"), 504)):
            with self.subTest(status=status):
                self.upstream_error = error
                response = self.ask()
                self.assertEqual(response.status_code, status)
                self.assertNotIn("private host", response.text)

    def test_qwen_server_failures(self):
        for upstream_status, status in ((404, 503), (500, 502)):
            with self.subTest(status=status):
                self.upstream_response = httpx.Response(upstream_status, json={"error": "private server details"})
                response = self.ask()
                self.assertEqual(response.status_code, status)
                self.assertNotIn("private server details", response.text)

    def test_qwen_empty_malformed_and_non_json_responses(self):
        for upstream in (httpx.Response(200, json={}), httpx.Response(200, text="not JSON"),
                         httpx.Response(200, json={"message": {"role": "assistant", "content": " "}})):
            self.upstream_response = upstream
            self.assertEqual(self.ask().status_code, 502)

    def test_existing_page_health_and_docs_remain_available(self):
        for url in ("/health", "/test", "/test-assets/app.js", "/test-assets/styles.css", "/docs"):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(self.requests, [])
        self.transcriber.transcribe.assert_not_called()

    def test_openapi_documents_uploads_and_response_contract(self):
        schema = self.client.get("/openapi.json").json()
        operation = schema["paths"]["/assistant/ask"]["post"]
        body = operation["requestBody"]["content"]["multipart/form-data"]["schema"]
        request_schema = schema["components"]["schemas"][body["$ref"].split("/")[-1]]
        self.assertEqual(set(request_schema["required"]), {"audio", "image"})
        for name in ("audio", "image"):
            self.assertEqual(request_schema["properties"][name]["type"], "string")
            self.assertEqual(request_schema["properties"][name]["contentMediaType"], "application/octet-stream")
        response = schema["components"]["schemas"]["AssistantResponse"]
        self.assertEqual(set(response["required"]), {
            "question", "language", "answer", "speech_model", "vision_model",
            "transcription_seconds", "answering_seconds", "total_seconds",
        })


if __name__ == "__main__":
    unittest.main()
