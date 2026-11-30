"""Walking questions (2026-11-26 phone test): "Is there anything in front of me?" names a chair ahead even when it
is not yet close, and the live tracker keeps watching it (no repeat; measured approach -> "getting closer")."""
import unittest

from backend.integration.awareness import AwarenessTracker
from backend.integration.intent import path_answer, question_intents
from tests.test_awareness import STEADY, W, H, det

# A chair straight ahead whose base is at 80% of the view height: "may become relevant" for the proactive warnings
# (medium risk, silent), but named when the user asks before walking.
CHAIR_AHEAD = (0.42, 0.40, 0.58, 0.80)
LIVE = [{'label': 'chair', 'confidence': 0.7, 'position': 'center', 'lower_centre': True, 'box': list(CHAIR_AHEAD), 'obstacle_class': True},
        {'label': 'dining table', 'confidence': 0.6, 'position': 'right', 'lower_centre': False, 'box': [0.55, 0.45, 0.74, 0.7], 'obstacle_class': True},
        {'label': 'tv', 'confidence': 0.9, 'position': 'center', 'lower_centre': False, 'box': [0.4, 0.1, 0.6, 0.3], 'obstacle_class': False}]


class WalkingQuestionTests(unittest.TestCase):
    def test_walking_questions_are_path_questions_in_three_languages(self):
        for question in ('Hey, I want to walk forward. Is there anything in front of me?', "I want to walk, what's ahead?",
                         'Is there something in my way?', "Can you tell me what's directly ahead?",
                         "Est-ce qu'il y a quelque chose devant moi ?", 'Il y a un obstacle devant moi ?',
                         'في شي قدامي؟', 'شو في بطريقي؟', 'هل يوجد شيء أمامي؟',
                         'في شير كدامي', 'في حدا قدامي؟'):   # as Whisper heard the Lebanese question on the real backend
            self.assertIn('path', question_intents(question), question)
        # General questions stay general (a description, not an obstacle report).
        for question in ('What is in front of me?', "Qu'est-ce qu'il y a devant moi ?", 'شو في قدامي؟', 'شو في كدامي',
                         'شو مكتوب عالباب؟', 'Is there a chair?'):
            self.assertNotIn('path', question_intents(question), question)

    def test_a_chair_ahead_not_yet_close_is_named_first_then_the_table_once(self):
        self.assertEqual(path_answer(LIVE, 'en', forward=True),
                         "There's a chair directly ahead of you. Be careful. There's also a table on your right.")
        self.assertEqual(path_answer(LIVE, 'fr', forward=True),
                         'Il y a une chaise juste devant vous. Faites attention. Il y a aussi une table à votre droite.')
        self.assertEqual(path_answer(LIVE[:1], 'ar', forward=True), 'يوجد كرسي أمامك مباشرة. انتبه.')
        # Farther ahead still (base at 45% of the view): named; a background object above the floor area is not.
        far = [{**LIVE[0], 'lower_centre': False, 'box': [0.45, 0.2, 0.55, 0.45]}]
        self.assertEqual(path_answer(far, 'en', forward=True), "There's a chair directly ahead of you. Be careful.")
        self.assertIsNone(path_answer([{**LIVE[0], 'lower_centre': False, 'box': [0.45, 0.05, 0.55, 0.3]}], 'en', forward=True))

    def test_a_chair_on_the_side_keeps_its_camera_relative_direction(self):
        side = [{**LIVE[0], 'position': 'left', 'box': [0.26, 0.5, 0.39, 0.9]}]
        self.assertEqual(path_answer(side, 'en', forward=True), "There's a chair ahead, on your left. It may be in your way.")
        # Camera direction not declared: only the position in the view, never "ahead".
        self.assertEqual(path_answer(side, 'en'), 'I can see a chair on the left. It may be in your way.')


def chair(scale=1.0):
    x1, y1, x2, y2 = CHAIR_AHEAD
    cx, w, h = (x1 + x2) / 2, (x2 - x1) * scale, (y2 - y1) * scale
    return det('chair', cx - w / 2, y2 - h, cx + w / 2, min(0.86, y2 + 0.03 * (scale - 1)))


class AfterTheAnswerTests(unittest.TestCase):
    def run_frames(self, frames, motion, mention=True):
        tracker, texts = AwarenessTracker(), []
        for i, detections in enumerate(frames):
            if i == 2 and mention:   # the question is answered once the chair is tracked
                tracker.mention('chair', CHAIR_AHEAD, i * 0.5)
            result = tracker.update(detections, W, H, i * 0.5, forward=True, motion=motion)
            texts += [a['text'] for a in result['alerts']]
        return texts

    def test_a_stationary_chair_is_not_announced_again(self):
        self.assertEqual(self.run_frames([[chair()]] * 12, STEADY), [])

    def test_walking_toward_it_says_getting_closer_once(self):
        frames = [[chair()]] * 4 + [[chair(1.0 + 0.15 * k)] for k in range(1, 7)]
        self.assertEqual(self.run_frames(frames, STEADY), ["Careful, you're getting closer to the chair."])

    def test_a_camera_turn_is_never_taken_for_an_approach(self):
        frames = [[chair()]] * 4 + [[chair(1.0 + 0.15 * k)] for k in range(1, 7)]
        turning = {**STEADY, 'reliable': False, 'reason': 'rotation'}
        self.assertEqual(self.run_frames(frames, turning), [])
        self.assertEqual(self.run_frames(frames, None), [])

    def test_no_repeat_after_a_loss_but_new_objects_and_escalation_are_still_said(self):
        # 2026-11-27 phone report: "be careful... be careful". A near chair straight ahead, lost for 12 s (longer than
        # re-identification), comes back unchanged: not announced again. A table on the right: announced. Approach: said.
        near_chair = det('chair', 0.42, 0.45, 0.58, 0.92)
        tracker, texts, t = AwarenessTracker(), [], 0.0
        def run(frames):
            nonlocal t
            for detections in frames:
                texts.extend(a['text'] for a in tracker.update(detections, W, H, t, forward=True, motion=STEADY)['alerts']); t += 0.5
        run([[near_chair]] * 3)
        run([[]] * 24)                                   # 12 s without it (hand over the lens, turned away)
        run([[near_chair]] * 6)
        self.assertEqual(texts, ["Careful, there's a chair directly ahead."])
        run([[near_chair, det('dining table', 0.55, 0.5, 0.85, 0.95)]] * 8)
        self.assertEqual(texts[-1], "Careful, there's a table ahead, on your right.")
        grow = [[det('chair', 0.5 - 0.08 * s, 0.92 - 0.47 * s, 0.5 + 0.08 * s, min(0.99, 0.92 + 0.02 * s))] for s in (1.15, 1.3, 1.45, 1.6, 1.75)]
        run(grow)
        self.assertEqual(texts[-1], "Careful, you're getting closer to the chair.")

    def test_without_the_answer_the_same_medium_risk_growth_stays_silent(self):
        # The previous behaviour (no question asked): growth of a not-yet-announced chair is only watched.
        frames = [[chair()]] * 4 + [[chair(1.0 + 0.15 * k)] for k in range(1, 7)]
        self.assertNotIn("Careful, you're getting closer to the chair.", self.run_frames(frames, STEADY, mention=False))


if __name__ == '__main__':
    unittest.main()
