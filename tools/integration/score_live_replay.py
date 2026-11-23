"""Score a live_session_replay.mjs run against the walk video's ground truth (2026-11-23).

Uploads are mapped to video time through the frame barcode (the video loops, so time = frame / fps).
Definitions:
* processed: the backend analysed the frame (HTTP 200). Skipped for memory ("duplicate", "interval",
  "unchanged_scene") is NOT a drop: those frames were still analysed for warnings and the current view.
* dropped: 429 busy, 503 analysis failure, network error, or no response.
* unusable: processed but judged blurry/dark (no named-object analysis on that frame).
* Spoken notices: speech requests by phrase key (limited_blur, restored...); warnings by alert id. Audible
  start = the next audio play() after the speech response.
* A hazard approach counts as warned when an alert is acknowledged for a frame sampled inside the approach
  or its hold; "timely" when that frame was sampled >= 1.0 s before contact. Alerts during "quiet" segments
  count as false alarms (turn segments are reported separately; furniture far away is listed separately).
Usage: python -m tools.integration.score_live_replay <label> [<label> ...]
"""
import json
import re
import sys
from collections import Counter
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[2]


def pct(values, q):
    values = sorted(values)
    return None if not values else values[min(len(values) - 1, int(q * (len(values) - 1) + 0.5))]


def score(label):
    run = json.loads((ROOT / f'data/audit/live-replay-{label}.json').read_text(encoding='utf-8'))
    name = (run.get('video') or {}).get('name') or 'walk-session'
    meta = json.loads((ROOT / f'data/audit/video/{name}.json').read_text(encoding='utf-8'))
    fps, segments, total = meta['fps'], meta['segments'], meta['frames']

    def segment_at(frame):
        t = (frame % total) / fps
        return next((s for s in segments if s['start'] <= t < s['end']), segments[-1]), t

    uploads = [u for u in run['uploads'] if u.get('done') is not None]
    # The video loops (the barcode restarts at 0): count loops from the upload order.
    loop, previous = 0, None
    for u in sorted(uploads, key=lambda u: u['t']):
        if u.get('source'):
            if previous is not None and u['source']['frame'] < previous - total // 2:
                loop += 1
            previous, u['loop'] = u['source']['frame'], loop
    duration = (max(u['done'] for u in uploads) - min(u['t'] for u in uploads)) / 1000 if uploads else 0
    status = Counter('network_error' if u.get('error') else str(u.get('status')) for u in uploads)
    ok = [u for u in uploads if u.get('status') == 200]
    reasons = Counter(u.get('reason') for u in ok)
    latency = [u['done'] - u['t'] for u in ok]
    server = [u['server_ms'] for u in ok if u.get('server_ms') is not None]
    by_kind = {}
    for u in ok:
        if not u.get('source'):
            continue
        seg, _ = segment_at(u['source']['frame'])
        k = by_kind.setdefault(seg['kind'], Counter())
        k['frames'] += 1
        k['unusable'] += 0 if (u.get('quality') or {}).get('usable', True) else 1
        issue = (u.get('quality') or {}).get('issue')
        if issue:
            k[issue] += 1
    # Speech: notices and warnings, with the audible start (next audio play after the response).
    plays = sorted(p['t'] for p in run['plays'])
    spoken = []
    for s in run['speech']:
        try:
            body = json.loads(s['body'])
        except (TypeError, ValueError):
            body = {}
        audible = next((p for p in plays if p >= s.get('done', s['t'])), None)
        spoken.append({'t': s['t'], 'phrase': body.get('phrase'), 'alert_id': body.get('alert_id'), 'status': s.get('status'),
                       'audible_ms_after_request': None if audible is None else round(audible - s['t'])})
    notices = Counter(s['phrase'] for s in spoken if s['phrase'])
    # Alerts acknowledged per upload, mapped to the video.
    alert_frames = {}
    for u in ok:
        for a in u.get('alerts') or []:
            alert_frames.setdefault(a['id'], (u, a))
    approaches, false_alarms, turn_alerts, far_furniture = [], [], [], []
    outcomes = Counter()
    loops = {}
    for alert_id, (u, a) in sorted(alert_frames.items(), key=lambda item: item[1][0]['t']):
        if not u.get('source'):
            continue
        seg, t = segment_at(u['source']['frame'])
        loop = u.get('loop', 0)
        # The app's own speech log: "#<id> spoken · speech began N ms after capture" or "#<id> not spoken: ...".
        logged = next((x['outcome'] for x in run.get('speech_log', [])
                       if x['outcome'].startswith(f'#{alert_id} ') and ' received ' not in x['outcome']), None)
        began = re.search(r'speech began (\d+) ms after capture', logged or '')
        audible = int(began.group(1)) if began else None
        outcomes[('spoken' if logged and ' spoken' in logged and 'not spoken' not in logged else
                  'not spoken' if logged else 'no outcome logged')] += 1
        record = {'loop': loop, 'video_t': round(t, 2), 'segment': seg['label'], 'kind': seg['kind'], 'text': a['text'],
                  'ack_ms': round(u['done'] - u['t']), 'capture_to_speech_ms': audible, 'speech': logged}
        if seg['kind'] in ('hazard', 'hazard_hold'):
            loops.setdefault((loop, seg['label']), []).append(record)
        elif seg['kind'] == 'turn':
            turn_alerts.append(record)
        elif seg['kind'] == 'quiet_furniture_far':
            far_furniture.append(record)
        else:
            false_alarms.append(record)
    hazards = [s for s in segments if s['kind'] == 'hazard']
    n_loops = max((u.get('loop', 0) for u in ok), default=0) + 1
    for loop in range(n_loops):
        for seg in hazards:
            # Only score approaches that this run actually played through.
            # Only approaches the run played to the end (the last loop may stop part-way).
            covered = any(u.get('source') and u.get('loop') == loop and (u['source']['frame'] % total) / fps >= seg['end']
                          for u in ok)
            if not covered:
                continue
            first = (loops.get((loop, seg['label'])) or [None])[0]
            if first is None:
                approaches.append({'loop': loop, 'label': seg['label'], 'outcome': 'missed'})
                continue
            lead = round(seg['contact_at'] - first['video_t'], 2)
            approaches.append({'loop': loop, 'label': seg['label'], 'outcome': 'timely' if lead >= 1.0 else 'late',
                               'seconds_before_contact': lead, 'text': first['text'], 'ack_ms': first['ack_ms'],
                               'capture_to_speech_ms': first['capture_to_speech_ms'], 'speech': first['speech']})
    res = run.get('resources') or {}
    procs = {}
    for p in res.get('process', []):
        procs.setdefault(p['name'], []).append(p)
    return {
        'label': label, 'low_power': run.get('low_power'), 'cpu_throttle': run.get('cpu_throttle'), 'seconds': round(duration, 1),
        'camera': {'settings': {k: (run.get('track') or {}).get(k) for k in ('width', 'height', 'frameRate')},
                   'page_video_fps': round(run['videoFrames'] / max(1, run['seconds']), 1)},
        'uploads': {'sent': len(uploads), 'per_s': round(len(uploads) / max(duration, 1e-6), 2), 'status': dict(status),
                    'processed_per_s': round(len(ok) / max(duration, 1e-6), 2),
                    'dropped': len(uploads) - len(ok), 'dropped_pct': round(100 * (len(uploads) - len(ok)) / max(1, len(uploads)), 1),
                    'kb_median': round(median(u['bytes'] for u in uploads) / 1024) if uploads else None,
                    'source_size': Counter(f"{u['source']['w']}x{u['source']['h']}" for u in uploads if u.get('source')).most_common(1)},
        'backend_reasons': dict(reasons.most_common()),
        'latency_ms': {'ack_median': round(median(latency)) if latency else None, 'ack_p90': round(pct(latency, 0.9)) if latency else None,
                       'server_median': round(median(server)) if server else None},
        'quality_by_segment_kind': {k: {**v, 'unusable_pct': round(100 * v['unusable'] / max(1, v['frames']), 1)} for k, v in by_kind.items()},
        'notices_spoken': dict(notices),
        'device_voice_spoken': dict(Counter(x['text'] for x in run.get('synth', [])).most_common()),
        'questions': {'asked': len(run.get('asks') or []), 'status': dict(Counter(str(a.get('status') or a.get('error')) for a in run.get('asks') or []))},
        'warning_speech': dict(outcomes),
        'warnings': {'approaches': approaches, 'false_alarms': false_alarms, 'during_turns': turn_alerts, 'far_furniture': far_furniture},
        'browser': run.get('browser'), 'cleanup': run.get('cleanup'), 'runtime_errors': run.get('runtime_errors'),
        'laptop': {name: {'cpu_pct_median': round(median(p['cpu'] for p in rows), 1), 'cpu_pct_p90': round(pct([p['cpu'] for p in rows], 0.9), 1),
                          'rss_mb_max': max(p['rss_mb'] for p in rows), 'rss_mb_first': rows[0]['rss_mb']} for name, rows in procs.items()},
        'free_ram_mb_min': min(res.get('free_ram_mb') or [0]),
        'gpu': {'util_median': median(g['util'] for g in res['gpu']) if res.get('gpu') else None,
                'mem_mb_max': max(g['mem_mb'] for g in res['gpu']) if res.get('gpu') else None},
    }


def main():
    for label in sys.argv[1:]:
        result = score(label)
        (ROOT / f'data/audit/live-replay-{label}-score.json').write_text(json.dumps(result, indent=1, ensure_ascii=False), encoding='utf-8')
        print(json.dumps(result, indent=1, ensure_ascii=False))


if __name__ == '__main__':
    main()
