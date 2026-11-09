import sqlite3
from pathlib import Path
import cv2
import numpy as np

class Database:
    def __init__(self,path='data/mira.sqlite'):
        if str(path) != ':memory:':
            Path(path).parent.mkdir(parents=True,exist_ok=True)
        self.connection=sqlite3.connect(path)
        self.connection.row_factory=sqlite3.Row
        self.connection.executescript(Path(__file__).with_name('schema.sql').read_text())
        self.connection.create_function('unicode_fold',1,str.casefold)

    def close(self):
        self.connection.close()

    def add(self,image,captured_at,stream,meta,detections=(),detector='none',ocr_text='',caption='',source_offset=None):
        ok,encoded=cv2.imencode('.jpg',image)
        if not ok: raise ValueError('JPEG encoding failed')
        with self.connection:
            cursor=self.connection.execute('INSERT INTO frames(stream,captured_at,source_offset,image,width,height,blur_score,brightness,enhanced,detector,caption,ocr_text) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',(stream,captured_at,source_offset,encoded.tobytes(),image.shape[1],image.shape[0],meta['blur_score'],meta['brightness'],int(meta['enhanced']),detector,caption,ocr_text))
            fid=cursor.lastrowid
            for d in detections:
                self.connection.execute('INSERT INTO objects(frame_id,label,confidence,x1,y1,x2,y2) VALUES(?,?,?,?,?,?,?)',(fid,d.label.casefold(),d.confidence,*d.box))
        return fid

    def search(self,start=None,end=None,objects=(),text='',stream=None,limit=20):
        if not 1 <= limit <= 1000: raise ValueError('limit must be 1..1000')
        clauses,params=[],[]
        for op,value in [('>=',start),('<=',end)]:
            if value is not None:
                clauses.append('f.captured_at '+op+' ?');params.append(value)
        if stream is not None:
            clauses.append('f.stream=?');params.append(stream)
        for label in objects:
            clauses.append('EXISTS(SELECT 1 FROM objects o WHERE o.frame_id=f.id AND o.label=?)');params.append(label.casefold())
        if text:
            clauses.append('(instr(unicode_fold(f.ocr_text),?)>0 OR instr(unicode_fold(f.caption),?)>0)');params.extend([text.casefold(),text.casefold()])
        where=' WHERE '+' AND '.join(clauses) if clauses else ''
        rows=self.connection.execute('SELECT f.id,f.stream,f.captured_at,f.source_offset,f.width,f.height,f.detector,f.ocr_text,f.caption FROM frames f'+where+' ORDER BY f.captured_at DESC,f.id DESC LIMIT ?',[*params,limit]).fetchall()
        results=[]
        for row in rows:
            item=dict(row)
            item['objects']=[dict(o) for o in self.connection.execute('SELECT label,confidence,x1,y1,x2,y2 FROM objects WHERE frame_id=?',(row['id'],))]
            results.append(item)
        return results

    def image(self,frame_id):
        row=self.connection.execute('SELECT image FROM frames WHERE id=?',(frame_id,)).fetchone()
        if row is None: raise KeyError(frame_id)
        return cv2.imdecode(np.frombuffer(row[0],np.uint8),cv2.IMREAD_COLOR)

    def enrich(self,frame_id,ocr_text=None,caption=None):
        with self.connection:
            for column,value in [('ocr_text',ocr_text),('caption',caption)]:
                if value is not None:
                    cursor=self.connection.execute('UPDATE frames SET '+column+'=? WHERE id=?',(value,frame_id))
                    if cursor.rowcount != 1: raise KeyError(frame_id)

    def prune(self,before):
        with self.connection:
            count=self.connection.execute('DELETE FROM frames WHERE captured_at < ?',(before,)).rowcount
        self.connection.execute('VACUUM')
        return count
