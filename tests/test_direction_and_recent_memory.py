"""Left/right consistency and recent object memory (iPhone reports, 2026-11-25).

Directions: positions are camera-relative (the uploaded JPEG is the rear camera's own, unmirrored view: the browser
draws the <video> frame into the canvas without any transform). These tests pin that a box on the right of the
image is "right" in landscape and portrait frames, in every spoken form and language, and that the spoken-style
rewrite never leaves a stray "right"/"droit" for something that is in the middle.

Memory: "What was written on the water bottle 10 seconds ago?" must find the bottle read 10 s earlier, never a door
sign, and must say so honestly when no bottle text was recorded.
"""
import unittest

from backend.integration.awareness import direction, normalized_box, phrase, view_factor
from backend.integration.intent import AHEAD, VIEW, spoken_style
from backend.integration.memory import _age, clarify, memory_answer, rank_events, sightings

SIDE_WORDS = {'en': ('left', 'right'), 'fr': ('gauche', 'droite'), 'ar': ('يسار', 'يمين')}


def place(width, height, x1, x2):
    """direction() of a box spanning x1..x2 (fractions of the image width), as the live path computes it."""
    box = normalized_box((x1 * width, 0.3 * height, x2 * width, 0.9 * height), width, height)
    return direction(box, view_factor(width, height))


class CameraRelativeDirectionTests(unittest.TestCase):
    FRAMES = {'landscape 960x540': (960, 540), 'portrait 540x960': (540, 960), 'portrait 720x1280': (720, 1280)}

    def test_left_centre_and_right_of_the_camera_image(self):
        for name, (width, height) in self.FRAMES.items():
            with self.subTest(frame=name):
                self.assertEqual(place(width, height, 0.02, 0.22), 'left')
                self.assertEqual(place(width, height, 0.42, 0.58), 'center')
                self.assertEqual(place(width, height, 0.78, 0.98), 'right')

    def test_a_mirrored_box_is_always_on_the_opposite_side(self):
        # The same scene mirrored must swap sides exactly (a mirrored camera would therefore reverse every answer).
        opposite = {'left': 'right', 'right': 'left', 'center': 'center'}
        for name, (width, height) in self.FRAMES.items():
            for start in [i / 20 for i in range(0, 17)]:
                with self.subTest(frame=name, start=start):
                    x1, x2 = start, start + 0.15
                    self.assertEqual(place(width, height, 1 - x2, 1 - x1), opposite[place(width, height, x1, x2)])

    def test_spoken_warnings_and_answers_name_the_same_side_in_every_language(self):
        for language, (left, right) in SIDE_WORDS.items():
            for forward in (True, False):
                with self.subTest(language=language, forward=forward):
                    self.assertIn(right, phrase('person', 'right', language, forward))
                    self.assertNotIn(left, phrase('person', 'right', language, forward))
                    self.assertIn(left, phrase('chair', 'left', language, forward))
                    self.assertNotIn(right, phrase('chair', 'left', language, forward))
            self.assertIn(right, VIEW[language]['right']); self.assertIn(left, VIEW[language]['left'])
            self.assertIn(right, AHEAD[language]['right']); self.assertIn(left, AHEAD[language]['left'])
            for where in (VIEW[language]['center'], AHEAD[language]['center']):
                self.assertNotIn(left, where); self.assertNotIn(right, where)

    def test_spoken_style_keeps_sides_and_never_invents_one(self):
        keeps = {'en': ('I can see a person on the right and a chair on the left.', 'There is a door on your right.'),
                 'fr': ('Je vois une personne à droite et une chaise à gauche.', 'Il y a une porte à votre droite.'),
                 'ar': ('أرى شخصًا على اليمين وكرسيًا على اليسار.', 'يوجد باب على يمينك.')}
        for language, sentences in keeps.items():
            left, right = SIDE_WORDS[language]
            for sentence in sentences:
                for forward in (True, False):
                    styled = spoken_style(sentence, language, forward)[0]
                    with self.subTest(sentence=sentence, forward=forward):
                        self.assertEqual((left in styled, right in styled), (left in sentence, right in sentence))
        # Something in the middle: "right in front of you" used to be spoken "a chair right."
        middle = {'en': ('There is a chair right in front of you.', 'A person is right ahead of you.',
                         'There is a bottle right in front of you, on the table.'),
                  'fr': ('Il y a une chaise droit devant vous.',),
                  'ar': ('يوجد كرسي أمامك مباشرة.',)}
        for language, sentences in middle.items():
            for sentence in sentences:
                for forward in (True, False):
                    styled = spoken_style(sentence, language, forward)[0]
                    with self.subTest(sentence=sentence, forward=forward):
                        self.assertNotRegex(styled, r'\bright\b|\bdroit\b|يمين', styled)
                        if not forward:
                            self.assertRegex(styled, r'in the middle|au milieu|في الوسط', styled)

    def test_fixed_warnings_never_say_right_ahead(self):
        from backend.integration.awareness import SURFACE_PHRASES
        self.assertEqual(AHEAD['en']['center'], 'directly ahead')
        self.assertNotIn('right ahead', SURFACE_PHRASES['plain_surface']['en'])


NOW = 10_000.0


def event(eid, ago, text, kind='text', carrier=None, confidence=0.95, duration=2.0):
    return {'id': eid, 'frame_id': eid, 'first_seen': NOW - ago - duration, 'last_seen': NOW - ago, 'kind': kind,
            'text': text, 'confidence': confidence, 'language': 'en', 'vector': None,
            'details': {'carrier': {'label': carrier}} if carrier else {}}


def spoken(events, question, language='en'):
    ranked = rank_events(events, question, NOW)
    if ranked['choice'] is None:
        return None
    if ranked['ambiguous']:
        return clarify([ranked['choice'], *ranked['alternatives']], language, NOW)
    return memory_answer(ranked['choice'], language, NOW, carrier_unconfirmed=ranked.get('carrier_unconfirmed'))


class RecentBottleMemoryTests(unittest.TestCase):
    BOTTLE = event(1, 10, 'AQUAFINA PURE WATER 500 ml', 'product_text', 'bottle')
    DOOR = event(2, 30, 'ROOM 110', 'room_sign')

    def test_seconds_are_a_time_not_text_that_must_appear_on_the_label(self):
        questions = ('What was written on the water bottle 10 seconds ago?', 'What was on the bottle ten seconds ago?',
                     "Qu'est-ce qui était écrit sur la bouteille il y a 10 secondes ?",
                     'شو كان مكتوب على القنينة قبل 10 ثواني؟', 'شو كان مكتوب على القنينة قبل عشر ثواني؟')
        for question in questions:
            with self.subTest(question=question):
                ranked = rank_events([self.DOOR, self.BOTTLE], question, NOW)
                self.assertEqual(ranked['choice']['id'], 1)
                self.assertIn('time_window', ranked['reasons'])
                self.assertNotIn('exact_text', ranked['reasons'])

    def test_after_ten_and_after_sixty_seconds(self):
        self.assertIn('AQUAFINA', spoken([self.BOTTLE], 'What was written on the water bottle 10 seconds ago?'))
        old = event(1, 60, 'AQUAFINA PURE WATER 500 ml', 'product_text', 'bottle')
        answer = spoken([old], 'What was written on the bottle 60 seconds ago?')
        self.assertTrue(answer.startswith('About a minute ago, I read text on a bottle'), answer)
        self.assertIn('AQUAFINA', spoken([old], 'ماذا كان مكتوبًا على الزجاجة قبل دقيقة؟', 'ar'))

    def test_a_door_sign_is_never_the_bottle_text(self):
        # The bottle reading 6 s after a door plate used to be absorbed by it, and the plate was quoted.
        plate, label = event(2, 20, 'LECTURE HALL B 204', 'room_sign'), event(3, 12, '500ml', 'product_text', 'bottle')
        self.assertEqual(len(sightings([plate, label])), 2)
        self.assertIn('"500ml"', spoken([plate, label], 'What was written on the bottle?'))
        self.assertIsNone(spoken([self.DOOR], 'What was written on the bottle?'))
        self.assertIsNone(spoken([self.DOOR], 'What was written on the bottle 10 seconds ago?'))
        self.assertIsNone(spoken([event(4, 20, 'EXIT', 'exit_sign')], 'شو كان مكتوب عالقنينة؟', 'ar'))
        door_question = rank_events([plate, label], 'What was written on the door?', NOW)   # doors still work
        self.assertEqual(door_question['choice']['id'], 2)

    def test_two_bottles_the_most_recent_or_ask_which_one(self):
        evian, sannine = event(4, 40, 'EVIAN natural mineral water', 'product_text', 'bottle'), \
            event(5, 12, 'SANNINE 1.5 L', 'product_text', 'bottle')
        self.assertIn('SANNINE', spoken([evian, sannine], 'What was written on the last bottle?'))
        self.assertIn('SANNINE', spoken([evian, sannine], 'What was written on the bottle 10 seconds ago?'))
        self.assertIn('SANNINE', spoken([evian, sannine], 'شو كان مكتوب على آخر قنينة؟', 'ar'))
        asked = spoken([evian, sannine], 'What was written on the bottle?')
        self.assertIn('Which one do you mean?', asked)
        self.assertIn('(about 40 seconds ago)', asked)          # the two can be told apart by when they were seen

    def test_one_bottle_read_twice_is_one_sighting(self):
        # Real PaddleOCR readings of one jug held for 3.6 s (end-to-end run, 2026-11-25).
        first = event(6, 14, "WATER THERMAL Mineral Content (milligrams per liter) ARKANSAS wulfate 165 oxygen 10 143'F",
                      'product_text', 'bottle', 0.931)
        second = event(7, 12, 'WATER calicium. THERMAL 45 Mineral Content (milligrams per liter) sodium. potassium '
                              'ARKANSAS silica magnesium 42 sulfate bicarbonate 5 oxygen 165 10 When Collected',
                       'product_text', 'bottle', 0.95)
        answer = spoken([first, second], 'What was written on the bottle?')
        self.assertNotIn('Which one', answer)
        self.assertIn('I read text on a bottle', answer)
        other = event(8, 10, '59c Nursmatic CLEAR PLASTIC NURSER with LES-AIR NIPPLE MODEL N1101', 'product_text', 'bottle')
        self.assertEqual(len(sightings([first, second, other])), 2)   # a different bottle stays separate

    def test_no_bottle_text_recorded_is_said_honestly(self):
        noise = event(9, 8, 'OVIHRAW', confidence=0.848)   # uncertain text of unknown origin from a passing scene
        self.assertIsNone(spoken([self.DOOR, noise], 'What was written on the bottle?'))
        self.assertIsNone(spoken([], 'What was written on the water bottle 10 seconds ago?'))
        clear = event(10, 20, 'ORGANIC OLIVE OIL')          # clearly read, object unknown: offered as such
        self.assertIn("couldn't tell what it was written on", spoken([clear], 'What was written on the bottle?'))

    def test_recent_ages_are_said_in_seconds(self):
        self.assertEqual(_age(8, 'en'), 'just now')
        self.assertEqual(_age(22, 'en'), 'about 20 seconds ago')
        self.assertEqual(_age(40, 'fr'), 'il y a environ 40 secondes')
        self.assertEqual(_age(30, 'ar'), 'قبل 30 ثانية تقريبًا')
        self.assertEqual(_age(60, 'en'), 'about a minute ago')


if __name__ == '__main__':
    unittest.main()
