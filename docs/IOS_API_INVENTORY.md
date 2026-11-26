# Native compatibility inventory — source 9ff39c047e4bd709430fb602612cfd27112fde1a

Traced web `localSession.ts` → `/local/bootstrap` → `LocalAccess.redeem` → cookie grant;
`/local/session` → `IntegrationService.control(create)` → session capability;
`desktopTesting.ts` → `SessionClient` → `/sessions/{id}/frames` and `/assistant/ask`.

| Route | Contract | Native use |
|---|---|---|
| GET /health | status=ok; liveness only | connection test |
| POST /local/bootstrap | X-WOL-Pair, Origin, X-WOL-Local; HttpOnly cookie + csrf | browser only; unchanged |
| POST/DELETE /local/session | cookie, Origin, X-WOL-CSRF; consent=true, language en/fr/ar | browser only; unchanged |
| POST /native/pair (additive) | JSON code, X-WOL-Native:1; exact LAN/private peer; no browser headers | memory grant token, expires_in, protocol |
| POST /native/session (additive) | grant Bearer, JSON consent=true, language en/fr/ar | id/token/expires_at/protocol; repeated start reuses live session |
| DELETE /native/session (additive) | grant Bearer | deletes only grant-owned session; 204 |
| DELETE /native/grant (additive) | grant Bearer | deletes session and grant; 204 |
| GET /sessions/{id} | session Bearer | expiry, language, detector, ocr_enabled; model_readiness unknown |
| POST /sessions/{id}/frames | multipart image JPEG, sequence 0..2^53-1, sampled_at epoch, camera_facing unknown/forward; optional camera_pitch/device_moving | processed ack, matching sequence, stored/reason, current_ready, privacy, preview base64 |
| POST /sessions/{id}/prepare | session Bearer | pin current evidence when utterance ends; 204 |
| POST /sessions/{id}/assistant/ask | multipart audio; mode current/auto/historical; optional frame_id, language_hint; no image for stream questions | question/answer, nullable model/timings, provenance, sampled_at, frame_id |
| GET /sessions/{id}/frames | text/objects/time filters | stored history; IDs for explicit historical questions |
| GET /sessions/{id}/events | remembered text metadata | memory list |
| GET /sessions/{id}/runtime | runtime state | model placement; unknown remains unknown |
| POST /sessions/{id}/language | JSON language | OCR/session language |
| DELETE /sessions/{id} | session Bearer | scoped cleanup |

Errors preserve detail string or validation-list forms. 401 requires reauthorization,
404 may mean no fresh evidence, 422 no usable speech/invalid input, 429 busy/lockout,
503 model/service unavailable, 504 timeout. Never substitute snapshots for stream questions.
Native adapter is necessary because fabricating Origin to satisfy browser-only checks
would conflate browser CSRF protections with native capability authentication.
