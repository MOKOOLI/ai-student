# Release Readiness Scorecard — 99% Gate

**Snapshot date:** 2026-12-22  
**Repository:** MOKOOLI/ai-student  
**Main commit at this snapshot:** `3f0d8e1763c2f948b164380ba51533efb3bf4ce2`

## Executive decision

**Release decision: NOT YET 99% READY.** The frontend is deployed and automated checks are green; the remaining P0 gap is validation against the actual local runtime and real learning workflows.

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
| Main branch CI | Backend: 126 tests passed on Windows after prerequisite setup (PR #50). Frontend: `npm ci`, typecheck and production build passed; 5 Playwright Chromium browser tests passed: workspace rendering, upload gating, guided practice with mocked API responses, keyboard navigation and responsive overflow checks at 390/430/768px. CodeQL (Python and JavaScript/TypeScript), npm audit and pip-audit passed, with one documented unpatched medium Pillow exception. | All relevant backend, frontend, browser and security checks passed. Latest main `3f0d8e1763c2f948b164380ba51533efb3bf4ce2` adds only Windows diagnostics, CI, E2E tests and documentation after the verified frontend build; no frontend runtime code changed. |
| Production frontend | Vercel deployment `dpl_Cy3HoKNjA4gwebM9mueWnDpfjZ2W` is `READY` at verified alias [ai-student-liart.vercel.app](https://ai-student-liart.vercel.app), commit `680da105` | Confirmed live. Main is four commits ahead, but the diff contains only docs, Windows doctor, CI and E2E test files—no frontend runtime changes. The Vercel status for later non-frontend commits still reports the daily deployment rate limit. |
| Windows runtime | Read-only `scripts/doctor.ps1` and `docs/LOCAL_READINESS.md` added; Windows Runner validated JSON output and passed 126 API tests after prerequisite setup | CI validated; actual owner machine, real media/document ingestion, CPU Whisper, Tesseract and Ollama still require a local smoke test |
| Accessibility and real-device UX | Keyboard-only operation, screen-reader semantics, zoom, 390/430/768 px layout and long-session usability | Not yet independently audited |
| Security and recovery | Bounded local session stores, malformed-store rejection, loopback-only Ollama, read-only CI tokens, CodeQL, npm audit, pip-audit and weekly Dependabot | Improved; one documented medium Pillow exception remains until upstream 13.1.0; full threat review, concurrent writes and deletion/backup behavior still pending |

## 99% readiness gates

A release may be described as 99% ready only when every P0 gate below has passing evidence.

### P0 — Must pass before release

- [x] Latest backend code passed 126 API tests on Windows after prerequisite setup; later main changes do not alter the backend runtime.
- [x] Latest frontend source passed `npm ci`, TypeScript and production build; no frontend runtime code changed after the deployed build.
- [x] Current frontend runtime is deployed and READY at `ai-student-liart.vercel.app` (commit `680da105`); subsequent main commits contain no frontend runtime changes.
- [ ] Verify a real local AI Engine connection and complete learner workflows against the deployed frontend.
- [ ] Windows end-to-end smoke test passes for video, PDF, DOCX and PPTX ingestion.
- [ ] FFmpeg extraction works on representative codecs and malformed inputs fail safely.
- [ ] faster-whisper CPU int8 completes on a long recording within documented resource limits.
- [ ] Tesseract OCR works with installed language packs; OCR uncertainty is visible.
- [ ] Ollama loopback-only mode works with the actual installed model; external URLs are rejected.
- [ ] Guided practice, cross-lecture exams, grading, analytics and review planning complete one end-to-end learner loop.
- [x] Answer keys remain hidden until exam submission; guided-practice solutions are gated until a learner attempt (covered by API tests).
- [x] Source timestamps, lecture IDs and page provenance are preserved in tested lecture, PDF, DOCX/PPTX and cross-source retrieval outputs.
- [x] Malformed/oversized exam session stores are rejected and duplicate exam submissions return a conflict (API tests).
- [ ] Interrupted writes and concurrent session-store updates are tested.
- [ ] No secrets, private learner files or personal recordings are present in repository history.
- [x] Dependency and static security checks have no unresolved high-severity findings; the documented medium Pillow CVE is the only accepted exception.

### P1 — Required for a high-confidence public release

- [x] Keyboard smoke test confirms the brand and Workspace links are reachable by Tab; full keyboard-only walkthrough and visible-focus review remain pending.
- [ ] Screen-reader labels and semantic heading/form structure.
- [x] Automated horizontal-overflow checks pass at 390, 430 and 768px; desktop visual review and zoom testing remain pending.
- [ ] Upload progress, cancellation, retry and recovery messaging reviewed.
- [ ] Long-running local inference, memory use and thermal behavior measured.
- [ ] Backup/export and user-controlled deletion behavior documented.
- [ ] Fresh install from a clean Windows account documented and repeated.
- [x] Add Playwright browser smoke coverage for the home workspace, upload gating and guided-practice flow (3 tests passed with mocked API responses).
- [ ] Add browser E2E against a real local backend/Ollama runtime; current guided-practice browser test uses mocked API responses.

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

## Production deployment evidence

- Vercel project: `ai-student`
- Production alias: [https://ai-student-liart.vercel.app](https://ai-student-liart.vercel.app)
- Deployment state: `READY`
- Deployed application commit: `680da105e50a2017186f5148690356159b8cb8a7`
- Later main commits add only scripts, documentation, workflow changes and browser tests; the frontend source is unchanged since this deployment.
- The local FastAPI/Ollama engine is not hosted by this frontend deployment and must be started on the learner's machine for local AI features.

## Local readiness tooling

- A read-only Windows diagnostic is available at `scripts/doctor.ps1`; usage is documented in [Local Readiness](LOCAL_READINESS.md). It checks Python/imports, Node/npm, FFmpeg, optional Tesseract/Ollama, local model availability and engine health. The script passed Windows GitHub Actions validation, but has not been run on the owner's device.

## Current implementation milestones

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
