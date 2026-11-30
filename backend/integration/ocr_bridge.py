"""Persistent local OCR subprocess for Karim's separately pinned environment.

The parent calls the same OCRExtractor API. BGR bytes cross anonymous pipes only;
there is no HTTP service, temporary image, media log or model download.
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
import json
import os
from pathlib import Path
import subprocess

from ocr import OCRLine, OCRModelError, OCRInferenceError


class ProcessOCRExtractor:
    def __init__(self, python, language):
        self.python, self.language = python, language
        self.process = None
        self.executor = None

    def _exchange(self, header, payload=b""):
        wire = json.dumps(header).encode() + b"\n"
        process = self.process
        process.stdin.write(wire)
        if payload:
            process.stdin.write(payload)
        process.stdin.flush()
        reply = process.stdout.readline(8 * 1024 * 1024 + 1)
        if not reply.endswith(b"\n") or len(reply) > 8 * 1024 * 1024:
            raise ValueError("Invalid OCR IPC response")
        value = json.loads(reply)
        if value.get("status") != "ok":
            raise ValueError("OCR worker failed")
        return value

    def _call(self, header, payload=b""):
        try:
            return self.executor.submit(self._exchange, header, payload).result(timeout=90)
        except Exception:
            self.close()
            raise OCRInferenceError("Local OCR worker failed or timed out.") from None

    def initialize(self):
        if self.process is not None:
            return
        if not Path(self.python).is_file():
            raise OCRModelError("WOL_OCR_PYTHON must name an existing local interpreter.")
        env = os.environ.copy()
        env.update(HF_HUB_OFFLINE="1", HF_DATASETS_OFFLINE="1",
                   PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK="True", OMP_NUM_THREADS="1",
                   # Paddle 3.3 Windows x86 oneDNN+PIR cannot run PP-OCRv5 inference
                   # (initialize succeeds, predict raises NotImplementedError). Use
                   # PaddleX's plain CPU run mode; macOS ARM never used oneDNN.
                   PADDLE_PDX_ENABLE_MKLDNN_BYDEFAULT="False")
        # Do not inject the backend virtual environment into the isolated runtime.
        env.pop("PYTHONPATH", None)
        # The isolated model process needs neither database nor HTTP credentials.
        for name in list(env):
            if name.startswith("POSTGRES_") or name in {"WOL_API_KEY", "WOL_LOCAL_ORIGIN", "WOL_SESSION_TOKEN"}:
                env.pop(name)
        root = Path(__file__).resolve().parents[2]
        # Below-normal priority: background OCR still uses idle CPU, but speech recognition, Qwen's
        # CPU work and live obstacle/face analysis come first (measured: the OCR process used ~30%
        # of all CPU threads in a changing scene while total CPU sat at ~96% during questions).
        flags = (subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS) if os.name == "nt" else 0
        self.process = subprocess.Popen([self.python, "-u", "-m", "backend.integration.ocr_process", self.language],
             cwd=root, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
             creationflags=flags)
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="wol-ocr-pipe")
        self._call({"command":"initialize"})

    def extract_text(self, bgr):
        self.initialize()
        if bgr.dtype.name != "uint8" or bgr.ndim != 3 or bgr.shape[2] != 3 or bgr.size > 60_000_000:
            raise OCRInferenceError("Invalid prepared BGR image.")
        result = self._call({"command":"extract", "shape":list(bgr.shape)}, bgr.tobytes(order="C"))
        return [OCRLine(line["text"], line["confidence"], tuple(tuple(p) for p in line["coordinates"]))
                for line in result["lines"]]

    def close(self):
        process, self.process = self.process, None
        if process:
            if process.poll() is None:
                process.kill()
            process.wait(timeout=5)
            with suppress(OSError):
                process.stdin.close()
            with suppress(OSError):
                process.stdout.close()
        if self.executor:
            self.executor.shutdown(wait=False, cancel_futures=True)
            self.executor = None
