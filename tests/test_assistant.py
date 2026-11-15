"""Unified endpoint contracts; real image validation and Ollama SDK, mocked models."""

import base64
import json
import unittest
import wave
from dataclasses import replace
from io import BytesIO
from threading import current_thread
from types import SimpleNamespace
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
from frame_providers import MockFrameProvider, WaitingFrameProvider
from test_transcription import make_audio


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
        with patch("backend.assistant.orchestrator.perf_counter", side_effect=[10, 11, 11.5, 12, 15]):
            response = self.ask()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {
            "question": "What is in front of me?", "language": "en", "answer": "A red square.",
            "speech_model": "faster-whisper-base", "vision_model": "qwen3-vl:4b-instruct",
            "transcription_seconds": 0.25, "retrieval_seconds": 0.5,
            "answering_seconds": 3.0, "total_seconds": 5.0,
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
        # Brevity changed on request (2026-11-14): one short sentence unless a description is asked.
        for instruction in ("visible evidence", "language of the question", "one short sentence",
                            "not sure", "do not invent", "unseen surroundings", "outside",
                            "Never claim a situation or action is safe", "Never say a path is clear",
                            "confirm the path is clear", "distance is unknown", "face recognition"):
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
        with self.assertLogs("backend.assistant.orchestrator", level="ERROR") as logs:
            response = self.ask()
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("credentials", response.text)
        self.assertNotIn("credentials", "\n".join(logs.output))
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
        self.assertEqual(response["properties"]["retrieval_seconds"]["minimum"], 0)

    def test_orchestration_with_real_audio_decode_and_mocked_inference(self):
        model = Mock()
        model.transcribe.return_value = (
            iter([SimpleNamespace(text=" Where is the door? ")]),
            SimpleNamespace(language="en"),
        )
        self.transcriber.transcribe.side_effect = SpeechTranscriber().transcribe
        stored = VisualFrame(image_bytes("blue"), "image/png")
        provider = MockFrameProvider(stored)
        app.dependency_overrides[get_frame_provider] = lambda: provider
        with patch.object(SpeechTranscriber, "_get_model", return_value=model):
            response = self.ask(audio=make_audio(sample_rate=48000, channels=2))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["question"], "Where is the door?")
        self.assertEqual(model.transcribe.call_args.args[0].size, 4000)
        self.assertEqual(provider.requests[0].question, "Where is the door?")
        self.assertEqual(base64.b64decode(json.loads(self.requests[0].content)["messages"][1]["images"][0]), stored.image)

    def test_stored_frame_keeps_retrospective_question_and_language(self):
        stored = VisualFrame(image_bytes("blue", format="JPEG"), "image/jpeg")
        provider = MockFrameProvider(stored)
        app.dependency_overrides[get_frame_provider] = lambda: provider
        question = "Qu'est-ce qui était écrit sur la porte ?"
        self.transcriber.transcribe.return_value = TranscriptionResponse(
            text=question, language="fr", transcription_seconds=0.1
        )
        self.upstream_response = httpx.Response(
            200, json={"message": {"role": "assistant", "content": "Je ne suis pas sûr."}}
        )
        response = self.ask()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["answer"], "Je ne suis pas sûr.")
        self.assertEqual(response.json()["language"], "fr")
        self.assertEqual(provider.requests, [FrameRequest(question, "fr", VisualFrame(self.image, "image/png"))])
        payload = json.loads(self.requests[0].content)["messages"][1]
        self.assertEqual(payload["content"], question)
        self.assertEqual(base64.b64decode(payload["images"][0]), stored.image)

    def test_sequential_requests_do_not_reuse_previous_evidence_or_language(self):
        provider = MockFrameProvider(
            VisualFrame(image_bytes("blue"), "image/png"), None,
            RuntimeError("private retrieval details"), VisualFrame(image_bytes("green"), "image/png"),
        )
        app.dependency_overrides[get_frame_provider] = lambda: provider
        for index, (text, language, status) in enumerate((
            ("What did I just pass?", "en", 200), ("شو في قدامي؟", "ar", 404),
            ("Que vois-tu ?", "fr", 503), ("What is here now?", None, 200),
        )):
            with self.subTest(index=index):
                self.transcriber.transcribe.return_value = TranscriptionResponse(
                    text=text, language=language, transcription_seconds=0.1
                )
                supplied = image_bytes((index * 50, 0, 0))
                with patch("backend.assistant.orchestrator.logger.error"):
                    response = self.ask(image=supplied, audio=f"audio-{index}".encode())
                self.assertEqual(response.status_code, status)
                request = provider.requests[-1]
                self.assertEqual((request.question, request.language), (text, language))
                self.assertEqual(request.supplied_frame.image, supplied)
                if status == 200:
                    self.assertEqual(response.json()["question"], text)
                    self.assertEqual(response.json()["language"], language)
        self.assertEqual(self.transcriber.transcribe.call_count, 4)
        self.assertEqual(len(provider.requests), 4)
        self.assertEqual(len(self.requests), 2)
        sent = [base64.b64decode(json.loads(r.content)["messages"][1]["images"][0]) for r in self.requests]
        self.assertEqual(sent, [image_bytes("blue"), image_bytes("green")])

    def test_retrieval_timeout_cancels_provider_and_skips_vision(self):
        provider = WaitingFrameProvider()
        app.dependency_overrides[get_frame_provider] = lambda: provider
        settings = replace(self.client.app.state.settings, frame_retrieval_timeout_seconds=0.01)
        with patch.object(self.client.app.state, "settings", settings):
            with self.assertLogs("backend.assistant.orchestrator", level="ERROR"):
                response = self.ask()
        self.assertEqual(response.status_code, 504)
        self.assertEqual(response.json(), {
            "detail": "Visual evidence retrieval timed out. Retry or check the retrieval service."
        })
        self.assertTrue(provider.cancelled)
        self.assertEqual(self.requests, [])

    def test_malformed_provider_results_are_sanitized(self):
        for result in ("private frame URL", b"image bytes without MIME", {},
                       VisualFrame("private base64", "image/png"), VisualFrame(self.image, None)):
            with self.subTest(result_type=type(result).__name__):
                provider = MockFrameProvider(result)
                app.dependency_overrides[get_frame_provider] = lambda: provider
                with self.assertLogs("backend.assistant.orchestrator", level="ERROR") as logs:
                    response = self.ask()
                self.assertEqual(response.status_code, 502)
                self.assertIn("invalid frame", response.json()["detail"])
                self.assertNotIn("private", response.text + "\n".join(logs.output))
        self.assertEqual(self.requests, [])

    def test_unusable_stored_frames_never_fall_back_to_uploaded_evidence(self):
        for frame, status in ((VisualFrame(b"", "image/png"), 400),
                              (VisualFrame(b"x" * (MAX_IMAGE_BYTES + 1), "image/png"), 413),
                              (VisualFrame(image_bytes(format="GIF"), "image/png"), 400)):
            with self.subTest(status=status):
                provider = MockFrameProvider(frame)
                app.dependency_overrides[get_frame_provider] = lambda: provider
                self.assertEqual(self.ask().status_code, status)
        self.assertEqual(self.requests, [])

    def test_speech_failure_skips_retrieval_and_next_request_can_succeed(self):
        provider = MockFrameProvider(VisualFrame(self.image, "image/png"))
        app.dependency_overrides[get_frame_provider] = lambda: provider
        self.transcriber.transcribe.side_effect = TranscriptionError(500, "Transcription failed. Check server logs and retry.")
        self.assertEqual(self.ask().status_code, 500)
        self.assertEqual(provider.requests, [])
        self.transcriber.transcribe.side_effect = None
        self.assertEqual(self.ask().status_code, 200)
        self.assertEqual(len(provider.requests), 1)

    def test_ollama_failure_does_not_reuse_previous_answer(self):
        self.assertEqual(self.ask().status_code, 200)
        self.upstream_error = httpx.ConnectError("private host")
        response = self.ask()
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("answer", response.json())
        self.upstream_error = None
        self.assertEqual(self.ask().status_code, 200)
        self.assertEqual(len(self.requests), 3)

    def test_standalone_routes_bypass_retrieval_and_preserve_response_shapes(self):
        provider = MockFrameProvider()
        app.dependency_overrides[get_frame_provider] = lambda: provider
        response = self.client.post("/ask", data={"question": "What is here?"}, files={
            "image": ("scene.png", self.image, "image/png")
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"answer": "A red square.", "model": "qwen3-vl:4b-instruct"})
        self.transcriber.transcribe.return_value = TranscriptionResponse(
            text="", language=None, transcription_seconds=0.1
        )
        response = self.client.post("/transcribe", files={"audio": ("a.m4a", self.audio, "audio/mp4")})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"text": "", "language": None, "transcription_seconds": 0.1})
        self.assertEqual(provider.requests, [])

    def test_shared_service_errors_match_on_standalone_and_unified_routes(self):
        self.transcriber.transcribe.side_effect = TranscriptionError(503, "Local speech unavailable.")
        standalone = self.client.post("/transcribe", files={"audio": ("a.m4a", self.audio)})
        unified = self.ask()
        self.assertEqual((standalone.status_code, standalone.json()), (unified.status_code, unified.json()))
        self.transcriber.transcribe.side_effect = None
        self.upstream_error = httpx.ConnectError("private host")
        standalone = self.client.post("/ask", data={"question": "What is here?"}, files={
            "image": ("scene.png", self.image, "image/png")
        })
        unified = self.ask()
        self.assertEqual((standalone.status_code, standalone.json()), (unified.status_code, unified.json()))

    def test_all_post_routes_document_multipart_and_legacy_success_fields(self):
        schema = self.client.get("/openapi.json").json()
        for path, required in (("/assistant/ask", {"audio", "image"}),
                               ("/ask", {"image", "question"}), ("/transcribe", {"audio"})):
            with self.subTest(path=path):
                operation = schema["paths"][path]["post"]
                ref = operation["requestBody"]["content"]["multipart/form-data"]["schema"]["$ref"]
                self.assertEqual(set(schema["components"]["schemas"][ref.split("/")[-1]]["required"]), required)
        self.assertEqual(set(schema["components"]["schemas"]["AnswerResponse"]["required"]), {"answer", "model"})
        self.assertEqual(set(schema["components"]["schemas"]["TranscriptionResponse"]["required"]),
                         {"text", "language", "transcription_seconds"})

    def test_mobile_style_multipart_bytes_and_utf8_text(self):
        boundary = "WorldOutLoud-test-boundary"

        def part(name, contents, mime, filename=None):
            disposition = f'Content-Disposition: form-data; name="{name}"'
            if filename:
                disposition += f'; filename="{filename}"'
            return (f"--{boundary}\r\n{disposition}\r\nContent-Type: {mime}\r\n\r\n".encode()
                    + contents + b"\r\n")

        headers = {"Content-Type": f"multipart/form-data; boundary={boundary}"}
        body = (part("audio", self.audio, "audio/mp4", "question.m4a")
                + part("image", self.image, "image/png", "scene.png")
                + f"--{boundary}--\r\n".encode())
        self.assertEqual(self.client.post("/assistant/ask", content=body, headers=headers).status_code, 200)
        self.transcriber.transcribe.assert_called_once_with(self.audio)
        question = "شو في قدامي؟"
        body = (part("question", question.encode("utf-8"), "text/plain; charset=utf-8")
                + part("image", self.image, "image/png", "scene.png")
                + f"--{boundary}--\r\n".encode())
        self.assertEqual(self.client.post("/ask", content=body, headers=headers).status_code, 200)
        self.assertEqual(json.loads(self.requests[-1].content)["messages"][1]["content"], question)
        body = part("audio", self.audio, "audio/mp4", "question.m4a") + f"--{boundary}--\r\n".encode()
        self.assertEqual(self.client.post("/transcribe", content=body, headers=headers).status_code, 200)


if __name__ == "__main__":
    unittest.main()
