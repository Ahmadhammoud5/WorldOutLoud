import unittest
import numpy as np
from backend.mira.processing import FrameSelector,Config
from backend.mira.database import Database
from backend.mira.detectors import Detection
from backend.mira.pipeline import Pipeline,timestamp
from backend.mira.evaluation import retrieval_metrics

class CoreTests(unittest.TestCase):
    def setUp(self):
        self.db=Database(':memory:')
        self.image=np.random.default_rng(42).integers(0,256,(160,240,3),dtype=np.uint8)
        self.meta={'blur_score':100.,'brightness':80.,'enhanced':False}
    def tearDown(self): self.db.close()
    def test_selection_rejection_and_heartbeat(self):
        selector=FrameSelector()
        self.assertEqual(selector.prepare(np.zeros_like(self.image),0)[1]['reason'],'blur')
        frame,meta=selector.prepare(self.image,1);self.assertIsNotNone(frame);selector.commit(1,meta)
        self.assertEqual(selector.prepare(self.image,1.5)[1]['reason'],'interval')
        self.assertEqual(selector.prepare(self.image,3)[1]['reason'],'duplicate')
        self.assertEqual(selector.prepare(self.image,20)[1]['reason'],'heartbeat')
    def test_brightness_and_pipeline(self):
        pipeline=Pipeline(self.db,selector=FrameSelector(Config(blur_threshold=1)))
        result=pipeline.ingest(self.image//6,100)
        self.assertTrue(result['stored'])
        self.assertEqual(self.db.connection.execute('SELECT enhanced FROM frames').fetchone()[0],1)
        self.assertEqual(self.db.image(result['id']).shape,self.image.shape)
    def test_combined_retrieval_unicode_literal_and_injection(self):
        fid=self.db.add(self.image,100,'phone',self.meta,[Detection('chair',.9,[1,2,30,40])],ocr_text='\u00c9tage 2 \u063a\u0631\u0641\u0629 100%')
        self.db.add(self.image,200,'phone',self.meta,ocr_text='Other')
        self.assertEqual([r['id'] for r in self.db.search(start=90,end=110,objects=['CHAIR'],text='\u00e9tage')],[fid])
        self.assertEqual(len(self.db.search(text='\u063a\u0631\u0641\u0629')),1)
        self.assertEqual(len(self.db.search(text='%')),1)
        self.assertEqual(self.db.search(objects=["chair' OR 1=1 --"]),[])
        self.db.enrich(fid,caption='Door');self.assertEqual(len(self.db.search(text='door')),1)
    def test_retention_cascades(self):
        fid=self.db.add(self.image,100,'phone',self.meta,[Detection('chair',.9,[1,2,30,40])])
        self.db.connection.execute('INSERT INTO embeddings VALUES(?,?,?,?)',(fid,'test',b'abcd',1));self.db.connection.commit()
        self.assertEqual(self.db.prune(101),1)
        for table in ['frames','objects','embeddings']:
            self.assertEqual(self.db.connection.execute('SELECT count(*) FROM '+table).fetchone()[0],0)
    def test_metrics_and_timezones(self):
        m=retrieval_metrics([9,2,3],[2,3,4],3)
        self.assertAlmostEqual(m['precision@3'],2/3);self.assertAlmostEqual(m['recall@3'],2/3);self.assertEqual(m['reciprocal_rank'],.5)
        self.assertEqual(timestamp('2026-11-09T10:00:00+02:00'),timestamp('2026-11-09T08:00:00Z'))
        with self.assertRaises(ValueError): timestamp('2026-11-09T10:00:00')
    def test_failed_write_does_not_commit_selector(self):
        pipeline=Pipeline(self.db);original=self.db.add
        def fail(*a,**kw): raise RuntimeError('write failed')
        self.db.add=fail
        with self.assertRaises(RuntimeError): pipeline.ingest(self.image,1)
        self.assertIsNone(pipeline.selector.last_time)
        self.db.add=original;self.assertTrue(pipeline.ingest(self.image,1)['stored'])
    def test_atomic_detection_failure(self):
        import sqlite3
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.add(self.image,100,'phone',self.meta,[Detection('chair',1.5,[1,2,30,40])])
        self.assertEqual(self.db.search(),[])

if __name__=='__main__': unittest.main()
