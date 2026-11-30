"""Focused actual Mira detector and isolated Karim OCR checks, no accuracy claims."""
import json
import os
from pathlib import Path
import time

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from backend.mira.detectors import Detector
from backend.integration.ocr_bridge import ProcessOCRExtractor

ROOT=Path(__file__).resolve().parents[2]


def main():
    os.environ.setdefault('YOLO_CONFIG_DIR',str(ROOT/'data/runtime/ultralytics'))
    os.environ['YOLO_OFFLINE']='1'
    detector=Detector('yolo26n',device='cpu',confidence=.5)
    import ultralytics
    # Public example already bundled in the installed official wheel.
    example=Path(ultralytics.__file__).parent/'assets/bus.jpg'
    image=cv2.imread(str(example))
    if image is None:raise RuntimeError('Official bundled detection example is missing.')
    before=time.perf_counter();objects=detector.predict(image)
    if not objects:raise RuntimeError('No detections on the official bundled example.')
    assert all(0<=item.confidence<=1 and len(item.box)==4 for item in objects)
    checks={'detector':'actual Mira YOLO26n CPU wrapper',
            'detections':len(objects),'labels':sorted(set(item.label for item in objects)),
            'inference_seconds':round(time.perf_counter()-before,3),'ocr':[]}
    del detector
    for language,text in (('en','TEST ROOM 204'),('fr','ENTREE SALLE 204'),('ar','غرفة 204')):
        image=Image.new('RGB',(1000,260),'white')
        draw=ImageDraw.Draw(image);font=ImageFont.truetype('C:/Windows/Fonts/arial.ttf',64)
        draw.text((40,70),text,font=font,fill='black')
        bgr=np.asarray(image)[:,:,::-1].copy()
        extractor=ProcessOCRExtractor(str(ROOT/'.venv-ocr/Scripts/python.exe'),language)
        try:
            before=time.perf_counter();extractor.initialize();lines=extractor.extract_text(bgr)
            assert all(0<=line.confidence<=1 and len(line.coordinates)==4 for line in lines)
            checks['ocr'].append({'language':language,'lines':len(lines),'nonempty':any(line.text.strip() for line in lines),
                'initialization_and_inference_seconds':round(time.perf_counter()-before,3)})
        finally:extractor.close()
    print(json.dumps(checks,indent=2))


if __name__=='__main__':main()
