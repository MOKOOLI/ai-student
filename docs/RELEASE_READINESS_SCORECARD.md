# Release Readiness Scorecard — 99% Gate

**Snapshot date:** 2026-12-22  
**Repository:** MOKOOLI/ai-student  
**Main commit at this snapshot:** `6b66bb4bbd7c65db3fbe8e4f887c25526f84eb26`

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
| Main branch CI | Main commit `6b66bb4bbd7c65db3fbe8e4f887c25526f84eb26`: Backend CI and Web typecheck/build passed; the security-remediation PR also passed Backend, Web, CodeQL (Python and JavaScript/TypeScript), npm audit and pip-audit with the one documented Pillow exception | Current CI uses checkout/setup-node/setup-python v7, read-only contents permissions, non-persisted checkout credentials, cancellation of superseded runs, and a committed npm lockfile |
| Production | Latest READY production deployment is commit `bbd749f912ad379e69adf9f8e4da5a1825058690`; current main is `6b66bb4bbd7c65db3fbe8e4f887c25526f84eb26` | Production is live but behind current main; a newer deployment is blocked by Vercel's free-tier deployment rate limit |
| Windows runtime | FFmpeg, CPU int8 Whisper, Tesseract, Ollama, real media/document imports and end-to-end learner workflows | Not verified on the target machine |
| Accessibility and real-device UX | Keyboard-only operation, screen-reader semantics, zoom, 390/430/768 px layout and long-session usability | Not yet independently audited |
| Security and recovery | Bounded local session stores, malformed-store rejection, loopback-only Ollama, read-only CI tokens, no persisted checkout credentials, and weekly Dependabot | Improved; full threat review, concurrent writes, deletion/backup behavior and dependency audit still pending |

## 99% readiness gates

A release may be described as 99% ready only when every P0 gate below has passing evidence.

### P0 — Must pass before release

- [x] Deterministic frontend dependency resolution: committed `package-lock.json`; `npm ci`, typecheck and production build passed on the security-remediation PR.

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
- [x] CodeQL and npm audit pass; pip-audit passes with only the documented temporary medium-severity Pillow CVE exception.

### P1 — Required for a high-confidence public release

- [ ] Keyboard-only walkthrough and visible focus checks.
- [ ] Screen-reader labels and semantic heading/form structure.
- [ ] Responsive review at 390, 430, 768 and desktop widths.
- [ ] Upload progress, cancellation, retry and recovery messaging reviewed.
- [ ] Long-running local inference, memory use and thermal behavior measured.
- [ ] Backup/export and user-controlled deletion behavior documented.
- [ ] Fresh install from a clean Windows account documented and repeated.
- [ ] Add a browser-level end-to-end test for the core learner loop; current web CI validates typecheck and production build but not browser interactions.

## Explicit security exception

- Pillow 13.0.0 is affected by [CVE-2026-137940](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9), a moderate local availability issue in ImageMath integer division/modulo. The advisory currently lists no patched version. A repository-wide search found no ImageMath/lambda_eval usage in AI Student. The pip audit ignores only this CVE; remove the exception as soon as a fixed Pillow release is available.

## Known product limitations that must remain visible

1. BM25 and keyword retrieval can miss synonyms and related wording; optional local semantic reranking is not a substitute for source verification.
2. AI-generated questions, hints, feedback and worked solutions are schema/evidence checked but are not psychometrically validated or independently proven correct.
3. Activity counts and review events are not validated mastery, retention, ability or score predictions. No mastery percentage should be inferred.
4. OCR and transcription can be incomplete or incorrect; original media and documents remain authoritative.
5. Current JSON-backed session stores are local single-user persistence, not a transactional multi-user database. Concurrent-write behavior needs explicit testing before multi-user deployment.

## Security automation

- Temporary accepted exception: Pillow 13.0.0 still has CVE-2026-137940; upstream lists it as fixed in the not-yet-released 13.1.0 line. The OCR flow processes FFmpeg-generated JPEG keyframes, not user-supplied TIFF files; the audit excludes only this documented CVE until the patched Pillow release is published. Track: https://github.com/advisories/GHSA-rr9w-vmjp-9cg9

- CodeQL analysis for JavaScript/TypeScript and Python, on pull requests, main pushes and weekly schedule.
- npm audit for the locked frontend dependency graph.
- pip-audit for base, development, optional ML and OCR Python requirements.
- GitHub Dependency Review is not yet available because the repository Dependency Graph is disabled; the npm/pip audits provide the current vulnerability gate until that setting is enabled.

## Current implementation milestones

- PR #20: https://github.com/MOKOOLI/ai-student/pull/20
- PR #21: https://github.com/MOKOOLI/ai-student/pull/21
- PR #22: https://github.com/MOKOOLI/ai-student/pull/22
- PR #23: https://github.com/MOKOOLI/ai-student/pull/23 (this scorecard)
- PR #25: https://github.com/MOKOOLI/ai-student/pull/25 (Node 24 CI migration)
- PR #27: https://github.com/MOKOOLI/ai-student/pull/27 (CI permissions and Dependabot)
- PR #38: https://github.com/MOKOOLI/ai-student/pull/38 (npm lockfile and deterministic install)
- PR #43: https://github.com/MOKOOLI/ai-student/pull/43 (PostCSS/Pillow security remediation; pending merge)

## Release policy

- Continue free-first and local-first. Do not add a paid service, paid model or subscription without explicit owner approval.
- Batch deployment after the Vercel quota window clears; do not create repeated deployment attempts.
- Never mark Production as current based only on a successful GitHub merge or CI run.
- Do not claim 99% readiness until every P0 gate has evidence. The remaining local-device and production gates cannot be completed from GitHub alone.
