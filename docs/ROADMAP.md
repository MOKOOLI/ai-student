# AI Student — Implementation Roadmap

The product vision includes 12 modules. Delivery is incremental; a module is not considered complete until implemented and tested. Checkmarks describe implementation status, while local-device verification is tracked separately.

## Milestone 1 — Local foundation
- [x] Product baseline and architecture documented
- [x] Python FastAPI service scaffold
- [x] Health endpoint
- [x] Local video upload with extension and size validation
- [x] FFmpeg audio extraction
- [x] API test suite passing on GitHub Actions (Windows)
- [ ] First end-to-end local run confirmed on the owner's Windows laptop

## Milestone 2 — Video intelligence
- [x] Local job-status and transcript retrieval endpoints
- [x] Local speech-to-text endpoint with timestamps (real model run pending)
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
- [x] Multi-turn Personal Tutor with keyword-retrieved source-grounded dialogue and optional local Ollama (local end-to-end run pending)
- [x] Library-wide Personal Tutor across recent lectures with per-excerpt lecture IDs and timestamps (local Ollama required; keyword retrieval only)
- [x] Cross-lecture AI Examiner with hidden answer keys, server-validated multi-lecture citations, and post-submission grading (local Ollama required)
- [x] Transparent adaptive 7-day study planner using due reviews and recorded quiz mistakes (local end-to-end run pending)
- [x] Export learner-wide study tasks to a source-traceable ICS calendar (all-day placeholders; exact times remain user-controlled)
- [ ] AI Examiner with semantically generated quizzes, explanations and adaptive feedback
- [x] Deterministic, source-grounded multiple-choice quiz engine with local answer checking
- [x] Source-grounded extractive flashcards with evidence and timestamps
- [x] Per-lecture spaced-repetition scheduling with Again / Hard / Good / Easy ratings
- [ ] Memory Coach with validated learner-level mastery tracking
- [x] Learner-wide review and quiz activity analytics API with per-concept provenance (activity signals only; mastery is not claimed)

## Milestone 5 — Research and documents
- [x] PDF ingestion with page-level provenance, integrity metadata, section detection and scanned-page reporting (OCR not included)
- [x] DOCX/PPTX ingestion with paragraph, table-row, slide and shape provenance
- [x] Research Library upload, browse, read and search interfaces
- [x] BM25-ranked local retrieval across PDF pages and Office blocks, with matched terms, relevance scores and source provenance
- [x] Optional local multilingual-E5 semantic reranking fused with BM25; CPU-capable, opt-in, and falls back to BM25 if unavailable
- [x] Per-paper evidence matrix with transparent keyword extraction and page/section provenance
- [x] Cross-paper evidence alignment across 2–10 PDFs, retaining source references and avoiding pooled conclusions
- [ ] Research Assistant with scientifically validated extraction
- [ ] DOI/metadata enrichment and citation tracking for external research sources
- [x] Per-lecture Knowledge Graph with timestamped concept evidence and co-mention links
- [x] Learner-wide Knowledge Graph across lectures
- [x] Cross-source Research Knowledge Graph across lectures, PDFs and Office documents, preserving source-specific provenance

## Milestone 6 — Remaining learning modules
- [ ] Problem Solver
- [ ] Language Coach
- [ ] Presentation Maker
- [ ] Audio Learning
- [ ] Performance Analyst
- [ ] Advanced study planning across multiple courses and source types

## Milestone 7 — Live and global collaboration
- [ ] Consent-based live capture
- [ ] Multilingual interface and localization
- [ ] Accessibility review
- [ ] Optional cloud sync and collaboration (only after explicit approval)
- [ ] Deployment and operational security review

## Current verification blockers
- The repository contains implementation code for the first video-learning workflow, but this is not proof that it has run successfully on the owner's Windows laptop.
- Whisper, Tesseract OCR and Ollama require local dependencies/models; each must be verified separately.
- Personal Tutor retrieval is keyword-based rather than semantic; local Ollama must be configured and tested on-device.
- Knowledge Graph links are based on extracted co-mentions and exact-label matches. They do not infer synonyms, translations, scientific equivalence, causal relationships or hierarchies.
- Research evidence extraction is heuristic, not scientifically validated. Scanned/image-only PDF pages remain unavailable without OCR.
- The owner's machine has 16 GB RAM and an NVIDIA Quadro P620. The current Whisper endpoint explicitly uses CPU int8; do not assume GPU acceleration.
- Do not install large models or additional runtimes until checking what is already installed and available disk space.

## Release rule
Do not mark an item complete based only on a plan or generated UI. Require implementation and automated tests; keep real-device verification separate and explicit.
