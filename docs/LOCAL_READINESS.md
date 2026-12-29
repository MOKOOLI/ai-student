# Local readiness check

Run from the repository root in PowerShell 7:

~~~powershell
pwsh -NoProfile -File .\scripts\doctor.ps1
~~~

If only Windows PowerShell 5.1 is available, use:

~~~powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\doctor.ps1
~~~

To use the project virtual environment explicitly:

~~~powershell
pwsh -NoProfile -File .\scripts\doctor.ps1 -Python .\.venv\Scripts\python.exe
~~~

For machine-readable output:

~~~powershell
pwsh -NoProfile -File .\scripts\doctor.ps1 -Json
~~~

Use `-Strict` to return a non-zero exit code when a required prerequisite is missing.

The script is read-only. It checks Python and required imports, Node/npm, FFmpeg, optional Tesseract/Ollama, installed local Ollama models, and the local engine health endpoint. It does not upload files or call a cloud model.

A passing result means prerequisites are present, not that video/document ingestion, Whisper quality, GPU acceleration, model correctness, accessibility, or production deployment has been validated. Complete the documented end-to-end smoke test before release.


## Local data backup

With the local engine running, download a backup from `http://127.0.0.1:8000/api/v1/data/backup` or call the endpoint from the local frontend. The ZIP contains a SHA-256 manifest and data files. The export is capped at 5,000 files / 2 GiB and skips symlinks, hidden/temp/lock files and cache directories. To restore, open `/workbench`, select the ZIP under **بازیابی نسخه پشتیبان محلی**, and choose **بررسی و بازیابی بدون بازنویسی**. The engine verifies the manifest, paths, sizes and checksums before merging. It never overwrites existing files; if any destination conflicts, resolve those conflicts and retry the whole archive. Keep the downloaded archive encrypted or in another secure location because it may contain private course materials. A handled write failure triggers best-effort rollback, but the import is not a crash-proof filesystem transaction.

## Optional offline text-to-speech

For the workbench WAV feature, install `services/ai-engine/requirements-audio.txt` in the AI-engine virtual environment and confirm that Windows has a speech voice installed. The local API exposes `/api/v1/workbench/audio-voices` to list voices without a remote request. This is optional: missing pyttsx3 or an unavailable Windows speech driver must not prevent the rest of AI Student from starting. Voice language quality depends on the installed OS voice; a Persian voice must be installed separately if Persian narration is required.


## Optional local image OCR

The document engine exposes `POST /api/v1/documents/ocr?language=eng` for single raster images decoded by Pillow. Install `services/ai-engine/requirements-ocr.txt` and the Tesseract executable separately; OCR is optional and does not affect startup. Uploads are capped at 15 MiB, images at 20 megapixels, and each Tesseract operation at 30 seconds. The selected language must have a matching local Tesseract language pack installed (for example, `eng` or `fas`). Extracted text is stored as uncertain OCR evidence with line provenance and confidence metadata; always verify it against the original image. This endpoint does not yet rasterize scanned PDF pages automatically.


## Scanned PDF OCR

The document library now has a bounded scanned-PDF workflow: `POST /api/v1/documents/pdf-ocr`. It validates the PDF container and encryption state, caps uploads at 30 MiB and PDFs at 1,000 pages, processes at most 20 selected pages per request, renders each page below the 20-megapixel ceiling, and applies local Tesseract with a 30-second per-image timeout. Extracted lines retain original PDF page numbers and are explicitly marked uncertain. Install `requirements-ocr.txt` (including pypdfium2) plus the Tesseract executable and requested language packs. CI mocks the renderer/OCR engine; actual Windows binary and language-pack operation must be verified on the owner device.
