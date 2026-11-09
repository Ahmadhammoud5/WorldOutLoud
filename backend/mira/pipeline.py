from collections import Counter
from datetime import datetime
import math
import time
import cv2
from .processing import FrameSelector

def timestamp(value):
    dt=datetime.fromisoformat(value.replace('Z','+00:00'))
    if dt.tzinfo is None: raise ValueError('Include a timezone, e.g. 2026-11-09T10:00:00+02:00')
    return dt.timestamp()

class Pipeline:
    def __init__(self,database,detector=None,selector=None,ocr=None):
        self.db,self.detector=database,detector
        self.selector,self.ocr=selector or FrameSelector(),ocr

    def ingest(self,frame,captured_at,stream='camera',source_offset=None):
        image,meta=self.selector.prepare(frame,captured_at)
        if image is None: return {'stored':False,'reason':meta['reason']}
        detections=self.detector.predict(image) if self.detector else []
        text=self.ocr(image) if self.ocr else ''
        fid=self.db.add(image,captured_at,stream,meta,detections,self.detector.name if self.detector else 'none',text,source_offset=source_offset)
        self.selector.commit(captured_at,meta)
        return {'stored':True,'id':fid,'reason':meta['reason']}

    def video(self,source,stream='camera',started_at=None,max_frames=None):
        cap=cv2.VideoCapture(int(source) if str(source).isdigit() else source)
        if not cap.isOpened(): raise ValueError('Cannot open video source')
        counts=Counter();fps=cap.get(cv2.CAP_PROP_FPS)
        if started_at is not None and (not math.isfinite(fps) or fps<=0):
            cap.release();raise ValueError('Recorded video needs valid FPS')
        try:
            index=0
            while max_frames is None or index<max_frames:
                ok,frame=cap.read()
                if not ok: break
                offset=index/fps if started_at is not None else None
                captured=started_at+offset if offset is not None else time.time()
                result=self.ingest(frame,captured,stream,offset)
                counts['read']+=1;counts['stored' if result['stored'] else result['reason']]+=1
                index+=1
        finally: cap.release()
        return dict(counts)
