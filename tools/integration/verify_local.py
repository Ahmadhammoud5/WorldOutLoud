"""Focused real checks on existing PostgreSQL in a disposable UUID schema.

Uses the actual app/TLS/Whisper/Qwen and generated pixels (or, with --webcam, real
camera pixels captured in memory), plus existing consented audio. Optional
installed Chrome uses explicitly synthetic camera devices; --hands-free feeds the
consented recording as Chrome's synthetic microphone. Does not stop the user's
server, reset a database, download models, print media, or claim accuracy.
"""
import argparse
from io import BytesIO
import json
import os
from pathlib import Path
import secrets
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from uuid import uuid4

import cv2
import httpx
import numpy as np
from PIL import Image, ImageDraw
from psycopg import sql
import truststore

from backend.mira.database import Database
from backend.integration.local import launch_code

ROOT=Path(__file__).resolve().parents[2]


def serve(port):
    from backend.integration.storage import SessionDatabase
    from backend.integration.service import IntegrationService, SessionWorker
    import backend.integration.service as module
    schema=os.environ['WOL_SMOKE_SCHEMA']
    if not schema.startswith('wol_smoke_') or not schema.removeprefix('wol_smoke_').isalnum():
        raise RuntimeError('Invalid isolated smoke schema')
    class IsolatedDatabase(SessionDatabase):
        def __init__(self):
            super().__init__()
            self.connection.execute(sql.SQL('SET search_path TO {}').format(sql.Identifier(schema)))
            self.connection.execute((ROOT/'backend/mira/schema.sql').read_text())
            self.connection.execute((ROOT/'backend/integration/schema.sql').read_text())
    original=IntegrationService
    module.IntegrationService=lambda settings:original(settings,lambda value:SessionWorker(value,database_factory=IsolatedDatabase))
    import uvicorn
    uvicorn.run('backend.main:app',host='127.0.0.1',port=port,workers=1,proxy_headers=False,
                access_log=False,log_level='error',ssl_certfile=str(ROOT/'data/tls/desktop-cert.pem'),
                ssl_keyfile=str(ROOT/'data/tls/desktop-key.pem'))


HANDS_FREE=r"""(async()=>{
  location.hash='#local=LAUNCH_CODE';
  const sleep=ms=>new Promise(r=>setTimeout(r,ms));
  const wait=async(test,ms)=>{for(let i=0;i<ms/100;i++){if(test())return true;await sleep(100);}return false;};
  // Count real assistant requests and their overlap (feedback/duplicate detection).
  const original=window.fetch;let asks=0,inFlight=0,maxInFlight=0;const statuses=[],askTimes=[],voiceLog=[];
  window.fetch=async(input,init)=>{const ask=String(input).endsWith('/assistant/ask');
    if(ask){asks++;inFlight++;maxInFlight=Math.max(maxInFlight,inFlight);}
    const sent=performance.now();
    try{const r=await original(input,init);if(ask){statuses.push(r.status);
      // Server stage times and model placement reported with each answer (no transcript text).
      // Streamed answers (NDJSON): the last line carries the normal response plus first-sentence timing.
      if(r.ok)r.clone().text().then(t=>{const streamed=(r.headers.get('Content-Type')||'').includes('ndjson');
        const last=streamed?JSON.parse(t.trim().split(String.fromCharCode(10)).at(-1)):null,a=streamed?last.response:JSON.parse(t);
        askTimes.push({at:Date.now()/1000,ms:Math.round(performance.now()-sent),stt:a.transcription_seconds,retrieval:a.retrieval_seconds,
        answer:a.answering_seconds,total:a.total_seconds,whisper:a.speech_device,model:a.speech_model,parts:a.speech_breakdown,qwen_gpu:a.vision_gpu_fraction,
        language:a.language,source:a.answer_source,streamed,phrases:last?.phrases,first_phrase_s:last?.first_phrase_seconds,vision:a.vision_breakdown,prepared:a.evidence_prepared,age:a.evidence_age_seconds,words:(a.answer||'').split(/\s+/).length});}).catch(()=>{});}
      return r;}finally{if(ask)inFlight--;}};
  const diagText=label=>[...document.querySelectorAll('.wl-diag dt')].find(d=>d.textContent===label)?.nextElementSibling?.textContent;
  const voiceSampler=setInterval(()=>{const v=diagText('Last spoken reply (ms)');if(v&&v!=='—'&&(!voiceLog.length||voiceLog.at(-1).text!==v))voiceLog.push({t:Math.round(performance.now()),text:v.slice(0,400)});},200);
  // Header language switch before starting: interface, warnings, OCR and speech hint.
  if('SPEECH_LANGUAGE'!=='auto')document.querySelector('.wl-lang input[value=SPEECH_LANGUAGE]')?.click();
  await sleep(300);
  document.querySelector('.wl-consent input').click();await sleep(100);
  document.querySelector('.wl-big-start').click();
  // Optional: hide the camera preview (no on-device face detection in the page).
  if(HIDE_PREVIEW){await wait(()=>!!document.querySelector('.wl-camera-head button[aria-expanded="true"]'),15000);document.querySelector('.wl-camera-head button[aria-expanded="true"]')?.click();}
  const phases=new Set(),answers=[];
  const started=performance.now();
  while(performance.now()-started<MAX_MS&&answers.length<MAX_ANSWERS){
    phases.add(document.querySelector('.wl-phase strong')?.textContent);
    const a=[...document.querySelectorAll('.wl-ai')].at(-1)?.textContent;
    const p=document.querySelector('.wl-meta')?.textContent||'';
    if(a&&(!answers.length||answers[answers.length-1].key!==a+p))answers.push({key:a+p,live:/Live camera view/.test(p),model:(p.match(/Heard by (Whisper \w+)/)||[])[1]||null,notice:[...document.querySelectorAll('.wl-conversation .wl-note')].map(n=>n.textContent.slice(0,90)).join(' | ')||null,hint:document.querySelector('main')?.getAttribute('lang')});
    await sleep(100);
  }
  const thirdFinished=answers.length>=MAX_ANSWERS&&await wait(()=>document.querySelector('.wl-phase strong')?.textContent==='Listening',60000);
  phases.add(document.querySelector('.wl-phase strong')?.textContent);
  const diag=label=>[...document.querySelectorAll('.wl-diag dt')].find(d=>d.textContent===label)?.nextElementSibling?.textContent;
  const result={syntheticCamera:true,syntheticMicrophoneFile:true,asks,maxConcurrentAsks:maxInFlight,statuses,
    answers:answers.length,allLive:answers.every(a=>a.live),speechModels:answers.map(a=>a.model),answerDetails:answers.map(a=>({model:a.model,notice:a.notice,hint:a.hint})),phases:[...phases].filter(Boolean),
    voice:diag('Playback voice'),speechLanguage:'SPEECH_LANGUAGE',
    speech:diag('Speech output'),listener:diag('Listener'),
    elapsedForThreeAnswersSeconds:Math.round((performance.now()-started)/100)/10,
    askTimes,voiceLog,models:diag('Models (GPU / CPU)'),preview:diag('Camera preview'),
    thirdPlaybackFinished:thirdFinished&&diag('Speech output')==='Finished speaking',
    manualCredentials:!!document.querySelector('input[type=password]')};
  document.querySelector('.wl-big-stop')?.click();
  await wait(()=>!!document.querySelector('.wl-big-start'),15000);
  result.stopped=!document.querySelector('video');result.stopRestoresStart=!!document.querySelector('.wl-big-start');
  return result;
})()"""


def hands_free(env,origin,language='en'):
    """Chrome with synthetic camera and the consented recording as a looping synthetic microphone."""
    import av
    import wave
    directory=Path(tempfile.mkdtemp(prefix='wol-fake-mic-'))
    try:
        samples=[]
        if os.environ.get('WOL_HF_QUESTION'):
            # SYNTHETIC question text (e.g. a description request that yields a multi-sentence answer).
            # "Question|Follow-up" alternates the two on the looping microphone (follow-up context).
            sources=[]
            for question in os.environ['WOL_HF_QUESTION'].split('|'):
                if language=='en':sources.append(BytesIO(windows_speech(question)))
                else:
                    from backend.integration.speech import LocalSpeech
                    sources.append(BytesIO(LocalSpeech().synthesize(question,language)[0]))
            source=sources[0]
        elif language in ('fr','ar'):
            # SYNTHETIC Piper question; not human/dialect speech.
            from backend.integration.speech import LocalSpeech
            audio,_=LocalSpeech().synthesize({'fr':'Quelle est la couleur du cercle ?','ar':'ماذا يوجد أمامي الآن؟'}[language],language)
            source=BytesIO(audio)
        else:source=str(ROOT/'tests/audio/english.m4a')
        pad=np.zeros(48000*3,np.int16)  # pauses so automatic end-of-speech can trigger
        for index,item in enumerate(sources if os.environ.get('WOL_HF_QUESTION') else [source]):
            if index:samples.extend([pad,pad])
            with av.open(item) as container:
                resampler=av.AudioResampler(format='s16',layout='mono',rate=48000)
                for frame in container.decode(audio=0):
                    for out in resampler.resample(frame):samples.append(out.to_ndarray().reshape(-1))
        speech=np.concatenate(samples).astype(np.int16)
        wav=directory/'microphone.wav'
        with wave.open(str(wav),'wb') as out:
            out.setnchannels(1);out.setsampwidth(2);out.setframerate(48000)
            out.writeframes(np.concatenate([pad,speech,pad]).tobytes())
        browserenv=env.copy();browserenv.update(WOL_BROWSER_ORIGIN=origin,WOL_BROWSER_FAKE_MEDIA='1',WOL_BROWSER_FAKE_AUDIO=str(wav),
            WOL_BROWSER_EXPRESSION=HANDS_FREE.replace('LAUNCH_CODE',launch_code(env['WOL_API_KEY'],origin)).replace('SPEECH_LANGUAGE',language)
            .replace('HIDE_PREVIEW','true' if os.environ.get('WOL_HF_HIDE_PREVIEW')=='1' else 'false')
            .replace('MAX_ANSWERS',os.environ.get('WOL_HF_ANSWERS','3')).replace('MAX_MS',str(int(float(os.environ.get('WOL_HF_SECONDS','150'))*1000))))
        if os.environ.get('WOL_HF_VIDEO'):
            # A prerecorded camera file instead of Chrome's synthetic pattern (e.g. faces and objects).
            browserenv.pop('WOL_BROWSER_FAKE_MEDIA',None);browserenv['WOL_BROWSER_FAKE_VIDEO']=os.environ['WOL_HF_VIDEO']
        result=subprocess.run(['node','tools/integration/browser_probe.mjs'],env=browserenv,cwd=ROOT,capture_output=True,
                              timeout=float(os.environ.get('WOL_HF_SECONDS','150'))+150)
        if result.returncode:raise RuntimeError('Installed Chrome hands-free probe failed.')
        text=result.stdout.decode('utf-8',errors='replace');print(text)
        # First JSON object is the sanitized page result; the second is console/network diagnostics.
        return json.loads(text[:text.index('\n}')+2])
    finally:
        for item in directory.iterdir():item.unlink()
        directory.rmdir()


RETRIEVAL_SIGNS=['ROOM 101 LIBRARY','ROOM 204 COMPUTER LAB','EXIT STAIRS','SALLE 310 CAFETERIA','ROOM 412 PRINTERS']
# (language, spoken question, expected sign index or None for "never shown"). SYNTHETIC speech.
RETRIEVAL_QUESTIONS=[
    ('en','What did the sign for room 204 say?',1),
    ('en','And the room number?',('follow',1)),   # follow-up: same stored sign, just the number
    ('en','Earlier, what did the room 101 sign say?',0),
    ('en','What was written on the previous sign?',4),
    ('en','What did the sign for room 999 say?',None),
    ('fr','Que disait le panneau de la salle 310 ?',3),
    ('fr','Et le numéro ?',('follow',3)),
    ('fr','Que disait le panneau précédent ?',4),
    ('ar','ماذا كان مكتوبا على لافتة الغرفة 204؟',1),
    ('ar','وما هو الرقم؟',('follow',1)),   # one-word "والرقم؟" was misheard by Whisper in the synthetic voice
    ('ar','ماذا كان مكتوبا على اللافتة السابقة؟',4),
]


def windows_speech(text):
    """Installed Windows English voice to WAV bytes (synthetic test speech)."""
    import base64
    script=("Add-Type -AssemblyName System.Speech;$s=[System.Speech.Synthesis.SpeechSynthesizer]::new();"
            "$m=[IO.MemoryStream]::new();$s.SetOutputToWaveStream($m);"
            f"$s.Speak([Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{base64.b64encode(text.encode()).decode()}')));"
            "$s.Dispose();[Convert]::ToBase64String($m.ToArray())")
    result=subprocess.run(['powershell','-NoProfile','-NonInteractive','-EncodedCommand',base64.b64encode(script.encode('utf-16le')).decode()],
                          capture_output=True,check=True,timeout=60,creationflags=subprocess.CREATE_NO_WINDOW)
    return base64.b64decode(result.stdout.strip())


def retrieval(client,require,prefix,auth):
    """Search-quality check: show distinct signs, then ask spoken memory questions."""
    from backend.integration.speech import LocalSpeech
    sequence=0;stored=[];uploads=[]
    for index,text in enumerate(RETRIEVAL_SIGNS):
        image=Image.new('RGB',(960,540),(235-index*20,240,225+index*5));draw=ImageDraw.Draw(image)
        draw.rectangle((60,150,900,390),fill='white',outline='black',width=6)
        draw.text((100,230),text,fill='black',font_size=64)
        output=BytesIO();image.save(output,'JPEG',quality=90);jpeg=output.getvalue()
        for _ in range(3):  # a few live samples per sign, ~1 s apart, like the browser
            sequence+=1
            reply=client.post(prefix+'/frames',headers=auth,files={'image':('sign.jpg',jpeg,'image/jpeg')},
                              data={'sequence':sequence,'sampled_at':time.time()})
            if reply.status_code==200 and reply.json()['stored']:stored.append(index)
            uploads.append((index,reply.status_code,reply.json().get('reason') if reply.status_code==200 else None))
            time.sleep(1.1)
    speech=LocalSpeech();results=[]
    for language,question,expected in RETRIEVAL_QUESTIONS:
        clip=windows_speech(question) if language=='en' else speech.synthesize(question,language)[0]
        before=time.perf_counter()
        reply=client.post(prefix+'/assistant/ask',headers=auth,files={'audio':('synthetic.wav',clip,'audio/wav')},
                          data={'mode':'auto','language_hint':language})
        if isinstance(expected,tuple):
            # Follow-up: must re-read the sign cited just before (historical) and say its number.
            from backend.integration.memory import normalized
            number=RETRIEVAL_SIGNS[expected[1]].split()[1]
            item={'language':language,'expected':f'follow-up: {number}','status':reply.status_code,'seconds':round(time.perf_counter()-before,2)}
            if reply.status_code==200:
                answer=reply.json()
                item.update(mode=answer['evidence_mode'],source=answer.get('answer_source'),transcript=answer['question'],answer=answer['answer'])
                item['correct']=answer['evidence_mode']=='historical' and answer.get('answer_source')=='memory_follow_up' and number in normalized(answer['answer'])
            else:item['correct']=False
            results.append(item);continue
        item={'language':language,'expected':None if expected is None else RETRIEVAL_SIGNS[expected],'status':reply.status_code,
              'seconds':round(time.perf_counter()-before,2)}
        if reply.status_code==200:
            answer=reply.json();ocr=((answer.get('perception') or {}).get('ocr_text') or '').upper()
            chosen=next((sign for sign in RETRIEVAL_SIGNS if sign.split()[1] in ocr),None) if answer['evidence_mode']=='historical' else 'CURRENT VIEW'
            item.update(mode=answer['evidence_mode'],chosen=chosen,speech_model=answer.get('speech_model'),
                        transcript=answer['question'],answer_mentions_key=expected is not None and RETRIEVAL_SIGNS[expected].split()[1] in answer['answer'])
            item['source']=answer.get('answer_source')
            # Never shown: the spoken "I don't remember seeing a sign like that" (status 200) is correct.
            item['correct']=(expected is not None and chosen==RETRIEVAL_SIGNS[expected]) or (expected is None and item['source']=='memory_not_recorded')
        else:item['correct']=expected is None and reply.status_code==404
        results.append(item)
    return {'material':'SYNTHETIC rendered signs and synthetic speech (Windows English voice, Piper fr/ar)',
            'signs_stored':sorted(set(stored)),'uploads':uploads,'questions':len(results),'correct':sum(r['correct'] for r in results),
            'answers_mentioning_expected_key':sum(bool(r.get('answer_mentions_key')) for r in results),'results':results}


BROWSER_MONITOR=r"""(async()=>{
  location.hash='#local=LAUNCH_CODE';
  const sleep=ms=>new Promise(r=>setTimeout(r,ms));
  const wait=async(test,ms)=>{for(let i=0;i<ms/100;i++){if(test())return true;await sleep(100);}return false;};
  const started=performance.now(),at=()=>Math.round(performance.now()-started)/1000;
  const frames=[],speech=[],statuses={},asks=[],listenerLog=[],previewLog=[],maskSamples=[];
  if(MASK_AUDIT){
    // Reads the DISPLAYED preview canvas 4x/s: frame barcode, masked cells (160x90 bits: 8x8 blocks whose fine
    // detail is gone, i.e. privacy-blurred or solid; evaluate_preview_masks.smooth_blocks) and the mask sources
    // the preview drew. Masked pixels only; nothing leaves this machine.
    setInterval(()=>{const c=document.querySelector('canvas.wl-preview');
      if(!c||c.hidden||!c.width){maskSamples.push({t:at(),live:false});return;}
      const ctx=c.getContext('2d');const row=ctx.getImageData(0,c.height-8,300,1).data;
      const bar=[...Array(15)].map((_,b)=>{const x=b*20+10;return Math.round((row[x*4]+row[x*4+1]+row[x*4+2])/3);});
      const W=c.width,H=c.height,px=ctx.getImageData(0,0,W,H).data,g=new Float32Array(W*H);const bytes=new Uint8Array(1800);
      for(let i=0;i<W*H;i++)g[i]=0.299*px[i*4]+0.587*px[i*4+1]+0.114*px[i*4+2];
      const bw=W/160,bh=H/90;
      for(let i=0;i<14400;i++){const x0=Math.floor((i%160)*bw),y0=Math.floor(Math.floor(i/160)*bh);let s=0,n=0;
        for(let y=Math.max(1,y0);y<Math.min(H-1,y0+bh);y++)for(let x=Math.max(1,x0);x<Math.min(W-1,x0+bw);x++){const k=y*W+x;
          s+=Math.abs(4*g[k]-g[k-1]-g[k+1]-g[k-W]-g[k+W]);n++;}
        if(n&&s/n<1.5)bytes[i>>3]|=128>>(i&7);}
      let bin='';bytes.forEach(v=>bin+=String.fromCharCode(v));
      maskSamples.push({t:at(),live:true,bar,mask:btoa(bin),masks:JSON.parse(c.dataset.masks||'[]'),motion:JSON.parse(c.dataset.motion||'null'),fps:Number(c.dataset.fps||0)});},250);
  }
  const previewSampler=setInterval(()=>{const d=[...document.querySelectorAll('.wl-diag dt')].find(x=>x.textContent==='Camera preview')?.nextElementSibling?.textContent;if(d)previewLog.push({t:at(),text:d.slice(0,400)});},1000);
  const sampler=setInterval(()=>{const l=[...document.querySelectorAll('.wl-diag dt')].find(d=>d.textContent==='Listener')?.nextElementSibling?.textContent;
    const p=document.querySelector('.wl-phase strong')?.textContent;const key=(l||'?')+'/'+(p||'?');if(!listenerLog.length||listenerLog.at(-1).key!==key)listenerLog.push({t:at(),key});},200);
  const original=window.fetch;
  window.fetch=async(input,init)=>{const sent=performance.now();const r=await original(input,init);const path=String(input);const ms=Math.round(performance.now()-sent);
    if(path.endsWith('/assistant/ask')){const row={t:at(),status:r.status,ms};asks.push(row);
      if(r.ok)r.clone().json().then(a=>Object.assign(row,{stt:a.transcription_seconds,retrieval:a.retrieval_seconds,answer:a.answering_seconds,
        total:a.total_seconds,device:a.speech_device,stt_parts:a.speech_breakdown,source:a.answer_source,frame:a.frame_sequence,age:a.evidence_age_seconds})).catch(()=>{});}
    if(path.endsWith('/frames')){statuses[r.status]=(statuses[r.status]||0)+1;
      if(r.ok){r.clone().json().then(a=>frames.push({t:at(),ms,detector:a.awareness?.detector_ms??null,stored:a.stored,issue:a.quality?.issue??null,sharpness:a.quality?.sharpness,brightness:a.quality?.brightness,
        status:a.awareness?.status,reason:a.awareness?.reason,alerts:(a.awareness?.alerts||[]).map(x=>x.text),
        candidates:(a.awareness?.candidates||[]).map(c=>[c.label,c.confidence,c.decision,c.position]),
        privacy:(a.privacy?.masks||[]).map(m=>m.source+'|'+m.reason)})).catch(()=>{});}}
    return r;};
  const play=HTMLMediaElement.prototype.play;
  HTMLMediaElement.prototype.play=function(){if(this.tagName==='AUDIO'&&String(this.src).startsWith('blob:'))speech.push({t:at(),text:'[offline Piper audio]'});return play.call(this);};
  const speak=window.speechSynthesis.speak.bind(window.speechSynthesis);
  window.speechSynthesis.speak=u=>{speech.push({t:at(),text:u.text.slice(0,120)});return speak(u);};
  const click=label=>[...document.querySelectorAll('button')].find(b=>b.textContent.trim()===label)?.click();
  document.querySelector('.wl-lang input[value=MON_LANG]')?.click();await sleep(300);
  document.querySelector('.wl-consent input')?.click();await sleep(100);
  document.querySelector('.wl-big-start')?.click();
  if(MON_FORWARD){  // the user's "Camera faces where I walk" setting (named warnings need it since 2026-11-22)
    await wait(()=>[...document.querySelectorAll('label')].some(l=>/Camera faces where I walk/.test(l.textContent)),15000);
    [...document.querySelectorAll('label')].find(l=>/Camera faces where I walk/.test(l.textContent))?.querySelector('input')?.click();}
  await sleep(DURATION_MS);
  const text=document.body.innerText;
  const result={source:'SOURCE',frames:frames.length,statuses,firstFrameAt:frames.length?frames[0].t:null,
    issues:frames.reduce((m,f)=>(m[f.issue??'usable']=(m[f.issue??'usable']||0)+1,m),{}),
    awareness:frames.reduce((m,f)=>(m[(f.status||'none')+(f.reason?':'+f.reason:'')]=(m[(f.status||'none')+(f.reason?':'+f.reason:'')]||0)+1,m),{}),
    sharpness_median:frames.map(f=>f.sharpness).filter(x=>x!=null).sort((a,b)=>a-b)[Math.floor(frames.length/2)]??null,
    brightness_median:frames.map(f=>f.brightness).filter(x=>x!=null).sort((a,b)=>a-b)[Math.floor(frames.length/2)]??null,
    alerts:frames.flatMap(f=>f.alerts.map(a=>({t:f.t,text:a}))),spoken:speech,
    candidates:Object.entries(frames.flatMap(f=>f.candidates).reduce((m,[l,c,d])=>{const k=l+' | '+d;m[k]=Math.max(m[k]||0,c);return m;},{})),
    asks,listenerLog:listenerLog.slice(0,40),maskSamples,
    serverMasks:Object.entries(frames.flatMap(f=>f.privacy||[]).reduce((m,k)=>(m[k]=(m[k]||0)+1,m),{})),previewLog:previewLog.slice(-60),notes:[...document.querySelectorAll('.wl-note,.wl-error')].map(e=>e.textContent.slice(0,140)),
    turns:[...document.querySelectorAll('.wl-turn')].map(t=>t.innerText.replace(/\s+/g,' ').slice(0,240)),meta:document.querySelector('.wl-meta')?.textContent??null,
    timing:{interval_median:(()=>{const d=frames.slice(1).map((f,i)=>f.t-frames[i].t).sort((a,b)=>a-b);return d.length?Math.round(d[Math.floor(d.length/2)]*1000):null;})(),
      upload_ms_median:frames.map(f=>f.ms).sort((a,b)=>a-b)[Math.floor(frames.length/2)]??null,upload_ms_max:Math.max(0,...frames.map(f=>f.ms)),slow:frames.filter(f=>f.ms>500).map(f=>[Math.round(f.t*10)/10,f.ms,f.stored]),
      detector_ms_median:frames.map(f=>f.detector).filter(x=>x!=null).sort((a,b)=>a-b)[Math.floor(frames.length/2)]??null,stored:frames.filter(f=>f.stored).length,
      processing:document.querySelector('.wl-diag')?[...document.querySelectorAll('.wl-diag dt')].find(d=>d.textContent==='Last frame decision')?.nextElementSibling?.textContent:null},
    errors:[...document.querySelectorAll('.wl-error')].map(e=>e.textContent.slice(0,160)),camera:[...document.querySelectorAll('.wl-diag dt')].find(d=>d.textContent==='Camera in use')?.nextElementSibling?.textContent,cameraNote:document.querySelector('.wl-conversation')?.parentElement?.querySelector('.wl-note')?.textContent??null};
  document.querySelector('.wl-big-stop')?.click();
  await wait(()=>!!document.querySelector('.wl-big-start'),15000);
  return result;
})()"""


SCREENSHOT=r"""(async()=>{
  location.hash='#local=LAUNCH_CODE';
  const sleep=ms=>new Promise(r=>setTimeout(r,ms));
  await sleep(500);
  const lang=[...document.querySelectorAll('.wl-lang input')].find(i=>i.value==='LANGUAGE');lang?.click();
  await sleep(300);
  if('LIVE'==='1'){document.querySelector('.wl-consent input')?.click();await sleep(100);document.querySelector('.wl-big-start')?.click();}
  await sleep(WAIT_MS);
  if('OPEN'==='1')document.querySelectorAll('details.wl-panel').forEach(d=>d.open=true);
  await sleep(300);
  let axeResult=null;
  if(window.axe){const r=await window.axe.run(document,{resultTypes:['violations']});
    axeResult=r.violations.map(x=>({id:x.id,impact:x.impact,nodes:x.nodes.length,example:x.nodes[0]?.target?.join(' ')}));}
  return {axe:axeResult,language:document.documentElement.querySelector('main')?.getAttribute('lang'),dir:document.querySelector('main')?.getAttribute('dir'),
    warning:document.querySelector('.wl-warning')?.textContent??null,turns:document.querySelectorAll('.wl-turn').length,
    phase:document.querySelector('.wl-phase strong')?.textContent,status:[...document.querySelectorAll('.wl-status strong')].map(e=>e.textContent),
    pageWidth:document.documentElement.scrollWidth,viewport:innerWidth};
})()"""


def screenshot(env,origin,name,width,seconds,language='en',live=True,video=None,audio=None,open_panels=False):
    """Real Chrome screenshot of the real UI (synthetic camera/microphone files when live)."""
    browserenv=env.copy()
    browserenv.update(WOL_BROWSER_ORIGIN=origin,WOL_BROWSER_SCREENSHOT='1',WOL_BROWSER_SCREENSHOT_NAME=name,WOL_BROWSER_WIDTH=str(width),WOL_BROWSER_AXE='1',
        WOL_BROWSER_EXPRESSION=SCREENSHOT.replace('LAUNCH_CODE',launch_code(env['WOL_API_KEY'],origin)).replace('LANGUAGE',language)
        .replace('WAIT_MS',str(int(seconds*1000))).replace("'LIVE'","'1'" if live else "'0'").replace("'OPEN'","'1'" if open_panels else "'0'"))
    if video:browserenv['WOL_BROWSER_FAKE_VIDEO']=str(video)
    if audio:browserenv['WOL_BROWSER_FAKE_AUDIO']=str(audio)
    result=subprocess.run(['node','tools/integration/browser_probe.mjs'],env=browserenv,cwd=ROOT,capture_output=True,timeout=seconds+120)
    text=result.stdout.decode('utf-8',errors='replace')
    if result.returncode:raise RuntimeError('Screenshot probe failed.')
    return json.loads(text[:text.index('\n}')+2])


def browser_monitor(env,origin,seconds,real_camera=False,video=None):
    """Drive the real frontend for N seconds; return sanitized per-frame evidence (no media)."""
    browserenv=env.copy()
    browserenv.update(WOL_BROWSER_ORIGIN=origin,WOL_BROWSER_EXPRESSION=BROWSER_MONITOR
        .replace('LAUNCH_CODE',launch_code(env['WOL_API_KEY'],origin)).replace('DURATION_MS',str(int(seconds*1000)))
        .replace('SOURCE','real camera' if real_camera else f'prerecorded video {Path(video).name}').replace('MON_LANG',os.environ.get('WOL_MONITOR_LANGUAGE','en'))
        .replace('MASK_AUDIT','true' if os.environ.get('WOL_MONITOR_MASKS')=='1' else 'false')
        .replace('MON_FORWARD','true' if os.environ.get('WOL_MONITOR_FORWARD')=='1' else 'false'))
    if real_camera:browserenv['WOL_BROWSER_REAL_MEDIA']='1'
    else:browserenv['WOL_BROWSER_FAKE_VIDEO']=str(video)
    folder=None
    if os.environ.get('WOL_MONITOR_QUESTION') and not real_camera:
        # SYNTHETIC spoken question as the fake microphone, ~8 s after capture starts.
        import wave
        language=os.environ.get('WOL_MONITOR_LANGUAGE','en');question=os.environ['WOL_MONITOR_QUESTION']
        from backend.integration.speech import LocalSpeech
        clip=windows_speech(question) if language=='en' else LocalSpeech().synthesize(question,language)[0]
        with wave.open(BytesIO(clip),'rb') as source:
            rate=source.getframerate();pcm=np.frombuffer(source.readframes(source.getnframes()),np.int16)
        pcm=np.interp(np.arange(0,len(pcm),rate/48000),np.arange(len(pcm)),pcm).astype(np.int16)
        folder=Path(tempfile.mkdtemp(prefix='wol-monitor-mic-'));mic=folder/'question.wav'
        with wave.open(str(mic),'wb') as out:
            out.setnchannels(1);out.setsampwidth(2);out.setframerate(48000)
            out.writeframes(np.concatenate([np.zeros(48000*int(os.environ.get("WOL_MONITOR_QUESTION_DELAY","8")),np.int16),pcm,np.zeros(48000*60,np.int16)]).tobytes())
        browserenv['WOL_BROWSER_FAKE_AUDIO']=str(mic)
    try:result=subprocess.run(['node','tools/integration/browser_probe.mjs'],env=browserenv,cwd=ROOT,capture_output=True,timeout=seconds+120)
    finally:
        if folder:
            for item in folder.iterdir():item.unlink()
            folder.rmdir()
    text=result.stdout.decode('utf-8',errors='replace')
    if result.returncode:raise RuntimeError('Browser monitor failed.')
    return json.loads(text[:text.index('\n}')+2])


class StoredFrameAudit:
    """Reads the JPEG bytes actually saved in PostgreSQL (isolated schema) while a live run streams.

    Bytes stay in memory only and are discarded after the coverage measurement.
    """
    def __init__(self,schema):
        import threading
        self.schema,self.frames,self.stop,self.error=schema,{},threading.Event(),None
        self.thread=threading.Thread(target=self.poll,daemon=True);self.thread.start()

    def poll(self):
        try:
            db=Database()
            while not self.stop.is_set():
                for row in db.connection.execute(sql.SQL('SELECT id,captured_at,image,ocr_text FROM {}.frames').format(sql.Identifier(self.schema))).fetchall():
                    self.frames[row['id']]={'image':bytes(row['image']),'ocr_text':row['ocr_text'] or self.frames.get(row['id'],{}).get('ocr_text','')}
                self.stop.wait(1.0)
            self.remaining=db.connection.execute(sql.SQL('SELECT count(*) AS n FROM {}.frames').format(sql.Identifier(self.schema))).fetchone()['n']
            db.close()
        except Exception as error:self.error=type(error).__name__

    def residual(self):
        """Real camera (no ground truth): faces still detectable in the saved bytes by YuNet at a
        LOWER threshold (0.2) than production, plus the pose head check. Expected 0."""
        import cv2
        self.stop.set();self.thread.join(15)
        from backend.integration.privacy import FaceRedactor
        detector=FaceRedactor();detector.yunet.setScoreThreshold(0.2)
        found=[];people=0
        for item in self.frames.values():
            image=cv2.imdecode(np.frombuffer(item['image'],np.uint8),cv2.IMREAD_COLOR)
            if image is None:continue
            faces=detector.faces(image);poses=detector.poses(image)
            people+=bool(poses)
            found.append(len(faces))
        report={'stored_frames_checked':len(found),'frames_with_people_detected':people,
                'frames_with_a_still_detectable_face':sum(1 for n in found if n),'faces_still_detectable':sum(found),
                'frames_left_after_stop':getattr(self,'remaining',None),'poll_error':self.error}
        self.frames.clear()
        return report

    def finish(self,truth):
        import cv2
        self.stop.set();self.thread.join(15)
        segments=truth['segments'];thumbs=[np.array(t,np.float32) for t in truth['thumbs']]
        rows=[];sign_frames=[]
        for frame_id,item in sorted(self.frames.items()):
            image=cv2.imdecode(np.frombuffer(item['image'],np.uint8),cv2.IMREAD_COLOR)
            if image is None:continue
            if image.shape[1]!=1280:image=cv2.resize(image,(1280,720))
            thumb=cv2.resize(cv2.cvtColor(image,cv2.COLOR_BGR2GRAY),(64,36)).astype(np.float32)
            index=int(np.argmin([np.abs(thumb-t).mean() for t in thumbs]))
            segment=segments[index]
            # Protected = (almost) no fine detail left: true for the privacy blur (a smooth function of a few
            # averages), the solid fallback and Mira's later low-light enhancement of either; a real face
            # has eyes, mouth and texture. Fine detail = grey minus its own sigma-2 smoothing, 7x7 local spread.
            gray=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY).astype(np.float32)
            fine=gray-cv2.GaussianBlur(gray,(0,0),2.0)
            # 1.6 is conservative (2026-11-26, 368 WIDER faces >= 32 px, JPEG q85): 93% of blurred faces count as
            # protected, 1.4% of UNblurred faces would; a privacy audit must under-, never over-report protection.
            masked=np.sqrt(np.maximum(cv2.blur(fine*fine,(7,7)),0))<1.6
            for face in segment['faces']:
                x1,y1,x2,y2=face['box']
                area=masked[max(0,y1):y2,max(0,x1):x2]
                rows.append({'category':segment['category'],'height':y2-y1,'pose':face['pose'],'occl':face['occl'],
                             'coverage':float(area.mean()) if area.size else 0.0})
            if segment['sign']:sign_frames.append(item['ocr_text'])
        def rate(selected):
            hits=sum(r['coverage']>=0.7 for r in selected)
            return f'{hits}/{len(selected)}'
        sized=[r for r in rows if r['height']>=32]
        report={'stored_frames_checked':len(self.frames),'face_instances_checked':len(rows),
                'protected_faces_ge_32px':rate(sized),'protected_faces_lt_32px':rate([r for r in rows if r['height']<32]),
                'by_category_ge_32px':{c:rate([r for r in sized if r['category']==c]) for c in sorted({r['category'] for r in rows})},
                'missed_faces_ge_32px':[{k:(round(v,2) if isinstance(v,float) else v) for k,v in r.items()} for r in sized if r['coverage']<0.7][:20],
                'sign_next_to_face_ocr':sign_frames[:4],
                'sign_read_after_redaction':any('204' in t and 'COMPUTER' in t.upper() for t in sign_frames),
                'frames_left_after_stop':getattr(self,'remaining',None),'poll_error':self.error}
        self.frames.clear()
        return report


def awareness_live(client,require,prefix,auth,camera_index,seconds):
    """Real webcam frames at 2 fps (in memory only): statuses, alerts, storage rate."""
    import collections,statistics
    camera=cv2.VideoCapture(camera_index,cv2.CAP_DSHOW)
    camera.set(cv2.CAP_PROP_FRAME_WIDTH,1280);camera.set(cv2.CAP_PROP_FRAME_HEIGHT,720)
    for _ in range(30):camera.read()
    sequence=10_000;acks=[];end=time.time()+seconds
    try:
        while time.time()<end:
            ok,pixels=camera.read()
            if not ok:raise RuntimeError('Webcam frame capture failed.')
            sequence+=1;started=time.perf_counter()
            reply=client.post(prefix+'/frames',headers=auth,files={'image':('f.jpg',cv2.imencode('.jpg',pixels,[cv2.IMWRITE_JPEG_QUALITY,80])[1].tobytes(),'image/jpeg')},
                              data={'sequence':sequence,'sampled_at':time.time()})
            if reply.status_code==200:
                ack=reply.json();ack['_ms']=(time.perf_counter()-started)*1000;acks.append(ack)
            time.sleep(max(0.0,0.5-(time.perf_counter()-started)))
    finally:camera.release()
    aw=[a['awareness'] for a in acks]
    return {'material':'REAL webcam pixels (camera %d), uncontrolled static room view, in memory only'%camera_index,
            'frames':len(acks),'stored':sum(a['stored'] for a in acks),
            'reasons':dict(collections.Counter(a['reason'] for a in acks)),
            'local_change_overrides_stored':'see reasons: new beyond the first',
            'awareness_status':dict(collections.Counter(a['status'] for a in aw)),
            'alerts':[x['text'] for a in aw for x in a['alerts']],
            'confirmed_obstacles_seen':sorted({o['label'] for a in aw for o in a['obstacles']}),
            'detector_ms_median':statistics.median(a['detector_ms'] for a in aw if a.get('detector_ms')) if any(a.get('detector_ms') for a in aw) else None,
            'ingest_ms_median':round(statistics.median(a['_ms'] for a in acks),1) if acks else None}


def awareness_check(client,require,prefix,auth):
    """Proactive-alert scenarios on the real ingest/YOLO26n/tracker path.

    Input: public COCO val2017 photos (data/audit/coco, CC-BY 4.0) streamed as live
    frames at the client's 2 fps. Real models, synthetic camera feed: not a physical
    walking test. Results are timings and alert texts only.
    """
    import statistics
    coco=lambda i:cv2.imread(str(ROOT/f'data/audit/coco/{i:012d}.jpg'))
    state={'sequence':0,'all':[]}
    def send(frame,facing='unknown'):
        state['sequence']+=1
        data=cv2.imencode('.jpg',frame,[cv2.IMWRITE_JPEG_QUALITY,85])[1].tobytes()
        started=time.perf_counter()
        reply=require(client.post(prefix+'/frames',headers=auth,files={'image':('f.jpg',data,'image/jpeg')},
                                  data={'sequence':state['sequence'],'sampled_at':time.time(),'camera_facing':facing}))
        ack=reply.json();ack['_ms']=round((time.perf_counter()-started)*1000,1);state['all'].append(ack)
        time.sleep(max(0.0,0.5-(time.perf_counter()-started)))
        return ack
    def stream(frames,facing='unknown'):
        acks=[send(f,facing) for f in frames]
        return acks,[a['text'] for ack in acks for a in ack['awareness']['alerts']]
    def first_alert_seconds(acks):
        for index,ack in enumerate(acks):
            if ack['awareness']['alerts']:return round(index*0.5+ack['_ms']/1000,2)
        return None
    blank=np.full((480,640,3),128,np.uint8)
    results={}
    def scenario(name,frames,facing='unknown'):
        stream([blank]*1)  # neutral separator frame
        time.sleep(3.0)    # > STALE_GAP: each scenario starts without earlier tracks
        acks,alerts=stream(frames,facing)
        results[name]={'frames':len(frames),'alerts':alerts,'first_alert_s':first_alert_seconds(acks),
                       'status':[a['awareness']['status'] for a in acks][-1],
                       'obstacles_last':[o['label'] for o in acks[-1]['awareness']['obstacles']]}
        return acks
    acks=scenario('couch_lower_right',[coco(4495)]*4)
    scenario('bedroom_bed_in_path',[coco(1993)]*4)
    scenario('background_tv_laptop',[coco(1503)]*6)
    scenario('distant_narrow_chairs',[coco(139)]*6)
    scenario('no_detection_scene',[coco(6818)]*6)
    scenario('same_scene_10s_suppression',[coco(13923)]*20)
    # Approach: the scene starts small (padded, far) and fills more of the frame each step.
    person=coco(3156);h,w=person.shape[:2];approach=[]
    for scale in (0.45,0.45,0.45,0.6,0.6,0.75,0.75,0.9,0.9):
        canvas=np.full((h,w,3),120,np.uint8);ch,cw=int(h*scale),int(w*scale)
        canvas[h-ch:,(w-cw)//2:(w-cw)//2+cw]=cv2.resize(person,(cw,ch))  # anchored at the floor line
        approach.append(canvas)
    scenario('approaching_person_zoom',approach)
    scenario('forward_facing_wording',[coco(4495)]*3,facing='forward')
    blurred=cv2.GaussianBlur(coco(4495),(0,0),8);dark=(coco(4495)*0.05).astype(np.uint8)
    stream([blank]);time.sleep(3.0)
    q=[send(f) for f in (blurred,blurred,dark,dark)]
    results['blurred_then_dark']={'status':[a['awareness']['status'] for a in q],'reasons':[a['awareness']['reason'] for a in q],
                                  'alerts':[x['text'] for a in q for x in a['awareness']['alerts']]}
    # Stall: confirmed couch, then a 4 s gap, then one frame: must not reuse old tracks.
    stream([blank]);time.sleep(3.0)
    pre,_=stream([coco(4495)]*2);time.sleep(4.0);post=send(coco(4495))
    results['stalled_stream']={'obstacles_before':[o['label'] for o in pre[-1]['awareness']['obstacles']],
                               'obstacles_first_frame_after_gap':[o['label'] for o in post['awareness']['obstacles']]}
    # Question while a warning is active (live frame of the couch scene).
    from backend.integration.speech import LocalSpeech
    speech=LocalSpeech();answers=[]
    questions=[('en','Is my path clear?'),('fr','Est-ce que mon chemin est dégagé ?'),('ar','هل طريقي خالٍ من العوائق؟')]
    # Synthesize first: the app streams continuously, so the current frame is never older than ~0.5 s.
    clips={language:(windows_speech(q) if language=='en' else speech.synthesize(q,language)[0]) for language,q in questions}
    for language,question in questions:
        stream([coco(4495)]*2)
        clip=clips[language]
        started=time.perf_counter()
        reply=require(client.post(prefix+'/assistant/ask',headers=auth,files={'audio':('q.wav',clip,'audio/wav')},
                                  data={'mode':'current','language_hint':language}))
        answer=reply.json()
        answers.append({'language':language,'transcript':answer['question'],'answer':answer['answer'],'source':answer.get('answer_source'),
                        'guarded':answer.get('answer_guarded'),'speech_model':answer.get('speech_model'),'seconds':round(time.perf_counter()-started,2)})
    results['questions_during_warning']=answers
    every=state['all']
    detector=[v['awareness'].get('detector_ms') for v in every if v['awareness'].get('detector_ms')]
    results['timing']={'frames':len(every),'ingest_roundtrip_ms_median':statistics.median(a['_ms'] for a in every),
                       'ingest_roundtrip_ms_p90':sorted(a['_ms'] for a in every)[int(len(every)*0.9)],
                       'detector_ms_median':statistics.median(detector) if detector else None}
    return results


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--serve',action='store_true',help=argparse.SUPPRESS)
    parser.add_argument('--port',type=int,default=8445)
    parser.add_argument('--audio',type=Path,default=ROOT/'tests/audio/english.m4a')
    parser.add_argument('--consent',action='store_true')
    parser.add_argument('--browser',action='store_true')
    parser.add_argument('--hands-free',action='store_true',help='Chrome hands-free loop with the consented recording as synthetic microphone')
    parser.add_argument('--languages',action='store_true',help='Additional synthetic French/Arabic memory questions and local speech checks')
    parser.add_argument('--browser-only',action='store_true',help='Only complete hands-free playback cycles, no backend benchmark repetitions')
    parser.add_argument('--webcam',type=int,default=None,help='OpenCV camera index for real frames (in memory only)')
    parser.add_argument('--speech-sequence',default=None,help='Comma list for --browser-only, e.g. en,ar,fr,ar (one server, sequential hands-free runs)')
    parser.add_argument('--screenshots',action='store_true',help='Real Chrome screenshots of the real UI into data/audit/ (start, live, diagnostics; desktop and phone)')
    parser.add_argument('--monitor-seconds',type=float,default=0,help='Drive the real frontend this long and report per-frame awareness evidence')
    parser.add_argument('--real-camera',action='store_true',help='With --monitor-seconds: the real webcam through Chrome (supervised)')
    parser.add_argument('--fake-video',type=Path,default=None,help='With --monitor-seconds: prerecorded MJPEG/Y4M as the camera')
    parser.add_argument('--privacy-audit',type=Path,default=None,help='With --monitor-seconds/--fake-video: ground-truth JSON of make_privacy_video; measures face coverage in the bytes saved in PostgreSQL')
    parser.add_argument('--mask-audit',action='store_true',help='With --monitor-seconds: data/audit/video/mask-audit.mjpeg as camera; scores the displayed preview and stored images (evaluate_preview_masks)')
    parser.add_argument('--live-seconds',type=float,default=40,help='With --awareness --webcam N: real-camera duration')
    parser.add_argument('--awareness',action='store_true',help='Proactive obstacle alert scenarios (real models, COCO photos as live frames)')
    parser.add_argument('--retrieval',action='store_true',help='Search-quality check: distinct synthetic signs, then spoken en/fr/ar memory questions')
    parser.add_argument('--switching',action='store_true',help='en -> ar -> fr -> ar speech-language switching with model reporting checks')
    parser.add_argument('--speech-language',choices=['en','fr','ar'],default=None,
                        help='Hands-free synthetic microphone language (default: fr with --languages, otherwise en)')
    args=parser.parse_args()
    speech_language=args.speech_language or ('fr' if args.languages else 'en')
    if args.serve:return serve(args.port)
    if not args.consent:raise RuntimeError('Explicit --consent for the existing test recording is required.')
    audio=args.audio.read_bytes()
    with socket.socket() as probe:
        if probe.connect_ex(('127.0.0.1',args.port))==0:raise RuntimeError('Verification port is already in use; choose another port.')
    schema='wol_smoke_'+uuid4().hex
    db=Database()
    db.connection.execute(sql.SQL('CREATE SCHEMA {}').format(sql.Identifier(schema)))
    env=os.environ.copy();origin=f'https://localhost:{args.port}'
    env.update(WOL_SMOKE_SCHEMA=schema,WOL_API_KEY=secrets.token_urlsafe(32),WOL_LOCAL_ORIGIN=origin,
               WOL_INTEGRATION_ENABLED='1',HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',
               WOL_DETECTOR=env.get('WOL_DETECTOR','none'),WOL_OCR_ENABLED=env.get('WOL_OCR_ENABLED','0'))
    context=truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    process=None
    try:
        process=subprocess.Popen([sys.executable,'-m','tools.integration.verify_local','--serve','--port',str(args.port)],
            cwd=ROOT,env=env,stdout=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW,
            # Opt-in diagnostics for synthetic runs only; never point this at a tracked path.
            stderr=open(os.environ['WOL_VERIFY_SERVER_LOG'],'ab') if os.environ.get('WOL_VERIFY_SERVER_LOG') else subprocess.DEVNULL)
        with httpx.Client(base_url=origin,verify=context,trust_env=False,timeout=180) as client:
            for _ in range(90):
                if process.poll() is not None:raise RuntimeError('Isolated verification server failed startup.')
                try:
                    if client.get('/health',timeout=2).status_code==200:break
                except httpx.HTTPError:pass
                time.sleep(1)
            else:raise RuntimeError('HTTPS verification server did not become ready.')
            def require(response,status=200):
                if response.status_code!=status:raise RuntimeError(f'Verification request returned HTTP {response.status_code} at {response.request.url.path}.')
                return response
            if args.screenshots:
                # Start screen (desktop, phone, Arabic) and live screens with a real warning and answer.
                import av,wave
                video=Path(os.environ.get('WOL_SHOT_VIDEO',str(ROOT/'data/audit/video/obstacle-scenario.y4m')))
                folder=Path(tempfile.mkdtemp(prefix='wol-shot-mic-'));mic=folder/'microphone.wav'
                try:
                    samples=[]
                    with av.open(str(ROOT/'tests/audio/english.m4a')) as container:
                        resampler=av.AudioResampler(format='s16',layout='mono',rate=48000)
                        for frame in container.decode(audio=0):
                            for out in resampler.resample(frame):samples.append(out.to_ndarray().reshape(-1))
                    pad=np.zeros(48000*9,np.int16)  # first question after ~9 s of silence
                    with wave.open(str(mic),'wb') as out:
                        out.setnchannels(1);out.setsampwidth(2);out.setframerate(48000);out.writeframes(np.concatenate([pad,np.concatenate(samples).astype(np.int16),np.zeros(48000*30,np.int16)]).tobytes())
                    silent=folder/'silent.wav'
                    with wave.open(str(silent),'wb') as out:
                        out.setnchannels(1);out.setsampwidth(2);out.setframerate(48000);out.writeframes(np.zeros(48000*60,np.int16).tobytes())
                    shots={}
                    plan=[('ui-start-desktop.png',1366,1,'en',False,False),('ui-start-phone.png',390,1,'en',False,False),
                          ('ui-start-arabic-phone.png',390,1,'ar',False,False),('ui-live-desktop.png',1366,24,'en',True,False),
                          ('ui-live-phone.png',390,24,'en',True,False),('ui-live-arabic-desktop.png',1366,12,'ar',True,False),
                          ('ui-live-diagnostics-phone.png',390,16,'en',True,True),('ui-live-diagnostics-desktop.png',1366,20,'en',True,True),('ui-preview-moving.png',1366,14,'en',True,False)]
                    only=os.environ.get('WOL_SHOTS')
                    for name,width,seconds,language,live,panels in plan:
                        if only and name not in only.split(','):continue
                        shots[name]=screenshot(env,origin,name,width,seconds,language,live,video if live else None,(mic if language=='en' else silent) if live else None,panels)
                finally:
                    for item in folder.iterdir():item.unlink()
                    folder.rmdir()
                print(json.dumps({'screenshots':shots},indent=2,ensure_ascii=False));return
            if args.monitor_seconds:
                if args.mask_audit:
                    # Real preview + stored images vs ground truth (evaluate_preview_masks make).
                    from tools.integration import evaluate_preview_masks as masks
                    os.environ['WOL_MONITOR_MASKS']='1';env['WOL_MONITOR_MASKS']='1'
                    audit=StoredFrameAudit(schema)
                    result=browser_monitor(env,origin,args.monitor_seconds,video=masks.VIDEO)
                    time.sleep(3);audit.stop.set();audit.thread.join(15)
                    truth=masks.Truth()
                    samples=result.pop('maskSamples',[])
                    if os.environ.get('WOL_MASK_SAMPLES'):
                        # Optional raw samples for offline policy comparison (mask bits and box positions only).
                        Path(os.environ['WOL_MASK_SAMPLES']).write_text(json.dumps(samples),encoding='utf-8')
                    if os.environ.get('WOL_DUMP_STORED'):
                        # Diagnostics only: the REDACTED stored JPEGs (public benchmark pictures) to a folder you choose.
                        folder=Path(os.environ['WOL_DUMP_STORED']);folder.mkdir(parents=True,exist_ok=True)
                        for frame_id,item in audit.frames.items():(folder/f'stored-{frame_id}.jpg').write_bytes(item['image'])
                    report={'browser_preview':masks.analyse_browser(truth,samples),
                            'stored_images':masks.analyse_stored(truth,[item['image'] for item in audit.frames.values()]),
                            'server_masks_per_reason':result.get('serverMasks'),
                            'browser':{k:result.get(k) for k in ('timing','frames','notes','errors','issues','previewLog') if k in result}}
                    audit.frames.clear()
                    print(json.dumps({'mask_audit':report},indent=2,ensure_ascii=False));return
                audit=StoredFrameAudit(schema) if args.privacy_audit else None
                result=browser_monitor(env,origin,args.monitor_seconds,real_camera=args.real_camera,video=args.fake_video)
                if audit:
                    time.sleep(3)
                    summary=audit.residual() if args.privacy_audit.name=='residual' else audit.finish(json.loads(args.privacy_audit.read_text()))
                    result={'privacy_audit':summary,'browser':{k:result.get(k) for k in ('timing','meta','alerts','candidates','frames','notes','errors','issues') if k in result}}
                print(json.dumps({'browser_monitor':result},indent=2,ensure_ascii=False));return
            if args.browser_only:
                # One server for the whole sequence: its single Whisper slot switches
                # between runs exactly as it would when the user changes language.
                runs=[]
                for language in (args.speech_sequence.split(',') if args.speech_sequence else [speech_language]):
                    result=hands_free(env,origin,language)
                    wanted=int(os.environ.get('WOL_HF_ANSWERS','3'))
                    if os.environ.get('WOL_HF_LENIENT')=='1':pass  # long-session runs report what happened instead of asserting
                    elif result.get('answers')!=wanted or result.get('maxConcurrentAsks')!=1 or not result.get('thirdPlaybackFinished') or result.get('statuses')!=[200]*wanted:
                        raise RuntimeError(f'Three complete browser speech cycles were not verified for {language}; inspect sanitized browser output.')
                    want='Whisper Small' if language=='ar' else 'Whisper Base'
                    details=result.get('answerDetails') or []
                    # Arabic may fall back to Base only with the visible low-memory/missing notice.
                    ok=[d.get('model')==want or (language=='ar' and d.get('model')=='Whisper Base' and d.get('notice')) for d in details]
                    if args.speech_sequence and os.environ.get('WOL_HF_LENIENT')!='1' and (len(ok)!=wanted or not all(ok) or any(d.get('hint')!=language for d in details)):
                        raise RuntimeError(f"{language}: UI reported {result.get('speechModels')}, expected {want}.")
                    result['arabicFallbacks']=sum(1 for d in details if d.get('notice'))
                    runs.append(result)
                print(json.dumps({'browser_only':runs if len(runs)>1 else runs[0]},indent=2));return
            code=launch_code(env['WOL_API_KEY'],origin)
            local={'Origin':origin,'X-WOL-Local':'1'}
            grant=require(client.post('/local/bootstrap',headers={**local,'Authorization':'Bearer '+code})).json()
            local['X-WOL-CSRF']=grant['csrf']
            session=require(client.post('/local/session',headers=local,json={'consent':True,'language':'en'}),201).json()
            prefix='/sessions/'+session['id'];auth={'Authorization':'Bearer '+session['token']}
            checks={'tls_verified':True,'postgresql':'existing instance, isolated disposable schema',
                    'detector':env['WOL_DETECTOR'],'ocr':env['WOL_OCR_ENABLED']=='1'}
            if args.awareness:
                checks['awareness']=(awareness_live(client,require,prefix,auth,args.webcam,args.live_seconds)
                                     if args.webcam is not None else awareness_check(client,require,prefix,auth))
                require(client.delete('/local/session',headers=local),204)
                print(json.dumps(checks,indent=2,ensure_ascii=False));return
            if args.retrieval:
                checks['retrieval']=retrieval(client,require,prefix,auth)
                require(client.delete('/local/session',headers=local),204)
                print(json.dumps(checks,indent=2,ensure_ascii=False));return
            image=Image.new('RGB',(640,480),'white');draw=ImageDraw.Draw(image)
            draw.text((40,160),'WorldOutLoud TEST ROOM 204',fill='black',font_size=36)
            for x in range(10,630,20):draw.line((x,30,x,100),fill='black',width=3)
            output=BytesIO();image.save(output,'JPEG');jpeg=output.getvalue()
            camera=None
            if args.webcam is not None:
                camera=cv2.VideoCapture(args.webcam,cv2.CAP_DSHOW)
                camera.set(cv2.CAP_PROP_FRAME_WIDTH,1280);camera.set(cv2.CAP_PROP_FRAME_HEIGHT,720)
                for _ in range(30):camera.read()  # exposure warm-up
                if not camera.read()[0]:raise RuntimeError('Webcam unavailable (it may be in use by another application).')
                checks['frames']='real webcam pixels (in memory, browser-like JPEG q80)'
            def frame_bytes():
                if camera is None:return jpeg
                ok,pixels=camera.read()
                if not ok:raise RuntimeError('Webcam frame capture failed.')
                return cv2.imencode('.jpg',pixels,[cv2.IMWRITE_JPEG_QUALITY,80])[1].tobytes()
            # Genuinely blurry pixels must be rejected and never become current evidence.
            sharp=cv2.imdecode(np.frombuffer(frame_bytes(),np.uint8),cv2.IMREAD_COLOR)
            blurred=cv2.imencode('.jpg',cv2.GaussianBlur(sharp,(0,0),6),[cv2.IMWRITE_JPEG_QUALITY,80])[1].tobytes()
            ack=require(client.post(prefix+'/frames',headers=auth,files={'image':('blurred.jpg',blurred,'image/jpeg')},
                                    data={'sequence':1,'sampled_at':time.time()})).json()
            if ack['stored'] or ack['current_ready'] or ack['reason']!='blur':raise RuntimeError('Blurred frame was not rejected.')
            checks['blurred_frame']={'reason':ack['reason'],'sharpness':ack['quality']['sharpness'],'current_ready':ack['current_ready']}
            stop=threading.Event();stored=[];failures=[];acks=[]
            def upload():
                sequence=1
                with httpx.Client(base_url=origin,verify=context,trust_env=False,timeout=120) as sender:
                    while not stop.is_set():
                        sequence+=1
                        response=sender.post(prefix+'/frames',headers=auth,files={'image':('frame.jpg',frame_bytes(),'image/jpeg')},
                                             data={'sequence':sequence,'sampled_at':time.time()})
                        if response.status_code==200:
                            acks.append(response.json())
                            if response.json()['stored']:stored.append(response.json()['id'])
                        elif response.status_code!=429:failures.append(response.status_code)
                        stop.wait(1)
            sender=threading.Thread(target=upload);sender.start()
            try:
                for _ in range(100):
                    if stored:break
                    time.sleep(.1)
                if not stored:raise RuntimeError('Actual generated frame was not selected/stored.')
                fid=stored[0]
                checks['answers']=[]
                if args.switching:
                    # Explicit speech-language switching as the UI does: en (consented human
                    # recording) -> ar -> fr -> ar -> ar memory -> automatic. Arabic must use the
                    # Arabic-only model; everything else the primary model.
                    cases=[('current','en'),('current','ar'),('auto','fr'),('current','ar'),('auto','ar'),('current',None)]
                elif args.languages:cases=[('current',None),('auto','fr'),('auto','ar')]
                else:cases=[(mode,None) for mode in ('current','current','historical')]
                from backend.speech.transcriber import available_memory
                questions={('auto','fr'):'Que disait le panneau précédent ?',('auto','ar'):'ماذا كان مكتوبا على اللافتة التي مررت بها؟',
                           ('current','fr'):'Que voyez-vous devant moi ?',('current','ar'):'ماذا يوجد أمامي الآن؟'}
                for mode,language in cases:
                    fields={'mode':mode}
                    if mode=='historical':fields['frame_id']=str(fid)
                    if args.switching and language:
                        # Same call the Speech language selector makes (also switches OCR language).
                        require(client.post(prefix+'/language',headers=auth,json={'language':language}))
                    if language in ('fr','ar'):
                        from backend.integration.speech import LocalSpeech
                        clip,_=LocalSpeech().synthesize(questions[(mode,language)],language);fields['language_hint']=language
                    else:
                        clip=audio
                        if language:fields['language_hint']=language
                    before=time.perf_counter()
                    synthetic=language in ('fr','ar')
                    answer=require(client.post(prefix+'/assistant/ask',headers=auth,files={'audio':('synthetic.wav' if synthetic else 'consented.m4a',clip,'audio/wav' if synthetic else 'audio/mp4')},data=fields)).json()
                    expected='historical' if mode=='auto' else mode
                    if not (answer['question'].strip() and answer['answer'].strip() and answer['evidence_mode']==expected):
                        # Sanitized: no transcript/answer text, only which condition failed.
                        raise RuntimeError(f"Case {mode}/{language}: question_empty={not answer['question'].strip()} "
                                           f"answer_empty={not answer['answer'].strip()} mode={answer['evidence_mode']} expected={expected}")
                    checks['answers'].append({'mode':mode,'http_seconds':round(time.perf_counter()-before,3),
                        'actual_mode':answer['evidence_mode'],'language':answer['language'],
                        'evidence_source':answer.get('evidence_source'),'stored_frame':answer['frame_id'] is not None,
                        'perception_attached':bool(answer.get('perception')),
                        'speech_hint':language,'speech_model':answer.get('speech_model'),'speech_model_note':answer.get('speech_model_note'),
                        'available_ram_mb_after':(lambda m:None if m is None else round(m/2**20))(available_memory()),
                        **{k:v for k,v in answer.items() if k.endswith('_seconds')}})
                    if args.switching:
                        want='faster-whisper-small' if language=='ar' else 'faster-whisper-base'
                        # A low-memory fallback is acceptable only if it is reported explicitly.
                        if answer.get('speech_model')!=want and not (language=='ar' and answer.get('speech_model_note')):
                            raise RuntimeError(f"Case {mode}/{language}: speech_model={answer.get('speech_model')} expected={want}")
                    if mode=='current' and answer.get('evidence_source')!='live':raise RuntimeError('Current answer did not use live evidence.')
                    if language in ('fr','ar'):
                        before=time.perf_counter()
                        spoken=require(client.post(prefix+'/speech',headers=auth,json={'question_id':answer['question_id']}))
                        assert spoken.headers['content-type']=='audio/wav' and len(spoken.content)>44
                        checks['answers'][-1]['speech']={'bytes':len(spoken.content),'seconds':round(time.perf_counter()-before,3),
                            'voice':spoken.headers['x-wol-speech-voice']}
            finally:
                stop.set();sender.join(125)
                if camera is not None:camera.release()
            usable=[a for a in acks if a.get('current_ready')]
            checks['live_frames']={'processed':len(acks),'current_ready':len(usable),'stored':len(stored),
                'reasons':{r:sum(1 for a in acks if a['reason']==r) for r in sorted({a['reason'] for a in acks})},
                'median_sharpness':sorted(a['quality']['sharpness'] for a in acks)[len(acks)//2] if acks else None}
            if failures:raise RuntimeError('Frame upload had unexpected HTTP status codes.')
            rows=require(client.get(prefix+'/frames',headers=auth)).json()
            checks['stored_frames']=len(rows);checks['question_records']=len(require(client.get(prefix+'/questions',headers=auth)).json())
            assert len(rows)>=1 and checks['question_records']==len(cases)
            require(client.get(prefix+f'/frames/{fid}/image',headers=auth))
            checks['objects_detected']=sum(len(row['objects']) for row in rows)
            checks['ocr_nonempty_frames']=sum(bool(row['ocr_text']) for row in rows)
            if args.languages:
                # Authorization and real retention SQL. All fixture rows remain
                # inside this verification-only UUID schema, never production.
                other=require(client.post('/sessions',headers={'Authorization':'Bearer '+env['WOL_API_KEY']},json={'consent':True,'language':'en'}),201).json()
                otherauth={'Authorization':'Bearer '+other['token']}
                assert client.post('/sessions/'+other['id']+'/speech',headers=otherauth,json={'question_id':answer['question_id']}).status_code==404
                require(client.delete('/sessions/'+other['id'],headers=otherauth),204)
                from backend.integration.storage import SessionDatabase
                with db.connection.transaction():
                    db.connection.execute(sql.SQL('SET LOCAL search_path TO {}').format(sql.Identifier(schema)))
                    db.connection.execute('INSERT INTO frames(stream,captured_at,image,width,height,blur_score,brightness,enhanced,detector,ocr_text) '
                        'SELECT stream,captured_at+n*.001,image,width,height,blur_score,brightness,enhanced,detector,ocr_text '
                        'FROM frames CROSS JOIN generate_series(1,105) AS n WHERE id=%s',(fid,))
                    scoped=SessionDatabase.__new__(SessionDatabase);scoped.connection=db.connection
                    scoped.prune_memory(session['id'],100)
                    count=db.connection.execute('SELECT count(*) AS n FROM frames WHERE stream=%s',(session['id'],)).fetchone()['n']
                    assert count==100
                    assert db.connection.execute('SELECT count(*) AS n FROM wol_questions WHERE session_id=%s',(session['id'],)).fetchone()['n']==3
                    db.connection.execute('UPDATE wol_sessions SET expires_at=%s WHERE id=%s',(time.time()-1,session['id']))
                assert client.post(prefix+'/speech',headers=auth,json={'question_id':answer['question_id']}).status_code==401
                replacement=require(client.post('/local/session',headers=local,json={'consent':True,'language':'en'}),201).json()
                assert replacement['id']!=session['id']
                checks.update(cross_session_speech_denied=True,total_memory_bound=100,expiry_and_replacement=True)
            require(client.delete('/local/session',headers=local),204)
            assert client.get(prefix,headers=auth).status_code==401
            checks['deletion_and_revocation']=True
            if args.hands_free:
                checks['hands_free_browser']=hands_free(env,origin,speech_language)
            if args.browser:
                expression="""(async()=>{
                  location.hash='#local=LAUNCH_CODE';
                  const wait=async test=>{for(let i=0;i<100;i++){if(test())return;await new Promise(r=>setTimeout(r,100));}throw Error('Browser workflow timed out');};
                  document.querySelector('input[type=checkbox]').click();
                  document.querySelector('.wl-big-start').click();
                  await wait(()=>document.querySelector('video')?.videoWidth>0);
                  await new Promise(r=>setTimeout(r,6500));
                  const video=document.querySelector('video');
                  const result={syntheticBrowserMedia:true,videoWidth:video.videoWidth,liveTracks:video.srcObject.getTracks().length,
                    storedEvidenceVisible:/Visual memory · \\d+ saved frames/.test(document.body.innerText),liveBadge:document.body.innerText.includes("LIVE"),manualCredentials:!!document.querySelector('input[type=password]')};
                  document.querySelector('.wl-big-stop')?.click();
                  await wait(()=>!!document.querySelector('.wl-big-start'));
                  result.stopRestoresStart=!!document.querySelector('.wl-big-start');
                  result.videoRemoved=!document.querySelector('video');return result;
                })()""".replace('LAUNCH_CODE',launch_code(env['WOL_API_KEY'],origin))
                browserenv=env.copy();browserenv.update(WOL_BROWSER_ORIGIN=origin,WOL_BROWSER_EXPRESSION=expression,WOL_BROWSER_FAKE_MEDIA='1')
                result=subprocess.run(['node','tools/integration/browser_probe.mjs'],env=browserenv,cwd=ROOT,capture_output=True,timeout=60)
                if result.returncode:raise RuntimeError('Installed Chrome workflow probe failed.')
                # Probe output is restricted to explicitly sanitized fields.
                print(result.stdout.decode('utf-8',errors='replace'))
            print(json.dumps(checks,indent=2))
    finally:
        if process:
            process.terminate()
            try:process.wait(20)
            except subprocess.TimeoutExpired:process.kill();process.wait(5)
        db.connection.execute(sql.SQL('DROP SCHEMA {} CASCADE').format(sql.Identifier(schema)))
        db.close()


if __name__=='__main__':
    try:main()
    except Exception as error:
        print(str(error) if isinstance(error,RuntimeError) else f'Focused verification failed ({type(error).__name__}); private diagnostics not printed.',file=sys.stderr)
        if error.__traceback__:
            last=traceback.extract_tb(error.__traceback__)[-1]
            print(f'Check location: {Path(last.filename).name}:{last.lineno}',file=sys.stderr)
        raise SystemExit(1)
