# AI Student — Architecture

## 1. System overview

AI Student is a local-first learning workspace with a Next.js frontend and a Python FastAPI engine. The browser UI calls the local API; media, learner documents, extracted evidence and learning state are processed and stored locally by default.

```text
Next.js web workspace
        |
        | HTTP (local API base URL)
        v
FastAPI AI engine
  |-- Video ingestion and job orchestration
  |-- FFmpeg audio extraction and frame sampling
  |-- Optional faster-whisper transcription
  |-- Optional Tesseract slide OCR
  |-- PDF / DOCX / PPTX extraction
  |-- BM25 retrieval (default)
  |-- Optional multilingual-E5 reranking
  |-- Flashcards, quizzes, review scheduling and study planning
  |-- Tutor (optional loopback-only Ollama)
        |
        v
Local data directory and SQLite-backed state
  |-- Source files and metadata
  |-- Timestamped transcript and OCR events
  |-- Page / paragraph / table / slide / shape evidence
  |-- Review history, quiz attempts and tutor sessions
```

## 2. Technology choices

| Layer | Technology | Operating mode |
|---|---|---|
| Web UI | Next.js App Router, React, TypeScript | Local-first frontend |
| API | FastAPI + Python | Local service |
| Media | FFmpeg | Local executable |
| Speech | faster-whisper | Optional local inference; current endpoint uses CPU int8 |
| OCR | Tesseract / pytesseract | Optional local OCR; English and Persian language data |
| PDF | Local text extraction | Page provenance; scanned pages are flagged, not silently OCR'd |
| Office | DOCX/PPTX text extraction | Paragraph, table-row, slide and shape provenance |
| Lexical retrieval | BM25 | Default, offline retrieval |
| Semantic retrieval | multilingual-E5-small | Optional local CPU reranking; BM25 fallback |
| Tutor model | Ollama | Optional loopback-only endpoint |
| Metadata and learning state | SQLite / local data storage | Local development default |

Large model weights are not bundled. Optional model installation and first-run downloads require explicit local user action. No paid API or hosted model is required by the default workflow.

## 3. Processing pipeline

1. Validate file type, MIME type and size.
2. Generate an unpredictable job or document identifier.
3. Store the source outside the public web root.
4. For video, extract audio and optionally transcribe it locally.
5. Sample frames and optionally run local OCR.
6. Build a chronological timeline while keeping speech and slide OCR as distinct evidence types.
7. Extract PDF/Office text while retaining page, paragraph, table-row, slide and shape references.
8. Index local text for BM25 retrieval; semantic reranking is opt-in.
9. Generate learning aids from extracted evidence and retain source references.
10. Let the learner inspect, correct, export and delete the resulting material.

## 4. Evidence and provenance

Speech segments retain start/end timestamps and are labelled as transcript evidence. Slide text retains sampled-frame timestamps and is labelled as OCR evidence. The combined timeline sorts events chronologically but does not claim nearby slide text was spoken or semantically matched to speech.

Research retrieval returns source-unit references: PDF filename/page/section, DOCX paragraph/table row, or PPTX slide/shape/table row. BM25 scores are relative ranking signals, not probabilities or evidence-quality judgments. Semantic reranking is optional and does not establish scientific equivalence. Evidence matrices use transparent keyword heuristics; they are not validated scientific extraction.

Knowledge Graph edges represent co-mentions within an extracted source unit. Exact-label cross-source matches do not establish synonymy, causality, hierarchy or scientific equivalence.

## 5. Local/cloud boundary

Local processing is the default. Any future cloud adapter must remain disabled by default and require:
- explicit user opt-in;
- a clear explanation of what data leaves the device;
- provider, retention and cost disclosure;
- owner-approved configuration.

No paid provider is enabled in the default repository configuration. Personal Tutor accepts only a loopback Ollama endpoint; it does not send learner material to a hosted model.

## 6. Security and privacy controls

- Upload size and extension allowlists.
- Randomized server-side filenames.
- Uploaded files are never executed.
- Temporary/source storage remains outside the public web root.
- No secrets in source control.
- Deletion and retention controls are required before production multi-user use.
- Authentication and authorization are required before multi-user cloud deployment.
- Recording consent and copyright/institutional requirements must be respected.

## 7. Local model and hardware considerations

The owner's Windows laptop has 16 GB RAM and an NVIDIA Quadro P620. The current Whisper endpoint explicitly uses CPU int8; GPU acceleration must not be assumed. Start with CPU-compatible, small workloads and check available disk space before downloading models.

For optional Ollama use:
1. Install Ollama for Windows and start the local application.
2. Download only a model that fits available RAM and disk.
3. Configure `AI_STUDENT_LLM_PROVIDER=ollama`, `OLLAMA_BASE_URL=http://127.0.0.1:11434` and the exact installed `OLLAMA_MODEL` tag.
4. Restart the API and check `GET /api/v1/llm/status`.
5. Test generation with a non-sensitive sample lecture and verify all generated claims against the original source.

Health/status checks do not contact the model. Model installation, downloads and actual local inference must be verified on the owner's device before describing them as operational.
