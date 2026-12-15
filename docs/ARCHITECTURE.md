# AI Student — Architecture

## 1. High-level design

```text
Web UI (planned)
    |
Local API (FastAPI)
    |
Ingestion and orchestration
    |-- Media validation
    |-- FFmpeg audio extraction
    |-- Speech recognition (optional local model)
    |-- Key-frame sampling
    |-- OCR / visual analysis (later)
    |
Personal knowledge store (local-first)
    |-- Source files and metadata
    |-- Timestamped transcript
    |-- Notes and extracted concepts
    |-- Embeddings / retrieval index (later)
    |
Learning modules
    |-- Tutor
    |-- Examiner
    |-- Memory Coach
    |-- Research Assistant
    |-- Study Planner
    |-- Remaining modules
```

## 2. Initial technology choices

| Layer | Initial choice | Notes |
|---|---|---|
| Web UI | Next.js + TypeScript | Planned; not yet scaffolded |
| API | FastAPI + Python | First implementation |
| Media | FFmpeg | Local executable; user installs it |
| Speech | faster-whisper | Optional local inference |
| Image processing | OpenCV | Later milestone |
| OCR | Tesseract via pytesseract | Optional local OCR for sampled slides; English and Persian language data supported |
| Local model runtime | Ollama | Optional; model download/storage requirements apply |
| Metadata | SQLite | Local development default |
| Semantic retrieval | FAISS | Later milestone |

Dependencies will be added only when their milestone needs them. Large model weights are not bundled in the repository.

## 3. Processing pipeline

1. Validate extension, MIME type and file size.
2. Generate an unpredictable job identifier.
3. Store the source in a local, non-public data directory.
4. Extract audio with FFmpeg.
5. Optionally transcribe using a local speech model.
6. Sample frames at a configurable interval.
7. Run OCR locally over sampled frames when enabled.
8. Build a unified timeline from transcript segments and slide OCR events while keeping their provenance separate.
9. Build notes that preserve timestamps and source references.
9. Allow the learner to inspect, edit and export the result.

## 4. Timeline and provenance

Speech segments retain start/end timestamps and are labelled `speech` / `transcript`. Slide text retains the sampled-frame timestamp and is labelled `slide_ocr` / `ocr`. The timeline sorts these events chronologically but does not claim that nearby slide text was spoken or semantically matched to the speech. The API exposes the combined view at `GET /api/v1/videos/{job_id}/timeline`.

## 5. Local/cloud boundary

Local processing is the default. Cloud adapters must be disabled by default and must require:
- explicit user opt-in;
- a clear explanation of what data leaves the device;
- provider, retention and cost disclosure;
- an owner-approved configuration.

No paid provider is configured in the initial repository.

## 6. Security controls

- Upload size and extension allowlists.
- Randomized server-side filenames.
- No execution of uploaded files.
- Temporary storage outside the public web root.
- No secrets in source control.
- Clear deletion and retention controls before production use.
- Authentication and authorization required before multi-user cloud deployment.
