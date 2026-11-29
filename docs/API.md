# WorldOutLoud API

**Transport:**
- HTTPS on the private LAN. Bodies are **multipart** (not JSON/base64) unless noted.
- Errors are `{"detail": "message"}`, or `{"detail": [...]}` for validation errors.
- Both the web app and the native iOS app use these routes. Architecture: [ARCHITECTURE.md](ARCHITECTURE.md).

## Summary of the routes the applications use

| Method and path | Who | Purpose |
|---|---|---|
| `GET /health` | All | Liveness only: `{"status":"ok"}` |
| `POST /local/bootstrap` | Web app | Exchanges the launch code (laptop) or a 6-digit pairing code (header `X-WOL-Pair`) for a cookie session with a CSRF token |
| `GET /local/pairing` | Web app (laptop) | Shows the phone address and a fresh pairing code |
| `GET /local/ca.crt` | Phones | The public local CA certificate to trust |
| `POST /local/session`, `DELETE /local/session` | Web app | Start a consented session (JSON `{consent, language}`) / stop it and delete its data |
| `POST /native/pair` | iOS app | Exchange the 6-digit pairing code for a device grant |
| `POST /native/session`, `DELETE /native/session`, `DELETE /native/grant` | iOS app | Start/stop a consented session; remove the grant |
| `POST /sessions/{sid}/frames` | Both | One JPEG frame: `image`, `sequence`, `sampled_at`, optional `camera_facing`, `camera_pitch`, `device_moving`. Returns the frame acknowledgement: quality, warnings, privacy, blurred preview |
| `POST /sessions/{sid}/prepare` | Both | The user started speaking: ordinary warnings wait |
| `POST /sessions/{sid}/prefetch` | Both | First pause: Qwen pre-reads the current blurred view |
| `POST /sessions/{sid}/assistant/ask` | Both | The question: `audio` file, `mode` (`auto`), optional `language_hint`, `stream=true` for NDJSON sentences, `speech` (`local`, `piper`, `natural`). The final event carries the full answer (question, language, answer, evidence, timings, `memory`, `visual_evidence`, `visual_checks`) |
| `POST /sessions/{sid}/speech` | Both | WAV for a stored answer, a recent alert or a fixed phrase (JSON) |
| `POST /sessions/{sid}/language` | Both | Change the session language |
| `GET /sessions/{sid}`, `GET /sessions/{sid}/runtime` | Both | Session status; model and runtime diagnostics |
| `GET /sessions/{sid}/live` | Dashboard | Newest blurred frame (JPEG) |
| `GET /sessions/{sid}/frames`, `/frames/{id}/image` | Dashboard | Stored views (time, objects, OCR text) and their redacted images |
| `GET /sessions/{sid}/events` | Dashboard | Remembered signs and text |
| `GET /sessions/{sid}/memory/visual?q=…` | Dashboard | Appearance search (CLIP text → image) |
| `GET /sessions/{sid}/frames/{id}/similar`, `GET /sessions/{sid}/memory/similar-to-current` | Dashboard | Similar views (image → image) |
| `GET /sessions/{sid}/memory/visual/status` | Dashboard | Image-embedding coverage |
| `GET /sessions/{sid}/questions` | Dashboard | Questions and answers of the session |
| `DELETE /sessions/{sid}` | Both | Delete the session and everything it stored |
| `POST /ask`, `POST /transcribe`, `POST /assistant/ask` | Legacy | Single-image API (no database), kept compatible |

**Contract rules:**
- **Compatibility:** keep `/ask` (`image` + `question`), `/transcribe` (`audio`) and `/assistant/ask` (`audio` + `image`) compatible.
- **Additions only:** new response fields are additive, and clients ignore unknown fields.
- **Audit field:** `question_text` on `/sessions/{sid}/assistant/ask` is accepted **only** by a test backend started with `WOL_AUDIT_TEXT_QUESTIONS=1`. A normal backend ignores it.

The detailed contract follows. It was written as the system grew, and dated notes record when each part was added.

---

## Opt-in team integration protocol 1.0 (November 13, 2026)

This section is the shared contract for `integration/full-system`. The following
Milestone 4 sections retain the legacy single-image contracts and historical results.
Operational setup is in [SETUP.md](SETUP.md).
The phone transport has been edited on Windows and requires Xcode/device verification.

The integration is disabled unless `WOL_INTEGRATION_ENABLED=1`. It requires a
server-only `WOL_API_KEY` of at least 32 characters, PostgreSQL, and configured local
models. It uses Mira's existing `Pipeline`/`Database.search`, Karim's `OCRExtractor`
and evidence converter, and Ahmad's existing speech/orchestration/VLM services.
No models are fetched by this adapter. Optional `WOL_OCR_PYTHON` selects a persistent
local OCR subprocess in Karim's separately pinned environment; BGR pixels cross
anonymous pipes, with a 90-second IPC deadline. It creates no second HTTP backend.
Without that setting OCR runs in the backend environment, whose compatibility must
be verified before enabling it. `WOL_OCR_ENABLED=0` / `WOL_DETECTOR=none` explicitly
disable stages for transport/storage checks; these runs are incomplete demos.

### Identity, access and consent

This is a single-operator laptop demo with up to four independent consenting
sessions, not a multiuser account system. The operator uses `Authorization: Bearer
<operator-key>` only for session creation. A returned random session capability
authorizes sending, reading and deleting **that session only**. Anyone holding it
has these rights; provision it privately to the consenting tester and dashboard.
The operator key is never sent to the phone. Tokens travel in headers, never URLs,
launch flags, logs or UserDefaults/localStorage. Only token hashes persist server-side.
The session ID alone grants no access. There is no global/cross-session search.

In integration mode all media/session endpoints require HTTPS; the legacy media
routes additionally require the session bearer and `X-WOL-Session: <id>`. Their
multipart names and JSON success/error shapes remain unchanged. Without integration
mode their original stateless, loopback development behavior is preserved. `/health`
remains unauthenticated liveness only. Direct TLS deployment disables forwarded-header
trust; there is no global ATS exception or certificate-verification bypass. No CORS
is enabled: host the dashboard under the backend's `/dashboard/` HTTPS origin.

### Session lifecycle and bounded resources

`POST /sessions` is JSON `{ "consent": true, "language": "en" }` (also `fr`, `ar`).
The language explicitly selects OCR recognition, independently of Whisper's detected
question language. Creation initializes/reuses that language's local extractor and
fails with 503 if it cannot initialize. Success is 201:

```json
{"id":"<server UUID>","token":"<private random capability>","expires_at":"<UTC ISO time>","protocol":"1.0"}
```

Each session expires 15 minutes after creation, with no renewal. The consenting
local application may replace it with a new session, deleting prior evidence;
this is not an extension of the old capability. Phone resume remains explicit.
Access expires immediately by server clock. A five-second sweeper deletes its
frames, objects, OCR payloads, questions and selector/live state; blocked native
work/database outage can delay physical deletion, but cannot authorize expired reads.
`DELETE /sessions/{id}` revokes and deletes immediately when the worker is available.
Stop Streaming ends transmission while retaining the session for review until
explicit deletion/expiry. Graceful shutdown deletes integration sessions; restart
revokes/removes any recorded integration leftovers. Standalone Mira observations
are preserved. Run exactly one backend process; multiple workers/instances sharing
this integration database are unsupported. Docker volumes survive service stops;
normal database backups/WAL need the operator's own retention policy.

At most 100 selected frames and the latest 100 answers are retained per session.
Additional frames receive 429; delete/start another session. Full frames are bounded
to 10 MiB/20 MP. A session's raw preview uses one replaceable slot and becomes
unavailable after five seconds. No request audio is persisted. Responses use
`Cache-Control: no-store`. Media/error diagnostics must never be logged.

### Frame sender: HTTPS multipart, one outstanding request

`POST /sessions/{id}/frames`, session bearer required:

| Part | Contract |
| --- | --- |
| `image` | Actual JPEG bytes, MIME `image/jpeg`, <=10 MiB and <=20 MP; upright pixel orientation. EXIF is normalized before processing. |
| `sequence` | Integer 0..9007199254740991, strictly increasing per session; gaps are allowed. |
| `sampled_at` | Finite Unix seconds at client sampling receipt: the phone's `CameraFrame.receivedAt`, or desktop JPEG draw time, **not verified exposure time**. Strictly increasing, within 10 seconds past / 2 seconds future of server time. If the session's FIRST frame is outside that window but within 600 s (phone and laptop clocks disagree), the difference is measured once and later frames are converted and checked against the same window; the acknowledgment then carries `clock_offset_s` (seconds added) and still echoes the client's own `sampled_at`. Synchronize clocks anyway. |

Whole multipart bodies, including chunked bodies, are bounded to 21 MiB. The
receiver validates and offloads normalization, OpenCV, detection, OCR and SQL to
one dedicated serialized worker. Models stay warm; each session has a separate
selector. A transaction stores Mira's frame/objects/plain OCR text and full OCR
v1 evidence together. Polygons and object boxes refer to the exact prepared,
resized/enhanced pixels, with stored width/height; live preview uses source pixels,
so these boxes must not be overlaid onto it without a transform. Vendor ordering,
confidence, language and Unicode strings remain unchanged. Empty OCR means no text
recognized; disabled OCR yields null evidence. Failures never become empty success.
Integration wraps Mira's unchanged selector (`backend/integration/selection.py`).
Her absolute Laplacian threshold (65 at up to 1280 px) rejected every real 720p
webcam frame measured on the project laptop (clear scene ≈ 20). Integration instead
measures sharpness at a 640 px analysis width with an absolute floor of 10 (heavy
Gaussian/motion blur ≈ 2–6, clear webcam scenes ≈ 45–90) plus a relative check:
below 40% of the stream's recent median is `motion_blur`. Mean brightness below
20 is `dark`. Interval/duplicate/low-light enhancement remain Mira's code; an
unchanged scene is re-stored for visual memory every 10 seconds (standalone
default stays 15). Memory is rolling: each session keeps its newest 100 frames,
never pruning a frame cited by a saved answer.

Acknowledgment follows completed processing and successful storage transaction:

```json
{"stored":true,"id":123,"reason":"new","sequence":7,"sampled_at":"<UTC ISO time>","received_at":"<server UTC receipt>","acknowledgment":"processed",
 "current_ready":true,"quality":{"usable":true,"issue":null,"sharpness":47.4,"baseline":46.0,"brightness":140.2,"sharpness_floor":10.0}}
```

A valid rejected frame returns 200 with `stored:false`, reason `blur`/`motion_blur`/
`dark`/`interval`/`duplicate`, sequence/times/acknowledgment, and no `id`.
`current_ready` (additive) is true when the frame passed decoding, sequence/time and
quality checks: it is then valid **current-view** evidence even if memory selection
skipped it as a duplicate/interval sample. `quality` reports the measured values.
409 means duplicate/out-of-order sequence or sampling time; 422 means invalid time;
429 means busy/storage/session cap; 503 is a sanitized stage failure. Other media
errors preserve 400/413/415. No automatic image retry or durable offline queue is
implemented. The iPhone keeps only its newest capture slot plus one active upload.
On 429 it drops that sample and checks the newest slot next. Its visible counter
counts completed send attempts, **not stored frames**. Timeout/network/protocol
failure stops the sender until explicit restart; a potentially committed retry
must not be treated as a new frame. Start a new session after capture sequence reset.
Connect checks `GET /sessions/{id}` and protocol 1.0; disconnect ends transmission.

The worker admits no additional frame job while native work runs (429 drops).
Small authorization/search/selection/save/delete controls may wait for the active
job, bounded to eight waiters and ten seconds before admission. They execute on
the same single worker, and freshness is checked at execution. There is no media
queue. Only one scoped assistant question is admitted process-wide; another gets
429. Caller cancellation/10-second retrieval timeout cannot kill running native
work; frame admission stays closed until it actually finishes. SQL uses
Mira's 5-second connection/10-second statement/3-second lock bounds. General worker
awaits time out at 120 seconds; OCR subprocess IPC can terminate its child at 90.
Graceful cleanup awaits at most 15 seconds, leaving native completion to the executor.
These are admission/await bounds, not a promise that native inference is interruptible.

### Authorized dashboard and search

Every route below requires that session's bearer. Errors are `{"detail":"..."}`
or FastAPI's validation `detail` list; no secret/provider exception text is returned.

| Route | Response |
| --- | --- |
| `GET /sessions/{id}` | Expiry, language, last sequence, protocol, media limits, detector and OCR configuration; model readiness remains `unknown`. |
| `GET /sessions/{id}/live` | Actual latest raw JPEG; 404 when absent/stale. `X-WOL-Sequence`, `X-WOL-Sampled-At`, `X-WOL-Received-At`, optional `X-WOL-Frame-Id` headers. Sequence identifies sampling even when no stored ID exists. |
| `GET /sessions/{id}/frames` | Newest first metadata from Mira's search, plus `sampled_at` and nullable `ocr_evidence` v1. Filter `text`, repeated exact `objects` (AND), finite inclusive `start`/`end` Unix seconds, `limit` 1..100. |
| `GET /sessions/{id}/frames/{frame_id}/image` | Bounded JPEG fetch in SQL, scoped to the authorized stream. Unknown/cross-session IDs return 404. |
| `GET /sessions/{id}/questions` | Latest 100: server receipt timestamp, question/answer response, evidence mode and nullable stored frame ID. |
| `GET /sessions/{id}/events` | Remembered signs/text of this session only (automatic OCR memory), newest first, at most 100: `id`, nullable `frame_id`, `text`, `kind` (`room_sign`/`exit_sign`/`direction_sign`/`product_text`/`text`), `confidence`, `language`, `door` (`text_on_door`/`door_in_view`/`unknown`), `room_numbers`, nullable `carrier` (what the text was written on: `bottle`, `box`, `door`, `label`, `sign`… only when a detector found that object around the text), `facts` (`[{type: quantity|expiry|date, text}]`, quoted exactly as read), ISO `first_seen`/`last_seen`. Embedding vectors are never returned. Read by the web app's Memory screen only while it is open. |
| `GET /sessions/{id}/memory/visual?q=&language=&limit=` | **Added 2026-11-28, optional.** Stored views of this session ranked by appearance (CLIP ViT-B/32 image embeddings; text encoded by the multilingual student, en/fr/ar). `q` 1..200 chars (question words are stripped), `language` `en`/`fr`/`ar` optional, `limit` 1..20. Returns `{query, encoder, accept, label_bonus, answered, coverage:{stored_views, embedded, waiting}, results:[{frame_id, similarity, sampled_at, objects, ocr_text}]}`. `answered` is false when the best score is below `accept` (show nothing). 503 when image embeddings are off or not provisioned. Never returns vectors or pixels. |
| `GET /sessions/{id}/frames/{frame_id}/similar?limit=` | **Added 2026-11-28.** Image → image from that stored view's vector; same response shape (the view itself excluded). 409 if the view has no embedding yet, 404 for unknown/cross-session ids, 503 when off. |
| `GET /sessions/{id}/memory/similar-to-current?limit=` | **Added 2026-11-28.** Image → image from the newest privacy-checked live view (embedded in memory outside the session worker, never stored). 404 without a fresh view. |
| `GET /sessions/{id}/memory/visual/status` | **Added 2026-11-28.** `{enabled, available, model, revision, dimensions, coverage, indexer:{waiting, running, queued, embedded, failed, dropped_full, dropped_deleted, deferred:{reason: count}, last_wait_reason, job_ms_median, job_ms_max, model_loaded}, text_languages}`. Counts only. |
| `DELETE /sessions/{id}` | 204 after owned evidence and credentials are removed. |

The dashboard polls one live request at a time, one second after the previous
completes. GETs retry 429 at most twice (125/250 ms) within a shared 15-second
deadline; mutations never retry. History/status reads run sequentially. A final
404/429 clears displayed current pixels and waits; authorization or
other failures stop with an explicit retry. History/status refresh every five
seconds or on Refresh. Backgrounding leaves the browser session and clears media.
Fixtures remain available in a separate clearly labeled demo workspace, with no
fallback from real requests. The receive-only viewer accesses no browser devices.
The separate, explicitly consented **Live Desktop Testing Mode** uses the browser
webcam/microphone with these same session APIs; see the launch guide below.
The 100-row cap avoids pagination for this bounded demo; no unbounded history is claimed.

**Image embeddings and spoken answers (2026-11-28, additive; `docs/evaluation/VISUAL_EMBEDDINGS.md`).**
- A past-tense appearance question in `mode=auto` ("Did I pass a red chair?", "Est-ce que j'ai vu…", "شفت…") is
  answered from the stored view that best matches the description. Qwen examines that view.
- The answer adds diagnostics `visual_evidence` (`query`, `similarity`, `rank`, `views_compared`, `encoder`,
  `accept`, `coverage`, `query_ms`; never vectors) and `retrieval_method`.
- No view at or above `accept` gives a spoken answer with `answer_source: "memory_no_matching_view"`: "I don't have
  a saved view that clearly shows that…" in en/fr/ar. Exception (2026-11-28): when the question gives a time
  ("two minutes ago") and views exist then, Qwen examines the best one of that moment and `visual_evidence` adds
  `weak_match_in_time_window: true`. The "no matching sign" reply is now given only when the sign search missed.
- Any answer about a saved view that claims absence ("you did not see…") is replaced by that same sentence.
- 2026-11-29 (additive, `docs/evaluation/MEMORY_DIAGNOSIS.md`): with no view at or above `accept` and no time in the
  question, Qwen first checks up to 3 candidate views with a yes/no question (at most 3 s each, none started after
  4.5 s). The first confirmed view is answered from; `visual_evidence` then adds `confirmed_by_check: true` and
  `checks`. The answer also adds `visual_checks` (`frame_id`, `confirmed` true/false/null, `similarity`, `ms`; null when
  no check ran). With none confirmed, the reply is the same "no saved view" sentence. "Did I see a bottle?" and "What
  was next to the bottle?" now use this view search instead of text read on the bottle.
- Mira's `embeddings` table gains nullable `revision` and `normalization` columns and an index `(model, revision)`;
  its original four-column insert is unchanged.
- `WOL_IMAGE_EMBEDDINGS=0` disables the feature; every other route is unaffected.
- No existing field, route or error format changed.

### Scoped voice answers and evidence selection

`POST /sessions/{id}/assistant/ask` accepts multipart:

- `audio` required; same Whisper byte/duration constraints as the legacy route.
- `mode=current` (default), no image: use the newest `current_ready` live frame of
  this session captured within five seconds (in memory only; not necessarily stored).
  Selection repeats after transcription to recheck freshness; blurry/dark/rejected
  or older pixels are never current evidence. If none qualifies, 404 explains why
  (for example "too blurry"), with no fallback. Freshness applies at retrieval;
  VLM latency can age the pixels before the answer arrives. When that exact frame
  was also stored, its YOLO objects and OCR text are added to the VLM context as
  possibly-wrong supporting data.
- `mode=historical`, required `frame_id` from authorized search: use precisely that
  stored frame. Historical context and its sampling timestamp are sent to the VLM;
  no current-surroundings conclusion is authorized.
- Optional `image` with current mode selects a supplied snapshot with unverified
  capture time; it is labeled `snapshot`, not current stream evidence. It cannot
  combine with historical/frame-ID selection and is not retained as a new frame.

Success preserves all existing assistant fields and adds `evidence_mode`, nullable
`frame_id` (null when a live frame was used but not kept in memory), nullable
`sampled_at` (capture time), and additive provenance: `evidence_source`
(`live`/`stored`/`snapshot`), `evidence_age_seconds` at retrieval, `frame_sequence`
and `perception` (`objects`, `ocr_text`, `detector` of exactly that frame, or null). Additive (2026-11-26):
Speech (2026-11-26, additive): the streamed ask accepts `speech=natural` (the laptop's natural voice: Kokoro for
English/French, Piper for any other language); session status adds `speech_natural_voices` (languages Kokoro speaks);
`POST /sessions/{id}/speech` accepts `voice: "piper" | "natural"` (default `piper`, unchanged); with `natural`,
alerts and fixed phrases come from a pre-generated cache (503 if not ready within 4 s: the client has played the
warning tone) and phrases `connection_lost`/`connection_restored` exist so a client can keep them for offline use. Without
`language_hint`, the spoken and answer language is chosen among en/fr/ar only, with the session language as the
tie-breaker (`docs/evaluation/PERFORMANCE.md` §11); the legacy `/transcribe` is unchanged.
`evidence_pin` says whether the view pinned by `POST /sessions/{id}/prefetch` was answered from —
`"used"`, `"none"` (no pause reported) or `"expired (N s old)"` (older than the 3 s limit); diagnostics only.
`/prefetch` sent while an earlier pin is still being encoded now re-pins the newest view once that encode
finishes (still one encode at a time; never after the question has arrived). The response/question history retains the original
untranslated question. Trusted temporal context is added for VLM answering while
the shared safety/language prompt remains unchanged. This is prompt context, not
a guarantee of model compliance. Permission/expiry is checked again before saving
or returning an answer after inference. The original `FrameRequest` and `VisualFrame`
constructors remain unchanged: scope is bound in a request-local provider, never
shared global request state. Direct legacy APIs bypass storage/retrieval as before.

The iPhone's optional **Use the running camera stream for voice answers** setting
uses audio-only scoped requests. Start Streaming, then **Ask while streaming** in
that sheet so transmission stays active while recording. Snapshot mode remains
the default. Native speech still starts with **Speak Answer**; no automatic TTS
or auto-resume was introduced. Historical questions can be exercised through the
API; a native historical-frame picker is not implemented.

### Hands-free local application (default real UI)

`LiveAssistant` reuses the desktop client below for camera sampling and asks. After
camera permission it opens the microphone (echo cancellation/noise suppression on)
and runs local energy-based voice activity detection in the browser
(`services/voiceActivity.ts`): ~0.6 s noise calibration, speech start after ~200 ms
above 3× the noise floor, end after 1 s of silence, utterances under 400 ms voiced
discarded, 25 s cap, 400 ms pre-roll. Each utterance is a 16 kHz WAV sent once as
audio-only `mode=current`; the answer is spoken with a local browser voice. The
loop is half-duplex: listening pauses from end-of-speech until 0.6 s after playback
ends, so TTS cannot trigger questions. Busy/no-evidence/unrecognized replies are
shown and never retried; three consecutive failures turn hands-free off. **Tap to
ask** is the manual fallback (same capture, or MediaRecorder without Web Audio).
No cloud speech service is used.

### Live desktop client

The authorized React workspace includes an optional desktop testing panel. An
explicit consent checkbox and Start action open continuous local video via
`getUserMedia`; a single serial loop samples JPEGs (up to 1280 × 720) about once a
second after the previous upload completes. Stalled/muted preview pixels are not
re-stamped as fresh. Frame POSTs use the same sequence/limits/acknowledgments as
the phone; 429 drops that sample, storage-cap responses stop the sender.

Microphone recording is explicit and bounded to 55 seconds / 10 MiB. Stop recording
then Send submits audio-only `mode=current` through the existing Whisper/retrieval/
Qwen workflow. Video and sampling continue. Known stale selected evidence blocks
sending with an explanation; the server remains authoritative and rechecks after
transcription. No snapshot/historical fallback or automatic audio retry occurs.
Answers display evidence ID/time and can auto-speak using available local browser
voices, with explicit replay/stop. No browser speech recognition or new AI is used.

Stop, camera loss, expiry/auth denial, backgrounding, closing the panel or leaving
the session cancels requests/speech and releases devices. Cancellation cannot kill
already-running server inference. Browser recordings and JPEGs remain in memory;
selected server evidence follows the existing session retention/deletion policy.
In the advanced operator panel history/status polling and the receive-only viewer
pause while this panel is open. In the normal local application, sequential history
reads run between uploads about every five seconds, skipped during a question.
The local UI also offers explicit historical-frame voice selection, stored-pixel
object boxes/OCR polygons, original speech and stage timing. It never overlays
stored detections on newer webcam pixels.
Exact Windows launch instructions are in
[SETUP.md](SETUP.md#5-start).

### Local Windows bootstrap (loopback only)

`start-worldoutloud.ps1` binds one backend worker to **127.0.0.1**, sets exact
`WOL_LOCAL_ORIGIN=https://localhost:8443`, loads the private Windows CurrentUser
DPAPI operator key and opens the existing dashboard. It never prints the key or
persists browser tokens. The launch URL contains a **separate**, HMAC-authenticated
60-second local bootstrap capability in the fragment (never an HTTP URL/query),
removed immediately from browser history and retained only until exchange.
Session/operator bearer tokens are never URL parameters. Launch codes can be
replayed during their 60-second window only from the configured loopback origin;
they do not authorize network/iPhone APIs.

The `/local` routes are disabled unless explicitly configured. Every request
checks actual loopback peer, exact HTTPS origin/Host, `X-WOL-Local: 1`, and rejects
non-same-origin Fetch Metadata. Mutations additionally require exact `Origin`.
No CORS or certificate bypass is added. There is no unauthenticated session mint.

| Local route | Authorization and result |
| --- | --- |
| `POST /local/bootstrap` | `Authorization: Bearer <launch-code>`; returns only CSRF value and an opaque Secure/HttpOnly/SameSite=Strict `/local` cookie. Up to four in-memory browser grants, eight-hour lifetime, no persistent cookie. |
| `GET /local/bootstrap` | Existing grant cookie; returns its CSRF value to same-origin code. Missing/expired grant is 401 with launcher instructions. |
| `POST /local/session` | Grant cookie plus `X-WOL-CSRF`, JSON consent/language as `/sessions`; returns one scoped session capability. Repeated Start reuses its active session; expired sessions are replaced. |
| `DELETE /local/session` | Same cookie/CSRF; idempotently deletes only that grant's session and evidence, 204 after completion. |

The launcher's authenticated bootstrap probe includes `X-WOL-Check: 1` and
receives only `{ "ready": true }`; it creates no cookie/grant or session.

Normal Start Live obtains the CSRF/session internally, then explicitly consented
camera activation follows the button action and browser permission. Stop Live
releases devices immediately and attempts deletion; failed deletion blocks another
Start until explicit cleanup succeeds. Hide also attempts cleanup; closing a page
cannot guarantee an HTTP deletion, so server expiry/sweeping remains authoritative.
Expiry/storage cap while visible replaces the local session under the existing
consent, clears old history and restarts camera; question audio is never replayed.
Only one sending tab is supported. The loopback launch capability above never works
from the network.

### Optional phone access on the same Wi-Fi (`start-worldoutloud.ps1 -Lan`, November 23)

Off unless the launcher is started with `-Lan`. Then the single worker binds all
IPv4 interfaces, uses a mkcert leaf certificate for `localhost` plus the detected
RFC 1918 address (`data/tls/lan-cert.pem`, ignored), and sets
`WOL_LAN_ORIGIN=https://<private IPv4>:<same port>`. `LocalAccess` then accepts a
second exact origin with these rules (the loopback origin is unchanged):

- Peer address must be RFC 1918 IPv4 (or IPv6 ULA/link-local, or loopback); public
  or documentation-range peers get 403. Host spoofing of the loopback origin from the
  LAN still fails the loopback-peer check. Same `X-WOL-Local`, Fetch Metadata and
  exact-`Origin` rules apply.
- `POST /local/bootstrap` on the LAN origin requires `X-WOL-Pair: <6 digits>` instead
  of the launcher capability. The code is single use, valid 15 minutes, printed in the
  laptop terminal and shown by `GET /local/pairing`; five wrong codes replace it and
  pause pairing for 30 s. Success yields the **same** grant cookie, CSRF and per-grant
  scoped session as the loopback flow (still at most four grants).
- `GET /local/pairing` (laptop loopback grant only; 403 from the LAN, 404 when `-Lan`
  is off) returns `{url, code, expires_in, certificate_url}`.
- `GET /local/ca.crt` (LAN mode, private peers only) returns the local mkcert CA's
  **public** certificate as DER so a phone can be told to trust it; a file containing a
  private key or more than one certificate is refused. The CA key is never read.
- `GET /local/bootstrap` additionally returns `network: "lan" | "loopback"`.

Session APIs (`/sessions/...`) are unchanged and remain bearer-scoped; nothing is
exposed without a grant. Setup steps: [docs/SETUP.md](SETUP.md#6-connect-a-phone-web-app).

## Product additions: multilingual speech and spoken memory (November14)

Existing clients keep their default multipart behavior and original response
fields. The scoped assistant route additionally accepts optional
`language_hint=en|fr|ar`. Omission preserves automatic Whisper language detection
with the primary model (Base). The hint is echoed as `speech_language_hint`.
Detected/selected language is explicitly requested in the VLM context. This is
not proof of dialect or model-language accuracy.

**Arabic-only Whisper Small (approved 2026-11-14).**
- **Routing.** `language_hint=ar` transcribes with locally provisioned
  `models/whisper-small` using `language="ar"`. Automatic, `en` and `fr` always
  use Base, so Small's language detection is never used.
- **Memory.** One Whisper model's weights are resident at a time, switched in
  the existing serialized transcription lock with CTranslate2
  `unload_model()`/`load_model()`.
- **Fallback.** Before loading Small, the server needs available physical RAM
  of at least the model file size plus 512 MiB, and Windows commit headroom of
  at least 3 GiB. If either is missing, or the load fails, or the files are
  absent, Base transcribes in Arabic.
- **Reporting.** `speech_model` now names the model that **actually**
  transcribed this request (previously a static label). The scoped route adds
  `speech_model_note`: `null`, `arabic_model_skipped_low_memory`,
  `arabic_model_load_failed` or `arabic_model_missing`.
- **Reverting.** `WOL_ARABIC_WHISPER=base` turns the routing off. Legacy
  `/transcribe` and `/assistant/ask` responses keep their exact shapes.

**Assistive awareness additions (2026-11-14).** All additive and optional;
design and measurements are in `docs/evaluation/OBSTACLE_AWARENESS.md`.

- **Frames: input.** `POST /sessions/{id}/frames` accepts optional
  `camera_facing=forward|unknown` (default `unknown`). Send `forward` only when
  the user declares that the camera faces the walking direction; alert wording
  then uses "ahead".
- **Frames: output.** The acknowledgement adds `awareness`, computed for **this
  frame only**:
  `{status: active|unavailable, reason: null|no_detector|blur|motion_blur|dark,
  facing, obstacles: [{label, direction, track}], alerts: [{id, label,
  direction: left|center|right, facing, closer, text, language}], detector_ms}`.
  `alerts` contains only new, confirmed warnings. `text` is short,
  server-generated en/fr/ar text that never claims a clear or safe path.
- **Speech.** `POST /sessions/{id}/speech` accepts exactly one of `question_id`,
  `alert_id` or `phrase`. An `alert_id` must be a recent (≤ 30 s) alert of the
  same session. `phrase` is one of `test`, `limited_dark`, `limited_blur`,
  `limited_stalled` or `restored`: fixed server text in the session language
  (warning-sound test, limited-awareness notices). Arbitrary client text is
  never synthesized.
- **Awareness diagnostics (2026-11-15).** `awareness` also carries `candidates`:
  up to 8 detections on this frame, as `{label, confidence, position, box,
  decision}`, where `decision` is `not_obstacle_class`, `low_confidence`,
  `outside_forward_area`, `confirming n/2`, `alert`, `alert_closer`,
  `already_announced`, `queued_next_frame`, `queued_after_recent_warning` (a new object waits 3 s after the previous spoken warning) or `merged_with_identical_warning`.
  It also carries `stats` (usable/unusable/alerts counts). Alert `text` uses
  "Careful, …" / "Attention, …" / "انتبه، …" phrasing.
- **Scoped ask: response.** Adds `answer_source`: `detector` when a path
  question was answered from same-frame YOLO detections, otherwise `vlm`. Adds
  `answer_guarded`: true when a safety/movement verdict or invented distance was
  replaced by fixed text.
- **Scoped ask: provenance and prompt.** Current-view provenance carries the
  same frame's live detections. The shared VLM prompt now asks for one short
  sentence and reports obstacles factually: never "path clear", distance
  unknown. The legacy route response shapes are unchanged.

**Privacy, smarter awareness and event memory (2026-11-15).** Additive; details in
`docs/evaluation/PRIVACY.md`, `docs/evaluation/OBSTACLE_AWARENESS.md` and `docs/evaluation/VISUAL_MEMORY.md`.

- **Face privacy (all session frames).** Every `POST /sessions/{id}/frames` image is
  face-redacted (OpenCV YuNet + YOLO26n-pose head keypoints; since 2026-11-26 an irreversible
  privacy blur — each region keeps at most 4 × 4 colour averages, solid grey only as a fallback;
  `docs/evaluation/PRIVACY.md` §10) on the
  worker before it is stored, kept as the live/current frame, read by OCR, returned
  by `/frames/{fid}/image` or `/live`, or sent to Qwen. Snapshot questions
  (`/sessions/{id}/assistant/ask` with `image`) and, when integration is enabled,
  legacy `/ask` and `/assistant/ask` images are redacted the same way before the VLM.
  The acknowledgement adds
  `privacy: {status: redacted|failed, regions, faces, pose_heads, small_person_bands,
  milliseconds, boxes (normalized), redacted_frames, refused_frames}` and `preview`:
  a small base64 JPEG of the **redacted** frame for the supervisor preview (the
  dashboard never displays raw camera video). **Fail closed:** if redaction fails the
  frame is not stored or exposed (`stored:false`, `reason:privacy_failed`,
  `preview:null`, current/live evidence cleared); obstacle warnings still run on the
  in-memory pixels. Re-encoding also removes upload metadata (EXIF/GPS).
- **Awareness.** Candidates may add `verification` (`verified`, `no_pose`,
  `no_body_structure`) for people, `kind` (`named`, `near_field`) and `growth`
  (`not_interpreted_camera_moving_or_unknown`, `not_interpreted_box_cut_off`,
  `not_interpreted_inconsistent`). New decision `person_not_verified`. Alerts add
  `kind`; a `near_field` alert has `label: "near"` and the fixed text "Careful,
  something is very close to the camera." (fr/ar equivalents). `awareness` adds
  `camera: {steady, reliable, reason, shift, scale, rotation_deg}` and
  `person_check: pose|detector_only`.
- **Event memory.** Sign/text observations become session events (table
  `wol_events`, deleted with the session or its frame). For sign, door and room
  questions in `mode=auto|historical`, the response adds
  `memory: {event_id, text, kind, door, confidence, seen_at, ambiguous,
  alternatives: [{event_id, text, seen_at}], reasons, semantic, events_considered}`;
  `answer_source` is `memory` (stored OCR text quoted verbatim, or a clarifying
  question listing the candidates when `ambiguous`) or `memory_not_recorded`
  (a normal, spoken answer saying no matching sign was recorded; the current view
  is never substituted). Other historical questions keep the previous lookup.

**Responsiveness additions (2026-11-15, evening).** Additive. Measurements are in
`docs/evaluation/PERFORMANCE.md`.

- **Frames.** The acknowledgement adds `timings_ms`, a per-stage server time for
  that frame: `decode`, `models` (object detection, face detection and pose in
  parallel), `redact_encode`, `prepare`, `memory_store`, `awareness`, `preview`,
  `total`.
- **Current frames are fresh.** A "current" frame is at most **3 s** old (was
  5 s); status `current_max_age_seconds` is 3. Since 2026-11-23 a spoken question
  measures that age from the moment the question reached the server, for at most 30 s.
  This means model loading or transcription after a language switch cannot age the view
  the user asked about into "no usable camera frame". The newest checked frame is still
  used, and any other caller keeps the strict 3 s rule.
- **Scoped ask.** The response adds:
  - `evidence_preview`: a 320 px base64 JPEG thumbnail of the exact
    **redacted** frame the answer used, so preview and answer can be checked
    against each other;
  - `speech_device`: `gpu` or `cpu`, where Whisper ran.
- **Speech.** `/sessions/{id}/speech` behaviour is unchanged. Synthesis now runs
  outside the frame worker. Access is still re-checked after synthesis.
- **Warm-up.** Session creation and language changes warm Whisper (the Arabic
  model for Arabic) and Qwen in the background. Qwen `keep_alive` is 30
  minutes.
- **Prepare.** `POST /sessions/{id}/prepare` (bearer, no body, returns 204) is
  sent by the dashboard when speech starts. It wakes the resident Whisper model
  and GPU on silence. No audio is sent, and it never loads or swaps a model.
  Since 2026-11-28 it also marks the user's speaking turn: ordinary obstacle
  warnings are held (not consumed) until the question is saved or 10 s pass,
  at most 20 s; urgent escalations still go through. Same route, same 204.
- **Question timing.** The scoped ask response adds `speech_breakdown`:
  `{wait, decode, model, model_loaded_now, audio_seconds}`.
- **Language detection (2026-11-28, additive).** Without `language_hint` the scoped ask response adds
  `speech_language_detection`: `{whisper, whisper_probability, supported: {en, fr, ar}, prior, chosen, redecoded}`
  (Whisper's own pick, its en/fr/ar probabilities, the session language used only to break ties, the chosen
  language and whether the audio was decoded again in it); `null` with a hint. No audio or text. `/transcribe` is
  unchanged.
- **Whisper device.** `WOL_WHISPER_DEVICE=auto|cpu|cuda`, default `auto`. It
  uses the GPU when the CUDA 12 cuBLAS runtime is loadable, for example the copy
  installed with Ollama, and otherwise the same model on CPU.

**Memory saving and privacy diagnostics (2026-11-15, night).**

- **Frames are no longer written on arrival.** The acknowledgement keeps
  `stored`/`reason`, but `stored` is usually `false`. Reasons:
  - `candidate_reading_text`: background OCR decides;
  - `unchanged_scene`;
  - `not_saved_no_new_information`;
  - `keyframe` when saved at once without OCR.

  A candidate is saved after OCR when text was read, or as a keyframe at most
  every 20 s. Saved frames remain searchable through `GET /frames` as before.
  Clients must not assume each acknowledged frame is in memory.
- **`privacy.candidates`:** `[{source: yunet|pose_head, score, kept, box}]` for
  every proposed mask (positions only).
- **Smooth preview:** the dashboard uses the existing per-frame
  `privacy.boxes`. No new endpoint.

**Mask diagnostics and model placement (2026-11-15, late).** Additive fields
only; existing fields and error forms are unchanged.

- **`privacy.masks`:** one entry per masked region, in the same order as
  `privacy.boxes`: `{source: face|pose_head|small_person, score, reason}`.
  `reason` is one of `strong face score`, `small weak face (always masked)`,
  `weak face corroborated by a person`, `head keypoints of a pose person`,
  `small pose person: head band` or `small detector person: head band`.
  Positions and scores only; no pixels.
- **`GET /sessions/{id}/runtime`** (bearer) returns where the models run now:
  `{qwen_loaded, qwen_gpu_fraction, whisper: {model, device, gpu_allowed},
  notes: [{at, text}], checked_at}`. It is read-only (one Ollama `ps`, about
  5 ms); it never reloads a model.
- **GPU budget.** At Start Live, Qwen is loaded **first** and must be fully in
  video memory; Whisper then uses the GPU only with at least 600 MB free.
  Before each question, if Ollama reports Qwen partly on the CPU, Qwen is
  reloaded; if it still does not fit and Whisper is on the GPU, Whisper moves to
  the CPU and Qwen is reloaded again. The actions appear in `runtime.notes`.
- **Scoped ask** adds `vision_gpu_fraction`: Qwen's share in video memory when
  the question started (1.0 = fully on the GPU).
- **Arabic on a full GPU.** When Whisper Small does not fit in free video
  memory, Arabic uses Base with `speech_model_note:
  arabic_model_skipped_low_memory` (unchanged), and the decision is now kept
  for 30 s instead of being re-checked on every question.

**Blind-first speech, streamed answers and follow-ups (2026-11-22).** Additive and
opt-in; the default JSON response, `/ask`, `/transcribe`, `/assistant/ask` and the
`detail` error forms are unchanged.

- **Streamed answers (opt-in).** The scoped `POST /sessions/{id}/assistant/ask`
  accepts two more multipart form fields: `stream=true` and
  `speech=local|piper` (default `local`). With `stream=true` the response is
  `application/x-ndjson`, one JSON object per line:
  - `{"type":"phrase","index":0,"text":"…","language":"en","audio":"<base64 WAV>"?}`
    for each complete sentence as Qwen generates it. A sentence is released only
    after the safety guard passed on all text released so far; the first unsafe
    sentence stops the stream (nothing after it is sent).
  - `{"type":"answer","response":{…},"phrases":n,"complete":bool,"first_phrase_seconds":…,"audio"?}`
    last. `response` is exactly the normal JSON body (including `question_id`).
    `complete:true` means its sentences were all delivered as phrases; otherwise
    the client speaks `response.answer` (for example a quoted sign, a detector
    answer or a guard replacement).
  - `{"type":"error","status":…,"detail":"…"}` only for a failure after the first
    phrase. Failures before any phrase keep their normal HTTP status and body.

  With `speech=piper`, phrases (or a non-streamed final answer) carry Piper audio
  for French/Arabic, so no extra `/speech` request is needed. Distance questions
  and deterministic answers are not streamed. The one-question-at-a-time lock is
  held until the question really finishes, even if the client disconnects.
- **Spoken style.** Answers address the person directly. `answer_restyled: true`
  means a fixed rewrite changed only how a position was expressed (picture-talk
  such as "on the right side of the image", or "ahead"/"your left" when the
  camera direction is unknown); see `backend/integration/intent.py` `spoken_style`.
- **Camera direction.** "Ahead", "in front of you" and "your left/right" are used
  only for a live frame whose `camera_facing` was `forward`. Otherwise answers and
  warnings say "I can see …" with "on the left/right/in the middle".
- **Follow-ups.** The last 3 answers of the session from the last 3 minutes are
  given to Qwen as clearly labelled, possibly outdated context ("What colour is
  it?"). A narrow follow-up ("And the room number?", "Et le numéro ?", "والرقم؟")
  within 90 s of a memory answer reads the **same stored sign frame** again
  (`answer_source: memory_follow_up`, `evidence_mode: historical`).
- **More fixed phrases.** `POST /sessions/{id}/speech` `phrase` also accepts
  `ready`, `not_heard`, `view_dark`, `view_unclear`, `view_none`, `failed`,
  `busy`, `listening_paused`, `mic_unavailable`, `camera_stopped`, `on_battery`
  and `no_memory` (texts in `awareness.NOTICES`, mirrored in the dashboard).
- **`GET /sessions/{id}/runtime`** adds `power: {on_battery, battery_percent}`
  (Windows; `null` when unknown). On battery the RTX 3060 laptop answered about
  10× slower (measured, `PERFORMANCE.md` §8).
- **Hazard warnings (round 2, quiet by default).** Additive fields in the frame
  acknowledgement's `awareness`:
  - `alerts[].priority` (`high`; only high-priority hazards are spoken), `alerts[].reason`
    (`near`, `approaching`, `very_close`, or `time to contact N s`), and `alerts[].kind` may be
    `looming` (the forward view expands: `label` is `wall`, `door` or `unknown`).
  - `candidates[].risk` (`high|medium|low`), `candidates[].risk_reason`
    (`direction_unknown`, `on_furniture`, `far_or_raised`, `far`, `may_become_relevant`,
    `near`, `approaching`, `very_close`), `candidates[].on_surface`, and `decision` values
    `watching` / `silent`.
  - `obstacles[].risk`, and `looming: {ttc, frames}` (seconds; null when not expanding).
  - Named warnings now require `camera_facing=forward`; otherwise only near-field
    ("something is very close") alerts are sent. See `OBSTACLE_AWARENESS.md` §9.
- **Sign lists.** "What signs did we pass?" (en/fr/ar) answers with every recorded sign of the
  last 15 minutes, newest first (`memory.reasons: ["list of recorded signs"]`).
- **Face masks.** `privacy.candidates` may show YuNet detections rejected because
  they lie inside a detected face-free object with no person evidence
  (`PRIVACY.md` §9).

Optional `mode=auto` chooses current/historical **after transcription**. Explicit
past phrases in English, French or Arabic invoke a session-scoped adapter over
Mira's existing time/text/object search; otherwise current mode applies. The
adapter examines at most100 rows within900 seconds (120 seconds for “just passed”
phrases), prioritizes recorded object matches and readable stored OCR, and requires
requested room numbers/quoted text to match. Numeric minute offsets select within
45 seconds of that offset. Sign/door/room questions now use the event memory above
(hybrid ranking with optional multilingual-E5 embeddings); this frame lookup remains for objects.
Ambiguous/unsupported phrases may need explicit frame selection. There is never
a historical fallback when a current question lacks fresh evidence. The initial
validation seed can be stored pixels, but is not used for a current answer unless
post-STT fresh selection succeeds. Response `evidence_mode` is the actual
`current|historical`, with the selected frame/time/source provenance.

Scoped success also adds `question_id`, the database ID of that session's saved
answer. `POST /sessions/{id}/speech` requires the session bearer and JSON
`{"question_id":123}`. It fetches **only** that session's actual generated answer
and language, rechecks expiry after CPU synthesis, and returns bounded `audio/wav`
with `X-WOL-Speech-Voice`. Unknown/cross-session IDs return404, missing voice503,
expired access401. No arbitrary frontend text is synthesized, no audio persists,
and no models download at runtime. Status adds `speech_voices` for locally
provisioned fr/ar voices. Matching native local browser voices remain preferred;
unknown language does not select English silently.

`POST /sessions/{id}/language`, bearer required, JSON `{"language":"ar"}` (also
en/fr), reuses/initializes Karim's existing extractor and updates that session's
OCR language. New frames use it; old evidence retains its own language/schema.
It runs on the same bounded worker, so busy frames can drop during initialization.
The live speech-language selector also sends this update. Automatic speech keeps
the existing explicit OCR language. Failure is shown separately.

Answer language policy (November 23, iPhone test; docs/IPHONE_TEST_IMPROVEMENTS.md (archived: `git show ffd3a9b:docs/IPHONE_TEST_IMPROVEMENTS.md`)):
the session language (Whisper's forced `language_hint`) is authoritative unless the
question explicitly asks for another one ("answer in English", "جاوبني بالفرنسي").
`/assistant/ask` responses therefore carry `language` = the ANSWER language (the voice
must match it), `question_language` = Whisper's language, and
`answer_language_correction` = `null` | `rewritten` (a wrong-language VLM answer was
rewritten text-only, names and numbers kept) | `fallback` (a fixed sentence in the
right language). Streamed `phrase` events are never released in another language.
Distance questions about the live view may return `answer_source: "spatial"` with
`spatial_evidence` (`items[]`: label, level `very_close|near|fairly_close|farther|unknown`,
basis, approaching, source); no metric distance is ever given.

Frame acknowledgements: `awareness.hazard` explains each frame (`detected`,
`with_proximity_evidence`, `confirmed_hazards`, `alerts`, `why_silent`, and the
whole-view `expansion` scale/peak/spread); `awareness.looming` gives the measured time to
contact; `awareness.reason` may be `close_surface` (one featureless surface fills the
view right after approach).

Live stability pass, 2026-11-23 evening (LIVE_STABILITY.md (archived: `git show 684e6cb:docs/LIVE_STABILITY.md`)):
- **Blurred frames are analysed.** A bright frame that fails the sharpness check is no
  longer skipped for obstacles. It returns `status: active` with `degraded: "blur" |
  "motion_blur"`, its detections go through the same two-frame confirmation, and severe
  blur keeps only detections with confidence 0.5 or more. Only dark frames return
  `status: unavailable`.
- **`awareness.limited`** is `"blur"` or `"dark"` only when the view has stayed poor
  (85% of the frames in the last 6 s, spanning 4 s or more). Otherwise it is `null`.
  Clients announce limited perception from this field, not from single frames.
  `awareness.stats.degraded` counts the blurred frames that were analysed.
- **`detail_wanted`** (frame acknowledgement) is true while OCR's re-read window is open:
  text was seen but not yet read confidently. The web app normally sends 960-pixel
  frames and sends full 1280-pixel frames only then.
- **Admission.** A frame that arrives while the worker runs a short operation waits up to
  0.6 s instead of getting `429` at once. At most one frame waits, so stale frames
  never queue.
- **Portrait frames.** Floor-contact nearness, the walking corridor and left/right are
  judged in landscape-equivalent viewing angles. A portrait 16:9 frame sees 16/9 more
  vertically, so the earlier rules made objects seem farther than they were.

Real-device fixes, 2026-11-23 night (REAL_DEVICE_FIXES.md (archived: `git show 1c0250f:docs/REAL_DEVICE_FIXES.md`)). All
additions are optional and backward compatible:
- **`POST /sessions/{sid}/frames` optional form fields:**
  - `camera_pitch`: the back camera's elevation in degrees, −90…90 (+ up), from the
    phone's orientation sensor;
  - `device_moving`: `"1"` or `"0"`, from the accelerometer spread over 2 s.

  Both are omitted when the browser has no sensor or permission. Only these two values
  leave the phone.
- **`quality.issue`** may also be:
  - `"plain"`: one featureless surface (wall, door, ceiling, blank paper) fills the
    view;
  - `"bright"`: an overexposed view.

  These replace `"blur"`/`"motion_blur"` for such frames, and usability is unchanged.
  `awareness.limited` may also be `"plain"` or `"bright"`. New `/speech` phrase keys:
  `limited_plain` and `limited_bright`.
- **New alert:** `kind: "plain_surface"`, `label: "plain_surface"`, priority `high`,
  text "Careful, a wall or another plain surface may be directly ahead." (in fr and ar
  too). It is issued only when one plain surface fills the view, the camera direction
  is forward, and one of these holds:
  - the camera points roughly level (`camera_pitch` between −40 and +30);
  - without a tilt reading, the view measurably expanded just before;
  - without a tilt reading, the phone is moving and its surroundings just left the
    view.

  Pointing up (ceiling) or down (floor) never warns. It is issued once per situation
  and shares the 8 s wall/door cooldown. `awareness.hazard.surface` reports
  `{view, plain_share, saturated, pitch, state}`.
- **`detail_wanted`** is now also true for 2.5 s after a readable object (bottle, cup,
  book, phone, laptop, TV…) is detected, without waiting for a first OCR read. A
  steady, usable view of such an object is read by memory OCR on its enlarged region,
  with priority over generic new views, at most once every 3 s. New acknowledgement
  reasons: `reading_object_text`, `object_text_waiting_for_ocr` and
  `not_saved_object_read_waiting`.
- **Auto questions about remembered text in the present tense** ("What is written on the
  bottle?", "شو مكتوب عالقنينة؟") are answered from memory (`evidence_mode:
  "historical"`) when two things hold:
  - that object is not in the current fresh view;
  - a remembered text matches it.

  "Label" questions also match text read on bottles and other products.

Web app sequencing (November 23): the interface language is committed only after
this call returns the requested `language`. While it runs, the app pauses the
microphone, aborts any question in flight (its late answer is discarded), drops
answer sentences still streaming and queued answers/notices in the old language,
then says the fixed `ready` notice in the new language and resumes listening. The
next question carries the new `language_hint`, so Whisper, Qwen (answers in the
transcribed language) and the voice (local browser voice or Piper by language)
agree. Hazard warnings already queued keep their own text and language. On failure
the previous language stays active and the error is shown.

Summary/search OCR uses confidence>=0.7; complete raw hypotheses, confidences and
polygons remain unchanged in `ocr_evidence`. The cutoff is a display/search policy,
not a calibrated accuracy probability. High-confidence OCR can still be wrong;
the VLM treats it as untrusted data and must check the actual image.

Visual memory now has an exact100-total-frame bound including frames pinned by
the latest100 saved answers. Old unpinned frames roll off. If all100 are pinned,
new usable live pixels remain current evidence but return `stored:false`,
`reason:memory_full`; a deleted frame is never acknowledged as stored. Expiry/Stop
still removes the session. Current answers remain independent of memory capacity.

Browser hands-free replay also pauses actual mic tracks. Local speech preparation,
playback/cancel and completion are sequenced before listening resumes; a timeout
cancels audio rather than claiming completion. Manual capture has a hard25-second
cap. Three complete synthetic French browser cycles were verified separately from
physical microphone/speaker acceptance. See `LOCAL_SPEECH.md` and
`PRODUCT_ACCEPTANCE.md` for setup, measurements and manual gates.

## Legacy single-image foundation and historical Milestone 4 results

The backend is ready for adapter/client integration with mocked dependencies.
Mira's retrieval system and Karim's phone app are not connected yet. Production
still uses only the uploaded image; all simulated retrieval lives under `tests/`.
Milestones 1–3 endpoints and multipart field names are preserved. Milestone 4 adds
`retrieval_seconds` to successful `/assistant/ask` responses and bounds retrieval
waits. Clients should ignore unknown JSON fields.

## Current request flow

`POST /assistant/ask` accepts one question recording and one image as multipart
file uploads. It calls the existing Python services directly, rather than
making HTTP requests to `/transcribe` or `/ask`:

1. Read each file with its existing byte limit and close both uploads.
2. Validate the supplied image's MIME type, size, dimensions and decoded contents
   before invoking either model. Validation runs in the worker thread pool.
3. Reuse the same lazy-loaded `SpeechTranscriber` instance as `/transcribe`.
   Whisper Base runs on CPU with four threads, INT8 (`int8_float32` where selected
   by CTranslate2), one worker, and local-only loading. Decode/resampling,
   serialized STT requests and inference stay off the async event loop.
4. Trim the transcript without translating it. Stop if it is empty or exceeds
   the existing 2,000-character question limit. Preserve Whisper's language code.
5. Ask the injected frame provider for visual evidence with a configurable
   timeout (10 seconds by default). The default provider
   returns the supplied image itself; it performs no search or database call.
6. Validate any replacement frame, then await the existing
   `VisualAssistant.answer(image_bytes, question)` through local Ollama.
7. Return the recognized question, detected language, answer, model identifiers
   and elapsed times. No application audio/image history or session is stored.

`AssistantWorkflow` is stateless. The frame provider can be replaced through
FastAPI's `get_frame_provider` dependency without rewriting this sequence.
`/ask`, `/transcribe`, `/health`, `/test` and `/test-assets` remain available.
The existing testing page still coordinates its original standalone APIs; this
milestone does not replace that page or add a dashboard.

## HTTP contract for Karim

This is a framework-independent HTTP API, not an iOS-specific integration.

All three POST routes accept complete multipart requests, not JSON/base64:

| Endpoint | Required parts | HTTP 200 JSON fields | Dependencies used |
| --- | --- | --- | --- |
| `/assistant/ask` | `audio` file + `image` file | `question`, `language`, `answer`, `speech_model`, `vision_model`, `transcription_seconds`, `retrieval_seconds`, `answering_seconds`, `total_seconds` | Whisper → frame provider → Ollama |
| `/ask` | `image` file + `question` UTF-8 text | `answer`, `model` | Ollama directly; no retrieval or STT |
| `/transcribe` | `audio` file | `text`, `language`, `transcription_seconds` | Whisper only; no retrieval or Ollama |

`/ask` trims question text and requires 1–2,000 characters after trimming (the
incoming field also has a 2,000-character limit). `/transcribe` returns original
recognized text, without translation. All models run server-side. A successful
`/health` only means the HTTP application is alive, not that models or retrieval
are available. `/docs` and `/openapi.json` describe success and field validation
schemas; the runtime error behavior is listed below.

| Property | Contract |
| --- | --- |
| Method/path | `POST /assistant/ask` |
| Body | `multipart/form-data` with file parts `audio` and `image` |
| `audio` | Full recording, up to 10 MiB and 60 decoded seconds; WAV, M4A, MP3, FLAC, OGG or WebM when supported by installed PyAV |
| `image` | JPEG, PNG or WebP; declared MIME `image/jpeg`, `image/png` or `image/webp`; up to 10 MiB and 20 MP |
| Question/language input | Derived automatically from audio; no separate question or forced-language field |
| Success | HTTP 200, `application/json`, schema `AssistantResponse` in `/openapi.json` |
| Transport | One complete request/response; no streaming, callbacks or conversation/session history |

Send the actual image MIME type. Audio is decoded by contents rather than
trusting its extension/MIME. Multipart clients should generate the boundary;
do not manually set a bare `Content-Type: multipart/form-data` without it.
Convert iPhone HEIC images to JPEG before upload; HEIC is not supported. Send
original encoded recording/image bytes, not filesystem paths, URLs or data URIs.

Example response shape (illustrative text and timings):

```json
{
  "question": "What is in front of me? Can you describe the objects around me?",
  "language": "en",
  "answer": "I can see a red square on a white background.",
  "speech_model": "faster-whisper-base",
  "vision_model": "qwen3-vl:4b-instruct",
  "transcription_seconds": 1.2,
  "retrieval_seconds": 0.01,
  "answering_seconds": 7.5,
  "total_seconds": 8.72
}
```

| Response field | Meaning |
| --- | --- |
| `question` | Recognized text, trimmed, without translation; 1–2,000 characters |
| `language` | Whisper language code such as `en`, `fr` or `ar`; nullable when unavailable; not a claim of dialect accuracy |
| `answer` | Short answer generated by Qwen3-VL from the selected image and question |
| `speech_model` | Whisper model that actually transcribed this request: `faster-whisper-base` by default; `faster-whisper-small` for an explicit Arabic hint on the scoped route (see the Arabic-only section) or when the server sets `WOL_WHISPER_MODEL=small` |
| `vision_model` | Actual configured Ollama model, currently `qwen3-vl:4b-instruct` |
| `transcription_seconds` | Existing STT service elapsed time, including decode/resampling, lock wait and any first model load |
| `retrieval_seconds` | Wall time awaiting the frame provider (including its I/O, selection and queueing); excludes validation of the returned image |
| `answering_seconds` | Elapsed time around the awaited Ollama call, including local transport, any model loading/queueing and generation |
| `total_seconds` | Workflow elapsed time after bounded upload reads, including image validation, STT, frame selection and answering |

Times are nonnegative seconds rounded to three decimal places. Total time can
exceed the sum of the three stage times because image validation and workflow
overhead also take time. Independent rounding can differ by a millisecond.
These measurements exclude HTTP upload/multipart parsing and response delivery and are not GPU-only
timings. The first request may include model loading.

Karim's application owns camera capture/streaming, recording, upload UX and
native text-to-speech. It can display `question` for user review and speak
`answer`; those operations are not implemented here. The current API consumes
one selected image, not a camera stream. Any future session/frame identifiers,
authentication or deployment transport must be agreed separately. A physical
phone cannot access the laptop through the phone's own `127.0.0.1`; the commands
below are laptop-local tests, not mobile deployment instructions.

### Errors

Runtime errors use `{"detail": "Actionable message"}`. FastAPI validation errors
(e.g. missing file parts) use `{"detail": [...]}`. No partial success response is
returned when STT or vision fails. Later stages are skipped when an earlier
stage fails; clients should show the error and allow retry/recapture.

| HTTP status | Meaning |
| --- | --- |
| 400 | Empty, invalid, damaged, unreadable or sample-free audio/image contents |
| 404 | Frame provider returned no visual evidence; no Qwen call or fabricated result |
| 413 | Audio/image exceeds 10 MiB; audio exceeds 60 decoded seconds; image exceeds 20 MP |
| 415 | Unsupported declared image MIME type |
| 422 | Required upload missing/not a file, no recognized speech, or recognized question exceeds 2,000 characters |
| 500 | Existing STT inference failed; internal details stay in backend logs |
| 502 | Ollama failure, empty answer or invalid response |
| 503 | Local Whisper unavailable, Ollama/model unavailable, or frame provider failed |
| 504 | Ollama answering or frame retrieval timed out; `detail` identifies the stage |

Unlike standalone `/transcribe`, the unified endpoint returns 422 for silence or
empty recognized text, because there is no question to send to vision. Existing
standalone behavior (200 with empty text and null language) is unchanged.
File limits bound application reads after multipart parsing; they are not a
global HTTP request-size limit. Uploaded files may be temporarily spooled by
the framework and are closed after use.

The 502 category also includes a frame-provider contract violation, such as a
URL/string/dictionary instead of `VisualFrame`, or non-byte image data. A properly
typed returned frame with invalid encoded contents still uses the existing
400/413/415 validation errors. Provider failures return the same sanitized 503
regardless of internal cause. Retrieval logs contain only a fixed failure message,
without adapter exception text, credentials, media or transcript content.

Representative errors (messages are English diagnostics; the answer follows the
question's language through the existing model prompt):

```json
{"detail": "No visual evidence is available for this question."}
```

```json
{"detail": "Visual evidence is unavailable. Retry or check the backend logs."}
```

```json
{"detail": "Visual evidence retrieval timed out. Retry or check the retrieval service."}
```

For field-validation errors, `detail` is an array containing entries such as
`{"loc": ["body", "audio"], "msg": "Field required", "type": "missing"}`; additional
keys may be present. Clients must accept both string and array forms and use the
HTTP status for control flow, rather than matching English strings. Do not speak
an old answer after a failed request. On 400/413/415/422, correct or recapture the
input. On 404, obtain suitable evidence. On 5xx, show the message and allow a
deliberate retry; avoid repeated automatic retries that queue more model work.

### Swift multipart examples for Karim

These Foundation snippets are integration examples, not an app, recording client,
or camera implementation. They use async `URLSession` and `Codable`; the example
builder sets its own multipart boundary and preserves raw file bytes and UTF-8.
Names, filenames and MIME types below are fixed application values, not user text.

```swift
import Foundation

struct AssistantReply: Decodable {
    let question: String
    let language: String?
    let answer: String
    let speech_model: String
    let vision_model: String
    let transcription_seconds: Double
    let retrieval_seconds: Double? // Also decodes older Milestone 3 servers.
    let answering_seconds: Double
    let total_seconds: Double
}
struct AnswerReply: Decodable {
    let answer: String
    let model: String
}
struct TranscriptionReply: Decodable {
    let text: String
    let language: String?
    let transcription_seconds: Double
}
struct APIError: Decodable {
    struct Issue: Decodable { let msg: String }
    let message: String
    init(from decoder: Decoder) throws {
        let values = try decoder.container(keyedBy: CodingKeys.self)
        if let text = try? values.decode(String.self, forKey: .detail) {
            message = text
        } else {
            message = try values.decode([Issue].self, forKey: .detail)
                .map { $0.msg }.joined(separator: "; ")
        }
    }
    private enum CodingKeys: String, CodingKey { case detail }
}
struct BackendFailure: LocalizedError {
    let status: Int
    let message: String
    var errorDescription: String? { "HTTP \(status): \(message)" }
}
struct Part {
    let name: String
    let filename: String?
    let mime: String
    let bytes: Data
}

func postMultipart<T: Decodable>(
    baseURL: URL, path: String, parts: [Part], response: T.Type
) async throws -> T {
    let boundary = "WorldOutLoud-\(UUID().uuidString)"
    var body = Data()
    for part in parts {
        var header = "--\(boundary)\r\n"
        header += "Content-Disposition: form-data; name=\"\(part.name)\""
        if let filename = part.filename { header += "; filename=\"\(filename)\"" }
        header += "\r\nContent-Type: \(part.mime)\r\n\r\n"
        body.append(Data(header.utf8))
        body.append(part.bytes)
        body.append(Data("\r\n".utf8))
    }
    body.append(Data("--\(boundary)--\r\n".utf8))
    var request = URLRequest(url: baseURL.appendingPathComponent(path))
    request.httpMethod = "POST"
    request.timeoutInterval = 300 // Upload, STT, retrieval and Ollama.
    request.setValue("multipart/form-data; boundary=\(boundary)", forHTTPHeaderField: "Content-Type")
    request.setValue("application/json", forHTTPHeaderField: "Accept")
    let (data, reply) = try await URLSession.shared.upload(for: request, from: body)
    guard let http = reply as? HTTPURLResponse else { throw URLError(.badServerResponse) }
    guard http.statusCode == 200 else {
        let message = (try? JSONDecoder().decode(APIError.self, from: data).message)
            ?? "Backend request failed."
        throw BackendFailure(status: http.statusCode, message: message)
    }
    return try JSONDecoder().decode(response, from: data)
}
```

Use the same helper for the combined flow, transcription review, or a text question.
The caller supplies `audioM4A: Data`, `imageJPEG: Data`, and the agreed `baseURL`:

```swift
func askRecordedQuestion(baseURL: URL, audioM4A: Data, imageJPEG: Data) async throws -> AssistantReply {
    try await postMultipart(baseURL: baseURL, path: "assistant/ask", parts: [
        Part(name: "audio", filename: "question.m4a", mime: "audio/mp4", bytes: audioM4A),
        Part(name: "image", filename: "scene.jpg", mime: "image/jpeg", bytes: imageJPEG)
    ], response: AssistantReply.self)
}
func transcribeForReview(baseURL: URL, audioM4A: Data) async throws -> TranscriptionReply {
    try await postMultipart(baseURL: baseURL, path: "transcribe", parts: [
        Part(name: "audio", filename: "question.m4a", mime: "audio/mp4", bytes: audioM4A)
    ], response: TranscriptionReply.self)
}
func askTextQuestion(baseURL: URL, question: String, imageJPEG: Data) async throws -> AnswerReply {
    try await postMultipart(baseURL: baseURL, path: "ask", parts: [
        Part(name: "question", filename: nil, mime: "text/plain; charset=utf-8", bytes: Data(question.utf8)),
        Part(name: "image", filename: "scene.jpg", mime: "image/jpeg", bytes: imageJPEG)
    ], response: AnswerReply.self)
}
```

Handle network/cancellation errors separately from `BackendFailure`. Display an
empty `/transcribe` result as no speech and allow rerecording or editing. Native
speech playback should use the returned answer and the appropriate language;
`language` may be null and does not guarantee dialect accuracy. The small example
builds multipart data in memory; account for those copies on the phone and enforce
the upload limits before sending. A client timeout/cancellation does not guarantee
that queued server/model work has stopped.

Karim must provide a decodable recording (start with AAC in M4A or PCM WAV), an
encoded JPEG/PNG/WebP capture, and a client that sends these exact field names,
handles both error shapes, and ignores unknown response fields. Supply a real-device
request/response sample for verification. Agree a reachable server URL and HTTPS,
authentication and platform networking permissions before testing private user
data. Native URLSession does not require browser CORS. No permissive CORS policy,
public listener, ATS exception or authentication system has been added here.

## Frame provider contract for Mira

The integration types live in `backend/assistant/frames.py`:

```python
@dataclass(frozen=True)
class VisualFrame:
    image: bytes          # actual encoded JPEG/PNG/WebP, not a URL or path
    content_type: str     # image/jpeg, image/png, or image/webp

@dataclass(frozen=True)
class FrameRequest:
    question: str         # recognized question, no translation
    language: str | None  # Whisper language code
    supplied_frame: VisualFrame

class FrameProvider(Protocol):
    async def retrieve(self, request: FrameRequest) -> VisualFrame | None: ...
```

The default `SuppliedImageProvider` returns `request.supplied_frame` unchanged.
This is an adapter for the uploaded evidence, not a mocked retrieval system.

The existing protocol supports both current camera uploads and previously stored
frames without changing the HTTP fields or implementing a database in this
backend. The uploaded frame remains required and is validated first; an
audio-only historical query is not an endpoint supported by this milestone.

Mira can provide an adapter implementing this protocol. It receives the actual
question, language and supplied frame, then returns one actual relevant frame
from her system, or `None` if appropriate evidence is unavailable. Returning a
different frame replaces the uploaded evidence for this answer. Extending the
selection process with retrieval belongs inside that adapter; the current
vision call accepts one frame, so multi-frame answering requires a future
explicit API/service change. Return encoded bytes, not database credentials,
URLs, paths, object labels or a synthetic placeholder image.

The workflow validates a replacement frame under the same byte, MIME and pixel
limits. Adapter exceptions become a sanitized 503, with only a fixed failure
message logged. `None` becomes 404 and skips Qwen. There is no automatic fallback after a provider
reports no evidence or fails. A fallback to the supplied image, if desired,
must be an explicit evidence-selection policy agreed with Mira.

Wire an adapter at application composition through `app.state.frame_provider`
in the lifespan, or override the `get_frame_provider` dependency. No changes to
the speech service, vision service or workflow sequence are required. The
provider is shared across requests, so its implementation must support
concurrent calls. Use asynchronous I/O or offload blocking retrieval work within
the adapter; do not block FastAPI's event loop. The workflow uses
`asyncio.wait_for` and requests cancellation when its timeout expires, returning
504. The default `FRAME_RETRIEVAL_TIMEOUT_SECONDS=10` can be changed before
startup; it must be positive and finite, like `OLLAMA_TIMEOUT_SECONDS` (default
180). The adapter must honor cancellation and configure its own I/O timeouts.
Async cancellation cannot stop a blocking driver running in a worker thread;
cleanup must not wait indefinitely or suppress cancellation.

| Provider outcome | Workflow behavior |
| --- | --- |
| `request.supplied_frame` | Use the already validated camera/upload image |
| A different `VisualFrame` with real stored image bytes | Validate it and use only that selected frame |
| `None` (not found, insufficient evidence, or no frame with appropriate scope/freshness) | HTTP 404; skip Ollama, no fallback |
| Exception (retrieval service/driver failure) | HTTP 503; skip Ollama, no fallback, sanitize diagnostic text |
| Exceeded retrieval timeout | HTTP 504; request adapter cancellation and skip Ollama |
| Wrong Python return type or field types | HTTP 502; skip Ollama |
| Empty/damaged/oversize image or unsupported MIME in a `VisualFrame` | Existing 400/413/415 validation error; skip Ollama |

Mira must supply an async adapter plus representative real frames and expected
no-result/failure cases. It must materialize the encoded image bytes while
enforcing the size limit during its own reads, map no suitable match to `None`,
and raise on operational failures. Object detection, OCR, indexing and retrieval
remain her responsibilities. Keep request media and transcripts out of adapter
logs, caches and retained state unless a separate agreed privacy policy requires
storage. The backend does not send audio to the provider.

No database implementation, object detection, frame indexing, OCR, retrieval
algorithm, invented frame metadata or database access is part of this milestone.
Session IDs, capture timestamps, ownership and retrieval scope are not currently
accepted. Agree those inputs with Mira and Karim before connecting real user
data; image bytes carry no verified capture time or owner. Mira must define
which questions may use historical evidence and how to ensure current-view
questions use fresh evidence. Do not return an old frame as proof of the user's
current surroundings. If relevance, freshness or authorization cannot be
established, return `None`. A retrospective question and an appropriate stored
frame can pass through unchanged, but this backend does not verify their temporal
relationship. Cross-user database search is not authorized by this contract.

### Testing Mira's adapter without the mobile app

Start from `develop` and create `feature/mira-vision-db` as described in the root
[README](../README.md). Reuse Ahmad's `SpeechTranscriber`, `VisualAssistant` and
`AssistantWorkflow`; implement only the frame-processing/retrieval adapter.
The existing `tests/test_assistant.py` demonstrates dependency overrides and
checks that the selected frame bytes, question and language reach the VLM.

First run the baseline contracts with no models, database or phone:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p 'test_*.py' -v
```

For an adapter integration test, use the following pattern in a test module.
The sample uses the current real supplied-image provider so it runs before
Mira's implementation exists. Replace `provider` with her adapter once ready,
using controlled test storage/fixtures, not private user data. Speech and VLM
inference remain mocked while the actual adapter, HTTP route, workflow and image
decoder run. The generated square is explicitly a test fixture, never fallback
evidence in production.

```python
import unittest
from io import BytesIO
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
from PIL import Image

from backend.assistant.frames import SuppliedImageProvider
from backend.main import app, get_frame_provider
from backend.schemas import TranscriptionResponse


class AdapterContractTests(unittest.TestCase):
    def test_selected_frame_reaches_vision(self):
        output = BytesIO()
        Image.new("RGB", (8, 8), "red").save(output, format="PNG")
        image = output.getvalue()
        provider = SuppliedImageProvider()  # Replace with Mira's real adapter.
        transcript = TranscriptionResponse(
            text="What is visible?", language="en", transcription_seconds=0.0
        )
        with patch("backend.speech.transcriber.SpeechTranscriber.transcribe", return_value=transcript):
            with patch("backend.ai.ollama_client.VisualAssistant.answer", new_callable=AsyncMock,
                       return_value="Test answer.") as answer:
                with TestClient(app) as client:
                    previous = app.dependency_overrides.copy()
                    app.dependency_overrides[get_frame_provider] = lambda: provider
                    try:
                        reply = client.post("/assistant/ask", files={
                            "audio": ("question.wav", b"mocked STT input", "audio/wav"),
                            "image": ("scene.png", image, "image/png"),
                        })
                        self.assertEqual(reply.status_code, 200)
                        answer.assert_awaited_once_with(image, "What is visible?")
                    finally:
                        app.dependency_overrides.clear()
                        app.dependency_overrides.update(previous)
```

When the adapter chooses a stored frame, assert that `answer` received that
fixture's bytes instead of the upload. Add real-adapter cases for relevant
current/stored matches, missing matches, insufficient freshness/scope, driver
failures and cancellation. `tests/frame_providers.py` contains test-only scripted
and waiting providers; keep them out of production composition. Tests alone
do not establish correct real-world retrieval or authorization.

For manual model-backed checks, use `/docs` to upload your own consented image
and recording, or the existing `/test` tool. Clones do not contain Ahmad's ignored
recordings/screenshots; none are necessary for automated tests. Wiring the real
adapter into `app.state.frame_provider` belongs in a coordinated composition
change, with actual storage configuration and privacy policy supplied by Mira.

### Karim's streaming and OCR handoff

Start from `develop` on `feature/karim-mobile-web-ocr`. The three existing POST
routes accept complete media files and return one JSON result. `/assistant/ask`
does not return synthesized audio; native speech playback is Karim's component.
For review/edit UX, `/transcribe` then `/ask` are already available and bypass
database retrieval. Use the Swift examples above and the existing `/test` page
to inspect the current wire behavior without building a second AI backend.

No WebSocket, live video/session ingestion, OCR endpoint, frame-storage endpoint,
or final dashboard exists yet. Agree those additions with Ahmad and Mira before
implementing transport. Karim supplies PaddleOCR output; its fields, coordinates,
language metadata and association with frame IDs/timestamps must be agreed with
Mira, who stores/retrieves it. These are pending contracts, not accepted fields
on the current assistant endpoints. Keep the current multipart APIs functional.

## Answer behavior

The existing shared WorldOutLoud system prompt remains in use. It requests short
answers (normally one to three sentences), visible evidence only, the question's
language, explicit uncertainty when evidence is absent or unclear, no claims of
safety, and no identifying people or face recognition. Image text is evidence,
not instructions. The prompt also distinguishes image evidence from the user's
surroundings and disallows inferring objects or their absence outside the frame.
No additional visual facts are supplied by the orchestrator.

These are model instructions, not guaranteed correctness or a verified safety
filter. A language code is not an accuracy score. Multilingual/noisy speech and
ambiguous scenes need independently checked examples; this implementation does
not invent confidence values, word-error scores or visual information.

## Performance preparation

The three response stage timings use monotonic `perf_counter` measurements;
there are no profiling dependencies or process-global request timers. Retrieval
timing is measured around the provider await, not around returned-image decoding.
Total timing begins inside the workflow after upload reads. Failed requests
return their error contract without partial timing/answer fields. Standalone
response shapes are unchanged; `/transcribe` already exposes its service timing,
and client-side `/ask` elapsed time includes upload/validation plus Ollama.

Likely bottlenecks, to verify using real workloads:

| Resource/stage | Existing behavior and measurement guidance |
| --- | --- |
| CPU / STT | Four Whisper CPU threads; one locked transcription at a time per process. `transcription_seconds` includes lock queueing, decode and cold loading. Long audio and simultaneous callers increase wait time. Use one server worker initially; extra processes duplicate models/RAM. |
| CPU / images | Full image validation decodes pixels off the event loop. An uploaded image and a replacement frame may both need validation. The 20 MP limit still permits about 60 MB for one RGB decode, before copies/runtime overhead. |
| RAM / uploads | Up to 10 MiB of each uploaded file is read (plus one byte to detect oversize), plus decoded image buffers; multipart parsing can spool files. A 60-second mono float32 16 kHz waveform is about 3.84 MB, with additional chunk/concatenation buffers. Concurrent calls multiply memory use. |
| Retrieval | Driver I/O, database selection and fetching encoded images contribute to `retrieval_seconds`. Mira should bound query/fetch time and avoid shared mutable request state. No database cost has been measured yet. |
| GPU / VLM | Ollama manages GPU placement, CPU fallback, model loading and queueing. Model weights, image processing, context/KV memory and other GPU workloads can cause memory pressure or CPU offload. `answering_seconds` includes transport/loading/queueing/generation; it is not a GPU kernel timer. Five-minute `keep_alive` may retain model memory. |

The archived [STT comparison](evaluation/STT_COMPARISON.md) measured a 0.819-second warm
Whisper median and about 334.5 MiB peak Python RAM for one English clip on the
original laptop. The historical Milestone 3 smoke request below measured
1.433-second STT and 0.561-second answering after warm-up, versus an earlier
8.764-second total with cold models. These are prior observations with different
cache states, not new Milestone 4 benchmarks or latency guarantees.

For real integration, run one cold request, then at least three sequential warm
requests with the same consented input. Record every stage time, client HTTP time,
status and input sizes; use the warm median. Keep failures in the record. Use
Windows Task Manager for Python CPU/working set and the Ollama process/GPU memory,
or `ollama ps` to inspect model residency. Then try a small controlled concurrent
load and compare queueing/memory before choosing deployment limits. Do not store
raw recordings, frames or transcripts in performance logs by default. The mocked
test suite verifies timer boundaries and isolation, not hardware throughput.

## Local test, using installed models

From the repository root in PowerShell, start the installed Ollama service if
it is not already running (`ollama serve` or open the Ollama application).
`ollama list` must show `qwen3-vl:4b-instruct`. Do not pull another model.

Start FastAPI in a terminal:

```powershell
# Run from your cloned WorldOutLoud repository root.
$env:HF_HUB_OFFLINE = '1'
$env:TRANSFORMERS_OFFLINE = '1'
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload
```

In another terminal, select the existing sample image, or replace its path with
your own JPEG/PNG/WebP and matching MIME type:

```powershell
# Run from your cloned WorldOutLoud repository root.
curl.exe --max-time 240 -sS -X POST 'http://127.0.0.1:8000/assistant/ask' `
  -F 'audio=@tests/audio/english.m4a;type=audio/mp4' `
  -F 'image=@tests/audio/browser-test/scene.png;type=image/png'
```

The sample audio/image are local ignored fixtures, not files supplied in a fresh
clone. You can also open `http://127.0.0.1:8000/docs`, expand **POST /assistant/ask**,
choose both files and execute. `/test` continues to offer the existing camera,
microphone and editable-question interface through the standalone routes.

Run all automated tests without a running model or new dependencies:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p 'test_*.py' -v
```

## Milestone 4 verification on November 6, 2026

- **81 automated Python tests passed**: all 68 existing tests plus 13 integration
  and reliability cases. The existing timing test now checks retrieval separately.
  Coverage includes real audio/image decoding with mocked inference, current and
  stored frame bytes, missing/unusable evidence, adapter errors and malformed
  outputs, timeout/cancellation, multiple sequential requests and recovery,
  language/error propagation, and legacy endpoint/OpenAPI response contracts.
- Raw multipart bodies with CRLF boundaries, binary uploads and UTF-8 question
  text passed against all three POST endpoints. They exercise the wire format
  used by the Swift examples. No Swift toolchain is installed here, so those
  snippets have not been compiled or run on an iPhone.
- `pip check`, the unchanged testing page's JavaScript syntax check and
  `git diff --check` passed. No dependencies or models were downloaded.
- The existing local headless Chrome suite
  (`tests/audio/browser-test/milestone3-check-ui.mjs`, an ignored local QA artifact)
  passed against real installed Whisper/Ollama: simulated microphone, upload,
  review/edit/resend, camera capture/cleanup, permission/API/format errors, empty
  speech/backend failures, narrow layout and mocked French/Arabic voice routing.
  Initial real microphone flow showed 2.211 s STT and 8.30 s client `/ask` time.
- A separate real `/assistant/ask` request through Uvicorn used the unchanged
  ignored English recording and synthetic scene fixture. HTTP 200 returned
  `transcription_seconds: 1.403`, `retrieval_seconds: 0.0`,
  `answering_seconds: 0.690`, `total_seconds: 2.094`; client elapsed was 2.307 s.
  The supplied-image adapter's sub-millisecond retrieval rounded to zero; this
  does not measure a database. These are smoke observations, not benchmarks.

The `.venv` launcher could not access its Microsoft Store base interpreter in
this execution environment. Tests used the already installed Python 3.13 with
the existing `.venv/Lib/site-packages` and offline flags, without changing the
environment. If your launcher has the same problem, use a working local Python
3.13 executable (replace the placeholder below) from the repository root:

```powershell
$env:PYTHONPATH = (Resolve-Path '.venv/Lib/site-packages').Path
$env:HF_HUB_OFFLINE = '1'
$env:TRANSFORMERS_OFFLINE = '1'
& 'C:/path/to/Python313/python.exe' -m unittest discover -s tests -p 'test_*.py' -v
```

Still required with teammates: wire Mira's adapter and confirm retrieval
relevance/freshness/authorized scope on real frames; test Karim's actual encoded
recordings and images over the agreed secure phone-to-server connection; verify
physical camera/microphone and speech playback, multilingual/noisy input accuracy,
ambiguous-scene behavior, and real CPU/RAM/GPU latency under representative load.
No database, detection/OCR algorithm, iPhone app, stream or new frontend was built.

## Historical Milestone 3 verification on November 5, 2026

- All **68 automated tests passed**: the original 41 plus 27 orchestration tests.
  Automated inference/HTTP transport is mocked; audio and image validation use
  the installed real decoders where applicable. No model downloads are required.
- `pip check` found no broken requirements. The existing testing page's
  JavaScript syntax check and `git diff --check` passed.
- The existing headless Chrome suite passed against the real local Whisper and
  Qwen3-VL services: simulated microphone recording, upload, edit/review/resend,
  camera capture/cleanup, permission/API/format failures, empty speech, backend
  errors, narrow layouts and mocked French/Arabic UI/voice selection. Physical
  devices, audible playback and multilingual accuracy still need manual checks.
- A real `POST /assistant/ask` through Uvicorn on loopback port 8011 used the
  unchanged `tests/audio/english.m4a` and existing synthetic red-square sample
  `tests/audio/browser-test/scene.png`. It returned HTTP 200 using local Whisper
  and Ollama with no inference mocks or new models/dependencies.

The final recorded request, after the models had been warmed by earlier tests,
returned:

```json
{
  "question": "What is in front of me? Can you describe the objects around me?",
  "language": "en",
  "answer": "In front of you is a solid red square on a white background. There are no other objects or surroundings visible in the image.",
  "speech_model": "faster-whisper-base",
  "vision_model": "qwen3-vl:4b-instruct",
  "transcription_seconds": 1.433,
  "answering_seconds": 0.561,
  "total_seconds": 1.995
}
```

Client-observed HTTP elapsed time was 2.004 seconds. The initial smoke request
before the prompt clarification took 8.764 seconds of workflow time, including
first model loads. These are smoke-test observations with different cache/model
states, not a performance benchmark, accuracy score or evidence of real-world
scene understanding. Prompt compliance is not guaranteed for other inputs.
Raw local observations are retained in the Git-ignored files
`tests/audio/evaluation/milestone3-e2e.json` and `milestone3-e2e-final.json`.


## Native iOS pairing adapter (feature/karim-ios-full-system-pairing)

Browser `/local/*` cookie, Origin and CSRF rules are unchanged. A native URLSession
client must not impersonate browser Origin/Sec-Fetch headers. The additive
`/native/*` adapter uses the same `LocalAccess` six-digit code, 15-minute single-use
expiry, five-attempt/30-second shared lockout, and four-grant budget. Native grants
share the process-local grant store and expire after eight hours or backend restart.

All native routes require the exact configured LAN HTTPS origin, a private-network
peer and `X-WOL-Native: 1`. They reject Origin and Sec-Fetch headers and never read
cookies. The custom header is a browser preflight barrier, **not authentication or
app attestation**. There are no CORS permissions. TLS/proxy-header/body-limit and
no-store middleware also cover these routes.

| Method/path | Authentication/body | Response |
|---|---|---|
| POST /native/pair | JSON `{ "code": "<six ASCII digits>" }` | `{token, expires_in:28800, protocol:"1.0"}`; no cookie |
| POST /native/session | Native grant Bearer; JSON `{consent:true, language:"en"}` (`en/fr/ar`) | Existing session `{id,token,expires_at,protocol,...}`, HTTP 201 |
| DELETE /native/session | Native grant Bearer | Delete only this grant's session; HTTP 204, repeatable |
| DELETE /native/grant | Native grant Bearer | Delete owned session and revoke grant; HTTP 204 |

Repeated native Start reuses the existing authorized session. A per-grant async lock
serializes Start/Stop/Disconnect so cancelled/repeated requests do not create orphan
sessions. Invalid/revoked grants return 401; invalid code is 401, schema-invalid
code 422; lockout/grant limit 429; wrong address/peer/browser headers 403. A browser
cookie does not authorize native routes. The operator key is never returned.

After consent, use the returned **session** bearer on the existing `/sessions/{id}`
APIs. The native grant bearer cannot replace the session bearer. These session
contracts, expiry, privacy processing, current/auto/historical selection, error
detail string/list forms, and safety/language prompts are unchanged. Native
credentials stay in RAM for this app process and are not put in UserDefaults,
Keychain, URLs, logs or files. Only the validated server origin persists.

The default LAN origin remains an exact private IPv4 origin. Optional
`--lan-hostname <name>.local` configures an explicit native-only alias on the same
port and includes it in the mkcert certificate. `WOL_NATIVE_ORIGIN` must match
that HTTPS .local origin exactly. Browser origins are unchanged; wildcards,
public domains, different ports and ambiguous URL forms are rejected.
