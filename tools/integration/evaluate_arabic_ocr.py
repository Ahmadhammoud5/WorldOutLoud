"""Windows integration check of Karim's unchanged Arabic OCR under camera-like degradations.

SYNTHETIC: signs are rendered with Windows GDI+ (real RTL shaping; Pillow here has
no libraqm) and then perspective-warped, blurred, darkened, scaled into a webcam-
sized frame and JPEG-compressed. Runs through the product OCR subprocess bridge.
Not a real-camera accuracy result; Karim's Mac benchmark remains the OCR tuning
reference. Results: ignored data/audit/arabic-ocr-results.json.
"""
import base64
import json
from pathlib import Path
import statistics
import subprocess
import time

import cv2
import numpy as np

from backend.integration.ocr_bridge import ProcessOCRExtractor
from ocr.metrics import character_errors

ROOT = Path(__file__).resolve().parents[2]
SIGNS = ['مخرج', 'غرفة ٢٠٤', 'مختبر الحاسوب', 'ممنوع التدخين', 'قاعة المحاضرات', 'الطابق الأول']


def render(texts):
    lines = ';'.join("'" + t + "'" for t in texts)
    script = f"""Add-Type -AssemblyName System.Drawing
    $out=@()
    foreach($t in @({lines})){{
    $b=[Drawing.Bitmap]::new(900,240);$g=[Drawing.Graphics]::FromImage($b)
    $g.Clear([Drawing.Color]::FromArgb(250,250,245))
    $g.TextRenderingHint=[Drawing.Text.TextRenderingHint]::AntiAliasGridFit
    $f=[Drawing.Font]::new('Arial',92,[Drawing.FontStyle]::Bold,[Drawing.GraphicsUnit]::Pixel)
    $s=[Drawing.StringFormat]::new();$s.FormatFlags=[Drawing.StringFormatFlags]::DirectionRightToLeft
    $s.Alignment=[Drawing.StringAlignment]::Center;$s.LineAlignment=[Drawing.StringAlignment]::Center
    $g.DrawString($t,$f,[Drawing.Brushes]::Black,[Drawing.RectangleF]::new(10,10,880,220),$s)
    $m=[IO.MemoryStream]::new();$b.Save($m,[Drawing.Imaging.ImageFormat]::Png)
    $out+=[Convert]::ToBase64String($m.ToArray());$g.Dispose();$f.Dispose();$b.Dispose()}}
    $out -join ','"""
    encoded = base64.b64encode(script.encode('utf-16le')).decode()
    result = subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-EncodedCommand', encoded],
                            capture_output=True, check=True, timeout=60, creationflags=subprocess.CREATE_NO_WINDOW)
    return [cv2.imdecode(np.frombuffer(base64.b64decode(x), np.uint8), cv2.IMREAD_COLOR)
            for x in result.stdout.decode().strip().split(',')]


def in_frame(sign, width_fraction):
    """Place the sign on a mid-grey textured 1280x720 'wall' like a webcam frame."""
    rng = np.random.default_rng(0)
    frame = np.clip(rng.normal(150, 12, (720, 1280, 3)), 0, 255).astype(np.uint8)
    w = int(1280 * width_fraction); h = int(sign.shape[0] * w / sign.shape[1])
    small = cv2.resize(sign, (w, h), interpolation=cv2.INTER_AREA)
    y, x = (720 - h) // 2, (1280 - w) // 2
    frame[y:y + h, x:x + w] = small
    return frame


def jpeg(frame, quality=75):
    return cv2.imdecode(cv2.imencode('.jpg', frame, [cv2.IMWRITE_JPEG_QUALITY, quality])[1], cv2.IMREAD_COLOR)


def perspective(frame, amount=0.12):
    h, w = frame.shape[:2]; d = amount * w
    src = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    dst = np.float32([[d, d * 0.4], [w - d * 0.3, 0], [w, h], [d * 0.6, h - d * 0.4]])
    return cv2.warpPerspective(frame, cv2.getPerspectiveTransform(src, dst), (w, h), borderValue=(150, 150, 150))


CONDITIONS = {
    'sign_close_50pct': lambda s: jpeg(in_frame(s, 0.5)),
    'sign_far_25pct': lambda s: jpeg(in_frame(s, 0.25)),
    'perspective': lambda s: jpeg(perspective(in_frame(s, 0.5))),
    'soft_blur': lambda s: jpeg(cv2.GaussianBlur(in_frame(s, 0.5), (0, 0), 1.6)),
    'dim_low_contrast': lambda s: jpeg(cv2.convertScaleAbs(in_frame(s, 0.5), alpha=0.45, beta=20), 60),
}


def main():
    signs = render(SIGNS)
    extractor = ProcessOCRExtractor(str(ROOT / '.venv-ocr/Scripts/python.exe'), 'ar')
    report = {'material': 'SYNTHETIC GDI+ Arabic signs with simulated camera degradations', 'runs': {}}
    try:
        extractor.initialize()
        for name, make in CONDITIONS.items():
            edits = chars = exact = 0; seconds = []; samples = []
            for text, sign in zip(SIGNS, signs):
                frame = make(sign)
                started = time.perf_counter(); lines = extractor.extract_text(frame)
                seconds.append(time.perf_counter() - started)
                # Single-line signs: order RTL segments by x (right first) for scoring only.
                ordered = sorted(lines, key=lambda l: -float(np.mean([p[0] for p in l.coordinates])) if getattr(l, 'coordinates', None) else 0)
                got = ' '.join(l.text for l in ordered).strip()
                result = character_errors(text, got)
                edits += result['edits']; chars += result['characters']; exact += got.replace(' ', '') == text.replace(' ', '')
                samples.append({'reference': text, 'recognized': got,
                                'confidence': [round(l.confidence, 3) for l in lines]})
            report['runs'][name] = {'cer': round(edits / chars, 3), 'exact_ignoring_spaces': f'{exact}/{len(SIGNS)}',
                                    'median_seconds': round(statistics.median(seconds), 3), 'samples': samples}
            print(name, report['runs'][name]['cer'], report['runs'][name]['exact_ignoring_spaces'],
                  report['runs'][name]['median_seconds'], flush=True)
    finally:
        extractor.close()
    destination = ROOT / 'data/audit/arabic-ocr-results.json'
    destination.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding='utf-8')


if __name__ == '__main__':
    main()
