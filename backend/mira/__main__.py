import argparse
import json
from pathlib import Path
from .database import Database
from .pipeline import Pipeline,timestamp

def emit(value): print(json.dumps(value,indent=2,ensure_ascii=False))

def main():
    p=argparse.ArgumentParser(description='Mira computer vision and multimedia memory')
    p.add_argument('--db', '--dbname', dest='db', default=None,
                   help='PostgreSQL database name; defaults to POSTGRES_DB/.env. SQLite paths are unsupported.')
    sub=p.add_subparsers(dest='command',required=True)
    q=sub.add_parser('ingest');q.add_argument('source');q.add_argument('--stream',default='camera');q.add_argument('--started-at',type=timestamp);q.add_argument('--max-frames',type=int);q.add_argument('--detector',choices=['none','yolo26n','rfdetr-nano'],default='none');q.add_argument('--device',default='cpu')
    for command in ['search','semantic-search']:
        q=sub.add_parser(command);q.add_argument('--text',default='');q.add_argument('--start',type=timestamp);q.add_argument('--end',type=timestamp);q.add_argument('--stream');q.add_argument('--limit',type=int,default=20)
        if command=='search': q.add_argument('--object',action='append',default=[],dest='objects')
    q=sub.add_parser('export');q.add_argument('id',type=int);q.add_argument('output')
    q=sub.add_parser('enrich');q.add_argument('id',type=int);q.add_argument('--text');q.add_argument('--caption')
    q=sub.add_parser('prune');q.add_argument('--before',required=True,type=timestamp)
    sub.add_parser('semantic-index')
    q=sub.add_parser('evaluate-retrieval');q.add_argument('cases');q.add_argument('--k',type=int,default=10);q.add_argument('--semantic',action='store_true')
    q=sub.add_parser('benchmark');q.add_argument('--model',required=True,choices=['yolo26n','rfdetr-nano']);q.add_argument('--annotations',required=True);q.add_argument('--images',required=True);q.add_argument('--device',default='cpu');q.add_argument('--output',required=True)
    args=p.parse_args()
    if args.db and (args.db.endswith(('.sqlite', '.sqlite3', '.db')) or '/' in args.db or '\\' in args.db):
        p.error('--db now accepts a PostgreSQL database name, not a SQLite file path')
    if args.command.startswith('semantic-') or getattr(args, 'semantic', False):
        from .semantic import SEMANTIC_DISABLED
        p.error(SEMANTIC_DISABLED)
    if args.command=='benchmark':
        from .evaluation import benchmark
        report=benchmark(args.model,args.annotations,args.images,args.device)
        Path(args.output).parent.mkdir(parents=True,exist_ok=True);Path(args.output).write_text(json.dumps(report,indent=2),encoding='utf-8')
        emit({k:v for k,v in report.items() if k!='predictions'});return
    db=Database(dbname=args.db)
    try:
        if args.command=='ingest':
            from .detectors import Detector
            detector=Detector(args.detector,args.device) if args.detector!='none' else None
            emit(Pipeline(db,detector).video(args.source,args.stream,args.started_at,args.max_frames))
        elif args.command=='search': emit(db.search(args.start,args.end,args.objects,args.text,args.stream,args.limit))
        elif args.command=='export':
            import cv2
            if not cv2.imwrite(args.output,db.image(args.id)): raise ValueError('Cannot write image')
        elif args.command=='enrich': db.enrich(args.id,args.text,args.caption);emit({'updated':args.id})
        elif args.command=='prune': emit({'deleted':db.prune(args.before)})
        elif args.command.startswith('semantic-'):
            from .semantic import SemanticSearch
            engine=SemanticSearch(db)
            emit({'indexed':engine.index()} if args.command=='semantic-index' else engine.search(args.text,args.limit,args.start,args.end,args.stream))
        elif args.command=='evaluate-retrieval':
            from .evaluation import evaluate_retrieval
            from .semantic import SemanticSearch
            emit(evaluate_retrieval(db,json.loads(Path(args.cases).read_text(encoding='utf-8')),args.k,SemanticSearch(db) if args.semantic else None))
    finally: db.close()

if __name__=='__main__': main()
