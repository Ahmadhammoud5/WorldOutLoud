"""API and Ollama contract tests; no running model or extra test dependency needed."""

import base64
import json
import unittest
from io import BytesIO
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient
from ollama import AsyncClient
from PIL import Image

from backend.images import MAX_IMAGE_BYTES
from backend.config import Settings
from backend.main import app


def make_image(format: str = "PNG") -> bytes:
    output = BytesIO()
    Image.new("RGB", (8, 8), color="red").save(output, format=format)
    return output.getvalue()


class BackendTests(unittest.TestCase):
    def setUp(self) -> None:
        self.requests = []
        self.upstream_error = None
        self.upstream_response = httpx.Response(
            200, json={"message": {"role": "assistant", "content": " A red square. "}}
        )

        async def respond(request):
            self.requests.append(request)
            if self.upstream_error is not None:
                raise self.upstream_error
            return self.upstream_response

        sdk = AsyncClient(host="http://ollama.test", transport=httpx.MockTransport(respond))
        self.sdk_patch = patch("backend.main.AsyncClient", return_value=sdk)
        self.sdk_patch.start()
        self.addCleanup(self.sdk_patch.stop)
        self.client = self.enterContext(TestClient(app))
        self.image = make_image()

    def ask(self, image=None, question="What is visible?", content_type="image/png"):
        return self.client.post(
            "/ask",
            files={"image": ("image.png", self.image if image is None else image, content_type)},
            data={"question": question},
        )

    def test_health_does_not_contact_ollama(self):
        response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})
        self.assertEqual(self.requests, [])

    def test_answer_and_actual_ollama_request(self):
        response = self.ask(question="  What is visible?  ")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(), {"answer": "A red square.", "model": "qwen3-vl:4b-instruct"}
        )
        request = self.requests[0]
        self.assertEqual(request.url.path, "/api/chat")
        payload = json.loads(request.content)
        self.assertEqual(payload["model"], "qwen3-vl:4b-instruct")
        self.assertFalse(payload["stream"])
        self.assertEqual(payload["messages"][0]["role"], "system")
        user = payload["messages"][1]
        self.assertEqual(user["content"], "What is visible?")
        self.assertEqual(base64.b64decode(user["images"][0]), self.image)

    def test_supported_formats(self):
        for format, content_type in (("JPEG", "image/jpeg"), ("PNG", "image/png"), ("WEBP", "image/webp")):
            with self.subTest(format=format):
                self.assertEqual(self.ask(make_image(format), content_type=content_type).status_code, 200)

    def test_missing_image(self):
        response = self.client.post("/ask", data={"question": "Describe this."})
        self.assertEqual(response.status_code, 422)
        self.assertEqual(self.requests, [])

    def test_missing_question(self):
        response = self.client.post("/ask", files={"image": ("a.png", self.image, "image/png")})
        self.assertEqual(response.status_code, 422)
        self.assertEqual(self.requests, [])

    def test_invalid_questions(self):
        for question in ("", " \n\t ", "x" * 2001):
            with self.subTest(question_length=len(question)):
                self.assertEqual(self.ask(question=question).status_code, 422)
        self.assertEqual(self.requests, [])

    def test_non_english_question_is_preserved(self):
        question = "ماذا يوجد في الصورة؟"
        self.assertEqual(self.ask(question=question).status_code, 200)
        payload = json.loads(self.requests[0].content)
        self.assertEqual(payload["messages"][1]["content"], question)

    def test_json_instead_of_multipart(self):
        response = self.client.post("/ask", json={"question": "Describe this."})
        self.assertEqual(response.status_code, 422)
        self.assertEqual(self.requests, [])

    def test_empty_or_fake_or_damaged_image(self):
        for data in (b"", b"not an image", self.image[:24], make_image("JPEG")[:-30]):
            with self.subTest(size=len(data)):
                response = self.ask(image=data)
                self.assertEqual(response.status_code, 400)
        self.assertEqual(self.requests, [])

    def test_unsupported_content_type(self):
        self.assertEqual(self.ask(content_type="text/plain").status_code, 415)
        self.assertEqual(self.requests, [])

    def test_unsupported_image_contents_even_with_png_header(self):
        self.assertEqual(self.ask(image=make_image("GIF")).status_code, 400)
        self.assertEqual(self.requests, [])

    def test_file_size_limit(self):
        self.assertEqual(self.ask(image=b"x" * (MAX_IMAGE_BYTES + 1)).status_code, 413)
        self.assertEqual(self.requests, [])

    def test_pixel_limit(self):
        with patch("backend.images.MAX_IMAGE_PIXELS", 4):
            self.assertEqual(self.ask().status_code, 413)
        self.assertEqual(self.requests, [])

    def test_ollama_unreachable(self):
        self.upstream_error = httpx.ConnectError("Connection refused")
        response = self.ask()
        self.assertEqual(response.status_code, 503)
        self.assertIn("Start Ollama", response.json()["detail"])

    def test_ollama_timeout(self):
        self.upstream_error = httpx.ReadTimeout("Timed out")
        self.assertEqual(self.ask().status_code, 504)

    def test_ollama_connection_dropped(self):
        self.upstream_error = httpx.RemoteProtocolError("Connection dropped")
        self.assertEqual(self.ask().status_code, 503)

    def test_model_not_found_does_not_trigger_download(self):
        self.upstream_response = httpx.Response(404, json={"error": "model not found"})
        response = self.ask()
        self.assertEqual(response.status_code, 503)
        self.assertIn("ollama list", response.json()["detail"])
        self.assertEqual([r.url.path for r in self.requests], ["/api/chat"])

    def test_ollama_failure_does_not_expose_internal_details(self):
        self.upstream_response = httpx.Response(500, json={"error": "private server details"})
        response = self.ask()
        self.assertEqual(response.status_code, 502)
        self.assertNotIn("private server details", response.text)

    def test_empty_or_malformed_ollama_response(self):
        for body in (
            {},
            {"message": None},
            {"message": {"role": "assistant", "content": "  "}},
            {"message": {"role": "assistant", "content": None}},
            {"message": "not a message"},
        ):
            with self.subTest(body=body):
                self.upstream_response = httpx.Response(200, json=body)
                self.assertEqual(self.ask().status_code, 502)

    def test_non_json_ollama_response(self):
        self.upstream_response = httpx.Response(200, text="not JSON")
        self.assertEqual(self.ask().status_code, 502)

    def test_retrieval_timeout_settings(self):
        with patch.dict("os.environ", {}, clear=True):
            self.assertEqual(Settings.from_env().frame_retrieval_timeout_seconds, 10.0)
        with patch.dict("os.environ", {"FRAME_RETRIEVAL_TIMEOUT_SECONDS": "2.5"}):
            self.assertEqual(Settings.from_env().frame_retrieval_timeout_seconds, 2.5)
        for value in ("0", "-1", "nan", "inf", "not a number"):
            with self.subTest(value=value), patch.dict("os.environ", {"FRAME_RETRIEVAL_TIMEOUT_SECONDS": value}):
                with self.assertRaises(ValueError):
                    Settings.from_env()


if __name__ == "__main__":
    unittest.main()
