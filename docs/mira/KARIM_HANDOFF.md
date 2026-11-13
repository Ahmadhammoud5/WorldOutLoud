# Mira -> Karim: iPhone and OCR handoff

Mira's vision/storage modules work standalone. They are **not yet connected to
the iPhone or FastAPI ingestion**. For backend implementation details see
[Ahmad's integration handoff](INTEGRATION_HANDOFF.md). Existing HTTP contracts and
Swift examples remain in [ASSISTANT_API.md](../ASSISTANT_API.md).

## What Mira provides

- OpenCV prepares frames: resizing, blur checks, duplicate filtering and optional
  enhancement of dark images. Some frames are deliberately not stored.
- YOLO26n, or optional RF-DETR Nano, detects objects in the prepared image.
- PostgreSQL stores the saved JPEG, timestamp, stream identifier, detections,
  image dimensions, quality information, OCR text and optional caption.
- Search combines time, object labels, stream and OCR/caption text. Text search
  matches literal case-insensitive substrings; it is not a question parser.
  Optional semantic search is currently disabled.

## How Karim's OCR text can be stored

There are two existing **Python-level** paths, not mobile API endpoints:

1. **OCR during processing:** `Pipeline(database, detector=None, selector=None,
   ocr=None)` accepts an optional synchronous OCR callback. It receives the
   prepared OpenCV BGR image and must return a text string. The pipeline stores
   that text with the accepted frame. Karim owns the OCR engine; Mira stores its
   output. A phone's precomputed OCR text is not automatically a callback input.
2. **OCR after storage:** Ahmad can associate an authorized OCR result with the
   saved frame and call `db.enrich(frame_id, ocr_text=recognized_text)`.
   `frame_id` comes from a successful `Pipeline.ingest(...)` result. A rejected
   frame has no saved ID; its text must not be attached to another image.

The backend can then use `db.search(text=recognized_phrase, stream=authorized_stream)`
with optional `start`/`end` time filters. This searches **OCR OR caption**.
`enrich` replaces the OCR text; it does not append a result history. The current
schema stores plain OCR text, not per-word boxes, confidence or OCR language.
Captions are separate from OCR; no caption generation is supplied by Pipeline.

## Proposed information to send to Ahmad

These are requirements for a **future agreed ingestion payload**, not fields
currently accepted by the assistant routes:

| Information | Meaning |
|---|---|
| Encoded frame bytes and MIME type | Actual JPEG/PNG/WebP content, not a phone-local path. Agree image orientation and size limits. |
| Capture timestamp | When the image was captured, with timezone/UTC information; distinguish it from upload/processing time. Mira's pipeline receives epoch seconds. |
| Stream/session identifier | Identifies the camera session for ordering and frame selection. Ahmad must validate its ownership; the string alone is not authorization. |
| OCR text, when available | Actual recognized text, tied to that exact frame. Missing OCR is not proof that no text exists. |
| Frame association identifier | Agree a client frame ID or sequence number so delayed OCR and retries can be matched without confusion. No such transport contract exists yet. |

The iPhone should communicate with Ahmad's backend, **never directly with
PostgreSQL**. Database credentials stay server-side.

## Proposed end-to-end flow

1. Karim captures an image and its timestamp/session information on the iPhone.
2. The app sends the frame through an agreed, authenticated FastAPI ingestion
   interface. OCR may arrive with it or later, depending on the team's decision.
3. Ahmad validates the upload and authorization, decodes bytes to BGR, and calls
   Mira's pipeline off FastAPI's event loop. Each camera stream has its own
   selector state, with processing serialized for that stream.
4. Mira prepares the frame, runs detection and any configured OCR callback, then
   stores accepted observations. The pipeline returns a saved ID or a rejection
   reason. Ahmad defines how the app receives that outcome.
5. If OCR arrives later, Ahmad verifies the frame association/ownership before
   attaching it. Later authorized searches can retrieve image evidence and text.
6. Ahmad's assistant selects suitable evidence and generates an answer; Karim's
   app displays it and uses native speech. Historical images must not be presented
   as evidence of current surroundings.

Today, `/ask` accepts image + text question, `/transcribe` accepts audio, and
`/assistant/ask` accepts audio + image, using multipart uploads. They do not
provide stream/session ingestion, external OCR submission or stored-frame upload
contracts. Do not add proposed metadata to them without agreement. The retrieval
provider adapter is also still missing; follow the shared API document when
integrating it.

## Decisions to agree before connecting real data

- **OCR location/timing:** phone or server; before/after frame selection; how to
  handle rejected frames, delays, errors and repeated OCR updates.
- **Image/text association:** exact frame ID, retry behavior, orientation and
  resize/crop transformations. OCR boxes, if added later, need an agreed coordinate
  system because stored images may be resized/enhanced.
- **API payloads:** endpoint/transport, field names, MIME/size limits, timestamp
  format, upload acknowledgement and rejection/error responses.
- **Authorization:** authenticated users, session ownership and permitted retrieval
  scope. Current `FrameRequest` has no user/session/capture-time fields; a database
  `stream` filter alone does not prevent cross-user access.
- **Privacy and freshness:** consent, retention/deletion, no private media/text in
  logs, and rules for using current versus historical observations.

## Responsibility split

| Person | Ownership |
|---|---|
| Karim | SwiftUI app, camera/microphone capture, mobile transport with Ahmad, PaddleOCR implementation/evaluation, dashboard and native speech. |
| Ahmad | FastAPI contracts, validation/authentication, async worker integration, speech/VLM services, frame association and retrieval-provider composition. |
| Mira | Frame processing/selection, detector evaluation, PostgreSQL storage, structured retrieval and database evaluation; consumes Karim's OCR output. |

Everyone reviews shared contracts and tests the integrated flow. This document
proposes coordination; it does not claim the mobile/backend integration is done.
