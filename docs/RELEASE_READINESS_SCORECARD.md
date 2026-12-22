# Release Readiness Scorecard — 99% Gate

**Snapshot date:** 2026-12-22  
**Repository:** MOKOOLI/ai-student  
**Main commit:** `08211bab8dec1c49ba6cec83f49d76177888d180`

## Executive decision

**Release decision: NOT YET 99% READY.** The frontend is live in Vercel; the remaining gap is local-device and end-to-end operational validation, not a missing frontend deployment.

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
| Main branch CI | Latest merged feature PRs passed Backend (126 tests), Web typecheck/build on Node 24 with `npm ci`, Playwright browser tests (3 passed), npm audit (0 vulnerabilities), pip-audit (no known vulnerabilities except one documented unpatched exception ignored), and CodeQL for JavaScript/TypeScript and Python. Windows readiness doctor output was validated after installing Python 3.11, Node 24 and backend test dependencies. | All relevant PR checks passed; main-branch reruns for the latest commit were in progress at this snapshot. Vercel is the only reported deployment check failure. |
| Production frontend | Vercel deployment `dpl_Cy3HoKNjA4gwebM9mueWnDpfjZ2W` is `READY` at verified alias [ai-student-liart.vercel.app](https://ai-student-liart.vercel.app), commit `680da105` | Confirmed live. Main is four commits ahead, but the diff contains only docs, Windows doctor, CI and E2E test files—no frontend runtime changes. The Vercel status for later non-frontend commits still reports the daily deployment rate limit. |
| Windows runtime | FFmpeg, CPU int8 Whisper, Tesseract, Ollama, real media/document imports and end-to-end learner workflows | Not verified on the target machine |
| Accessibility and real-device UX | Keyboard-only operation, screen-reader semantics, zoom, 390/430/768 px layout and long-session usability | Not yet independently audited |
| Security and recovery | Bounded local session stores, malformed-store rejection, loopback-only Ollama, read-only CI tokens, no persisted checkout credentials, and weekly Dependabot | Improved; full threat review, concurrent writes, deletion/backup behavior and dependency audit still pending |

## 99% readiness gates

A release may be described as 99% ready only when every P0 gate below has passing evidence.

### P0 — Must pass before release

- [ ] Latest `main` Backend CI passes.
- [ ] Latest `main` Web typecheck and production build pass.
- [x] Current frontend runtime is deployed and READY at `ai-student-liart.vercel.app` (commit `680da105`); subsequent main commits contain no frontend runtime changes.\n- [ ] Verify a real local AI Engine connection and complete learner workflows against the deployed frontend.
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
- [x] Add Playwright browser smoke coverage for the home workspace, upload gating and guided-practice flow (3 tests passed with mocked API responses).\n- [ ] Add browser E2E against a real local backend/Ollama runtime; current guided-practice browser test uses mocked API responses.

## Explicit security exception\n\n- Pillow 13.0.0 is affected by [CVE-2026-137940](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9), a moderate local availability issue in ImageMath integer division/modulo. The advisory currently lists no patched version. A repository-wide search found no ImageMath/lambda_eval usage in AI Student. The pip audit ignores only this CVE; remove the exception as soon as a fixed Pillow release is available.\n\n## Known product limitations that must remain visible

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

## Production deployment evidence\n\n- Vercel project: `ai-student`\n- Production alias: [https://ai-student-liart.vercel.app](https://ai-student-liart.vercel.app)\n- Deployment state: `READY`\n- Deployed application commit: `680da105e50a2017186f5148690356159b8cb8a7`\n- Later main commits add only scripts, documentation, workflow changes and browser tests; the frontend source is unchanged since this deployment.\n- The local FastAPI/Ollama engine is not hosted by this frontend deployment and must be started on the learner's machine for local AI features.\n\n## Local readiness tooling\n\n- A read-only Windows diagnostic is available at `scripts/doctor.ps1`; usage is documented in [Local Readiness](LOCAL_READINESS.md). It checks Python/imports, Node/npm, FFmpeg, optional Tesseract/Ollama, local model availability and engine health. The script passed Windows GitHub Actions validation, but has not been run on the owner's device.\n\n## Current implementation milestones

- PR #20: https://github.com/MOKOOLI/ai-student/pull/20
- PR #21: https://github.com/MOKOOLI/ai-student/pull/21
- PR #22: https://github.com/MOKOOLI/ai-student/pull/22
- PR #23: https://github.com/MOKOOLI/ai-student/pull/23 (this scorecard)
- PR #25: https://github.com/MOKOOLI/ai-student/pull/25 (Node 24 CI migration)
- PR #27: https://github.com/MOKOOLI/ai-student/pull/27 (CI permissions and Dependabot)
- PR #38: https://github.com/MOKOOLI/ai-student/pull/38 (npm lockfile and deterministic install)

## Release policy

- Continue free-first and local-first. Do not add a paid service, paid model or subscription without explicit owner approval.
- Batch deployment after the Vercel quota window clears; do not create repeated deployment attempts.
- Never mark Production as current based only on a successful GitHub merge or CI run.
- Do not claim 99% readiness until every P0 gate has evidence. The remaining local-device and real local-engine gates cannot be completed from GitHub alone.
