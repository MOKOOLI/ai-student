# AI Student

**Production frontend:** [ai-student-liart.vercel.app](https://ai-student-liart.vercel.app) — the last explicitly confirmed deployment was commit `680da105`; later main commits are not confirmed live because the Vercel free-tier deployment API was rate-limited. Local FastAPI/Ollama features still require the local engine.

**AI Student** is a local-first, multimodal learning companion for a global audience. It turns lectures, recordings, documents and research material into structured, searchable knowledge and active learning workflows.

## Product decisions

- **Brand:** ai-student
- **Market:** Global
- **Deployment:** Local-first, with optional cloud capabilities
- **Scope:** Complete product vision across 12 learning modules
- **Initial budget:** Zero. No paid API, hosting, model endpoint or subscription may be enabled without the owner's explicit approval.

## The 12 product modules

1. Video Student — lecture video, audio, slides, diagrams and formulas
2. Personal Tutor — conversational tutoring grounded in the learner's sources
3. Memory Coach — flashcards and spaced repetition
4. AI Examiner — quizzes, written questions and feedback
5. Knowledge Graph — concepts and relationships across learning sources
6. Research Assistant — paper and evidence analysis
7. Problem Solver — step-by-step problem explanations
8. Language Coach — language practice and specialist vocabulary
9. Presentation Maker — presentation outlines and slide content
10. Study Planner — study plans and exam preparation
11. Audio Learning — audio revision and learning summaries
12. Performance Analyst — progress, mastery and knowledge-gap analysis

## Current implementation

### AI engine

Python FastAPI service in `services/ai-engine`:
- Local video ingestion and FFmpeg audio extraction
- Local research PDF ingestion with page-numbered text extraction, SHA-256 integrity metadata, explicit scanned-page detection, heuristic paper-section detection and cross-document literal search (no cloud OCR)
- Local DOCX/PPTX ingestion with paragraph, table-row, slide and shape provenance; bounded extraction, SHA-256 integrity metadata and literal cross-document search
- Optional local Whisper transcription
- Key-frame extraction
- Optional Tesseract OCR
- Combined speech/slide timeline with source provenance
- Source-grounded extractive flashcards
- Local spaced-repetition review queue with persistent Again/Hard/Good/Easy scheduling
- Adaptive 7-day study plan based on due reviews and recorded quiz mistakes
- Multi-turn Personal Tutor API using keyword-ranked lecture evidence and an explicitly configured loopback-only Ollama model
- Source-grounded staged practice with bounded local session persistence, intermediate-step feedback, gated worked explanations, session recovery and explicit deletion
- Optional offline text-to-speech via pyttsx3 and installed operating-system voices; WAV output is generated in a temporary directory and streamed without retaining audio

### Web application

Next.js App Router frontend:
- Video upload and local preview
- Processing status and local transcription, key-frame and OCR actions
- Timestamped speech/slide timeline and literal lecture search
- Ask My Lecture evidence retrieval with source timestamps
- Optional local Ollama study-guide generation
- Source-grounded flashcards with persistent spaced repetition
- Local multiple-choice quizzes with evidence-backed answer checking
- Adaptive 7-day study plan using actual review and quiz history
- Multi-turn Personal Tutor chat with timestamped supporting excerpts and locally persisted session history
- Interactive lecture Knowledge Graph with clickable concept evidence and explicit non-causal relationship semantics
- Local Research Assistant foundation: upload/list/read PDF documents via `/api/v1/research/documents`, with page-level provenance and explicit extraction limitations
- Local DOCX/PPTX library API: upload/list/read/search Office documents via `/api/v1/documents`, retaining paragraph, table-row, slide and shape references
- Research evidence matrix: keyword-triggered sentence evidence grouped into study-design, population, intervention, comparator, outcomes, results and limitations fields, with section/page provenance and visible heuristic caveats
- Cross-paper evidence matrix: align independently extracted evidence snippets by study field across 2–10 PDFs, retaining each document and page reference without pooling effects or synthesizing conclusions
- Learner-wide local Knowledge Graph API (`GET /api/v1/knowledge-graph`) that merges exact-label concepts across lectures and preserves job-level evidence provenance
- Cross-source Research Knowledge Graph (`GET /api/v1/research-knowledge-graph`) combining lecture and PDF page-level terms with separate source provenance, exact-label matches, and source-unit-only co-mention edges
- `GET /api/v1/study-plan/calendar.ics?days=7&minutes_per_day=30&max_jobs=50` — export the learner-wide local study plan as an RFC 5545 calendar file. Events are all-day placeholders (no timezone or start time is inferred), include estimated effort and source IDs, and remain tentative/transparent.
- Learner-wide learning analytics API (`GET /api/v1/learning-analytics`) aggregating observed flashcard review ratings, due reviews and quiz/exam errors by extracted concept; reports activity signals without claiming mastery
- `/workbench` connects source-grounded practice, resumable sessions, editable PowerPoint export, optional offline WAV synthesis, live learning analytics and capacity-aware review planning

## Local data backup export

- `GET /api/v1/data/backup` — download a ZIP export of regular files stored below the configured local data directory.
- The archive contains a `manifest.json` with format version, UTC creation time, relative paths, byte sizes and SHA-256 checksums. User files are namespaced under `data/` to keep the manifest unambiguous.
- The export skips symbolic links, hidden files, lock/temp files and cache/temp directories. It is bounded to 5,000 files and 2 GiB of source data; exceeding either limit returns HTTP 413 before streaming begins.
- The archive is generated in a temporary directory outside the data store and is not retained by the engine. Store downloaded backups somewhere secure because they may contain recordings, transcripts and personal learning data.
- `POST /api/v1/data/restore` accepts an AI Student ZIP backup as multipart field `file`. It validates the versioned manifest, archive paths, file sizes and SHA-256 checksums before writing. Restore merges only non-conflicting files; it never overwrites existing files and rejects the entire import if any conflict exists. Handled write failures trigger best-effort rollback of files created by that restore. The archive is staged locally and temporary files are removed after the request.

## Library-wide AI Examiner API

- `POST /api/v1/library/exam` — generates an answer-key-hidden multiple-choice exam across at least two recent local lecture folders; each question must cite server-validated lecture evidence IDs. `max_lectures` is bounded to 2–100.
- `POST /api/v1/library/exam/attempts` — grades one submitted answer, prevents duplicate submissions, and only then returns the correct answer and supporting lecture excerpts.
- Sessions are stored locally in `library_exam_sessions.json`; requires the existing loopback-only Ollama configuration. No cloud AI is used. Questions are not psychometrically validated.

## Library-wide Personal Tutor API

- `POST /api/v1/library/tutor` — ask a question across up to 100 recent local lecture folders using keyword-matched transcript/OCR excerpts; returns answer, evidence IDs, lecture IDs and timestamps. Requires an explicitly configured loopback-only Ollama model. The tutor refuses to generate an answer when no matching excerpts are found; retrieval may miss synonyms and is not semantic search.

## Local Office document API

- `POST /api/v1/documents` — upload a DOCX or PPTX for local text extraction.
- `GET /api/v1/documents` — list indexed Office documents and metadata.
- `GET /api/v1/documents/{document_id}` — retrieve extracted blocks with paragraph/table or slide/shape provenance.
- `GET /api/v1/documents/search?q=term&max_results=20` — local BM25-ranked lexical search with matched terms, relevance scores and paragraph/table or slide/shape provenance.
- Default upload limit: 30 MB; expanded Office archive limit: 100 MB; extracted text limit: 2,000,000 characters. Configure with `AI_STUDENT_MAX_DOCUMENT_MB`.
- Embedded images, diagrams, speaker notes and media are not extracted; BM25 ranks lexical term overlap but does not provide semantic retrieval.

### Office archive and local-index safety

- Office ZIP containers are rejected when they exceed 5,000 entries, 100 MB expanded size, contain encrypted entries, or exceed the configured per-entry expansion-ratio guard (1,000:1).
- Extracted Office JSON is capped at 8 MB and written with unique same-directory temporary files plus atomic replacement. A failed oversized write leaves the previous file intact.
- Listing and lexical search inspect at most 500 indexed Office documents per request and cap aggregate indexed text at 20 million characters. Corrupt or oversized stored documents are skipped in list/search and reported as invalid when fetched directly.
- These are local resource-safety limits, not a multi-process database. The engine's documented single-process concurrency boundary still applies.


## Research PDF API

### Research Library interface

- `/research` — browser interface for local PDF upload, research-library browsing, literal cross-paper search with page references, section inspection, page-level text review and per-paper heuristic evidence matrices.
- The interface consumes the existing `/api/v1/research/*` endpoints; it does not add cloud processing or claim semantic paper interpretation.


- `POST /api/v1/research/documents` — upload a PDF for local text extraction.
- `GET /api/v1/research/documents` — list indexed PDFs and metadata.
- `GET /api/v1/research/documents/{document_id}` — retrieve page-numbered text and heuristically detected paper sections.
- `GET /api/v1/research/search?q=term&max_results=20` — local BM25-ranked retrieval across indexed PDF pages and DOCX/PPTX text blocks, with optional multilingual-E5 semantic reranking and reciprocal-rank fusion, with matched-term explanations, relevance scores, section and page/paragraph/table/slide/shape provenance. 
- `GET /api/v1/research/compare?document_ids=id1,id2` — align detected Abstract/Methods/Results/Discussion/Conclusion/Limitations sections across 2–10 indexed PDFs, preserving page references; no scientific synthesis or quality scoring.
- `GET /api/v1/research/evidence-matrix/{document_id}` — group keyword-triggered sentence excerpts into study-design, population, intervention, comparator, outcomes, results and limitations fields, preserving section provenance and matching exact PDF pages when text permits (otherwise a section-range fallback); no inferred missing fields or validated annotations.
- `GET /api/v1/research/evidence-compare?document_ids=id1,id2` — align extracted evidence snippets by field across 2–10 PDFs, preserving filename, section and page provenance; does not pool effects, rank studies or synthesize scientific conclusions.
- `GET /api/v1/research-knowledge-graph?max_jobs=20&max_documents=30&max_concepts=80` — merge exact-label terms across lecture segments, indexed PDF pages and local DOCX/PPTX blocks. Provenance includes lecture timestamps, PDF filename/page/section, DOCX paragraph/table row and PPTX slide/shape/table row. Office co-mention edges are scoped to one extracted block; heuristic term extraction only.
- Default limits: 50 MB per PDF, 300 pages, 30,000 extracted characters per page and 2,000,000 characters per document. Configure with `AI_STUDENT_MAX_RESEARCH_MB` and `AI_STUDENT_MAX_RESEARCH_PAGES`.
- Stored PDF JSON is capped at 8 MB and validated before retrieval; research listing/search inspect at most 200 PDF records and cap combined indexed text at 20 million characters. Corrupt or oversized records are skipped by list/search and rejected on direct retrieval.
- Common standalone headings (Abstract, Introduction, Methods, Results, Discussion, Conclusion, Limitations and References) are detected heuristically. This can miss nonstandard layouts and is not a validated document parser.
- Research-library retrieval uses local BM25 lexical ranking, not semantic embeddings; related concepts without shared words may not match. Scanned/image-only pages are flagged; OCR, DOI lookup, citation generation and semantic paper analysis are not yet included.
## Local data and concurrency boundary

The AI engine stores learner content and progress on the configured local data directory. JSON artifacts are written through a same-directory temporary file and atomic replacement so interrupted writes do not leave a partially serialized destination. Temporary filenames are unique, so simultaneous file replacements do not collide. This is a single-user, single-engine-process design: concurrent requests that read, modify and replace the same logical store are not a multi-user transaction system, and last-writer-wins updates may occur. Do not run multiple workers against the same data directory or expose the local engine as a shared multi-user service. Back up the data directory before manual changes; no cloud copy is created.

### Video artifact read safety

Saved transcripts, OCR results and keyframe manifests are treated as untrusted local files when read back. Their JSON must be a valid object and must remain within the 5 MiB artifact limit; transcript segments, OCR results and keyframe metadata also receive structural, numeric-range, count and path checks. Malformed, non-object, oversized or structurally unsafe files are rejected instead of being returned to the frontend or passed into downstream timeline/learning routes. This limit matches the bounded JSON persistence helper used by the video pipeline. Cross-lecture tutor and practice retrieval use the same validated readers and stop after at most 2,000 candidate evidence records per request, before ranking the final excerpts.

## Run locally

Requirements: Windows 11, Python 3.11+, Node.js 22+ (CI validated on Node.js 24), and FFmpeg available on PATH.

### 1. Start the AI engine

```powershell
cd services/ai-engine
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m pip install -r requirements-ml.txt
python -m pip install -r requirements-ocr.txt
# Optional: install only if offline text-to-speech is wanted
python -m pip install -r requirements-audio.txt
python -m pip install -r requirements-dev.txt
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Whisper downloads its model the first time it is used. Tesseract OCR also requires the Tesseract desktop engine and language packs to be installed separately. See `docs/OCR_SETUP.md`.

### 2. Start the web app

Open a second PowerShell window at the repository root:

```powershell
npm ci
npm run dev
```

Open http://localhost:3000.

The frontend uses `NEXT_PUBLIC_API_BASE_URL`, defaulting to `http://127.0.0.1:8000`. Keep both services on the same computer for the current local workflow.

## Zero-cost and privacy principles

- Local processing is the default.
- Cloud processing is opt-in and must be clearly disclosed.
- Never commit API keys, passwords, private recordings or personal learner data.
- Respect copyright, institutional rules and recording consent.
- AI-generated claims must be distinguishable from source material.
- Any future paid integration requires explicit owner approval.

See [Product specification](docs/PRODUCT_SPEC.md), [Architecture](docs/ARCHITECTURE.md), [Roadmap](docs/ROADMAP.md), [Privacy](docs/PRIVACY.md) and the [Release Readiness Scorecard](docs/RELEASE_READINESS_SCORECARD.md). For Windows setup diagnostics, see the [Local Readiness Check](docs/LOCAL_READINESS.md).

## Optional local semantic retrieval

The Research Library defaults to dependency-free BM25. To enable the opt-in hybrid mode, install `services/ai-engine/requirements-semantic.txt`, set `AI_STUDENT_SEMANTIC_SEARCH=true`, and request `/api/v1/research/search?mode=hybrid`. The first semantic request downloads the multilingual `intfloat/multilingual-e5-small` model; subsequent inference runs locally on CPU. If the optional package or model is unavailable, the endpoint falls back to BM25. Embeddings are cached in process memory for the current indexed corpus; no document text is sent to a hosted inference API.


### Optional offline audio synthesis

The workbench can synthesize a short WAV chunk using pyttsx3 and a voice already installed in Windows. Install the optional package with `pip install -r services/ai-engine/requirements-audio.txt` from the repository root (or `pip install -r requirements-audio.txt` inside `services/ai-engine`). No voice package is downloaded by AI Student and no cloud TTS fallback exists. Persian output requires an appropriate Persian speech voice installed in Windows. The feature is optional; the rest of the engine does not depend on pyttsx3.
