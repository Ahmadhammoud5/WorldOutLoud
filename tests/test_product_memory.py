"""Multilingual memory intent, bounded selection and no current/history confusion."""
import unittest

from backend.integration.memory import choose,historical_intent


class MemoryTests(unittest.TestCase):
    def test_language_intent_preserves_present_questions(self):
        for question in ('What did the sign I just passed say?',"Qu’y avait-il sur le panneau précédent ?",'ماذا كان مكتوبا على الباب الذي مررت به؟'):
            self.assertTrue(historical_intent(question),question)
        for question in ('What is in front of me?','What is before me?',"Que se passe-t-il devant moi ?",'ماذا امامي؟'):
            self.assertFalse(historical_intent(question),question)

    def test_real_row_selection_uses_objects_text_numbers_and_time(self):
        rows=[{'id':1,'captured_at':700,'ocr_text':'Room 204','objects':[{'label':'chair'}]},
              {'id':2,'captured_at':980,'ocr_text':'Sortie','objects':[{'label':'bottle'}]},
              {'id':3,'captured_at':990,'ocr_text':'','objects':[{'label':'chair'}]}]
        self.assertEqual(choose(rows,'What did the sign I just passed say?',1000)['id'],2)
        self.assertEqual(choose(rows,'What color was the chair earlier?',1000)['id'],3)
        self.assertEqual(choose(rows,'ماذا كان مكتوبا في الغرفة ٢٠٤ سابقا؟',1000)['id'],1)
        self.assertIsNone(choose(rows,'What did the sign for room 999 say earlier?',1000))
        self.assertIsNone(choose(rows,'Where was the laptop earlier?',1000))
        self.assertEqual(choose(rows,'What did the sign say 5 minutes ago?',1000)['id'],1)

    def test_old_absent_and_wrong_content_evidence_never_matches(self):
        self.assertIsNone(choose([], 'What was written earlier?',1000))
        self.assertIsNone(choose([{'id':1,'captured_at':1,'ocr_text':'text'}], 'What did the sign just passed say?',1000))
        self.assertIsNone(choose([{'id':1,'captured_at':999,'ocr_text':'Room 203'}], 'Read the previous sign "204"',1000))
        self.assertIsNone(choose([{'id':1,'captured_at':999,'ocr_text':'Room 1204'}], 'Read the previous sign for room 204',1000))


class SpokenNumberAndTenseTests(unittest.TestCase):
    def test_arabic_number_words_match_ocr_digits_instead_of_the_latest_sign(self):
        from backend.integration.memory import normalized
        for spoken,digits in (('مائتان وأربعة','204'),('مائتين واربعة','204'),('مأتان وأربعة','204'),('ثلاثمائة وعشرة','310'),
                              ('أربعمائة واثنا عشر','412'),('اربعة وعشرون','24'),('احد عشر','11'),('ثلاث مائة','300'),('٢٠٤','204')):
            self.assertEqual(normalized('الغرفة '+spoken),'الغرفة '+digits,spoken)
        self.assertEqual(normalized('وقت مساء واحد'),'وقت مساء 1')  # ordinary words untouched
        rows=[{'id':1,'captured_at':990,'ocr_text':'ROOM 204 COMPUTER LAB','objects':[]},
              {'id':2,'captured_at':995,'ocr_text':'ROOM 412 PRINTERS','objects':[]}]
        self.assertEqual(choose(rows,'ماذا كان مكتوبا على لافتة الغرفة مائتان وأربعة؟',1000)['id'],1)
        # A misheard number must not fall back to the most recent sign.
        self.assertIsNone(choose(rows,'ماذا كان مكتوبا على لافتة الغرفة مائة واربع؟',1000))

    def test_french_imperfect_tense_is_a_memory_question(self):
        for question in ('Que disait le panneau de la salle 310 ?',"Qu'indiquait la porte ?","Qu'est-ce que j'ai vu sur le mur ?"):
            self.assertTrue(historical_intent(question),question)
        for question in ('Que montre cette image ?','Que dit ce panneau ?','Que se passe-t-il devant moi ?'):
            self.assertFalse(historical_intent(question),question)
