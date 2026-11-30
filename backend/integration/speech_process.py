"""Private pipe protocol of the speech helper process; launch only through speech.SpeechProcess.

Runs everything that touches espeak-ng: Piper synthesis (French/Arabic voices) and the phonemes of Kokoro (English/
French natural voice). espeak-ng is native code and crashed the whole backend once (2026-11-29, espeakbridge.pyd); in
this process a crash only loses the sentence being spoken. Same design as ocr_process.py: one JSON header line per
request on stdin; one JSON line per reply on stdout, followed by the WAV bytes for ``piper``.
"""
import json
import os
import sys


def main():
    # Keep native stdout/stderr (espeak prints diagnostics) away from both the protocol and the application logs.
    protocol = os.fdopen(os.dup(sys.stdout.fileno()), "wb", buffering=0)
    with open(os.devnull, "wb") as null:
        os.dup2(null.fileno(), 1)
        os.dup2(null.fileno(), 2)
    from fastapi import HTTPException
    from backend.integration.speech import LocalSpeech
    speech = LocalSpeech(isolated=False)
    espeak = None
    while True:
        header = sys.stdin.buffer.readline(16384)
        if not header:
            return   # the backend closed the pipe (stopped or restarted the helper)
        payload = b""
        try:
            if len(header) > 16383:
                raise ValueError("header too long")
            request = json.loads(header)
            command, text, language = request["command"], request.get("text", ""), request.get("language", "")
            if command == "ping":
                reply = {"status": "ok"}
            elif command == "piper":
                payload, voice = speech.piper(text, language)
                reply = {"status": "ok", "voice": voice, "size": len(payload)}
            elif command == "phonemes":
                from backend.integration import kokoro
                if espeak is None:
                    from piper import espeakbridge
                    from piper.phonemize_espeak import ESPEAK_DATA_DIR
                    espeakbridge.initialize(str(ESPEAK_DATA_DIR))
                    espeak = espeakbridge
                reply = {"status": "ok", "phonemes": kokoro.espeak_phonemes(espeak, text, language)}
            else:
                raise ValueError("unknown command")
        except HTTPException as exc:   # e.g. no provisioned voice: reported, the helper keeps running
            payload, reply = b"", {"status": "error", "code": exc.status_code, "detail": str(exc.detail)}
        except Exception as exc:       # a Python-level failure for this request only
            payload, reply = b"", {"status": "error", "code": 500, "detail": type(exc).__name__}
        protocol.write(json.dumps(reply, ensure_ascii=False).encode() + b"\n")
        if payload:
            protocol.write(payload)


if __name__ == "__main__":
    main()
