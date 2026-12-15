# Local OCR setup (Windows)

AI Student uses Tesseract locally for slide OCR. No image is sent to a cloud OCR service.

## 1. Install the Python packages

From `services/ai-engine`, activate the project virtual environment and run:

```powershell
pip install -r requirements-ocr.txt
```

## 2. Install the Tesseract OCR engine

Install a Windows build of Tesseract OCR from its official project distribution or a trusted Windows package source. During installation, include the English (`eng`) and Persian (`fas`) language data. The Python package alone is not the OCR engine.

If `tesseract.exe` is not on PATH, set the executable path in your local environment before starting the API, or add its installation directory to Windows PATH. Restart PowerShell after changing PATH.

## 3. Verify the installation

```powershell
tesseract --version
tesseract --list-langs
```

The language list should include `eng` and `fas` for bilingual OCR.

## 4. Run the workflow

First upload a video and extract key frames. Then call:

```http
POST /api/v1/videos/{job_id}/ocr?language=eng+fas
```

Supported language values are `eng`, `fas`, and `eng+fas`. OCR output is saved locally as `data/jobs/{job_id}/ocr.json`.

The current endpoint uses the default 30-second frame interval. It does not yet perform layout reconstruction, table extraction, or transcript-to-slide alignment. These are planned follow-up improvements.

## Privacy

Video frames and OCR results remain in the configured local data directory. Cloud processing is disabled by default.
