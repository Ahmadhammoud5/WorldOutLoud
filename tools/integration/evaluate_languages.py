"""Small real component diagnostic, using explicitly synthetic public test inputs.

Not a real-room, human-speech or perceptual TTS evaluation. No private recordings,
transcripts or camera frames are read. No models are downloaded by this command.
"""
import asyncio
import argparse
import base64
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import time
import wave

import cv2
import httpx
import numpy as np
from ollama import AsyncClient
from PIL import Image,ImageDraw,ImageFont,features

from backend.ai.ollama_client import VisualAssistant
from backend.integration.speech import LocalSpeech
from backend.integration.ocr_bridge import ProcessOCRExtractor
from backend.speech.transcriber import SpeechTranscriber
from ocr.metrics import recognition_metrics

ROOT=Path(__file__).resolve().parents[2]
QUESTIONS={'en':'What color is the circle?', 'fr':'Quelle est la couleur du cercle ?', 'ar':'ما لون الدائرة؟'}
SIGNS={'en':'ROOM 204','fr':'ENTRÉE SALLE 204','ar':'مرحبا بالعالم'}


def english_audio():
    script="""Add-Type -AssemblyName System.Speech
    $s=[System.Speech.Synthesis.SpeechSynthesizer]::new()
    $m=[IO.MemoryStream]::new();$s.SetOutputToWaveStream($m)
    $s.Speak('What color is the circle?');$s.Dispose()
    [Convert]::ToBase64String($m.ToArray());$m.Dispose()
    """
    result=subprocess.run(['powershell','-NoProfile','-NonInteractive','-Command',script],capture_output=True,check=True,timeout=30,creationflags=subprocess.CREATE_NO_WINDOW)
    return base64.b64decode(result.stdout.strip())


def arabic_sign():
    # This Windows Pillow build has no libraqm. GDI+ performs actual Arabic
    # shaping/RTL layout; do not score OCR against isolated/reversed fake glyphs.
    script="""Add-Type -AssemblyName System.Drawing
    $b=[Drawing.Bitmap]::new(1200,300);$g=[Drawing.Graphics]::FromImage($b)
    $g.Clear([Drawing.Color]::White)
    $g.TextRenderingHint=[Drawing.Text.TextRenderingHint]::AntiAliasGridFit
    $f=[Drawing.Font]::new('Arial',76,[Drawing.FontStyle]::Regular,[Drawing.GraphicsUnit]::Pixel)
    $s=[Drawing.StringFormat]::new();$s.FormatFlags=[Drawing.StringFormatFlags]::DirectionRightToLeft
    $g.DrawString('مرحبا بالعالم',$f,[Drawing.Brushes]::Black,[Drawing.RectangleF]::new(40,70,1120,180),$s)
    $m=[IO.MemoryStream]::new();$b.Save($m,[Drawing.Imaging.ImageFormat]::Png)
    [Convert]::ToBase64String($m.ToArray());$g.Dispose();$f.Dispose();$s.Dispose();$b.Dispose();$m.Dispose()
    """
    encoded=base64.b64encode(script.encode('utf-16le')).decode()
    result=subprocess.run(['powershell','-NoProfile','-NonInteractive','-EncodedCommand',encoded],capture_output=True,check=True,timeout=30,creationflags=subprocess.CREATE_NO_WINDOW)
    return Image.open(BytesIO(base64.b64decode(result.stdout.strip()))).convert('RGB')


def evaluate_ocr(language):
    extractor=ProcessOCRExtractor(str(ROOT/'.venv-ocr/Scripts/python.exe'),language)
    try:
        extractor.initialize();sign=Image.new('RGB',(1200,300),'white')
        draw=ImageDraw.Draw(sign);font=ImageFont.truetype('C:/Windows/Fonts/arial.ttf',76)
        draw.text((45,85),SIGNS[language],font=font,fill='black')
        if language=='ar':sign=arabic_sign()
        before=time.perf_counter();lines=extractor.extract_text(np.asarray(sign)[:,:,::-1].copy())
        text=' '.join(line.text for line in lines)
        blank=extractor.extract_text(np.full((300,1200,3),255,np.uint8))
        return {'reference':SIGNS[language],'recognized':text,'confidences':[round(line.confidence,3) for line in lines],
                'metrics':recognition_metrics(SIGNS[language],text),'seconds_including_blank':round(time.perf_counter()-before,3),
                'blank_false_lines':len(blank),'renderer':'Windows GDI+ RTL' if language=='ar' else 'Pillow Latin'}
    finally:extractor.close()


def evaluate_speech(language,speech=None,whisper=None):
    speech=speech or LocalSpeech();whisper=whisper or SpeechTranscriber()
    before=time.perf_counter()
    if language=='en':audio=english_audio();voice='installed Windows English'
    else:audio,voice=speech.synthesize(QUESTIONS[language],language)
    timing={'voice':voice,'seconds':round(time.perf_counter()-before,3),'bytes':len(audio)}
    with wave.open(BytesIO(audio),'rb') as wav:timing['audio_seconds']=round(wav.getnframes()/wav.getframerate(),3)
    automatic=whisper.transcribe(audio);hinted=whisper.transcribe(audio,language=language)
    return {'tts':timing,'stt':{'automatic_language':automatic.language,'automatic_text':automatic.text,
        'automatic_seconds':automatic.transcription_seconds,'hinted_text':hinted.text,'hinted_seconds':hinted.transcription_seconds,
        'hinted_metrics':recognition_metrics(QUESTIONS[language],hinted.text)}}


async def main(ocr_only=None,speech_only=None):
    if speech_only:
        destination=ROOT/'data/audit/language-results.json';report=json.loads(destination.read_text(encoding='utf-8'))
        result=evaluate_speech(speech_only);report['languages'][speech_only].update(result)
        report['arabic_diacritization']='Piper1.8 bundled local model enabled'
        destination.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps(result,ensure_ascii=False,indent=2));return
    if ocr_only:
        destination=ROOT/'data/audit/language-results.json'
        report=json.loads(destination.read_text(encoding='utf-8'))
        report['arabic_sign_renderer']='Windows GDI+ RTL/shaping'
        report['languages'][ocr_only]['ocr']=evaluate_ocr(ocr_only)
        destination.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps(report['languages'][ocr_only]['ocr'],ensure_ascii=False,indent=2));return
    report={'test_material':'generated geometric scene and rendered signs; synthetic Windows English and Piper French/Arabic speech',
            'physical_devices':False,'audible_intelligibility_verified':False,'arabic_shaping_raqm':features.check_feature('raqm'),'languages':{}}
    report['arabic_sign_renderer']='Windows GDI+ RTL/shaping'
    scene=Image.new('RGB',(640,480),'white');ImageDraw.Draw(scene).ellipse((160,80,480,400),fill='red')
    output=BytesIO();scene.save(output,'JPEG');jpeg=output.getvalue()
    speech=LocalSpeech();whisper=SpeechTranscriber()
    async with AsyncClient(host='http://127.0.0.1:11434',timeout=httpx.Timeout(180,connect=5),trust_env=False) as client:
        assistant=VisualAssistant(client,'qwen3-vl:4b-instruct')
        for language in ('en','fr','ar'):
            item=evaluate_speech(language,speech,whisper)
            name={'en':'English','fr':'French','ar':'Arabic'}[language]
            before=time.perf_counter();answer=await assistant.answer(jpeg,f'Answer in {name}. '+QUESTIONS[language])
            color= {'en':'red' in answer.casefold(),'fr':'rouge' in answer.casefold(),'ar':any(term in answer for term in ('أحمر','حمراء','احمر'))}[language]
            item['vlm']={'answer':answer,'seconds':round(time.perf_counter()-before,3),'expected_red_present':color,'detector_labels_supplied':False}
            item['ocr']=evaluate_ocr(language)
            report['languages'][language]=item
    destination=ROOT/'data/audit/language-results.json';destination.parent.mkdir(parents=True,exist_ok=True)
    destination.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False,indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--ocr-only',choices=['en','fr','ar'])
    parser.add_argument('--speech-only',choices=['en','fr','ar']);args=parser.parse_args()
    asyncio.run(main(args.ocr_only,args.speech_only))
