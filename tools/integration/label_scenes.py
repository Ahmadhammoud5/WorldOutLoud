"""Test scenes with printed labels on real objects (for e2e_ai_improvements.py).

COCO validation photos (public, kept in ignored data/audit/coco) with a drawn test label; no private images.
"""
import cv2, numpy as np
def bottle_scene():
    img = cv2.imread('data/audit/coco/000000005193.jpg')
    x1, y1, x2, y2 = 367, 96, 390, 174
    cx, cy = (x1 + x2) // 2, (y1 + y2) // 2
    crop = img[max(0, cy - 70):cy + 70, max(0, cx - 125):cx + 125]
    big = cv2.resize(crop, (1280, 720), interpolation=cv2.INTER_CUBIC)
    # bottle now spans about x 1280*(x1-(cx-125))/250 ... ; print a label across its middle
    bx1 = int(1280 * (x1 - (cx - 125)) / 250); bx2 = int(1280 * (x2 - (cx - 125)) / 250)
    by = int(720 * (cy - (cy - 70)) / 140)
    cv2.rectangle(big, (bx1 + 4, by - 70), (bx2 - 4, by + 60), (245, 245, 245), -1)
    for i, t in enumerate(('MINERAL', 'WATER', '500 ml')):
        cv2.putText(big, t, (bx1 + 10, by - 35 + 40 * i), cv2.FONT_HERSHEY_DUPLEX, 0.9, (20, 40, 160), 2, cv2.LINE_AA)
    return big
def cup_scene():
    img = cv2.imread('data/audit/coco/000000012576.jpg')
    big = cv2.resize(img, (720, 960), interpolation=cv2.INTER_CUBIC)
    canvas = np.full((720, 1280, 3), 200, np.uint8)
    canvas[:, 280:1000] = big[120:840]
    x1, y1, x2, y2 = [int(v * 1.5) for v in (364, 211, 457, 372)]
    x1 += 280; x2 += 280; y1 -= 120; y2 -= 120
    cv2.rectangle(canvas, (x1 + 8, y1 + 60), (x2 - 8, y1 + 150), (250, 250, 250), -1)
    cv2.putText(canvas, 'ESPRESSO', (x1 + 14, y1 + 98), cv2.FONT_HERSHEY_DUPLEX, 0.75, (30, 30, 30), 2, cv2.LINE_AA)
    cv2.putText(canvas, 'EXP 12/2027', (x1 + 14, y1 + 136), cv2.FONT_HERSHEY_DUPLEX, 0.6, (30, 30, 30), 2, cv2.LINE_AA)
    return canvas
