# Full Product Audit and Next Implementation Phase

**Audit baseline:** 2026-12-22  
**Repository:** MOKOOLI/ai-student  
**Audited main commit:** 62cdfd9a7ee55e93bcb1b9b42ff119146f202544

## Executive assessment

AI Student has moved beyond a lecture transcription prototype. The repository now contains a local-first learning and research workflow: media/document ingestion, transcript/OCR evidence, retrieval, tutoring, active recall, spaced repetition, adaptive planning, diagnostics, reports, calendar export, research-paper comparison, knowledge graphs, and single-/cross-lecture AI examinations.

The most important next step is not to add disconnected AI buttons. It is to close the loop between evidence, practice, learner feedback, and planning, while keeping every recommendation traceable to its source and every expensive model call local and opt-in.

## Repository and delivery audit

- Main is at `62cdfd9a7ee55e93bcb1b9b42ff119146f202544`.
- PRs #1 and #3–#8, #10–#18 are merged. PR #9 and #2 are closed without merge; PR #9 was a duplicate stacked change and should remain closed.
- The latest main push has successful GitHub Actions runs for the web application and AI engine (run numbers 178 and 302, respectively).
- The only reported commit status failure is Vercel: `Deployment rate limited — retry in 24 hours`. This is an external deployment quota, not a failed application test.
- The repository homepage currently points to `https://ai-student-liart.vercel.app`; this audit does not assert that the latest main commit is deployed there.
- Local Ollama, FFmpeg, faster-whisper, Tesseract, GPU acceleration, and real-user file workflows have not been verified on the user's Windows machine in this audit.

## Capability inventory

| Area | Current implementation | Audit judgement |
|---|---|---|
| Media ingestion | Video upload, audio extraction, optional transcription and keyframes/OCR | Strong foundation; validate resource limits and failure recovery on Windows |
| Evidence model | Timestamped transcript/OCR and document/page provenance | Core differentiator; preserve provenance in every new workflow |
| Lecture learning | Structured notes, search, quiz, flashcards, spaced repetition | Broad coverage; improve quality and feedback loops |
| Personal tutoring | Per-lecture and library-wide local tutor | Useful, but keyword retrieval can miss synonyms and relevant passages |
| AI examinations | Per-lecture and cross-lecture generation, hidden keys, one-time grading | Strong safeguards; question quality is not psychometrically validated |
| Learner analytics | Activity counts, exact-label concept links, diagnostics | Transparent; do not relabel activity as mastery |
| Planning | Per-lecture/library plans, missed-question retries, calendar export | Good base; cross-lecture exam outcomes should be integrated explicitly |
| Research | PDF/office ingestion, BM25, optional semantic reranking, evidence matrices and graphs | Broad; scanned PDFs/OCR and citation verification remain gaps |
| Privacy/cost | Local files and loopback-only Ollama; no paid model requirement | Aligns with local-first and zero-budget constraints |
| Delivery | GitHub CI; Vercel free-tier deployment throttled | CI is green; production freshness is unconfirmed |

## Cross-cutting risks and required safeguards

1. **Evidence identity:** Evidence IDs are request/session scoped in several workflows. Persisted attempts must retain the session ID and source job/document ID; never treat a temporary evidence ID as globally stable.
2. **Concept attribution:** Keep exact extracted-label matching as the default. Do not infer synonyms, scientific equivalence, or cross-course concept identity without explicit evidence and a transparent matching method.
3. **Analytics interpretation:** Counts and review ratings are activity observations. They are not validated mastery, retention, ability, or exam-score predictions.
4. **Model output:** Validate schemas, option uniqueness, answer indices, evidence IDs, and lecture coverage server-side. Keep answer keys hidden until submission. Reject empty or malformed output.
5. **Local network boundary:** Ollama endpoints must remain loopback-only. Do not allow arbitrary user-supplied model URLs or cloud fallbacks.
6. **Persistence:** Validate JSON stores on read, bound their size, handle malformed/corrupt records, and avoid duplicate grading or duplicate event ingestion.
7. **Resource safety:** Bound upload bytes, pages, excerpts, lecture count, model timeout, and response size. Provide clear optional-dependency messages.
8. **Accessibility and UX:** Ensure keyboard operation, visible focus, readable evidence labels, responsive layouts, loading/error/empty states, and no hidden answer leakage.
9. **Deployment:** Batch changes and deploy only after the Vercel quota window clears. Do not purchase a plan or introduce paid APIs without explicit approval.

## Next integrated implementation phase

The following work should be delivered as one coherent learning loop rather than separate, overlapping features.

### P0 — Cross-lecture assessment feedback into learning analytics

- Read `library_exam_sessions.json` through a validated, bounded loader.
- Aggregate only submitted attempts; ignore unsubmitted questions and reject malformed records safely.
- Preserve exam session, question, lecture, evidence, and timestamp provenance.
- Link an outcome to a concept only when the source evidence supports an exact existing extracted label. Otherwise report it as an unlinked library-exam outcome.
- Deduplicate attempts by stable session/question identity.
- Add tests for corrupt stores, duplicate submissions, unsubmitted answers, multiple lecture coverage, exact-label links, and no false concept attribution.

### P0 — Cross-lecture adaptive review planning

- Feed validated failed library-exam outcomes into a separate retry task type.
- Keep the source lecture IDs and evidence references attached to each task.
- Prioritize due reviews and previously missed items using documented deterministic rules.
- Respect daily capacity; report unscheduled tasks instead of silently dropping them.
- Never claim that the plan predicts mastery or performance.

### P1 — Study Practice Studio / stepwise problem-solving tutor

- Reuse the local loopback Ollama configuration and server-selected evidence.
- Support staged hints: orienting hint, intermediate step, learner response, targeted feedback, and only then a worked solution when requested.
- Ask the learner to supply an intermediate step rather than immediately exposing the final answer.
- Require each substantive correction or explanation to reference available evidence IDs.
- Explicitly say when the lecture library does not support a requested step; do not fill gaps with outside model knowledge.
- Store practice sessions locally with bounded history and safe validation.
- Add tests for hint progression, answer-key leakage, invalid evidence, insufficient evidence, and duplicate/invalid session state.

### P1 — Retrieval and research quality

- Add retrieval diagnostics showing matched terms and why evidence was selected.
- Improve candidate diversity across lectures and transcript/OCR sources without pretending keyword retrieval is semantic.
- Keep BM25 as the dependable baseline; semantic reranking remains optional and local.
- Add explicit scanned/image-only PDF detection and a documented optional local OCR path.
- Preserve page-level provenance and mark OCR-derived text as uncertain.

### P1 — Reliability, privacy, and UX hardening

- Audit all persisted JSON stores for schema checks, bounded reads, and graceful corruption handling.
- Verify CORS and deployment configuration; ensure local-only endpoints are not accidentally exposed to the public frontend.
- Add clear model status and dependency diagnostics without making an unrequested network call.
- Check mobile layout, keyboard navigation, focus visibility, error states, and long evidence text.
- Add tests for upload limits, malformed JSON, missing dependencies, timeout paths, and unsupported file content.

### P2 — Windows local runtime verification

This cannot be truthfully completed from GitHub alone. A user-side smoke test is still required for:
- FFmpeg discovery and audio extraction;
- faster-whisper CPU int8 transcription;
- Tesseract OCR and keyframe processing;
- Ollama loopback configuration and selected model availability;
- end-to-end import, evidence navigation, tutor, exam, and calendar export;
- memory/CPU/GPU use on the target laptop.

## Acceptance criteria for the next code delivery

- Backend and web CI both pass.
- No paid service, API key, or cloud model is required.
- All model-backed flows are explicitly local and opt-in.
- Every generated learning item is tied to server-validated evidence.
- Cross-lecture exam mistakes can be traced into a review task without false concept attribution.
- Daily capacity and unscheduled work are visible.
- Corrupt local stores fail safely and do not erase source files.
- Documentation describes actual behavior and limitations, not aspirational functionality.
- Production is only marked updated after Vercel reports a successful deployment of the exact main commit.

## Current release decision

**GitHub CI:** passing on the audited main commit.  
**Production deployment:** blocked by Vercel free-tier API deployment rate limiting; not confirmed live.  
**Local device validation:** pending a real Windows smoke test.  
**Paid services:** none approved or required.


## Implementation update — 29 December 2026

The previously identified cross-lecture assessment feedback, failed-exam retry planning, learner analytics and staged source-grounded practice are present in the current mainline code. The next gap was discoverability and continuity inside the separate learning workbench, plus actual local audio output.

The current integrated batch adds:
- Workbench access to the existing source-grounded practice API, with persisted session listing, recovery and deletion.
- Stronger nested validation and serialized unique-temp-file writes for practice session state.
- Optional offline WAV synthesis using pyttsx3 and already-installed OS speech voices; no hosted TTS and no required dependency.
- Workbench voice selection, chunk synthesis, browser playback and WAV download.
- Direct loading of actual learner-wide analytics and the current capacity-aware seven-day study plan.
- API and Playwright coverage for recovery, deletion, optional TTS, WAV cleanup, browser playback/download and live analytics loading.

The implementation was merged to main in PR #73 (commit 9119b93c5d03eca850c60397eed84c1c02c11377). All eight PR checks passed: 185 backend tests, 10 browser tests, TypeScript, production build, dependency audits and CodeQL with no new alerts. Post-merge checks passed on the latest mainline snapshot. The change is not confirmed deployed. Actual Windows SAPI voice availability, Persian voice quality, playback behavior on the owner's device, and persistent audio-revision organization remain owner-device or future product acceptance work. The 100-task ledger intentionally does not mark the complete Problem Solver or Audio Learning modules as finished.

## Implementation update — local backup export — 29 December 2026

PR [#74](https://github.com/MOKOOLI/ai-student/pull/74) was merged to main as `3c2861d5bf19297bb16c93ef4df94f78de690768`. It adds:
- A bounded local ZIP export at `GET /api/v1/data/backup`.
- A versioned manifest with file paths, sizes, UTC timestamp and SHA-256 checksums.
- Exclusion of symbolic links, hidden paths, cache/temp directories, lock files and partial files; path validation before reads.
- Limits of 5,000 files and 2 GiB of source data, with temporary archive generation and no retained server-side backup copy.
- A direct backup-download link in the Persian RTL workbench.
- Six backend tests and one Playwright test, plus privacy and local-readiness documentation.

Validation on the PR head passed: 191 backend tests, 11 browser tests, TypeScript/build checks, npm and Python dependency audits, and Python plus JavaScript/TypeScript CodeQL. PR #76 adds a verified non-overwriting restore path with archive/path/checksum validation, conflict rejection, local staging and best-effort rollback on handled write errors. The import is not a crash-proof filesystem-wide transaction. A one-click full-data deletion control remains incomplete. Vercel production freshness and owner-device validation are still not confirmed.

## Implementation update — verified local backup restore — 29 December 2026

PR [#76](https://github.com/MOKOOLI/ai-student/pull/76) merged to main as `45317ec5efe5b7d3971b36ebe330225db29c5107`, adding a local ZIP restore flow to complement the existing export:
- Multipart upload is streamed to a temporary file; extraction is performed manually into a staging directory, never with `extractall`.
- Format/version, manifest, archive inventory, path safety, Windows portability, regular-file type, file count, expanded size, per-file size and SHA-256 are checked before destination writes.
- Traversal, symlinks, encrypted/unsupported entries, duplicate/case-colliding paths, file/directory prefix collisions, corrupt archives and existing destination conflicts are rejected.
- All files are staged and verified before merge. Existing files are never overwritten; if any path conflicts, the entire import is rejected before writes.
- Writes use atomic per-file replacement. Handled failures trigger best-effort rollback of files and directories created by the current import. This is not a crash-proof whole-directory transaction.
- The Persian RTL workbench exposes upload, restore, success and conflict states. No cloud service, external API, paid dependency or storage is introduced.

The PR head passed 213 backend tests, 12 browser tests, TypeScript/production build, npm and Python dependency audits, and both CodeQL analyses. Post-merge checks are running on the merge commit. A one-click full-data deletion control, production deployment and Windows owner-device validation remain open. The Vercel deployment check remains rate-limited; the new code is not confirmed live.


## Implementation update — scanned-PDF OCR — 29 December 2026

PR [#80](https://github.com/MOKOOLI/ai-student/pull/80) merged as `aadafb76429e513f3e7ee5b365d5659da568e028`. The document library now supports bounded rasterization of selected PDF pages and optional local Tesseract OCR, with page/line provenance and uncertain-text metadata. It limits each request to 20 pages, validates PDF structure and encryption state, and caps upload size, page count, pixel count, processing time and OCR output. The UI exposes page-range and language selection.

The PR passed 223 backend tests, browser smoke, web TypeScript/production build, dependency audits and CodeQL. CI mocks the rendering and OCR engines. Actual Windows PDFium/Tesseract operation, Persian/English language-pack availability and representative OCR quality remain owner-device checks. Complex layout reconstruction, tables, handwriting and reading-order fidelity are not claimed. Production deployment remains unconfirmed.


## Implementation update — interactive language retrieval practice — 29 December 2026

The next workbench increment closes a small but important learning-loop gap without pretending to deliver a grammar-aware language model:
- Cloze exercises now accept a learner response and offer an explicit answer-check action before revealing the expected answer.
- The local API compares normalized Unicode text (NFKC, case-folding and punctuation/whitespace normalization), returns only a correctness signal and feedback, and does not echo the expected answer or persist learner input.
- The workbench supports keyboard Enter submission, per-exercise response state, retry after a wrong answer, and a separate explicit answer-reveal control.
- Automated coverage includes case/punctuation normalization, wrong-answer behavior, blank/oversized input rejection and OpenAPI route registration.

This remains deterministic exact-answer practice: it does not assess grammar, translation quality, semantic equivalence, pronunciation or overall language proficiency. Task 088 remains open until the full multilingual Language Coach acceptance criteria are met. This increment adds no hosted service, paid dependency or cloud processing.


## Implementation update — persistent offline audio revisions — 29 December 2026

A cohesive Audio Learning increment adds a local revision library rather than leaving synthesized WAVs as transient downloads:
- Save a selected narration chunk as a local WAV with title, source title, chunk index, voice/rate settings, UTC creation time, byte count and SHA-256 metadata.
- List recent local revisions, download/stream a revision after checksum and RIFF/WAVE validation, and delete individual revisions.
- Bound storage to 100 items, 25 MiB per WAV and 250 MiB total; reject malformed IDs and oversized requests. Writes use unique temporary files, fsync and atomic replacement; temporary/partial files are cleaned on handled failures.
- Add a Persian RTL workbench library panel with refresh, download and delete actions.
- Add tests for save/list/download/delete lifecycle, invalid IDs, input bounds and corruption detection.

This closes the code-side persistent local audio-revision workflow, but task 090 remains open pending owner Windows acceptance of installed voices, Persian/English pronunciation quality, playback, and end-to-end import-to-revision usability. No cloud TTS, paid dependency or remote storage is introduced.
