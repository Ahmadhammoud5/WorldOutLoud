# Documentation cleanup (2026-11-28)

The documentation was consolidated into one research report, an architecture description, a setup guide, Karim's handover and a defence guide. Superseded, duplicate and temporary documents were deleted after their unique information was preserved.

**Nothing is lost from history.** Every deleted file can be read with `git show <commit>:<path>`, using the commit in the last column.

**File counts (tracked Markdown):**
- 49 before the cleanup;
- 31 after deleting 18 files;
- 37 after adding the new documents (research report, architecture, setup guide, Karim's handover, the reconstructed source record and this file).

`docs/PRESENTATION_DEFENSE_GUIDE.md` was rewritten in place. The research report also exists as a Word file.

| Deleted document | Reason | Where its unique information was preserved | Recover with |
|---|---|---|---|
| `HANDOFF.md` | Temporary session handoff for Karim's pairing branch | `docs/KARIM_IOS_HANDOVER.md`; Git history | `git show f981559:HANDOFF.md` |
| `IOS_FULL_SYSTEM_INTEGRATION_REPORT.md` | Dated integration report (2026-11-25), superseded | Native verification results → research report §15.4 and the handover; design → `docs/IOS_PHONE_PAIRING.md`, `mobile/README.md` | `git show f981559:IOS_FULL_SYSTEM_INTEGRATION_REPORT.md` |
| `docs/AI_MODELS_AND_COMPARISONS.md` | Individual technology report, superseded | Research report §3–§8, §12 (all comparison tables, measured results and rejected models). Note: a comment in `backend/integration/speech.py` still names this file; the same content is in research report §6 | `git show d9fafab:docs/AI_MODELS_AND_COMPARISONS.md` |
| `docs/WORLDOUTLOUD_TECHNICAL_REFERENCE.md` | Oversized reference (157 KB), superseded | Research report (inventory, decisions, image processing, database, evolution, performance, limitations); code map → `docs/ARCHITECTURE.md`; install → `docs/SETUP_GUIDE.md`; question bank → `docs/PRESENTATION_DEFENSE_GUIDE.md` | `git show d9fafab:docs/WORLDOUTLOUD_TECHNICAL_REFERENCE.md` |
| `docs/PROJECT_PRESENTATION.md` | Early presentation draft (2026-11-15) | `docs/PRESENTATION_DEFENSE_GUIDE.md` | `git show 65584da:docs/PROJECT_PRESENTATION.md` |
| `docs/PRODUCT_REQUIREMENTS_AUDIT.md` | Requirements audit of 2026-11-14, superseded | Research report §1.3 (traceability, updated); professor text → `docs/references/RECONSTRUCTED_SOURCE_RECORD.md` | `git show 1d54c8d:docs/PRODUCT_REQUIREMENTS_AUDIT.md` |
| `docs/LOCAL_INTEGRATION_CHECKPOINT.md` | Session-by-session work log (52 KB) | Chronology → research report §19; measurements are in the kept evidence documents (`PERFORMANCE.md`, `PRIVACY.md`, `OBSTACLE_AWARENESS.md`, `VISUAL_MEMORY.md`) | `git show a28bb25:docs/LOCAL_INTEGRATION_CHECKPOINT.md` |
| `docs/LIVE_STABILITY.md` | Dated fix report (2026-11-23) | Research report §13 and §19; `PHONE_ACCESS.md` (Low Power Mode figures) | `git show 684e6cb:docs/LIVE_STABILITY.md` |
| `docs/REAL_DEVICE_FIXES.md` | Dated fix report (2026-11-23) | Research report §9.13 (plain surfaces), §19; `ASSISTANT_API.md` | `git show 1c0250f:docs/REAL_DEVICE_FIXES.md` |
| `docs/IPHONE_TEST_IMPROVEMENTS.md` | Dated fix report (2026-11-23) | Research report §9.12–§9.13 (wall and door approach results), §19; `OBSTACLE_AWARENESS.md`, `VISUAL_MEMORY.md` | `git show ffd3a9b:docs/IPHONE_TEST_IMPROVEMENTS.md` |
| `docs/IOS_API_INVENTORY.md` | Trace of the native API surface, superseded | `docs/ASSISTANT_API.md` (authoritative contract) | `git show f981559:docs/IOS_API_INVENTORY.md` |
| `docs/IOS_UPDATE_GUIDE.md` | Previous update guide for Karim | `docs/KARIM_IOS_HANDOVER.md` (updated, cumulative) | `git show 01fde8a:docs/IOS_UPDATE_GUIDE.md` |
| `docs/IOS_WEB_PARITY.md` | Parity matrix (2026-11-26) | Research report §15.4 (web-only / native-only), simulator results; handover §6 | `git show f981559:docs/IOS_WEB_PARITY.md` |
| `docs/mira/INTEGRATION_HANDOFF.md` | Pre-integration handoff (2026-11-13), completed | Integration done; `docs/mira/README.md`, research report §10 | `git show a5b7405:docs/mira/INTEGRATION_HANDOFF.md` |
| `docs/mira/KARIM_HANDOFF.md` | Pre-integration handoff, completed | Research report §7, §10 | `git show a5b7405:docs/mira/KARIM_HANDOFF.md` |
| `docs/mira/DESIGN.md` | Short design note | Research report §9.9, §10 | `git show a5b7405:docs/mira/DESIGN.md` |
| `mobile/INTEGRATION_HANDOFF.md` | Pre-integration agreement checklist, completed | `docs/ASSISTANT_API.md`, handover | `git show 8c48730:mobile/INTEGRATION_HANDOFF.md` |
| `ocr/INTEGRATION_READINESS.md` | OCR readiness milestone (2026-11-13), superseded by the integration | `ocr/README.md` (interface), `ocr/EVALUATION.md` (results), research report §7 | `git show 8c48730:ocr/INTEGRATION_READINESS.md` |

## Kept, and why

| Document | Independent purpose |
|---|---|
| `README.md`, `AGENTS.md` | Entry point; contributor rules (protected) |
| `docs/ASSISTANT_API.md` | Active API contract |
| `docs/INTEGRATION_GUIDE.md`, `docs/INTEGRATION_REPORT.md` | Referenced by `AGENTS.md`; launch and verification details |
| `docs/PERFORMANCE.md`, `PRIVACY.md`, `OBSTACLE_AWARENESS.md`, `VISUAL_MEMORY.md`, `VISUAL_EMBEDDINGS.md`, `PRODUCT_ACCEPTANCE.md`, `LOCAL_SPEECH.md`, `STT_COMPARISON.md` | Detailed measurement records with methods and sample counts; cited by source-code comments and by the research report |
| `docs/PHONE_ACCESS.md` | Phone setup; printed by the launcher |
| `docs/IOS_PHONE_PAIRING.md`, `docs/MAC_M4_SETUP_KARIM.md` | Running the backend on Karim's Mac (optional alternative) |
| `docs/mira/README.md`, `EVALUATION.md`, `DETECTION_EVALUATION.md`, `RETRIEVAL_EVALUATION.md` | Mira's module and evaluation-tool documentation (README and EVALUATION are used by `tools/mira/build_report.py`) |
| `ocr/README.md`, `ocr/EVALUATION.md`, `ocr/ARABIC_EXPERIMENTS.md` | Karim's OCR component and its evaluation evidence |
| `mobile/README.md`, `mobile/XCODE_TESTING_GUIDE.md` | Karim's native app documentation |
| `backend/README.md`, `backend/speech/EVALUATION.md`, `web/dashboard/README.md`, `web/local-test/README.md`, `tools/mira/PRESENTATION_README.md` | Component documentation |
