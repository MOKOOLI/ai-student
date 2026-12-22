# Release Readiness Scorecard — 99% Gate

**Snapshot date:** 2026-12-22  
**Repository:** MOKOOLI/ai-student  
**Main commit:** `9c7393db6e85a615eacbf36196dce7d807068680`

## Executive decision

**Release decision: NOT YET 99% READY.**

The codebase has broad feature coverage and the latest feature branches passed their relevant automated checks. However, a 99% operational-readiness claim would be misleading until the current main commit has a confirmed deployment, the Windows local runtime has been exercised end-to-end, and security/accessibility/performance checks have evidence.

This scorecard deliberately uses evidence states instead of an invented percentage.

## Verified delivery evidence

| Area | Evidence | Status |
|---|---|---|
| Cross-lecture exam analytics | PR #20 merged; submitted cross-lecture attempts now contribute to library analytics with exact-label-only concept links | Verified in code; Backend CI passed |
| Adaptive review loop | Failed library-exam questions enter the shared capacity-aware retry queue with session/question provenance | Verified in code; Backend CI passed |
| Local practice backend | PR #21 merged; staged hint, intermediate-step feedback, solution gate, bounded local persistence and source evidence | Verified in code; Backend CI passed |
| Practice workspace UI | PR #22 merged; responsive panel, step submission, feedback, gated solution and lecture evidence links | Web typecheck and production build passed on PR head |
| Existing learning features | Video/document ingestion, transcript/OCR evidence, notes, retrieval, tutor, flashcards, spaced repetition, quizzes, single-/cross-lecture exams, analytics, diagnostics, planner, reports, calendar and research tools | Present in repository; individual limitations remain |
| Cost boundary | New workflows use existing loopback-only Ollama configuration; no paid API or cloud model fallback added | Verified in code |
| Main branch CI | Backend run #313: 126 passed, 1 warning; web run #180 passed; Node 24 migration PR #25 passed both Backend and Web workflows on its head | Application code and updated CI action versions passed tests, typecheck and production build; main-branch runs for the post-merge commit were queued at snapshot |
| Production | Vercel reports `Deployment rate limited — retry in 24 hours` | Blocked; latest main not confirmed live |
| Windows runtime | FFmpeg, CPU int8 Whisper, Tesseract, Ollama, real media/document imports and end-to-end learner workflows | Not verified on the target machine |
| Accessibility and real-device UX | Keyboard-only operation, screen-reader semantics, zoom, 390/430/768 px layout and long-session usability | Not yet independently audited |
| Security and recovery | Threat review, corrupt-store recovery, concurrent writes, deletion/backup behavior, dependency audit and file abuse tests | Partially covered; full release audit pending |

## 99% readiness gates

A release may be described as 99% ready only when every P0 gate below has passing evidence.

### P0 — Must pass before release

- [ ] Latest `main` Backend CI passes.
- [ ] Latest `main` Web typecheck and production build pass.
- [ ] Exact latest `main` commit is deployed successfully; production health is checked.
- [ ] Windows end-to-end smoke test passes for video, PDF, DOCX and PPTX ingestion.
- [ ] FFmpeg extraction works on representative codecs and malformed inputs fail safely.
- [ ] faster-whisper CPU int8 completes on a long recording within documented resource limits.
- [ ] Tesseract OCR works with installed language packs; OCR uncertainty is visible.
- [ ] Ollama loopback-only mode works with the actual installed model; external URLs are rejected.
- [ ] Guided practice, cross-lecture exams, grading, analytics and review planning complete one end-to-end learner loop.
- [ ] No answer key is exposed before submission or before the practice solution gate.
- [ ] Source timestamps, lecture IDs and page provenance remain traceable in all relevant outputs.
- [ ] Malformed/oversized persisted stores, duplicate submissions and interrupted writes are tested.
- [ ] No secrets, private learner files or personal recordings are present in repository history.
- [ ] Dependency and static security checks have no unresolved high-severity findings.

### P1 — Required for a high-confidence public release

- [ ] Keyboard-only walkthrough and visible focus checks.
- [ ] Screen-reader labels and semantic heading/form structure.
- [ ] Responsive review at 390, 430, 768 and desktop widths.
- [ ] Upload progress, cancellation, retry and recovery messaging reviewed.
- [ ] Long-running local inference, memory use and thermal behavior measured.
- [ ] Backup/export and user-controlled deletion behavior documented.
- [ ] Fresh install from a clean Windows account documented and repeated.

## Known product limitations that must remain visible

1. BM25 and keyword retrieval can miss synonyms and related wording; optional local semantic reranking is not a substitute for source verification.
2. AI-generated questions, hints, feedback and worked solutions are schema/evidence checked but are not psychometrically validated or independently proven correct.
3. Activity counts and review events are not validated mastery, retention, ability or score predictions. No mastery percentage should be inferred.
4. OCR and transcription can be incomplete or incorrect; original media and documents remain authoritative.
5. Current JSON-backed session stores are local single-user persistence, not a transactional multi-user database. Concurrent-write behavior needs explicit testing before multi-user deployment.

## Current implementation milestones

- PR #20: https://github.com/MOKOOLI/ai-student/pull/20
- PR #21: https://github.com/MOKOOLI/ai-student/pull/21
- PR #22: https://github.com/MOKOOLI/ai-student/pull/22\n- PR #23: https://github.com/MOKOOLI/ai-student/pull/23 (this scorecard)\n- PR #25: https://github.com/MOKOOLI/ai-student/pull/25 (Node 24 CI migration)

## Release policy

- Continue free-first and local-first. Do not add a paid service, paid model or subscription without explicit owner approval.
- Batch deployment after the Vercel quota window clears; do not create repeated deployment attempts.
- Never mark Production as current based only on a successful GitHub merge or CI run.
- Do not claim 99% readiness until every P0 gate has evidence. The remaining local-device and production gates cannot be completed from GitHub alone.
