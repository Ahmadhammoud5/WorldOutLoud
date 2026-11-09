from dataclasses import dataclass
import cv2

@dataclass
class Detection:
    label: str
    confidence: float
    box: list

class Detector:
    def __init__(self, name, device='cpu', confidence=0.25):
        self.name, self.device, self.confidence = name, device, confidence
        if name == 'yolo26n':
            from ultralytics import YOLO
            self.model = YOLO('yolo26n.pt')
        elif name == 'rfdetr-nano':
            from rfdetr import RFDETRNano
            self.model = RFDETRNano(device=device)
        else:
            raise ValueError('Unknown detector')

    def predict(self, bgr):
        if self.name == 'yolo26n':
            result = self.model.predict(bgr,conf=self.confidence,device=self.device,verbose=False)[0]
            return [Detection(result.names[int(b.cls.item())],float(b.conf.item()),b.xyxy[0].cpu().tolist()) for b in result.boxes]
        from rfdetr.assets.coco_classes import COCO_CLASSES
        result = self.model.predict(cv2.cvtColor(bgr,cv2.COLOR_BGR2RGB),threshold=self.confidence)
        return [Detection(COCO_CLASSES[int(cid)],float(score),box.tolist()) for cid,score,box in zip(result.class_id,result.confidence,result.xyxy)]
