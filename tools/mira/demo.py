import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
import numpy as np
from backend.mira.database import Database
from backend.mira.pipeline import Pipeline
from backend.mira.evaluation import evaluate_retrieval
path=Path(sys.argv[1] if len(sys.argv)>1 else 'data/mira/demo.sqlite')
if path.exists(): raise SystemExit('Demo database already exists; keep it or choose a fresh path.')
db=Database(path)
try:
    rng=np.random.default_rng(17);pipeline=Pipeline(db)
    first=pipeline.ingest(rng.integers(0,256,(240,320,3),dtype=np.uint8),10,'demo')['id']
    second=pipeline.ingest(rng.integers(0,256,(240,320,3),dtype=np.uint8),20,'demo')['id']
    db.enrich(second,ocr_text='Meeting Room 204')
    with db.connection:
        db.connection.execute('INSERT INTO objects(frame_id,label,confidence,x1,y1,x2,y2) VALUES(?,?,?,?,?,?,?)',(first,'chair',1.,1.,1.,50.,50.))
    cases=[{'name':'chair','query':{'objects':['chair']},'relevant_ids':[first]},{'name':'sign','query':{'text':'Room 204'},'relevant_ids':[second]}]
    Path('data/mira').mkdir(parents=True,exist_ok=True)
    Path('data/mira/demo_queries.json').write_text(json.dumps(cases),encoding='utf-8')
    report=evaluate_retrieval(db,cases,k=1)
    Path('data/mira').mkdir(parents=True,exist_ok=True)
    Path('data/mira/SYNTHETIC_DEMO_RESULTS.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report,indent=2))
finally: db.close()
