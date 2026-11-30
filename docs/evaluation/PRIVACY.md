# Face privacy and safe frame storage

Updated 2026-11-15 on `integration/full-system` (uncommitted).

WorldOutLoud covers faces in every live frame **before** the frame is stored,
shown, searched, read by OCR or sent to Qwen. Automated face detection cannot
guarantee that every face is found; the measured miss rates are below.

## 1. Where raw pixels exist, and where they do not

| Place | Raw pixels? | Notes |
| --- | --- | --- |
| Camera inside the browser or the iPhone app | **Yes** | The raw camera stream is never displayed by the dashboard. Its `<video>` element is sampled for uploads but hidden (1 px, transparent, `aria-hidden`). |
| HTTPS upload to this computer (`/sessions/{id}/frames`) | **Yes** | TLS to `localhost`. Uploads under 1 MB stay in memory; Starlette spools larger uploads to a temporary file. Normal 1280×720 frames are ~100–250 KB. |
| Backend worker, during one frame | **Yes, in memory, a few ms** | Decoded once. Used only for this frame's obstacle detection and face detection, then dropped (`del image`; the array goes out of scope). |
| PostgreSQL `frames.image` | **No, redacted** | Mira's pipeline receives the redacted array. |
| Live / current frame (questions, `/live`) | **No, redacted** | Redacted pixels re-encoded as JPEG. This also removes EXIF/GPS metadata from the upload. |
| Dashboard preview | **No, redacted** | A 480 px JPEG of the redacted frame, returned with each frame acknowledgement. |
| OCR, door detection, embeddings | **No, redacted** | They read the stored (redacted) frame. |
| Qwen (current, historical, snapshot and legacy `/ask` when integration is enabled) | **No, redacted** | Snapshot images are redacted by the worker first. The prompt says faces are deliberately covered and must never be identified. |
| Frame API `/frames/{id}/image` | **No, redacted** | Returns the stored bytes. |
| Logs | **No pixels** | Errors are logged by exception type only. |

Not covered:
- **Client-side redaction.** It is not implemented, because the browser has no
  dependable local face detector. Raw frames therefore leave the camera device,
  over TLS, to this computer.
- **The legacy `/ask` with integration disabled.** It is a stateless,
  local-only path that never stores images, and it is not redacted.
- **Karim's iPhone app.** It sends raw JPEG to the same backend, which redacts
  it. On-device redaction (Apple Vision `VNDetectFaceRectanglesRequest`) is a
  suggested next step for Karim. It is not implemented or tested.

## 2. How faces are found and covered (`backend/integration/privacy.py`)

1. **Faces.** OpenCV **YuNet 2023mar** (MIT, 0.23 MB), threshold **0.3**, at up
   to 1280 px. Each box is widened by 25% before masking.
2. **Heads.** **YOLO26n-pose** head keypoints (nose, eyes, ears) cover profiles,
   partly hidden and blurred faces. Pose runs on **every** frame, with its own
   person threshold of 0.2. When YuNet already covers a head's face, YuNet's
   tighter box is used. The same pass verifies people for obstacle warnings, so
   no extra model is needed.
3. **Small people.** For a person under 100 px tall without head keypoints, the
   top of the box (the head area) is masked.
4. **Masking.** Since 2026-11-26 an irreversible privacy blur (§10): each face or
   head region keeps at most 4 × 4 colour averages, smoothly enlarged, with a soft
   fade outside the box only. Solid grey (110,110,110) is the fallback if a region
   cannot be blurred. Only face and head regions are masked, so nearby signs stay
   readable. A face next to a door sign was verified end to end (§4, with grey masks).
5. **Fail closed.** Any detector or encoding error raises `PrivacyError`. That
   frame is then:
   - not stored and not sent to OCR;
   - not kept as current or live evidence (older current frames are cleared);
   - not previewed (`privacy.status = failed`, `stored:false`,
     `reason:privacy_failed`).

   Obstacle warnings still run on the in-memory pixels. The dashboard's "Face
   privacy" status shows "Check failed: image not kept".
6. **Startup.** The integration backend refuses to start without both privacy
   models. There is no switch to turn face privacy off.

No face recognition, identification, embeddings or attributes are computed.
Only box positions are kept, in the response's `privacy.boxes`.

## 3. Choosing the detector (measured)

**Benchmark.** WIDER FACE validation: 3,226 public images with per-face size,
pose, occlusion, illumination and blur labels (CC BY-NC-ND 4.0). It was used
locally, kept under ignored `data/audit/wider`, and never committed.

**Protected** means at least 70% of the annotated face box is masked. The
script is `tools/integration/evaluate_privacy.py`. Columns are faces ≥ 32 px
tall unless stated.

| Variant | Faces ≥ 32 px | Profile / atypical pose | Heavy occlusion | Extreme light | 16–31 px | < 16 px | Non-face pixels masked |
| --- | --- | --- | --- | --- | --- | --- | --- |
| YuNet 0.5 | 90.9% | 69.7% | 67.4% | 90.8% | 79.1% | 45.3% | 6.2% |
| YuNet 0.3 | 94.4% | 81.0% | 78.9% | 93.7% | 88.0% | 65.1% | 8.8% |
| YuNet 0.5 + pose (first design: pose only when a person was detected; full set) | 94.7% | 86.9% | 78.5% | 94.6% | 83.4% | 47.8% | 16.4% |
| **Final: YuNet 0.3 + pose on every frame + small-person bands; head box skipped when YuNet already covers that face (full set)** | **96.2%** | **90.4%** | **84.0%** | **95.5%** | **89.6%** | **66.0%** | **9.6%** |

**CPU time**, final configuration (i7-12650H, WIDER images about 1024×700):
- YuNet: 58 ms median.
- Detector + YuNet + pose: 95 ms median, 142 ms p95.

**Gating fix.** Pose now runs on every frame. Gating it on the obstacle
detector's person boxes missed a large profile face end to end (§4).

**Interpretation.** About 4 in 100 identifiable-size faces in hard, crowded
public photos are not fully covered. Most misses are heavily occluded or turned
away. Tiny faces under 16 px are covered only about two times in three, but at
that size a face is rarely identifiable. The 18.7% "non-face" figure includes
heads, hair and necks around faces. It reduces what Qwen sees of people, not of
signs or objects.

**Alternatives considered:**
- **SCRFD (InsightFace).** Strong on small faces, but its pretrained weights are
  licensed for non-commercial research only.
- **RetinaFace-MobileNet.** Similar accuracy to YuNet at a higher CPU cost.
- **MediaPipe BlazeFace.** Short-range only, and needs another runtime.
- **Ultra-Light-Fast.** Weak on small faces.

YuNet is already built into OpenCV, so it adds no package. Adding pose was the
measured improvement for profiles and occlusion.

## 4. End-to-end verification (real browser, backend and models)

**Run.** `tools/integration/make_privacy_video.py` builds
`data/audit/video/privacy-faces.y4m` (ignored). It has 12 WIDER scenes and 73
annotated faces:
- frontal faces;
- crowds;
- profiles;
- heavy occlusion;
- extreme light;
- small faces;
- one large face next to a rendered "ROOM 204 COMPUTER LAB" door sign.

It ran as Chrome's camera through the real dashboard into the real backend:
YOLO26n, privacy models, PaddleOCR, and PostgreSQL in a disposable schema.
`verify_local.py --privacy-audit` read the **JPEG bytes actually saved in
PostgreSQL** during the run (in memory only). It counts a face as masked when
≥ 70% of its annotated box is the solid grey, or flat after Mira's low-light
enhancement of dark frames.

| Run (75 s, 24 stored frames) | Result |
| --- | --- |
| Face instances ≥ 32 px in saved bytes | **64/66 masked (97%)** |
| By scene, ≥ 32 px | frontal 10/10 · crowd 22/22 · profile 6/6 · extreme light 6/6 · small faces 12/12 · face beside sign 2/2 · heavy occlusion **6/8** |
| The 2 misses | The same 59 px face of a cyclist, behind the bicycle wheel, in two stored frames (coverage 9%). |
| Faces < 32 px | 70/80 |
| Sign beside the masked face | OCR read **"RO0M 204 COMPUTER LAB"**: masking did not hide the text (O read as 0). |
| After Stop Live | 0 frames left in the schema |

**Fixed during this verification:**
1. **Profile face missed.** The first run (50 s) masked 36/39. A large profile
   face was missed because pose ran only when the obstacle detector reported a
   person at ≥ 0.25. Pose now runs on every frame.
2. **Sign clipped.** The large pose head box clipped the first letter of the
   sign ("OMPUTER"). The head box is now skipped when YuNet already covers that
   face.

**Screenshots.** The dashboard shows only the redacted preview; see
`data/audit/ui-*.png` from `verify_local --screenshots`.

Unit tests (`tests/test_privacy.py`) cover:
- solid masks;
- unchanged input;
- pose-only profiles;
- small people;
- detector failure (fail closed, no stale frame);
- that stored, current, live and preview copies are redacted;
- snapshot redaction before the VLM.

The PostgreSQL suite also checks the masked pixels in the bytes served from the
database.

## 5. Retention

Unchanged:
- Frames, OCR, events and answers are deleted on Stop Live, on session expiry
  (15 minutes) and at server start.
- Sign events (`wol_events`) cascade with their session and frame.
- Debug artefacts never contain raw frames. The evaluation tools keep stored
  bytes in memory only.
- Screenshots of the real UI show only the redacted preview.

## 6. Fewer false masks on round objects (2026-11-15, night)

**Diagnosis.** On 166 openly licensed photos of clocks, plates, wheels, balls,
manholes, sockets, lamps, fans, door knobs, pizza and pareidolia, the previous
rules put masks on 71 images:
- **156** regions came from YuNet;
- **18** from pose heads;
- **1** from a small-person band.

Almost all false masks were YuNet detections between 0.3 and 0.6 on round,
face-like textures. The threshold had been lowered to 0.3 for recall.

**Fix** (`privacy.select_faces`, `privacy.plausible_head`):
- A YuNet face scoring **≥ 0.6** is masked on its own.
- A **weaker** detection is masked if it is small (mask under 96 px tall,
  typical of crowds), or if a person corroborates it: its centre lies in the
  upper part of a pose or detector person, or near pose head keypoints.
- A pose head needs ≥ 2 facial keypoints, or one facial keypoint and a shoulder.

Every proposed mask is listed in Diagnostics → "Proposed face masks", with its
source, score and whether it was used. Positions only; no crops are made.

**Measured** with `tools/integration/evaluate_face_precision.py`, all rules on
the same cached model outputs:
- **Real faces:** 1,200 WIDER validation images, including the earlier misses.
- **Hard negatives:** 135 photos without people.
- **Face-like objects:** 20 (masks, pareidolia, a smiley), reported separately.

| Rule | Faces ≥ 32 px | Profile | Heavy occlusion | 16–31 px | Object photos with a false mask | False regions | Object area masked | Face-like objects masked |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Previous (YuNet ≥ 0.3 alone) | 96.1% | 88.7% | 85.4% | 86.2% | 47 / 135 | 93 | 3.85% | 15 / 20 |
| YuNet ≥ 0.6, weaker only with a person | 95.3% | 87.4% | 83.1% | **78.8%** | 20 | 36 | 1.19% | 9 / 20 |
| **Chosen: + weaker masks < 96 px always kept** | **96.0%** | **88.4%** | **85.4%** | **86.2%** | **30** | **58** | **1.21%** | 10 / 20 |

**The chosen rule:**
- removes 36% of the images with false masks and 69% of the wrongly covered
  area;
- loses 4 of 4,372 faces of 32 px and larger, and 1 profile face;
- keeps small-face coverage unchanged.

The stricter rule would have exposed 7% of small faces, so it was rejected.

**Remaining:** false masks are YuNet scores ≥ 0.6 on sockets and pizza. Masking a
carnival mask or a drawn face is acceptable.

**End to end** (real browser and backend, saved JPEG bytes in PostgreSQL):
- **Faces 32 px and larger:** 62 of 64 masked; the miss is the same heavily
  occluded face as before.
- **Faces under 32 px:** 70 of 80.
- **The sign beside a face:** read exactly.
- **After Stop Live:** nothing remains.

**Alternatives.**
- **SCRFD:** rejected on paper. The only ONNX copies are unofficial mirrors, and
  InsightFace weights are for non-commercial research.
- **MediaPipe BlazeFace short-range** (Apache-2.0): misses distant faces, so it
  is not used for stored images. It *is* used for the on-device preview (§7).

## 7. Smooth on-device preview (no unmasked frame is shown)

The supervisor preview is drawn locally at camera rate (`smoothPreview.ts`).

**Each frame:**
- MediaPipe BlazeFace (on-device, WebAssembly) finds faces in that exact frame.
- Masks are drawn for those faces and for the server's latest full redaction
  regions (YuNet + pose), enlarged by their age.
- Drawing and masking happen in the same browser task, so an unmasked frame is
  never painted.

**Fail closed:**
- **Detector missing or failing:** the dashboard falls back to the
  server-redacted frames.
- **Server regions older than 1.5 s:** the same fallback.
- **Server redaction fails:** the preview stops at once.

**Measured** in Chrome with a 30 fps moving-faces video:
- **19–20 fps** preview, BlazeFace 17–21 ms per frame;
- AI analysis unchanged at 2.6 frames/s;
- server regions 6–315 ms old.

**Limit:** in the fraction of a second between server analyses, a small or
profile face that BlazeFace misses is covered only by the enlarged previous
server region. This is a display aid; stored, served and VLM images always use
the full server redaction.

**Raw pixels:** the browser canvas receives raw camera pixels and overwrites them
with masks in the same synchronous step before anything is shown.

## 8. Unrelated objects were masked in the preview: diagnosis and fix (2026-11-15, late)

**Measured in the real preview.**

Material: `tools/integration/evaluate_preview_masks.py` builds a 136 s camera file (1280×720, 30 fps). It contains:
- 15 WIDER pictures with real faces: frontal, profile, occluded, small and crowds;
- 65 hard negatives without people, from §6;
- 6 face-like artworks.

Each picture is held still, then panned like a turning head. A frame number is printed in a strip of 16 rows at the bottom of the frame.

`verify_local --monitor-seconds 140 --mask-audit` plays this file as the camera in Chrome. The real backend, models and an isolated PostgreSQL schema are behind it. The tool:
- reads the displayed preview canvas 4 times per second (mask cells and frame number);
- reads the redacted JPEGs saved in PostgreSQL;
- scores both against the ground-truth face boxes.

"False mask" means masked area farther than about 60% of a face's size from any real face.

**Where the false masks came from.** Baseline recording, current code at the time:

| Source | Share of a no-face view masked |
| --- | --- |
| BlazeFace (browser, threshold 0.4) | **6.4%** |
| Server YuNet regions | 2.2% |
| Server pose heads | 0.04% |

Root causes:
1. **BlazeFace short-range false positives.** On negatives every detection scored 0.41–0.64.
2. **BlazeFace read stale camera frames, so its boxes were misplaced.** It ran on the `<video>` element, and other readers of that element could receive an older camera frame than the one drawn. Boxes of about 330 px appeared beside the real faces, sometimes copied from the previous picture.
3. **Server regions stayed where they were and grew.** Each region stayed at its old position for up to 1.5 s while the camera moved, and grew to 2.3× its size. Large faces left big grey blocks on unrelated things.
4. **After a fast turn, regions from the previous view were drawn on the new one.**

**Fix** (`web/dashboard/src/services/smoothPreview.ts`). The backend detector is unchanged.
- **Everything is measured on the displayed pixels.** The frame is drawn into the preview canvas, then motion and BlazeFace use that canvas, then the masks are drawn. All of this happens before the browser paints.
- **The preview follows camera motion.** Each uploaded frame keeps an 80×45 grey thumbnail in the browser; it is never sent or stored. The preview matches it against the current frame (about 1–3 ms) and moves the server regions by the measured shift. Followed regions grow little, by 10–30% depending on age; the old 15–65% growth is used only when motion cannot be measured.
- **The view changed (fast turn).** If the frames no longer match, the server has not checked these pixels yet. The last masked frame is shown until fresh regions arrive; the hold count appears in Diagnostics.
- **BlazeFace threshold 0.75** (was 0.4). It runs on alternate frames and reuses its last faces, widened, in between.
- **The whole preview step** (draw, motion, detection, masks) may use at most half of the main thread, so face analysis keeps 2.6 frames/s.
- **Fail closed.** A detector error or a changed view replaces the not-yet-painted frame with the last masked one, or with plain grey.

**Results.** Real Chrome on the GPU, the same video and backend:

| | Before | After |
| --- | --- | --- |
| No-face views: share falsely masked | **7.96%** | **1.29%** |
| No-face views with more than 1% masked | 109 / 383 | 38 / 397 |
| Pictures with frontal faces: false area | 23.6% | 8.6% |
| Faces ≥ 32 px covered (≥ 70% of the face) | 220 / 372 (59%) | **305 / 359 (85%)** |
| Faces < 32 px covered | 121 / 348 (35%) | 178 / 364 (49%) |
| Profile faces ≥ 32 px | 18 / 30 | 20 / 28 |
| Heavily occluded faces ≥ 32 px | 72 / 120 | 103 / 121 |
| Preview frame rate (median) | 16 fps* | **19 fps** (p10 11) |
| AI analysis rate | 2.6 /s | 2.6 /s |

\* The baseline frame rate was measured in software-rendered Chrome. After the fix, software rendering gives 13 fps.

**Remaining false masks** come from server YuNet detections on objects: about 1.3% of a no-face view. Face-like artworks are also masked, which is acceptable. Changing the backend rule would trade away small-face recall (§6), so it was left as is.

**Stored images (PostgreSQL).** The backend is unchanged. In the audits:
- **No-face frames:** 0.2–0.3% falsely masked.
- **Faces:** 26/30 (≥ 32 px) and 15/20 (< 32 px) in one run. The misses were confirmed against the exact redaction regions: a 44 px profile face and a half-hidden 68 px face, both hard WIDER cases (§3–6).

Only 23–25 frames are saved per run, so these counts vary between runs.

**Diagnostics** (dashboard → Diagnostics):
- **"Preview masks (this frame)":** each mask's detector, score, position, age and reason; the share of the view covered on-device and by server regions; an option to outline each mask's source on the preview. Outlines are drawn over pixels that are already masked.
- **"Camera preview":** whether camera motion was followed, the shift and residual, and frames held.
- **Server responses:** `privacy.masks` gives the reason for each region (API doc).

**Limits.**
- Synthetic camera files, not a physical camera; the C270 was not available.
- A face entering the view between server analyses, 0.4–0.8 s apart, is covered only if BlazeFace (≥ 0.75, close faces) finds it, or after the next analysis.
- The edge newly revealed during a pan is covered only by BlazeFace until the next analysis.
- This is a display aid. Stored, served and VLM images always use the full server redaction.

## 9. Root cause of the remaining false masks, and the object check (2026-11-22)

**Method.** `tools/integration/evaluate_face_precision.py` now keeps every detector object
(not only people) with the cached model outputs. It reports which detector proposed each
false region on the 135 photos of ordinary objects, and which detected object (if any)
contains it. Rules are compared on the same cached outputs; real faces are 1,200 WIDER
validation images (4,372 faces ≥ 32 px).

**Where the 58 remaining false regions came from** (previous rule):

| Source | Regions |
| --- | --- |
| Weak (< 0.6), small YuNet "face", inside no detected object | 22 |
| YuNet 0.6–0.9, inside no detected object (sockets, manholes, lamps) | 12 |
| YuNet inside a detected **dining table** | 7 |
| YuNet inside a detected **pizza** | 5 |
| Pose "heads" on objects | 7 |
| Other (YuNet ≥ 0.9; inside car, bus, train, cell phone) | 5 |

So the server's YuNet is the source, not the pose model or the mask expansion. Most cases
are textures the object detector cannot name (sockets are not a COCO class).

**Fix: object check** (`privacy.select_faces`, `OBJECT_VETO_*`). A face detection is dropped
when all of these hold:
- at least 70% of its box lies inside a same-frame detector object of a face-free class
  (clock, pizza, cake, bowl, cup, sink, oven, toilet, stop sign, fruit…) with confidence ≥ 0.5;
- and no person corroborates it (no pose head keypoints near it, and it is not in the upper
  part of a pose or detector person).

Screens (tv, laptop, cell phone) can show real faces, and people sit at tables and in
vehicles, so those classes never veto a face. The live pipeline already had the detections
(they now reach the face selector); no new model and no extra time.

| Rule (same cached outputs) | Faces ≥ 32 px | Profile | Heavy occlusion | 16–31 px | Object photos with a false mask | False regions | Object area masked |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Previous | 4196/4372 (96.0%) | 274/310 | 479/561 | 3231/3750 | 30 / 135 | 58 | 1.21% |
| **+ object check (≥ 0.5)** | **4196/4372 (96.0%)** | **274/310** | **479/561** | **3231/3750** | **28 / 135** | **52** | **1.13%** |
| + object check (≥ 0.35) | identical to ≥ 0.5 | | | | 28 | 52 | 1.13% |

- No real face was lost in any group; false regions fall by 10%.
- **Not done, and why.** Dropping the 22 small weak detections would expose about 7% of
  small faces (measured in §6). Adding "dining table" to the check would risk faces of
  people seated at a table. The 12 strong socket-like detections have no object evidence
  to check against.

**Browser preview.** The preview draws the server's regions (§7–8), so it gains the same
reduction. BlazeFace (≥ 0.75, on-device) is unchanged.

**End to end (real Chrome, backend and PostgreSQL; mask-audit video).**

| | 2026-11-15 | 2026-11-22 (3 runs) |
| --- | --- | --- |
| Preview: no-face views falsely masked | 1.29% | 1.20–1.26% |
| Preview: faces ≥ 32 px covered | 305/359 (85%) | 384/454 (85%), 313/363 (86%) |
| Preview: faces < 32 px covered | 178/364 (49%) | 276/518 (53%), 185/353 (52%) |
| Stored images: faces ≥ 32 px | 26/30 | 3/8 – 5/10 |
| Stored images: faces < 32 px | 15/20 | 0/13 (one crowd frame) |

The stored-image drop was investigated, not assumed. All three new runs stored the same crowd
picture (frame 726, "small faces"), because the 20-second keyframe timer fell on it; the
committed version stored other pictures in its run (22/22 and 16/20). Looking at the stored
image, every front-row face is masked; the unmasked faces are tiny faces under bearskin hats
that YuNet misses in that picture. On every 5th frame of every face segment of the video
(1,075 face instances, zoom and pan included; `tools/integration/check_object_veto_video.py`),
the live redaction path gives **identical** coverage with and without the object check
(500/544 ≥ 32 px, 384/531 < 32 px; no frame where it reduced a face mask). So this is the
known small-face limit (§3, §6), exposed by which frame was stored, not a change in redaction.

**Limits.** Photos and synthetic video only; no physical room test with people and household
objects in this session. Tiny faces in crowds remain the weakest case for stored images. The
supervised check in `PRODUCT_ACCEPTANCE.md` still applies.

## 10. Natural privacy blur instead of grey boxes (2026-11-26)

**What changed.** The same regions as before (§2: YuNet faces, pose heads, small-person bands; nothing about
*which* areas are masked changed) are now blurred instead of filled with grey, everywhere a mask was applied:

| Place | Code |
| --- | --- |
| Stored, served, OCR, Qwen and server-preview images | `backend/integration/privacy.py` `blur_regions` |
| iPhone smooth preview (Apple Vision faces + server regions) | `mobile/WorldOutLoud/Live/SmoothPreview.swift` `privacyBlur` |
| Browser smooth preview (BlazeFace + server regions) | `web/dashboard/src/services/smoothPreview.ts` `blurBox` |

**Why it is irreversible, not cosmetic.** Inside each box only a smooth enlargement of at most 4 × 4 area
averages of that box remains (`BLUR_CELLS = 4` across its longer side). A face — the inner ~2/3 of a YuNet box
after its 25% margins — keeps fewer than 3 averages across. Detail that is not in the averages cannot be
restored by any deblurring. A soft fade (15% of the box) lies **outside** the box only; the box itself is always
fully replaced. Boxes that overlap read the already blurred pixels, so a small box never re-exposes finer detail
of a larger one. The fast-turn "mosaic" of the previews keeps the same 16 blocks, now smoothly enlarged.

**Fail closed, unchanged.** A detector error still refuses the frame (§2.5). If blurring a region fails, that
region gets the solid grey fill. The previews keep their rules (§7–8): a detector error shows the last protected
frame or grey; stale server regions stop the preview. The Qwen prompt now says faces are "deliberately blurred".

**Strength, measured** (`tools/integration/evaluate_face_blur.py`, real YuNet + pose, 300 WIDER validation
images, 4,398 masked regions). A structural proxy — no face recognition is run, by design: does YuNet (threshold
0.3) still find a "face" inside a blurred region?

| Cells across a region | Regions where YuNet still finds a face | Fine detail left in faces ≥ 32 px (median / p95 of original) |
| --- | --- | --- |
| Solid grey (before) | 5 / 4,398 (0.1%) | — |
| 6 | 768 (17.5%) | 4% / 9% |
| 5 | 578 (13.1%) | 3% / 8% |
| **4 (chosen)** | **388 (8.8%)** | **3% / 7%** |
| 3 | 248 (5.6%) | 3% / 6% |

What YuNet still finds is a skin-coloured oval with a darker top (hair): presence, not identity. 4 cells halves
the 6-cell rate; 4-cell samples were checked by eye and look like a natural heavy blur (3 cells was measured but
not inspected visually). `BLUR_CELLS` is one constant if the team prefers 3.

**End to end** (`tools/integration/check_blur_e2e.py`: 40 WIDER photos uploaded through the real frame API and
models; the preview copy the backend returned was compared with the original): **134/134** masked faces of 24 px
or more had their fine detail removed (≤ 25% of the original's spread left, no correlation with it), including
**21/21 at the frame edge** and every frame with several faces. Below 24 px (crowds with 500–1,200 regions in a
480 px preview) the check cannot separate 4 averages from the face itself; those faces are not identifiable.
Stored copies were not selected by memory in that run; they are the same redacted array (unit tests check them).

**Cost.** Masking step on WIDER photos: blur 7 ms median, 50 ms p95, 140 ms worst (crowds with hundreds of
regions), vs 0.4 ms for grey. A first version that blurred at full resolution took up to 6.2 s on crowds and was
replaced by smoothing at 8 px per cell. Live frame round trip in the spoken-latency runs: 122 ms before, 120 ms
with blur. iPhone preview cost was not measured (no device here): per box one 4 × 4 thumbnail and a ≤ 64 × 64
fade mask; the whole-frame snapshot is retaken only when boxes overlap.

**Audit tools updated.** `verify_local --privacy-audit` and `evaluate_preview_masks.py` counted *grey* pixels.
They now count a region as masked when its fine detail is gone (blurred or grey). Thresholds were set
conservatively: 93% of blurred faces count as protected and 1.4% of unblurred faces would, so the audit
under-reports rather than over-reports protection. The full Chrome preview audit (§8) was **not** re-run.

**Not verified here:** the iPhone build and preview (no Xcode on this Windows laptop), a physical camera, real
people. The supervised check in `PRODUCT_ACCEPTANCE.md` still applies; expect blurred faces where it says grey.

## 11. Animals and symbols were blurred (2026-11-26, phone test)

**Where the false blurs come from.** The phone preview draws the server's regions plus its own on-device detector
(web BlazeFace at ≥ 0.75; iOS Vision). After the §8 fix, the remaining false masks in the preview were the server's
YuNet regions (§8 table), so the fix is on the server. Attribution on the object hard negatives (same model outputs):
small weak YuNet detections that are always masked (27 regions: wheels, buttons, manholes, doorknobs), confident
YuNet "faces" (12) and pose heads (9). On dog/cat photos the object check of §9 did not apply: animals were not in
its class list, and the pose model's "person" on an animal produced a head mask.

**Change (`privacy.py`).** Dog, cat, bird and teddy bear join `OBJECT_VETO_CLASSES` (same rule: only a face with no
person box or head keypoints around it); a pose head whose pose box lies inside such an animal, with no detector person
there, is not masked (`pose_head_on_animal` candidate). Horses, cows and elephants are left out: a rider's face lies
inside them (2 real faces lost when they were included). `SMALL_WEAK_SCORE` stays 0.3: raising it to 0.4 removed 6 of
28 object photos with a false mask but left 80 more small real faces (16-31 px) unprotected (86.2% → 84.1%).

| Same raw outputs (YuNet ≥ 0.3, pose, YOLO26n) | Before | After |
| --- | --- | --- |
| WIDER real faces ≥ 32 px protected (1,200 images) | 4196/4372 (96.0%) | 4195/4372 (96.0%) |
| Profile / heavily occluded ≥ 32 px | 274/310 / 479/561 | unchanged |
| Faces 16–31 px | 3234/3750 (86.2%) | unchanged |
| Animal, animal drawing, logo, emoji, round-sign photos without people (30): with a false blur | 4 (4.2% of area) | **2 (0.8%)** |
| Object hard negatives (135) / face-like artworks (20) | 28 / 10 photos | unchanged |

The lost real face: a face inside a detected dog's box with no person detected. Still false: confident YuNet "faces"
on some round objects, cartoons and masks; removing them would expose real faces. The 30 photos are openly licensed
Commons images (ignored `data/audit/face-negatives`, `fetch_commons_samples --set face-negatives`) plus existing
animal photos. The on-device preview detectors were not re-measured on them.

## 12. A fan was blurred (2026-11-27, phone test)

**Which detector.** Still photos of fans are not the problem: on 4 electric and 12 ceiling fans the server masked one
(a small weak YuNet "face") and the web preview's BlazeFace none at its 0.75 threshold (run in Chrome on the same
photos at 960 px; also 2/80 round objects, 0/16 fans). Under phone conditions (camera shake 9-31 px, fan farther away)
the server masked 17 of 96 fan frames, mostly through **YOLO26n-pose**: a low-confidence pose "person" (0.2-0.4) on
the hub and blades with plausible head keypoints became a head mask, and also "corroborated" weak YuNet faces nearby.
The obstacle detector saw no person in any of them. YuNet's own landmarks were tried as a filter and rejected: they are
face-shaped on plates and fans too (32/33 non-human weak detections passed a geometric check).

**Change.** `POSE_ALONE = 0.4`: a pose person that no detector person (≥ PERSON_HINT) overlaps counts as human
evidence (head mask, face corroboration) only from confidence 0.4.

| Same model outputs | Before (§11) | After |
| --- | --- | --- |
| Fan frames with a false mask (shaken / farther, 96) | 17 | **9** |
| Object hard negatives with a false mask (135) | 28 | **21** |
| WIDER faces ≥ 32 px protected | 4195/4372 | 4188/4372 (−7, 95.8%) |
| Profile / heavy occlusion ≥ 32 px | 274/310 / 479/561 | 273/310 / 478/561 |
| Faces 16–31 px | 3234/3750 | 3228/3750 |

0.5 and 0.6 removed slightly more fan masks (9 and 7) but lost 11 faces ≥ 32 px. Still masked on fans: confident pose
people (0.46-0.69), confident YuNet faces and small weak ones; removing them would expose real faces. The processed
images were inspected (before/after sheets; real crowd, profile and occluded faces still blurred). A mask on a fan can
also come from the preview carrying the previous checked frame's regions while the camera moves (§8); Diagnostics →
"Show mask sources" names the source of every mask on screen.
