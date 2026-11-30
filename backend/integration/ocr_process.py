"""Private pipe protocol; launch only through ProcessOCRExtractor."""
import json
import os
import sys


def main():
    # Keep native/vendor stdout/stderr away from both IPC and application logs.
    protocol = os.fdopen(os.dup(sys.stdout.fileno()), "wb", buffering=0)
    with open(os.devnull, "wb") as null:
        os.dup2(null.fileno(), 1)
        os.dup2(null.fileno(), 2)
    import numpy as np
    from ocr import OCRExtractor
    extractor = OCRExtractor(language=sys.argv[1])
    while True:
        header = sys.stdin.buffer.readline(4097)
        if not header:
            return
        try:
            if len(header) > 4096:
                raise ValueError()
            request = json.loads(header)
            if request["command"] == "initialize":
                extractor.initialize()
                result = {"status":"ok"}
            elif request["command"] == "extract":
                shape = request["shape"]
                if (len(shape) != 3 or shape[2] != 3 or any(type(v) is not int or v <= 0 for v in shape)
                        or shape[0]*shape[1] > 20_000_000):
                    raise ValueError()
                size = shape[0]*shape[1]*3
                data = sys.stdin.buffer.read(size)
                if len(data) != size:
                    return
                image = np.frombuffer(data, dtype=np.uint8).reshape(shape)
                result = {"status":"ok", "lines":[line.to_dict() for line in extractor.extract_text(image)]}
            else:
                raise ValueError()
            response = json.dumps(result,ensure_ascii=False,allow_nan=False).encode()+b"\n"
            if len(response) > 8*1024*1024:
                raise ValueError()
            protocol.write(response)
        except Exception:
            protocol.write(b'{"status":"error"}\n')
            return


if __name__ == "__main__": main()
