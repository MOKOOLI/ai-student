# Local readiness check

Run from the repository root in PowerShell:

~~~powershell
pwsh -NoProfile -File .\scripts\doctor.ps1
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
