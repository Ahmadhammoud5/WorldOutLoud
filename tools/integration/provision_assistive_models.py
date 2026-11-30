"""Explicit one-time provisioning of the privacy/awareness/memory models (never at startup).

Pinned official sources and the SHA-256 values measured when they were provisioned
on 2026-11-15. Existing files are verified, never replaced. Weights stay under the
ignored models/ folder; the record goes to ignored data/runtime/.

* OpenCV YuNet 2023mar face detector (opencv_zoo, MIT)            - face privacy (required)
* YOLO26n-pose (ultralytics/assets v8.4.0, AGPL-3.0 like YOLO26n)  - face privacy + person check (required)
* YOLOE-26n-seg prompt-free (ultralytics/assets v8.4.0)            - door association in memory (optional)
* multilingual-E5-small int8 ONNX (intfloat, MIT, pinned revision) - memory search (optional)
* CLIP ViT-B/32 image tower int8 ONNX (Xenova export of openai/clip-vit-base-patch32, MIT) + the multilingual
  text student clip-ViT-B-32-multilingual-v1 (sentence-transformers, Apache-2.0; quint8 AVX2 ONNX, tokenizer,
  768->512 dense layer) - visual memory search by appearance (optional; docs/evaluation/VISUAL_EMBEDDINGS.md)
RF-DETR Nano was benchmarked and rejected (docs/evaluation/OBSTACLE_AWARENESS.md); it is not provisioned here.
"""
import json
from pathlib import Path

from tools.integration.provision_models import fetch

ROOT = Path(__file__).resolve().parents[2]
E5 = "https://huggingface.co/intfloat/multilingual-e5-small/resolve/614241f622f53c4eeff9890bdc4f31cfecc418b3/onnx/"
CLIP = "https://huggingface.co/Xenova/clip-vit-base-patch32/resolve/6b7c523703ae26e39be4b03774966f8571c7f523/"
CLIP_ML = "https://huggingface.co/sentence-transformers/clip-ViT-B-32-multilingual-v1/resolve/58edf8cada9e398793dca955574a48cbb7f18be2/"
MODELS = [
    ("https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx",
     "models/privacy/face_detection_yunet_2023mar.onnx", "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4"),
    ("https://github.com/ultralytics/assets/releases/download/v8.4.0/yolo26n-pose.pt",
     "models/detection/yolo26n-pose.pt", "eb3bb8268828aeaf515cec23a4bfafd793944a86fe9af94ba7823609c14522a9"),
    ("https://github.com/ultralytics/assets/releases/download/v8.4.0/yoloe-26n-seg-pf.pt",
     "models/detection/yoloe-26n-seg-pf.pt", "ae805a9ac11c85214588b32da8248d68a516e1d071465e1e86a03cbfadb66ba7"),
    (E5 + "model_qint8_avx512_vnni.onnx", "models/embeddings/multilingual-e5-small/model_qint8_avx512_vnni.onnx",
     "dd476dd0c2514e9b9be83aeb3853fac0763e0bdf4a71645407587d77c48a2d88"),
    (E5 + "tokenizer.json", "models/embeddings/multilingual-e5-small/tokenizer.json",
     "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39"),
    (CLIP + "onnx/vision_model_quantized.onnx",
     "models/embeddings/clip-vit-b32/vision_model_quantized.onnx",
     "583fd1110a514667812fee7d684952aaf82a99b959760c8d7dca7e0ab9839299"),
    (CLIP_ML + "onnx/model_quint8_avx2.onnx",
     "models/embeddings/clip-b32-multilingual/model_quint8_avx2.onnx",
     "fbc8fbeaa5237d96bd1bf430057c70d34de8334a463e933a5faa305f6caeed9c"),
    (CLIP_ML + "tokenizer.json",
     "models/embeddings/clip-b32-multilingual/tokenizer.json",
     "5b4e1a8171c81dfd666ae40265b9530c6e0b3d53923fe8ac493dcc84229adf81"),
    (CLIP_ML + "2_Dense/model.safetensors",
     "models/embeddings/clip-b32-multilingual/dense_model.safetensors",
     "d12568dc7300970a4d3dbb49068ad16cd89b99840b74b026f8e48071e9414f74"),
    (CLIP_ML + "2_Dense/config.json",
     "models/embeddings/clip-b32-multilingual/dense_config.json",
     "48f4dfaf605a6c2869cd200970e54911c6c15053781d2bdcf3e81e89e77662ed"),
    (CLIP_ML + "1_Pooling/config.json",
     "models/embeddings/clip-b32-multilingual/pooling_config.json",
     "a37f83ada23e7887be6b88f4998927dbeac0038af301553c7cd5461413bf1a56"),
]


BLAZEFACE = ("https://storage.googleapis.com/mediapipe-models/face_detector/blaze_face_short_range/float16/1/blaze_face_short_range.tflite",
             "web/dashboard/public/models/mediapipe/blaze_face_short_range.tflite",
             "b4578f35940bf5a1a655214a1cce5cab13eba73c1297cd78e1a04c2380b0152f")


def browser_assets():
    """On-device preview masking: MediaPipe BlazeFace (Apache-2.0) + the WebAssembly runtime from the
    pinned npm package @mediapipe/tasks-vision 1.1.1 (run npm install first). Served locally only."""
    import shutil
    source = ROOT / "web/dashboard/node_modules/@mediapipe/tasks-vision/wasm"
    target = ROOT / "web/dashboard/public/models/mediapipe"
    target.mkdir(parents=True, exist_ok=True)
    if source.is_dir():
        for item in source.iterdir():
            shutil.copy2(item, target / item.name)
    return fetch(BLAZEFACE[0], ROOT / BLAZEFACE[1], BLAZEFACE[2])


def main():
    records = []
    records.append({"source": BLAZEFACE[0], "path": BLAZEFACE[1], "sha256": browser_assets()})
    for source, target, expected in MODELS:
        digest = fetch(source, ROOT / target, expected)
        records.append({"source": source, "path": target, "sha256": digest})
        print("ready", target)
    destination = ROOT / "data/runtime/assistive-model-sources.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(records, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
