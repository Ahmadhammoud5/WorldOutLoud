# WorldOutLoud client integration handoff

This is an **agreement checklist**, not a new API specification. No paths,
message formats, tokens or streaming protocol are agreed by this document.
[`docs/ASSISTANT_API.md`](../docs/ASSISTANT_API.md) remains the authoritative shared
contract. Accepted team interfaces should be recorded there before implementing
real adapters. Backend/CV/database code has not been changed for stabilization.

## Latest physical Streaming verification — user reported

Karim personally verified the current presentation on his **iPhone 15 Pro**:

| Check | Result |
| --- | --- |
| Normal-mode Streaming preview visible | PASS |
| Normal-mode Streaming preview moving | PASS |
| Production streaming correctly unavailable | PASS |
| Mock streaming preview remains moving | PASS |
| Delivered-frame counter increases | PASS |
| Preview remains moving after Stop Streaming | PASS |

These user-reported results supersede earlier pending statements for these six
checks. They verify local camera preview and mock frame delivery only. **Real
iPhone-to-website streaming and backend frame receipt were not tested.** Landscape,
maximum Dynamic Type, compact speech controls and missing-server VoiceOver checks
remain separate acceptance work unless explicitly reported elsewhere.

## Current functionality and evidence

- Native camera, local recording/snapshot questions and Apple TTS are implemented.
  Karim reports physical iPhone 15 Pro camera/microphone, English/French/Arabic
  TTS, Stop/Replay, mock streaming modes/recovery/cleanup and camera reuse passed.
  Arabic speech is understandable but somewhat unnatural; no voice-quality fix
  is claimed. Native accessibility checks were reported completed.
- The Streaming sheet now receives the Camera screen's existing `CameraManager`.
  Its preview stays above independently scrollable controls; state changes do
  not replace it. The underlying preview layer is detached while the sheet owns
  the binding and restored on dismissal. The same `AVCaptureSession`, inputs,
  output and latest JPEG pipeline remain owned by the Camera screen. Neither
  the sheet nor transport Start/Stop starts or stops capture. Camera lifecycle
  and explicit camera retry remain with the existing owner.
- Normal Debug and all Release builds still disable network streaming. Only an
  explicit Debug diagnostic enables the memory mock. The Simulator preview is
  an unavailable-camera surface, not fake live footage; generated mock samples
  never become camera evidence. Karim reports the current iPhone preview and
  mock delivery checks passed, as listed above.
- Dashboard features run with fictional fixtures. Karim reports Mac/iPhone
  Safari, VoiceOver, landscape, navigation, evidence/history/search/scenarios
  passed before stabilization. The new narrow-card layout needs device recheck.
  The new camera-frame receiver seam is tested with injected synthetic bytes,
  not an actual iPhone or backend connection.
- OCR preserves lazy initialization, synchronized reuse, polygons/confidence,
  evidence v1, languages and opt-in Arabic profiles. No metrics or algorithms
  changed. Arabic remains less reliable with mixed numerals/complex text. Fresh
  synthetic smoke matches are narrow regression evidence, not accuracy gains.

## Existing sender boundary (iOS)

`FrameStreamingTransport` remains `connect()`, `send(StreamingFrame)` and
`disconnect()`, all async with throwing connect/send. A fresh instance is made
by the injected factory per explicit Start. The future factory can capture an
approved configuration snapshot and an asynchronous credential provider; the
transport's connect implementation owns agreed authentication/session negotiation.
No auth/token storage or network implementation is shipped now. Do not put
credentials into launch flags, UserDefaults, frame metadata or logs.

`CameraStreamingModel` owns idle/connecting/streaming/stopping/failed, safe errors,
explicit retry and cancellation. Stop waits for disconnect before another start.
The adapter must cooperate with cancellation, use bounded I/O timeouts, and make
close complete even if the caller was cancelled. Connect/send/close are serial.
A socket-opening task must not outlive its cancelled owner.

`StreamingFrame.sequence` is a local ordering value, **not a global frame ID**.
`capturedUptime` is monotonic local sampling time; `image.receivedAt` is wall-clock
receipt and `presentationTime` is capture-pipeline metadata. None is an agreed
server timestamp/exposure clock. The adapter must map these to agreed session,
frame-ID and clock rules; do not fabricate global IDs or wire fields now.

One send is in flight, plus the latest capture slot. Intermediate samples are
dropped, preserving snapshot access without consuming that slot. Existing local
freshness/size bounds are not negotiated server limits, server acknowledgment or
end-to-end latency guarantees. Transport send completion must eventually have a
precise acknowledgment meaning supplied by Ahmad.

## Existing receiver boundary (web)

`LiveFeedService.kind` distinguishes demo from a future verified camera adapter.
`connect(signal, receive, context?)` returns an idempotent disposer. The internal
`LiveFeedContext` holds an opaque session identifier plus an async `authorize`
callback. The adapter invokes the provider with cancellation and applies the
team's agreed authentication; the component never handles/stores raw credentials.
This callback is not a token format, handshake or proposed authentication scheme.

`CameraFeedFrame` describes the UI's in-memory JPEG Blob, ID, subscription-scoped
sequence, optional capture time, client receipt time and optional associated
object/OCR evidence. These are **view models, not server messages**. The future
adapter must validate/decode its negotiated wire format and normalize ordering,
timestamps and evidence identity before emitting an event. A lower sequence is
dropped within one connection; sequences reset on explicit reconnect. Receipt
labels are not presented as capture times. Capture-clock agreement remains pending.

The hook coalesces bursts into one pending latest frame per animation paint, rejects duplicate/old
sequences and malformed/empty/non-JPEG or >10 MiB payloads (provisional local
bounds), and ignores stale callbacks after cancellation. The image view creates
one object URL for its current Blob and revokes it on replacement, stop, failure,
context change and unmount. No URL fetch, browser camera, file persistence or raw
media logging is added. Decoder/React/browser internal buffering still needs
measurement with the actual agreed rate; this is not a bandwidth/memory benchmark.

There is **no production adapter, subscription URL, socket, backend configuration
screen or activation path** in the dashboard. App composition always creates
mock services. `verified-camera` is an injection capability for future adapters
and tests, not proof that a server was verified. It requires an explicit session
context even in injected tests. Before real use, agree the contract/security,
implement and verify the adapter, then update global demo branding/composition
and provenance checks together. Do not turn a fixture flag into a real connection.

This architecture can accommodate an adapter using WebSocket/JPEG if the team
approves it; it makes no assumption that WebSocket or WebRTC already exists.

## Required from Ahmad

1. Approved HTTPS origin reachable/trusted on the iPhone; secure sender and
   receiver transport addresses and allowed web origins. Keep ATS/TLS validation;
   no global ATS bypass, cleartext temporary endpoint or hardcoded address.
2. Authentication mechanism, credential provisioning/refresh/revocation, token
   scopes/lifetimes, phone user/device/session ownership, and web subscription
   authorization. Confirm privacy and logging rules before media leaves a device.
3. Streaming protocol/version, session creation/join/start/stop/expiry, handshake
   and teardown. Provide real request/response/event examples and a test server.
   Do not assume WebRTC, WebSocket or another transport from this scaffold.
4. Encoding/MIME, binary/message framing, orientation, dimensions/byte limits,
   rate/bandwidth targets, sequencing, unique frame IDs and timestamp units/clock
   semantics, including what counts as stale/current versus historical evidence.
5. Delivery acknowledgment meaning (received/decoded/stored/processed), ordering,
   duplicate handling, drop policy/credits, outstanding-frame limits and timeouts.
6. Web subscription contract: session authorization, first/latest-frame delivery,
   optional evidence association, cancellation, disconnect and browser navigation
   cleanup. Supply a contract-test fixture for both sender and receiver.
7. Safe structured errors/close reasons; auth expiry, retry/reconnect/backoff and
   offline/timeout behavior. No silent auto-resume or unauthorized fallback.
8. History/frame-details/Q&A pagination and access scope; durable IDs, timestamps,
   model names, evidence associations, deletion and safe error forms.
9. Distinct HTTP liveness, model readiness, stream/processing/queue status with
   observation time/unknown/stale semantics. `/health` proves liveness only.
10. Consent, retention/deletion, cache/signed-preview expiry and authorized session
    access; rejected-media and revoked-access integration acceptance cases.

## Required from Mira (coordinate API ownership with Ahmad)

1. Detection labels/classes, confidence scale, boxes/polygons/coordinate space,
   model/version and failure/no-result distinctions.
2. How detection and Karim's OCR evidence schema v1 attach to the **same** stable
   frame/session ID, dimensions/orientation and timestamp. Preserve OCR line text,
   language, confidence and polygons; flat dashboard summaries are not the schema.
3. Database insertion/query ownership, frame/detail/search result contract, cursor
   ordering, authorized image/thumbnail access and missing/deleted evidence behavior.
4. Retrieval permission boundaries, current versus historical freshness, evidence
   selection identity and cancellation/timeouts for the existing FrameProvider.
5. Consent, retention/deletion and derived-evidence deletion rules; no private
   media, user/session ownership or authorized search scope should be inferred.

## Remaining independent QA gate

The earlier stabilization run passed 132 unit tests. The latest UI run passed
33/34 cases, including the new fully-visible caption control. The
remaining contrast audit identifies offscreen mock text using fixed-header
pixels in the missing-server screen. It remains failing and unfiltered; it is
not a pass. Controlled evidence supports a runtime audit pixel-sampling limitation.
All Streaming presentation cases and all four final builds passed. The six current
physical Streaming checks passed according to Karim; speech/landscape/maximum-text
layout checks remain separate follow-up. See XCODE_TESTING_GUIDE.md for exact evidence and final-source results.
Resolve/independently validate the audit before marking QA/Git preparation green.

## Integration acceptance gate

Client-only mock/compile tests and user-reported physical checks make these
components ready for **contract agreement and adapter integration work**, not
production streaming. Before enabling transmission, verify approved auth/TLS,
end-to-end frame identity/ordering/acknowledgments, cancellation/disconnect,
revocation/retention, optional evidence association and no mock-as-real labeling.
Moving preview and mock delivery in the current presentation are user-reported PASS.
Landscape/Dynamic Type and compact stacked speech controls still need a separate
physical recheck. Simulator cannot establish moving camera pixels, phone audio
quality, device thermals, bandwidth or sustained camera/decoder memory behavior.
