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

## 7. Optional local language model (Ollama)

The API can generate a study guide with a locally running Ollama instance. This is opt-in and disabled by default.

1. Install Ollama for Windows from its official website and start the local application.
2. In a terminal, download a model that fits the available memory. Model weights are not included in this repository; downloads may be several gigabytes.
3. Copy the optional settings from `services/ai-engine/.env.example` into the backend environment (or the shell that starts Uvicorn):
   - `AI_STUDENT_LLM_PROVIDER=ollama`
   - `OLLAMA_BASE_URL=http://127.0.0.1:11434`
   - `OLLAMA_MODEL=<exact-installed-model-tag>`
4. Restart the backend and call `GET /api/v1/llm/status` to verify the configuration.
5. Generate a guide from a processed lecture using `POST /api/v1/videos/{job_id}/study-guide` or the Study Guide control in the web app.

The backend accepts only an HTTP loopback Ollama URL, does not contact the model during health/status checks, and sends only the extracted transcript/OCR text to the local Ollama process when the user explicitly requests a guide. No cloud provider or API key is used. AI-generated claims and citations can be wrong; verify them against the original material.

The user's current Windows laptop has 16 GB RAM and a 2 GB GPU. Start with a small quantized model and CPU/offloaded inference; do not assume the GPU can hold a modern model. Measure generation speed and memory use before selecting a larger model. Ollama installation, model download, and actual local inference must be performed and tested on the user's computer.
