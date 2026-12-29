# AI Student — Consolidated 100-Task Release Execution Batch

**Purpose:** one consolidated execution ledger for the next release cycle. This is an evidence-based checklist, not a claim that all tasks are complete. `[x]` means implementation/automated evidence is already recorded in the repository snapshot; `[ ]` means work or real-world verification remains. The owner-device tasks cannot be honestly marked complete from GitHub CI alone.

**Baseline reviewed:** `main` at `01d52f6a7dfeef68d072f5e3c188eb77bc23b44b` (2026-12-29; follow-up security and persistence PRs included). **Release posture:** not yet release-ready; production deployment and local runtime gates remain open. **Constraints:** local-first, free-first, no paid APIs/cloud inference without explicit approval.

## Repository and reproducibility

- [x] **001.** Confirm the default branch is main and repository is public.
- [x] **002.** Confirm latest recorded main commit is 107134be.
- [x] **003.** Document the zero-budget and local-first product boundary.
- [x] **004.** Document all 12 planned product modules.
- [x] **005.** Document Windows, Python 3.11+, Node 22+ and FFmpeg prerequisites.
- [x] **006.** Add a read-only Windows readiness doctor.
- [x] **007.** Validate doctor JSON output in Windows CI.
- [x] **008.** Document PowerShell 7 and Windows PowerShell 5.1 invocation.
- [x] **009.** Keep optional dependencies explicitly optional.
- [ ] **010.** Run a clean-clone install on the owner's Windows machine.

## Backend and media pipeline

- [x] **011.** Verify FastAPI health and API test suite in Windows CI.
- [x] **012.** Verify bounded video upload validation in code and tests.
- [x] **013.** Verify FFmpeg extraction endpoint implementation.
- [x] **014.** Verify timestamped transcript retrieval API.
- [x] **015.** Verify key-frame extraction endpoint implementation.
- [x] **016.** Verify optional Whisper transcription integration.
- [x] **017.** Verify optional Tesseract OCR integration.
- [x] **018.** Verify transcript and slide timeline provenance.
- [ ] **019.** Run representative MP4, MOV and malformed media through local FFmpeg.
- [ ] **020.** Measure CPU Whisper int8 latency and peak memory on the owner's laptop.

## Documents and research

- [x] **021.** Verify PDF extraction retains page-level provenance.
- [x] **022.** Verify scanned PDF pages are explicitly flagged.
- [x] **023.** Verify DOCX paragraph and table-row provenance.
- [x] **024.** Verify PPTX slide, shape and table-row provenance.
- [x] **025.** Verify document size and extracted-text bounds.
- [x] **026.** Verify local BM25 search and matched-term explanations.
- [x] **027.** Verify optional multilingual-E5 hybrid reranking path.
- [x] **028.** Verify per-paper heuristic evidence matrix limitations are disclosed.
- [x] **029.** Verify cross-paper alignment preserves per-document page references.
- [ ] **030.** Test a mixed corpus of scanned PDFs, DOCX and PPTX on Windows.

## Learning workspace and active learning

- [x] **031.** Verify lecture search returns source timestamps.
- [x] **032.** Verify Ask My Lecture returns evidence excerpts.
- [x] **033.** Verify source-grounded flashcard generation.
- [x] **034.** Verify Again/Hard/Good/Easy spaced-repetition scheduling.
- [x] **035.** Verify local multiple-choice quiz answer checking.
- [x] **036.** Verify exam answer keys stay hidden before submission.
- [x] **037.** Verify cross-lecture exam questions cite validated evidence IDs.
- [x] **038.** Verify duplicate exam submissions are rejected.
- [x] **039.** Verify guided-practice solutions are gated until learner attempt.
- [x] **040.** Verify learning analytics reports activity, not unvalidated mastery.

## Tutor, planner and knowledge graph

- [x] **041.** Verify multi-turn lecture tutor API.
- [x] **042.** Verify library-wide tutor bounds source folders and evidence.
- [x] **043.** Verify tutor refuses when matching evidence is absent.
- [x] **044.** Verify adaptive 7-day plan uses due reviews and quiz mistakes.
- [x] **045.** Verify calendar export uses transparent all-day placeholders.
- [x] **046.** Verify lecture Knowledge Graph exact-label evidence links.
- [x] **047.** Verify learner-wide Knowledge Graph merges exact-label concepts.
- [x] **048.** Verify cross-source graph retains lecture/PDF/Office provenance.
- [ ] **049.** Run one complete local tutor conversation with Ollama.
- [ ] **050.** Review graph quality on a multilingual scientific corpus.

## Frontend, UX and browser quality

- [x] **051.** Verify frontend TypeScript check and production build in CI.
- [x] **052.** Verify Playwright workspace rendering smoke test.
- [x] **053.** Verify upload gating browser test.
- [x] **054.** Verify guided-practice browser flow with mocked API.
- [x] **055.** Verify keyboard navigation smoke coverage.
- [x] **056.** Verify horizontal overflow at 390px viewport.
- [x] **057.** Verify horizontal overflow at 430px viewport.
- [x] **058.** Verify horizontal overflow at 768px viewport.
- [ ] **059.** Perform full keyboard-only walkthrough with visible-focus review.
- [ ] **060.** Perform screen-reader and semantic heading/form audit.

## Security, privacy and resilience

- [x] **061.** Verify CodeQL Python analysis passed on latest recorded main.
- [x] **062.** Verify CodeQL JavaScript/TypeScript analysis passed on latest recorded main.
- [x] **063.** Verify npm audit passed on latest recorded main.
- [x] **064.** Verify pip-audit passed with documented Pillow exception.
- [x] **065.** Verify Ollama configuration is loopback-only by design.
- [x] **066.** Verify no paid API or hosted model fallback is introduced.
- [x] **067.** Document known Pillow CVE exception and removal condition.
- [ ] **068.** Retest Pillow audit when upstream patched release is available.
- [x] **069.** Test interrupted JSON-store writes and recovery (atomic replacement; size-limit failures preserve the prior valid file; regression coverage in the persistence hardening PRs).
- [x] **070.** Test concurrent session-store writes and document single-user boundary (concurrent replacement regression test and explicit single-process/single-user limitation in README).

## Deployment and operations

- [x] **071.** Record the currently READY Vercel production frontend.
- [x] **072.** Record the exact deployed frontend commit.
- [x] **073.** Record that latest main frontend rollout is pending quota reset.
- [ ] **074.** Deploy latest main frontend after free-tier build quota resets.
- [ ] **075.** Verify production alias serves the new commit.
- [ ] **076.** Verify frontend-to-local-engine connectivity on a real machine.
- [ ] **077.** Test upload progress, cancellation, retry and recovery messaging.
- [ ] **078.** Measure browser performance on desktop and mobile.
- [ ] **079.** Measure local inference memory and thermal behavior.
- [x] **080.** Document backup, export and user-controlled deletion (local ZIP export, SHA-256 manifest, secure storage, verified non-overwriting restore, and manual local-directory removal documented; one-click full-data deletion remains open).

## Twelve-module product completion

- [ ] **081.** Complete Video Student real-device workflow.
- [ ] **082.** Complete Personal Tutor with real local model and evidence review.
- [ ] **083.** Complete Memory Coach with defensible learner-level mastery validation.
- [ ] **084.** Complete AI Examiner semantic question generation and adaptive feedback.
- [ ] **085.** Complete Knowledge Graph multilingual concept normalization.
- [ ] **086.** Complete Research Assistant scientifically validated extraction.
- [ ] **087.** Implement Problem Solver with source-grounded step verification.
- [ ] **088.** Implement Language Coach with multilingual practice.
- [x] **089.** Implement Presentation Maker with editable slide export (source-traceable outline plus editable in-memory PPTX download; advanced visual authoring remains future work).
- [ ] **090.** Implement Audio Learning with local audio revision workflow.

## Global readiness and release

- [ ] **091.** Implement Performance Analyst with validated, explainable metrics.
- [ ] **092.** Implement advanced multi-course study planning.
- [ ] **093.** Add multilingual interface and localization coverage.
- [ ] **094.** Complete consent-based live capture design and implementation.
- [ ] **095.** Complete accessibility review and remediation.
- [ ] **096.** Complete operational security and threat-model review.
- [ ] **097.** Complete fresh-install guide and repeatable Windows setup.
- [ ] **098.** Run end-to-end learner journey with real local media and Ollama.
- [ ] **099.** Publish privacy and data-handling documentation for public users.
- [ ] **100.** Approve public release only after all P0 gates have evidence.

## Completion accounting

- Total tracked tasks: 100.
- Existing implementation/CI evidence recorded: 66.
- Remaining implementation or real-world verification: 34.
- Follow-up merged PRs #63–#72 added lifecycle regression coverage, bounded atomic persistence, Windows-safe concurrent JSON replacement, archive/document hardening, video artifact validation, bounded cross-lecture evidence retrieval, and the integrated learning workbench. These changes do not close owner-device, production, accessibility or incomplete-module gates.
- The existing checkmarks do not imply successful owner-device execution or current production deployment.

## Release stop conditions

Do not announce a 99% readiness state or public release until the latest frontend is deployed and verified, Windows local media/document ingestion passes, real local Ollama/Whisper/OCR workflows pass, persistence/recovery checks pass, and accessibility/security review is documented. Keep all limitations visible to users.


## Consolidated workbench progress — 29 December 2026

PR [#72](https://github.com/MOKOOLI/ai-student/pull/72) extends the existing 100-task batch with a connected, Persian RTL learning-workbench foundation:
- Problem Solver: five-step reasoning scaffold and learner-level prompts; it does not validate or generate domain solutions.
- Language Coach: source-grounded cloze retrieval practice with answer reveal; it is not yet a grammar-aware multilingual coach.
- Presentation Maker: source-traceable editable outline; PowerPoint export is now implemented in PR #72; citation/visual authoring remain open.
- Audio Learning: segmented TTS-ready text plus optional local WAV synthesis/playback are implemented in the current batch; persistent audio-revision library and Windows voice acceptance remain open.
- Performance Analyst: denominator-aware activity ratios; longitudinal, validated learning analytics remain open.
- Added a responsive /workbench page and homepage navigation link for all five workflows.
- Added a Playwright smoke path, API contract tests, and review-count validation. The earlier CI failure in the route-registration test was fixed by asserting the generated OpenAPI paths rather than internal route wrappers.
- PR #72 passed all eight PR checks (172 backend tests, 7 browser tests, TypeScript, production build, CodeQL and dependency audits). Post-merge checks are re-running on main. Local model, audio synthesis, analytics validation and owner-device acceptance remain open.

The 100-task ledger now records **65 evidenced / 35 open**. Task 089 is checked because editable PPTX export is implemented and tested; tasks 087, 088, 090 and 091 remain open because their full acceptance criteria are not yet met. PR #72 has been merged to main as commit b6571fc98fe4ae9e2af0028dbbf49b728b863b9a. Post-merge GitHub Actions are re-running; the Vercel deployment check remains rate-limited.


## Local data backup batch — 29 December 2026

PR [#74](https://github.com/MOKOOLI/ai-student/pull/74) merged as `3c2861d5bf19297bb16c93ef4df94f78de690768`:
- Added `GET /api/v1/data/backup`, a local ZIP export with versioned manifest and per-file SHA-256 checksums.
- Bounded export to 5,000 files / 2 GiB; excluded hidden paths, cache/temp directories, lock/partial files and symbolic links; validated resolved paths before reading.
- Added direct backup download to the RTL workbench.
- Added six backend tests and one Playwright test; PR checks passed with 191 backend tests, 11 browser tests, web build/type checks, dependency audits and CodeQL.
- Updated privacy and local readiness documentation. Backup is export-only; automated restore/import and one-click full-data deletion remain open.
- Vercel deployment is not claimed; the deployment status remains subject to the previously observed free-tier rate limit.

The evidence ledger is now **66/100 evidenced / 34 open**. This is a checklist count, not a percentage of overall product completion.


## Verified local backup restore batch — 29 December 2026

PR [#76](https://github.com/MOKOOLI/ai-student/pull/76) merged as `45317ec5efe5b7d3971b36ebe330225db29c5107`:
- Added `POST /api/v1/data/restore` with streaming upload to a temporary local file and a hard archive-size bound.
- Verifies format/version, manifest, archive inventory, file sizes and SHA-256 digests before writing any destination.
- Rejects path traversal, noncanonical/Windows-reserved names, case collisions, file/directory prefix conflicts, symlinks, non-regular entries, encrypted/unsupported ZIP entries, corrupt content and oversized expansion.
- Stages the complete import first; merges only non-conflicting paths and never overwrites existing files. A conflict rejects the whole archive before writes. Handled write failures trigger best-effort rollback of files and directories created by the operation.
- Adds a Persian RTL restore panel, success/conflict feedback, 16+ restore-focused backend cases and Playwright coverage.
- Updates privacy and Windows readiness documentation. Import remains local-only and is not a crash-proof filesystem-wide transaction.
- Validation on the PR head passed: 213 backend tests, 12 browser tests, TypeScript/production build, npm and Python dependency audits, and Python plus JavaScript/TypeScript CodeQL. Post-merge checks are running on the merge commit.
- The 100-task evidence count remains 66/100; restore extends task 080 rather than closing another separately tracked task. One-click full-data deletion and owner-device verification remain open. Vercel remains rate-limited; deployment is not confirmed.


## Learning-loop and offline audio batch — 29 December 2026

Branch `feature/learning-loop-audio-batch` advances the existing modules without changing the evidence or local-first constraints:
- Optional pyttsx3 offline speech synthesis API: enumerate installed OS voices and generate a bounded WAV attachment in a temporary directory; no cloud fallback, persistent audio file, or mandatory dependency.
- Workbench audio UI: choose an installed voice and a text chunk, synthesize, play, and download WAV.
- Source-grounded problem practice is now reachable inside /workbench through the existing loopback Ollama practice workflow, not only the deterministic five-step scaffold.
- Added bounded list/read/delete endpoints for saved practice sessions so a learner can resume after page reload and remove a session locally.
- Practice persistence now validates nested evidence/attempt fields, serializes writes under the existing process lock, and uses unique temporary files before atomic replacement.
- Workbench performance mode can read actual learner-wide analytics and the seven-day capacity-aware study plan; manually entered activity remains clearly separate.
- Added API and browser tests for local TTS responses, missing optional dependency, voice validation, temporary-file cleanup, practice recovery/deletion, audio playback/download, and actual analytics integration.
- Updated README, local readiness and workbench documentation.

This is still a branch under validation, not a merged release. The batch does not close Windows voice-language quality, persistent audio library, or real-device acceptance. Do not count the full Audio Learning or Problem Solver product modules as complete yet.


## Bounded local image OCR — 29 December 2026

PR [#78](https://github.com/MOKOOLI/ai-student/pull/78) merged as `b0b2e86270dcaa2d13e497195a9fe6631cf9322f`:
- Added `POST /api/v1/documents/ocr` for single raster images using optional local Tesseract.
- Added strict limits for upload bytes, decoded pixel count, OCR duration, output size and result structure; malformed and animated images are rejected.
- OCR lines retain image provenance, confidence metadata and an explicit uncertain-text marker; no hosted OCR or cloud processing is used.
- Added an upload/language UI to `/documents`, plus setup and limitation documentation.
- The updated PR head passed 219 backend tests, browser smoke, web type/build, npm and Python dependency audits, and CodeQL. OCR engine execution is mocked in CI; real Tesseract/language-pack availability remains an owner-device check.
- The change extends the scanned-document workflow but does not yet rasterize scanned PDF pages automatically. The evidence ledger remains 66/100; no separate task is marked complete solely for this incremental OCR path.


## Local scanned-PDF OCR batch — 29 December 2026

PR [#80](https://github.com/MOKOOLI/ai-student/pull/80) merged to main as `aadafb76429e513f3e7ee5b365d5659da568e028`:
- Added optional `pypdfium2` page rendering and local Tesseract OCR at `POST /api/v1/documents/pdf-ocr`.
- Added bounded page selection (up to 20 pages per request), 30 MiB upload cap, 1,000-page document cap, 20-megapixel rendered-page cap and 500,000-character OCR output cap.
- Retained PDF page/line provenance and uncertain OCR markers; added page-range controls to the document library UI.
- Added API tests for selected-page provenance, invalid inputs, out-of-range pages and missing optional renderer.
- PR checks passed: 223 backend tests, browser smoke, web build/type checks, dependency audits and CodeQL. Tesseract and PDFium execution are mocked in CI; real Windows binary/language-pack/rendering quality still requires owner-device verification.
- The 100-task ledger remains **66/100 evidenced**. This improves document ingestion but does not close the full scanned-document/layout or learning-module acceptance criteria.
