# WorldOutLoud dashboard

The normal dashboard opens WorldOutLoud's real **Start Live** application.
Launch from the repository root with `.\start-worldoutloud.ps1`, consent, then
Start Live. The launcher handles private local authorization; camera permission
follows Start and microphone permission follows Record question. Repeated voice
questions use the existing Whisper/Qwen services with browser speech. Stored
frames, actual detections/OCR and question history come from the scoped backend.
Stop Live releases devices and deletes that local session. No fixture fallback.

Other workspaces retains authenticated iPhone/operator pairing and an explicitly
selected synthetic demo. The advanced desktop testing panel is also preserved.

Use the [Windows launch/test instructions](../../docs/INTEGRATION_GUIDE.md#8-local-windows-application)
and the [shared API contract](../../docs/ASSISTANT_API.md). Build with the existing
dependencies and serve `/dashboard/` from the trusted HTTPS FastAPI origin; the
fixture-only Vite dev server is not the desktop backend launch path. Historical
component milestone notes below describe the source branch before integration.


## Stabilization and future receiver boundary

This historical source-branch milestone composed **only demo services**, with no backend
address, socket, real-adapter activation path, browser camera or transmission.
`LiveFeedService.kind` distinguishes a demo from a future injected verified-camera
adapter. The optional `LiveFeedContext` supplies an opaque session ID and async
`authorize(signal)` callback; only the future adapter performs agreed auth.
No token type/storage, route, handshake or wire schema is prescribed.

`CameraFeedFrame` is an internal view model: a JPEG Blob, ID, subscription-scoped
sequence, optional capture time, client receipt time and optional OCR/object
association. The renderer can consume those adapter-provided bytes without a
remote URL. The hook coalesces bursts to one pending latest frame per animation paint, keeps the newest ordered frame, ignores duplicates/stale
callbacks and rejects malformed/empty/non-JPEG/>10 MiB values (local provisional
bounds, not a negotiated backend contract). Object URLs are revoked on replacement,
Stop, terminal disconnect/failure, authorization/session replacement and unmount.
Terminal media/evidence is cleared and reconnection always requires explicit
Start. No sensitive persistence, credentials or image-content logging is added.

Historical tests inject synthetic bytes into this boundary; the integrated
backend transport is documented above.
`verified-camera` is a capability declaration by the future adapter, not proof of
backend approval. Before real use, agree contracts, implement/validate the adapter
and update composition/global demo provenance together. See
the integration handoff (archived: `git show 8c48730:mobile/INTEGRATION_HANDOFF.md`) for exact Ahmad/Mira
requirements and the shared API reference. WebSocket/JPEG could be supported if
approved; no protocol has been selected here.

Responsive inspection confirmed that Overview's three columns at 320 pixels made
labels very small. At <=480 pixels the cards now stack, retain readable label/
explanation sizes and keep counts aligned; wider layouts are preserved. Chrome
review verified the 320-pixel development layout and 390-pixel production layout. Karim reports prior Mac/iPhone Safari,
VoiceOver and landscape checks passed; the new cards need device recheck.

Fresh stabilization checks passed **38 tests**, strict TypeScript and the production build. New receiver tests cover explicit authorization gating, latest/duplicate ordering,
malformed media, evidence, replacement cleanup, context changes, failure/retry,
terminal disconnect and unmount. These are memory-only tests and not proof of
real backend authentication, bandwidth, camera decoding or browser screen-reader
behavior. The existing mock viewer, scenarios, search/history and status remain.

## Install and launch

Use a current supported Node.js release and npm. Validated here with Node 26.11.1
and npm 11.20.0; dependency versions are pinned in `package-lock.json`.

```sh
cd web/dashboard
npm ci
npm run dev -- --port 5173
```

Open <http://127.0.0.1:5173/>. The server binds to loopback only. Stop with Ctrl-C.
No Python environment, backend server, API key, model or camera permission is
needed. Runtime dependencies are only React and React DOM. No CDN, remote fonts,
telemetry, analytics, external images or browser inference is used.

```sh
npm run typecheck
npm test
npm run build
npm run preview -- --port 4173
```

The production build is written to ignored `dist/`. Preview at
<http://127.0.0.1:4173/>. Serve this as a static application when deployment is
separately agreed. Hash navigation does not require a server-side route fallback.
No deployment has been configured or performed. No lint configuration is present;
strict TypeScript, component/service tests and the production build are the
current checks.

## Features and demonstration

- **Overview:** sample-session counts, explicit zero real connections, mock feed,
  recent frame links, latest multilingual question and integration readiness.
- **Live feed:** explicit Start/Stop, connecting/running/stopped/error states,
  synthetic SVG frames, retry and a controlled Simulate failure action.
- **Frame timeline:** newest-first fixed timestamps, ID/object/OCR search,
  processing-status filters, selectable details, optional preview, object
  confidence and multilingual text evidence. Missing metadata stays missing.
- **Q&A history:** English, French and Arabic fixtures, search/language filters,
  optional evidence links and expandable model identifiers. Arabic content uses
  language annotations and automatic text direction.
- **System status:** simulated backend/camera/OCR/detection/inference states
  separate from real service state, which remains unknown.
- **Scenario selector:** Standard session, Empty session, or First request fails.
  In the failure scenario each resource fails its first request and succeeds on
  retry. Reset creates a fresh mock session; it never reconnects the feed.

Illustrations show a fictional library, not camera footage. IDs, timestamps and
confidence percentages are made-up data for UI testing, not evaluation results.
Feed frames cycle through four illustrated records every two seconds; they are
not newly captured frames. All times display in Asia/Beirut for the fixed
13 November 2026 demo session. The UI is English; the evidence is multilingual.

## Architecture

```text
App / hash navigation / scenario lifetime
  -> pages: Overview, Frames, Questions, Status
  -> reusable components: LiveFeed, ScenePreview, ResourceView, Empty, Badge
  -> hooks: useResource (abort + retry), useLiveFeed (explicit lifecycle)
  -> DashboardServices interfaces
  -> createMockServices / typed fixtures (in-memory only)
```

| Location | Responsibility |
| --- | --- |
| `src/models/types.ts` | Frame, Question, SystemModule, FeedEvent and service interfaces |
| `src/services/mockServices.ts` | Injected asynchronous demo services, abort, failures, copies |
| `src/services/adapters.ts` | Pure validators/mappers for existing health and assistant reply shapes |
| `src/mocks/fixtures.ts` | Six frame records, four conversations, five status modules |
| `src/hooks/` | Request cancellation/retry and feed ownership/cleanup |
| `src/components/` | Presentation and reusable live viewer |
| `src/pages/` | Five dashboard views |
| `src/tests/` | Vitest/jsdom service, component and accessibility checks |

`DashboardServices` contains five replaceable capabilities:

```ts
liveFeed.connect(signal, receive, context?): () => void
liveFeed.simulateFailure(): void // demo diagnostic; future transport may no-op
frames.list(signal): Promise<Frame[]>
frameDetails.get(id, signal): Promise<Frame>
questions.list(signal): Promise<Question[]>
status.get(signal): Promise<SystemModule[]>
```

The feed emits `FeedEvent` with `disconnected | connecting | connected | error`,
optional frame and safe user-facing message. `connected` is rendered as **Demo
feed running**, never as an actual server connection. A mock service instance
allows one active feed and refuses a duplicate. Stop cancels connection delay,
interval and abort listener; no frame queue accumulates. The hook ignores stale
callbacks and cleans up on navigation, scenario reset, unmount, pagehide and
hidden-tab backgrounding. Feed data is cleared when stopped. Every start needs
an explicit user action, including after a failure.

Requests support AbortSignal, return independent fixture copies, and expose
loading/empty/error/retry UI. Frame details have their own cancellable request.
No real transport implementation or route is configured. A future implementation
should be injected at the composition boundary rather than adding fetch calls
inside pages. The current model types describe the dashboard's view model, not
an agreed backend wire schema. `origin` makes demo versus future backend data
explicit. Future production composition must replace demo wording/status fields
as well as service implementations before release.

## Verified backend capabilities

Source inspection: `backend/main.py`, `backend/schemas.py` and
[`docs/ASSISTANT_API.md`](../../docs/ASSISTANT_API.md), 13 November 2026.
The shared API document remains the authoritative contract.

| Existing route | Verified behavior |
| --- | --- |
| `GET /health` | `{status: "ok"}` indicates HTTP application liveness only |
| `POST /ask` | Multipart image + question text; answer + model |
| `POST /transcribe` | Multipart audio; text, nullable language, transcription_seconds |
| `POST /assistant/ask` | Multipart audio + image; question, nullable language, answer, speech_model, vision_model and stage timings |

`/test`, `/test-assets`, OpenAPI and FastAPI documentation also exist. The backend
is stateless for these requests. No feed, WebSocket, WebRTC, frame ingestion,
frame history/details, Q&A history, event subscription or per-model readiness
route was found. Browser CORS/authentication and authorized media access are not
configured as a dashboard contract. The dashboard calls none of these routes.

`parseHealth` validates liveness and always leaves model readiness unknown.
`mapAssistantReply` maps the existing answer fields into a Question without
performing I/O. Callers must supply a client ID, receipt timestamp and optional
frame association because the server response supplies no persisted identity or
capture/session timestamp. The receipt time must never be presented as a capture
time. Unknown language codes map to an unknown display language. Extra response
fields are ignored; stage timings are not currently displayed. These pure
adapters do not implement backend integration or history storage.

## Contracts to agree with Ahmad and Mira

No proposed route names below are implied. Agree the contracts together, then
record accepted interfaces in the shared API documentation.

1. **Feed:** which transport is supported, who publishes the iPhone stream, how
   the dashboard subscribes, connection/stop/error events, frame sequencing,
   capture versus receipt timestamps, supported encodings/sizes/rates,
   backpressure, reconnection and expiration. Is an authorized preview stream
   available, or only selected processed frames?
2. **Ownership/security:** user/device/session identifiers, authentication,
   authorization scope, HTTPS, browser origins/CORS, token expiry, cancellation,
   rate limits and safe structured error messages. No secrets in Vite variables.
3. **Frame list/details:** stable IDs, chronological order/cursor pagination,
   timezone, status/failure semantics, optional authorized thumbnail access and
   expiration, detection labels/confidences/model version, and how Mira stores
   Karim's versioned OCR evidence (language/text/boxes/confidence/source IDs).
   Agree confidence scales and coordinate spaces; this UI's flat summaries are
   view models, not a replacement for OCR evidence schema v1.
4. **Q&A history:** authorized list/detail behavior, IDs, question/answer language,
   model names, request/receipt timestamps and links to the precise evidence
   frames used. Decide if history exists at all; do not create it implicitly in
   the browser. Clarify whether assistant stage timings are exposed in history.
5. **Status:** distinct backend liveness, model readiness, processing queue and
   stream status contracts with observation timestamps and unknown/stale states.
   `/health` alone cannot prove any individual model is running.
6. **Retention:** consent, media/transcript retention and deletion, signed preview
   URLs/cache policy, search scope and access audit without sensitive payloads.

## Privacy and accessibility

Only code-native illustrations and public fictional fixtures ship with the app.
There is no `getUserMedia`, microphone, upload, external request, localStorage,
IndexedDB, cookie, service worker, export or sensitive logging feature. Scenario,
search, selection and mock history stay in React memory and reset on refresh.
Do not replace fixture images with private frames in a public bundle. Future
real-media integration must negotiate authorization and retention first.

Semantic landmarks, a skip link, page heading focus, visible focus outlines,
labelled filters, `aria-current`, `aria-pressed` frame selection and a collapsible
mobile menu support keyboard users. Escape closes the mobile navigation and
returns focus to its toggle. Loading/status/error messages are announced. Styles
adapt at 1200/960/700 pixels and honor reduced motion and forced colors.

Automated axe checks run against all five routes. Color contrast is excluded
from jsdom axe because jsdom cannot measure rendered text/layout; this does not
establish full WCAG conformance. An optional axe canvas probe prints a jsdom
not-implemented diagnostic without failing tests. No canvas package is installed
just to silence it. Check actual contrast, layout, browser zoom and screen reader
behavior in a real browser before presenting accessibility as fully evaluated.

## Verification and manual review

Current automated validation: **38 tests passed**, TypeScript check and production
build passed. Tests cover all routes, feed states/duplicate starts/abort/cleanup,
frame delivery and selection, retry, missing metadata, multilingual questions,
status, boundary adapters, empty/error scenarios, navigation, keyboard skip/menu,
no fetch/storage writes and axe checks. These are mocks, not model accuracy or
end-to-end backend tests. No lint configuration was added.

Independent QA on 13 November 2026 repeated all 33 tests, strict TypeScript and
production build successfully. Chrome UI review exercised development navigation,
explicit feed start/failure/retry and keyboard activation. Built-production review
covered overview, frame details/Arabic OCR, Q&A search, system status, Empty and
First request fails scenarios with retry. Sampled responsive widths were 320,
390, 768 and approximately 1440 CSS pixels (1434 reported by the available
viewport at the largest setting). This is sampled visual QA, not exhaustive
cross-browser/device acceptance.

Two confirmed issues were fixed: the paused-feed viewport's aspect ratio could
make its placeholder wider than the card at narrow widths; an explicit 100% width
now keeps it inside the card. Simulate failure removed its focused button;
keyboard focus now moves to Retry demo feed, verified in both a component test and
Chrome. A missing favicon caused a browser 404; a local inline SVG icon fixes the
request without adding an external asset. No services, fixture contents or
backend behavior changed. Development and production previews returned HTTP 200.
The final production keyboard failure flow left focus on Retry as expected.

Actual VoiceOver/NVDA output, rendered contrast audits, 200%/400% zoom and a full
cross-browser/physical-device layout matrix remain acceptance work. jsdom axe
checks continue to exclude only rendered color contrast for the reason above;
no accessibility violations were suppressed to make these fixes pass.

Manual demonstration checklist:

1. Open the local URL; verify DEMO MODE and zero real connections before starting.
2. Open Live feed; start, stop, simulate failure and retry. Navigate away during
   connecting, switch tabs, then return: the feed must require another start.
3. Inspect all six timeline records including queued/failed/no-preview records.
   Select Arabic OCR; search English/French/Arabic text and clear empty filters.
4. Inspect all Q&A examples, open model details and follow a frame evidence link.
5. Check System status: actual services must remain Unknown, including AI.
6. Try Empty and First request fails scenarios, Retry and Reset. Confirm there is
   no media permission prompt and no backend/media requests in browser tools.
7. At widths 1440, 1024, 768, 390 and 320 pixels, inspect all pages for overflow,
   reflow and readable controls. Try 200% and 400% zoom; expand the mobile menu.
8. Use only Tab/Shift-Tab/Enter/Space/Escape. Check skip link, current page, filter
   labels, frame selected state and retry announcements with VoiceOver/NVDA.

Remaining work is real contracts/authentication/authorized media, production
adapters, integration tests against Ahmad/Mira's services, and physical/browser
accessibility evaluation. This dashboard does not implement capture, networking,
backend storage, OCR/detection algorithms, or AI inference.
