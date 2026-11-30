import math
from pathlib import Path
import platform
import statistics
import time
import cv2
import numpy as np
from .detectors import Detector

def retrieval_metrics(ranked,relevant,k=10):
    if k<=0 or len(ranked)!=len(set(ranked)): raise ValueError('Invalid k or duplicate IDs')
    relevant=set(relevant);hits=[int(fid in relevant) for fid in ranked[:k]]
    dcg=sum(hit/math.log2(i+2) for i,hit in enumerate(hits))
    ideal=sum(1/math.log2(i+2) for i in range(min(k,len(relevant))))
    return {f'precision@{k}':sum(hits)/k,f'recall@{k}':sum(hits)/len(relevant) if relevant else 0.,'reciprocal_rank':next((1/(i+1) for i,h in enumerate(hits) if h),0.),f'ndcg@{k}':dcg/ideal if ideal else 0.}

def evaluate_retrieval(db,cases,k=10,semantic=None):
    reports=[]
    for case in cases:
        if not case['relevant_ids']: raise ValueError('Score no-match questions separately')
        started=time.perf_counter()
        rows=semantic.search(limit=k,**case['query']) if semantic else db.search(limit=k,**case['query'])
        latency=(time.perf_counter()-started)*1000
        reports.append({'name':case['name'],'latency_ms':latency,'ranking':[r['id'] for r in rows],**retrieval_metrics([r['id'] for r in rows],case['relevant_ids'],k)})
    if not reports: raise ValueError('No queries')
    fields=['latency_ms',f'precision@{k}',f'recall@{k}','reciprocal_rank',f'ndcg@{k}']
    return {'queries':reports,'mean':{f:statistics.mean(r[f] for r in reports) for f in fields}}

def synchronize():
    import torch
    if torch.cuda.is_available(): torch.cuda.synchronize()

def benchmark(name,annotation_file,image_dir,device='cpu',warmup=3):
    from pycocotools.coco import COCO
    from pycocotools.cocoeval import COCOeval
    import psutil
    import torch
    from importlib.metadata import version
    coco=COCO(str(annotation_file));ids=sorted(coco.imgs)
    if not ids: raise ValueError('No evaluation images')
    categories={c['name'].casefold():cid for cid,c in coco.cats.items()}
    model=Detector(name,device,confidence=0.001)
    first=cv2.imread(str(Path(image_dir)/coco.imgs[ids[0]]['file_name']))
    if first is None: raise ValueError('Missing first evaluation image')
    for _ in range(warmup): model.predict(first)
    synchronize()
    if torch.cuda.is_available(): torch.cuda.reset_peak_memory_stats()
    predictions,times,rss,cpu=[],[],[],[]
    process=psutil.Process();process.cpu_percent()
    for fid in ids:
        image=cv2.imread(str(Path(image_dir)/coco.imgs[fid]['file_name']))
        if image is None: raise ValueError(f'Missing image {fid}')
        synchronize();started=time.perf_counter()
        detections=model.predict(image)
        synchronize();times.append((time.perf_counter()-started)*1000)
        rss.append(process.memory_info().rss/1024**2);cpu.append(process.cpu_percent())
        for d in detections:
            if d.label.casefold() not in categories: continue
            x1,y1,x2,y2=d.box
            predictions.append({'image_id':fid,'category_id':categories[d.label.casefold()],'bbox':[x1,y1,x2-x1,y2-y1],'score':d.confidence})
    if predictions: detected=coco.loadRes(predictions)
    else:
        detected=COCO();detected.dataset={'images':list(coco.imgs.values()),'categories':list(coco.cats.values()),'annotations':[]};detected.createIndex()
    evaluator=COCOeval(coco,detected,'bbox');evaluator.params.imgIds=ids
    evaluator.evaluate();evaluator.accumulate();evaluator.summarize()
    return {'model':name,'device':device,'platform':platform.platform(),'python':platform.python_version(),'versions':{p:version(p) for p in ['torch','ultralytics' if name=='yolo26n' else 'rfdetr','opencv-python']},'images':len(ids),'confidence_floor':0.001,'warmup':warmup,'map50_95':float(evaluator.stats[0]),'map50':float(evaluator.stats[1]),'ap_small':float(evaluator.stats[3]),'mean_inference_ms':statistics.mean(times),'p95_inference_ms':float(np.percentile(times,95)),'inference_fps':1000/statistics.mean(times),'sampled_peak_process_ram_mb':max(rss),'mean_process_cpu_percent':statistics.mean(cpu),'peak_torch_allocated_mb':torch.cuda.max_memory_allocated()/1024**2 if device!='cpu' and torch.cuda.is_available() else None,'predictions':predictions,'notes':'Native input settings. Synchronized model API timing includes preprocessing/postprocessing, excludes image decoding. CPU may exceed 100% on multicore. RAM is sampled; GPU metric is PyTorch allocation, not total VRAM.'}
