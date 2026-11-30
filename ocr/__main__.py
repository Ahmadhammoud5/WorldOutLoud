"""Run `python -m ocr --help` from the repository root."""

import argparse
import json
import sys

from . import OCRError, OCRExtractor


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Read one local image with provisioned OCR models.")
    parser.add_argument("image", help="Local JPEG, PNG, or WebP path")
    parser.add_argument("--language", default="en", help="Explicit language: en (default), fr, or ar")
    parser.add_argument("--detection-model-dir", help="Override local detector directory")
    parser.add_argument("--recognition-model-dir", help="Override directory; model must match language")
    parser.add_argument("--arabic-profile", choices=("default", "compact", "binarized"), default="default",
                        help="Explicit Arabic tuning; experimental profiles can regress some text")
    args = parser.parse_args(argv)
    try:
        options = dict(
            language=args.language,
            detection_model_dir=args.detection_model_dir,
            recognition_model_dir=args.recognition_model_dir,
        )
        if args.arabic_profile != "default":
            options["arabic_profile"] = args.arabic_profile
        extractor = OCRExtractor(**options)
        # Keep vendor progress messages out of the JSON output stream.
        from contextlib import redirect_stdout
        with redirect_stdout(sys.stderr):
            lines = extractor.extract_text(args.image)
        print(json.dumps({
            "language": extractor.language,
            "text": "\n".join(line.text for line in lines),
            "lines": [line.to_dict() for line in lines],
        }, ensure_ascii=False, allow_nan=False))
        return 0
    except (OCRError, ValueError) as error:
        print(str(error), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
