# AI Student — Implementation Roadmap

The product vision includes all 12 modules. Delivery is incremental; a module is not considered complete until implemented and tested. Checkmarks below distinguish implemented code from verified local operation.

## Milestone 1 — Local foundation
- [x] Product baseline and architecture documented
- [x] Python FastAPI service scaffold
- [x] Health endpoint
- [x] Local video upload with extension and size validation
- [x] FFmpeg audio extraction
- [x] API test suite authored and passing on GitHub Actions (Windows)
- [ ] First end-to-end local run confirmed on the owner's Windows laptop

## Milestone 2 — Video intelligence
- [x] Local job-status endpoint
- [x] Local transcript retrieval endpoint
- [x] Local speech-to-text endpoint with timestamps (faster-whisper; real model run pending)
- [x] Local FFmpeg key-frame extraction endpoint (real video run pending)
- [x] Optional local Tesseract OCR endpoint for English/Persian (real OCR run pending)
- [x] Unified transcript + visual timeline endpoint and UI (real local workflow pending)

## Milestone 3 — Learning workspace
- [x] Timestamped Markdown export combining speech and slide OCR
- [x] Per-lecture literal text search with timestamps
- [x] Ask My Lecture evidence retrieval with ranked excerpts and source labels
- [x] Local Ollama study-guide generation endpoint (configuration and real model run pending)
- [ ] Structured, pedagogically edited lecture notes with topic hierarchy and concept explanations
- [ ] Search across multiple learner sources and sessions

## Milestone 4 — Active learning
- [x] First Personal Tutor with multi-turn, keyword-retrieved source-grounded dialogue and local Ollama (API tests pass; local end-to-end run pending)
- [x] First transparent adaptive 7-day study planner using due reviews and actual quiz mistakes (API tests pass; local end-to-end run pending)
- [ ] AI Examiner with semantically generated quizzes, explanations and adaptive feedback
- [x] First deterministic, source-grounded multiple-choice quiz engine with local answer checking (API tests pass; local end-to-end run pending)
- [x] Source-grounded extractive flashcards with evidence and timestamps (API tests pass; local end-to-end run pending)
- [x] Local spaced-repetition scheduling with persistent per-lecture review state (API tests pass; local end-to-end run pending)
- [ ] Memory Coach with learner-level review analytics and mastery tracking
- [x] First learner-wide review and quiz activity analytics API with per-concept provenance (mastery tracking intentionally not claimed)

## Milestone 5 — Research and documents
- [x] PDF ingestion with page-level text provenance, integrity metadata, section detection and scanned-page reporting (OCR not included)
- [x] Local DOCX/PPTX ingestion with paragraph, table-row, slide and shape provenance plus bounded BM25-ranked lexical search (CI API tests pass; on-device verification pending)
- [x] Research PDF foundation: local upload, listing, page reader, BM25-ranked cross-source search across PDF/DOCX/PPTX and section alignment
- [x] Per-paper evidence matrix with transparent keyword extraction and exact-page matching where possible
- [x] Cross-paper evidence alignment across 2–10 PDFs, retaining document/section/page provenance and explicitly avoiding pooled conclusions (new API/UI tests submitted to CI)
- [ ] Research Assistant with scientifically validated extraction
- [x] Optional local multilingual-E5 semantic reranking for PDF/Office research search, fused with BM25; CPU inference, opt-in configuration, dependency/model failure fallback and deterministic API coverage
- [x] Unified local BM25 retrieval across PDF pages and Office blocks with ranked scores, matched terms and page/paragraph/table/slide/shape provenance (96 API tests pass; web typecheck/build pass; on-device verification pending)\n- [x] First offline BM25-ranked lexical retrieval for Office documents with matched-term explanations and source provenance (CI verification pending)
- [ ] DOI/metadata enrichment and citation tracking for external research sources
- [x] First per-lecture extractive Knowledge Graph with timestamped concept evidence and co-mention links
- [x] Learner-wide local Knowledge Graph merging normalized concepts across lectures with per-document evidence provenance (API tests authored; UI integration and on-device verification pending)
- [x] Cross-source Research Knowledge Graph merges exact-label lecture, PDF and Office terms with timestamp, page/section, paragraph/table-row and slide/shape provenance (CI API tests and web build pass; on-device verification pending)

## Milestone 6 — Complete learning suite
- [ ] Problem Solver
- [ ] Language Coach
- [ ] Presentation Maker
- [ ] Study Planner
- [ ] Audio Learning
- [ ] Performance Analyst

## Milestone 7 — Live and global collaboration
- [ ] Consent-based live capture
- [ ] Multilingual interface and localization
- [ ] Accessibility review
- [ ] Optional cloud sync and collaboration (only after explicit approval)
- [ ] Deployment and operational security review

## Current verification blockers
- The repository contains implementation code for the first video-learning workflow, but this is not proof that it has run successfully on the owner's Windows laptop.
- Personal Tutor retrieval is keyword-based rather than semantic; local Ollama must be configured and tested on-device.
- Knowledge Graph now aggregates exact-label concepts across local lectures and preserves per-lecture evidence. It aggregates only within-lecture co-mention edges; it does not infer synonyms, translations, semantic, causal, or hierarchical relationships.
- The learner-wide graph and cross-source Research Knowledge Graph have library-level views. Exact-label matches are heuristic and do not establish scientific equivalence; paper navigation opens the source document, while lecture timestamps remain provenance references.
- Whisper, Tesseract OCR and Ollama require local dependencies/models; each must be verified separately.
- The owner's machine has 16 GB RAM and an NVIDIA Quadro P620. The current Whisper endpoint explicitly uses CPU int8; do not assume GPU acceleration.
- Do not install large models or additional runtimes until checking what is already installed and available disk space.

## Release rule

Do not mark an item complete based only on a plan or generated UI. Require code, tests or a documented manual verification. Keep implementation status separate from real-device verification.
