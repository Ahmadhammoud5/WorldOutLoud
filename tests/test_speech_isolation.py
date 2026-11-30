"""Speech helper process (speech.SpeechProcess): an espeak-ng/Piper crash never stops the backend (2026-11-29).

Fault tests use a tiny fixture helper that crashes, hangs or answers on request; the last test (skipped without the
provisioned Piper voices) runs the real helper, kills it, and checks that the next sentence is spoken again."""
import sys
import time
import unittest

from fastapi import HTTPException

from backend.integration.speech import SpeechProcess, available_voices

FIXTURE = r'''
import json, os, sys, time
out = os.fdopen(os.dup(sys.stdout.fileno()), "wb", buffering=0)
while True:
    line = sys.stdin.buffer.readline()
    if not line:
        break
    request = json.loads(line)
    text = request.get("text", "")
    if text == "crash":
        os._exit(3)                                   # like a native crash: no reply at all
    if text == "hang":
        time.sleep(30)
    if text == "missing":
        out.write(b'{"status": "error", "code": 503, "detail": "No voice"}\n')
        continue
    wav = b"RIFF" + text.encode() if request["command"] == "piper" else b""
    out.write(json.dumps({"status": "ok", "voice": "fixture", "size": len(wav), "phonemes": "p"}).encode() + b"\n" + wav)
'''


def helper():
    process = SpeechProcess(command=[sys.executable, '-u', '-c', FIXTURE])
    process.PIPER_TIMEOUT = 1.0
    return process


class SpeechProcessTests(unittest.TestCase):
    def tearDown(self):
        self.process.close()

    def test_a_sentence_is_spoken_through_the_helper(self):
        self.process = helper()
        self.assertEqual(self.process.piper('Bonjour.', 'fr'), (b'RIFFBonjour.', 'fixture'))
        self.assertEqual(self.process.phonemes('Hello.', 'en'), 'p')

    def test_a_crash_fails_only_that_sentence_and_the_next_one_restarts_the_helper(self):
        self.process = helper()
        self.process.piper('before', 'fr')
        first = self.process.process.pid
        with self.assertRaises(HTTPException) as caught:
            self.process.piper('crash', 'ar')
        self.assertEqual(caught.exception.status_code, 503)
        self.assertEqual(self.process.piper('after', 'ar'), (b'RIFFafter', 'fixture'))
        self.assertNotEqual(self.process.process.pid, first)
        self.assertEqual(self.process.status()['restarts'], 1)

    def test_a_hanging_helper_is_killed_and_replaced(self):
        self.process = helper()
        started = time.monotonic()
        with self.assertRaises(HTTPException):
            self.process.piper('hang', 'fr')
        self.assertLess(time.monotonic() - started, 5)          # bounded by the timeout, never stuck
        self.assertEqual(self.process.piper('next', 'fr')[0], b'RIFFnext')

    def test_repeated_crashes_pause_the_helper_instead_of_looping(self):
        self.process = helper()
        for _ in range(SpeechProcess.MAX_CRASHES):
            with self.assertRaises(HTTPException):
                self.process.piper('crash', 'ar')
        self.assertTrue(self.process.status()['paused'])
        started = time.monotonic()
        with self.assertRaises(HTTPException):
            self.process.piper('fine', 'fr')                    # refused at once: no new process is started
        self.assertLess(time.monotonic() - started, 0.5)
        self.assertIsNone(self.process.process)
        self.process.paused_until = 0                           # after the cool-down it works again
        self.assertEqual(self.process.piper('fine', 'fr')[0], b'RIFFfine')

    def test_an_ordinary_error_keeps_the_helper_running(self):
        self.process = helper()
        self.process.piper('warm', 'fr')
        pid = self.process.process.pid
        with self.assertRaises(HTTPException) as caught:
            self.process.piper('missing', 'fr')
        self.assertEqual((caught.exception.status_code, self.process.process.pid), (503, pid))


@unittest.skipUnless({'fr', 'ar'} <= set(available_voices()), 'Piper voices are not provisioned')
class RealHelperTests(unittest.TestCase):
    def test_real_piper_survives_a_killed_helper(self):
        self.process = SpeechProcess()
        try:
            wav, voice = self.process.piper('Bonjour, je vois une chaise.', 'fr')
            self.assertTrue(wav.startswith(b'RIFF') and len(wav) > 10_000, voice)
            self.process.process.kill()                         # simulate the espeak-ng crash
            self.process.process.wait(timeout=5)
            wav, voice = self.process.piper('مرحبا، أرى كرسيًا.', 'ar')
            self.assertTrue(wav.startswith(b'RIFF') and len(wav) > 10_000, voice)
        finally:
            self.process.close()


if __name__ == '__main__':
    unittest.main()
