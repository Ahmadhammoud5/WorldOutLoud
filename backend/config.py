"""Local Ollama settings, read when the application starts."""

import os
from dataclasses import dataclass
from math import isfinite


@dataclass(frozen=True)
class Settings:
    ollama_host: str
    ollama_timeout_seconds: float
    model: str = "qwen3-vl:4b-instruct"
    frame_retrieval_timeout_seconds: float = 10.0

    @classmethod
    def from_env(cls) -> "Settings":
        timeout = float(os.getenv("OLLAMA_TIMEOUT_SECONDS", "180"))
        if not isfinite(timeout) or timeout <= 0:
            raise ValueError("OLLAMA_TIMEOUT_SECONDS must be a positive finite number.")
        retrieval_timeout = float(os.getenv("FRAME_RETRIEVAL_TIMEOUT_SECONDS", "10"))
        if not isfinite(retrieval_timeout) or retrieval_timeout <= 0:
            raise ValueError("FRAME_RETRIEVAL_TIMEOUT_SECONDS must be a positive finite number.")
        return cls(
            ollama_host=os.getenv("OLLAMA_HOST", "http://127.0.0.1:11434"),
            ollama_timeout_seconds=timeout,
            frame_retrieval_timeout_seconds=retrieval_timeout,
        )
