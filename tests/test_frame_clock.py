"""Phone/laptop clock difference (service.SessionWorker.clock_offset): measured once, stale frames still refused."""
from types import SimpleNamespace
import unittest

from backend.integration.service import CLOCK_SKEW_LIMIT, FIRST_FRAME_AGE, SessionWorker


def offset(worker, captured_at, now, last_sequence=-1, sid='s'):
    return SessionWorker.clock_offset(worker, sid, {'last_sequence': last_sequence}, captured_at, now)


class ClockOffsetTests(unittest.TestCase):
    def test_synchronised_clocks_are_not_corrected(self):
        worker = SimpleNamespace()
        self.assertEqual(offset(worker, 999.2, 1000.0), 0.0)
        self.assertEqual(offset(worker, 1000.0, 1001.0, last_sequence=0), 0.0)     # measured once per session

    def test_a_phone_clock_45_s_ahead_or_behind_still_streams(self):
        # Before: every frame failed "within ten seconds past and two seconds future" (422) and the phone stopped.
        for skew in (45.0, -45.0):
            worker = SimpleNamespace()
            first = offset(worker, 1000.0 + skew, 1000.0)
            self.assertAlmostEqual(1000.0 + skew + first, 1000.0 - FIRST_FRAME_AGE)
            # A later frame 0.4 s after the first one maps to the laptop timeline with the same offset.
            self.assertEqual(offset(worker, 1000.4 + skew, 1000.5, last_sequence=0), first)

    def test_only_the_first_frame_of_a_session_sets_it_and_absurd_clocks_are_not_trusted(self):
        worker = SimpleNamespace()
        self.assertEqual(offset(worker, 900.0, 1000.0, last_sequence=5), 0.0)      # not a first frame: checked as before
        self.assertEqual(offset(SimpleNamespace(), 1000.0 - CLOCK_SKEW_LIMIT - 1, 1000.0), 0.0)

    def test_sessions_are_independent(self):
        worker = SimpleNamespace()
        offset(worker, 1060.0, 1000.0, sid='a')
        self.assertEqual(offset(worker, 999.5, 1000.0, sid='b'), 0.0)


if __name__ == '__main__':
    unittest.main()
