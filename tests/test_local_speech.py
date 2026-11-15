"""Speech authorization/cancellation bounds; fixtures, not voice quality tests."""
import unittest
from unittest.mock import MagicMock,patch

from fastapi import HTTPException

from backend.integration.service import SessionWorker
from backend.integration.speech import BoundedAudio,LocalSpeech,MAX_WAV


class LocalSpeechTests(unittest.TestCase):
    def test_language_switch_reuses_the_extractor_and_rechecks_access(self):
        worker=SessionWorker.__new__(SessionWorker);worker.authorize=MagicMock();worker.warm_ocr=MagicMock();worker.release_unused_ocr=MagicMock();worker.db=MagicMock();worker.settings=MagicMock(ocr=True)
        self.assertEqual(worker.set_language('session','token','ar'),{'language':'ar','ocr_enabled':True})
        worker.warm_ocr.assert_called_once_with('ar')
        self.assertEqual(worker.authorize.call_count,2)
        self.assertEqual(worker.db.connection.execute.call_args.args[1],('ar','session'))

    def test_unused_ocr_language_processes_are_released(self):
        worker=SessionWorker.__new__(SessionWorker);worker.clock=lambda:100.0;worker.db=MagicMock()
        worker.db.connection.execute.return_value.fetchall.return_value=[{'language':'ar'}]
        worker.extractors={name:MagicMock() for name in ('en','fr','ar')};closed=dict(worker.extractors)
        worker.release_unused_ocr()
        self.assertEqual(list(worker.extractors),['ar'])
        closed['en'].close.assert_called_once();closed['fr'].close.assert_called_once();closed['ar'].close.assert_not_called()
        self.assertEqual(worker.db.connection.execute.call_args.args[1],(100.0,))

    def test_unsupported_language_never_falls_back_or_downloads(self):
        with patch('backend.integration.speech.available_voices',return_value={}):
            with self.assertRaises(HTTPException) as caught:LocalSpeech().synthesize('bonjour','fr')
        self.assertEqual(caught.exception.status_code,503)

    def test_generated_audio_allocation_is_bounded(self):
        output=BoundedAudio();output.seek(MAX_WAV-1)
        with self.assertRaises(HTTPException) as caught:output.write(b'xx')
        self.assertEqual(caught.exception.status_code,413)
        self.assertEqual(len(output.getvalue()),0)

    def test_speech_reads_only_the_authorized_stored_answer(self):
        worker=SessionWorker.__new__(SessionWorker);worker.authorize=MagicMock();worker.db=MagicMock()
        worker.db.connection.execute.return_value.fetchone.return_value={'response':{'answer':'Bonjour','language':'fr'}}
        worker.synthesizer=MagicMock();worker.synthesizer.synthesize.return_value=(b'generated WAV','French fixture')
        self.assertEqual(worker.speech('own-session','private-token',7),(b'generated WAV','French fixture'))
        self.assertEqual(worker.db.connection.execute.call_args.args[1],('own-session',7))
        worker.synthesizer.synthesize.assert_called_once_with('Bonjour','fr')
        self.assertEqual(worker.authorize.call_count,2)
        worker.db.connection.execute.return_value.fetchone.return_value=None
        with self.assertRaises(HTTPException) as caught:worker.speech('another-session','other-token',7)
        self.assertEqual(caught.exception.status_code,404)
        self.assertEqual(worker.synthesizer.synthesize.call_count,1)

    def test_expiry_after_native_synthesis_discards_audio(self):
        worker=SessionWorker.__new__(SessionWorker);worker.authorize=MagicMock(side_effect=[None,HTTPException(401,'Expired')])
        worker.db=MagicMock();worker.db.connection.execute.return_value.fetchone.return_value={'response':{'answer':'Bonjour','language':'fr'}}
        worker.synthesizer=MagicMock();worker.synthesizer.synthesize.return_value=(b'private synthesized audio','French fixture')
        with self.assertRaises(HTTPException) as caught:worker.speech('session','token',1)
        self.assertEqual(caught.exception.status_code,401)


class SpeechOffWorkerTests(unittest.TestCase):
    def test_answer_synthesis_is_split_from_the_worker_and_rechecks_access(self):
        worker=SessionWorker.__new__(SessionWorker);worker.authorize=MagicMock();worker.db=MagicMock();worker.alert_audio={};worker.alerts={}
        worker.db.connection.execute.return_value.fetchone.return_value={'response':{'answer':'Bonjour','language':'fr'}}
        plan=worker.speech_plan('s','t',7)
        self.assertEqual((plan['text'],plan['language'],plan['audio'],plan['cache']),('Bonjour','fr',None,False))
        worker.synthesizer=MagicMock();worker.synthesizer.synthesize.return_value=(b'wav','fr voice')
        plan['audio']=worker.synthesize_locked(plan['text'],plan['language'])
        self.assertEqual(worker.speech_deliver('s','t',plan),(b'wav','fr voice'))
        self.assertEqual(worker.authorize.call_count,2)
        self.assertEqual(worker.alert_audio,{})  # answers are never cached

    def test_fixed_phrase_audio_is_cached_and_reused(self):
        worker=SessionWorker.__new__(SessionWorker);worker.authorize=MagicMock(return_value={'language':'en'});worker.alert_audio={};worker.alerts={}
        plan=worker.speech_plan('s','t',None,None,'test')
        plan['audio']=(b'wav','voice');worker.speech_deliver('s','t',plan)
        self.assertEqual(worker.speech_plan('s','t',None,None,'test')['audio'],(b'wav','voice'))
        worker.authorize.side_effect=HTTPException(401,'Expired')
        with self.assertRaises(HTTPException):worker.speech_deliver('s','t',plan)
