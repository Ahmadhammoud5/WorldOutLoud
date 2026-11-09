from dataclasses import dataclass
import cv2
import numpy as np

@dataclass
class Config:
    blur_threshold: float = 65.0
    dark_threshold: float = 70.0
    min_interval: float = 1.0
    max_interval: float = 15.0
    duplicate_distance: int = 4
    duplicate_mae: float = 8.0
    max_width: int = 1280

class FrameSelector:
    def __init__(self, config=None):
        self.config = config or Config()
        self.last_time = self.last_hash = self.last_thumb = None

    def prepare(self, frame, seconds):
        c = self.config
        if frame is None or frame.size == 0:
            raise ValueError('Empty image')
        if self.last_time is not None and seconds < self.last_time:
            raise ValueError('Timestamps must be monotonic per stream')
        h, w = frame.shape[:2]
        image = cv2.resize(frame, (c.max_width, round(h*c.max_width/w))) if w > c.max_width else frame.copy()
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        blur, brightness = float(cv2.Laplacian(gray, cv2.CV_64F).var()), float(gray.mean())
        meta = {'blur_score': blur, 'brightness': brightness, 'enhanced': False}
        if blur < c.blur_threshold:
            return None, meta | {'reason': 'blur'}
        elapsed = float('inf') if self.last_time is None else seconds-self.last_time
        if elapsed < c.min_interval:
            return None, meta | {'reason': 'interval'}
        tiny = cv2.resize(gray, (9,8))
        fingerprint = (tiny[:,1:] > tiny[:,:-1]).flatten()
        thumb = cv2.resize(gray,(32,32)).astype(np.float32)
        duplicate = self.last_hash is not None and np.count_nonzero(fingerprint != self.last_hash) <= c.duplicate_distance and float(np.abs(thumb-self.last_thumb).mean()) <= c.duplicate_mae
        if duplicate and elapsed < c.max_interval:
            return None, meta | {'reason': 'duplicate'}
        if brightness < c.dark_threshold:
            lab = cv2.cvtColor(image, cv2.COLOR_BGR2LAB)
            lab[:,:,0] = cv2.createCLAHE(clipLimit=2.0,tileGridSize=(8,8)).apply(lab[:,:,0])
            image = cv2.cvtColor(lab,cv2.COLOR_LAB2BGR)
            meta['enhanced'] = True
        return image, meta | {'reason': 'heartbeat' if duplicate else 'new', '_hash':fingerprint, '_thumb':thumb}

    def commit(self, seconds, meta):
        self.last_time, self.last_hash, self.last_thumb = seconds, meta['_hash'], meta['_thumb']
