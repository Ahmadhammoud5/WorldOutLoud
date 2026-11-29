"""Multilingual text embeddings for visual-memory events (multilingual-E5-small, local ONNX).

Official ``intfloat/multilingual-e5-small`` (MIT) int8 ONNX export, CPU only,
loaded lazily on first use and never downloaded at runtime. Only short text is
embedded: OCR text of saved signs ("passage: ...") and questions ("query: ...").
No images, faces or audio. Used as ONE signal in the hybrid ranking of
memory.py; exact OCR/room-number matching and time constraints remain hard
filters (measured: docs/evaluation/VISUAL_MEMORY.md).
"""
from pathlib import Path
from threading import Lock

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
MODEL_DIRECTORY = ROOT / "models" / "embeddings" / "multilingual-e5-small"
MODEL_FILE = "model_qint8_avx512_vnni.onnx"
MAX_TOKENS = 128
NAME = "multilingual-e5-small-int8"


class TextEmbedder:
    def __init__(self, directory=MODEL_DIRECTORY):
        self.directory = Path(directory)
        self.session = self.tokenizer = None
        self.lock = Lock()

    def available(self):
        return (self.directory / MODEL_FILE).is_file() and (self.directory / "tokenizer.json").is_file()

    def _load(self):
        if self.session is None:
            import onnxruntime
            from tokenizers import Tokenizer
            options = onnxruntime.SessionOptions()
            options.intra_op_num_threads = 2  # leave cores for the obstacle loop
            options.inter_op_num_threads = 1
            self.session = onnxruntime.InferenceSession(str(self.directory / MODEL_FILE), options,
                                                        providers=["CPUExecutionProvider"])
            self.tokenizer = Tokenizer.from_file(str(self.directory / "tokenizer.json"))
            self.tokenizer.enable_truncation(MAX_TOKENS)
            self.tokenizer.enable_padding()
            self.inputs = {item.name for item in self.session.get_inputs()}

    def embed(self, texts, kind="passage"):
        """L2-normalised float32 vectors (n x 384). ``kind``: 'query' or 'passage' (E5 prefixes)."""
        with self.lock:
            self._load()
            encoded = self.tokenizer.encode_batch([f"{kind}: {text}" for text in texts])
            ids = np.array([e.ids for e in encoded], dtype=np.int64)
            mask = np.array([e.attention_mask for e in encoded], dtype=np.int64)
            feed = {"input_ids": ids, "attention_mask": mask}
            if "token_type_ids" in self.inputs:
                feed["token_type_ids"] = np.zeros_like(ids)
            hidden = self.session.run(None, feed)[0]
        summed = (hidden * mask[:, :, None]).sum(axis=1)
        vectors = summed / np.maximum(mask.sum(axis=1, keepdims=True), 1)
        return (vectors / np.maximum(np.linalg.norm(vectors, axis=1, keepdims=True), 1e-9)).astype(np.float32)


_shared = None


def shared():
    """Process-wide embedder (one ONNX session), or None when the model is not provisioned."""
    global _shared
    if _shared is None:
        candidate = TextEmbedder()
        if not candidate.available():
            return None
        _shared = candidate
    return _shared
