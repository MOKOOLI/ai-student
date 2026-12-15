from __future__ import annotations

import json
import os
import shutil
import subprocess
import uuid
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware

APP_ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = Path(os.getenv("AI_STUDENT_DATA_DIR", str(APP_ROOT / "data"))).resolve()
UPLOAD_DIR = DATA_ROOT / "uploads"
JOB_DIR = DATA_ROOT / "jobs"
MAX_UPLOAD_BYTES = int(os.getenv("AI_STUDENT_MAX_UPLOAD_MB", "1024")) * 1024 * 1024
ALLOWED_EXTENSIONS = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v"}

app = FastAPI(
    title="AI Student Local Engine",
    description="Local-first API for multimodal learning workflows.",
    version="0.1.0",
)

# Local development only. Production origins must be explicitly configured.
allowed_origins = [
    origin.strip()
    for origin in os.getenv("AI_STUDENT_ALLOWED_ORIGINS", "http://localhost:3000").split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


def ensure_workspace() -> None:
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    JOB_DIR.mkdir(parents=True, exist_ok=True)


def ffmpeg_path() -> str | None:
    return shutil.which("ffmpeg")


@app.get("/")
def root() -> dict[str, str]:
    return {
        "name": "AI Student Local Engine",
        "status": "ready",
        "mode": "local-first",
        "version": "0.1.0",
    }


@app.get("/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "ffmpeg_available": ffmpeg_path() is not None,
        "local_data_directory": str(DATA_ROOT),
        "cloud_processing": "disabled",
    }


@app.post("/api/v1/videos")
async def ingest_video(file: UploadFile = File(...)) -> dict[str, Any]:
    """Store a video locally and extract its audio with FFmpeg.

    This endpoint does not call external APIs or upload content to the cloud.
    """
    ensure_workspace()

    original_name = Path(file.filename or "upload").name
    extension = Path(original_name).suffix.lower()
    if extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=415,
            detail=f"Unsupported video extension. Allowed: {', '.join(sorted(ALLOWED_EXTENSIONS))}",
        )

    job_id = uuid.uuid4().hex
    job_dir = JOB_DIR / job_id
    job_dir.mkdir(parents=True, exist_ok=False)
    source_path = job_dir / f"source{extension}"
    audio_path = job_dir / "audio.wav"

    total = 0
    try:
        with source_path.open("wb") as destination:
            while chunk := await file.read(1024 * 1024):
                total += len(chunk)
                if total > MAX_UPLOAD_BYTES:
                    raise HTTPException(
                        status_code=413,
                        detail=f"File exceeds the {MAX_UPLOAD_BYTES // (1024 * 1024)} MB upload limit.",
                    )
                destination.write(chunk)
    except Exception:
        shutil.rmtree(job_dir, ignore_errors=True)
        raise
    finally:
        await file.close()

    if total == 0:
        shutil.rmtree(job_dir, ignore_errors=True)
        raise HTTPException(status_code=400, detail="The uploaded file is empty.")

    executable = ffmpeg_path()
    if executable is None:
        # Keep the source so the user can install FFmpeg and retry in a later version.
        return {
            "job_id": job_id,
            "status": "uploaded_ffmpeg_missing",
            "message": "Video saved locally. Install FFmpeg and retry audio extraction.",
            "file_size_bytes": total,
            "local_source": str(source_path),
            "cloud_processing": False,
        }

    command = [
        executable,
        "-nostdin",
        "-y",
        "-i",
        str(source_path),
        "-vn",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-c:a",
        "pcm_s16le",
        str(audio_path),
    ]
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=60 * 30,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise HTTPException(
            status_code=504,
            detail={
                "message": "Audio extraction exceeded the 30-minute processing limit.",
                "job_id": job_id,
            },
        ) from exc
    except OSError as exc:
        raise HTTPException(
            status_code=503,
            detail={"message": "FFmpeg could not be started.", "job_id": job_id},
        ) from exc
    if completed.returncode != 0:
        raise HTTPException(
            status_code=422,
            detail={
                "message": "FFmpeg could not extract audio from this video.",
                "diagnostic": completed.stderr[-2000:],
                "job_id": job_id,
            },
        )

    return {
        "job_id": job_id,
        "status": "audio_extracted",
        "file_size_bytes": total,
        "local_source": str(source_path),
        "local_audio": str(audio_path),
        "next_step": "local_transcription_not_configured",
        "cloud_processing": False,
    }


_WHISPER_MODELS: dict[str, Any] = {}


@app.post("/api/v1/videos/{job_id}/transcribe")
def transcribe_video_audio(job_id: str, model_size: str = "base") -> dict[str, Any]:
    """Transcribe a previously extracted audio track using local CPU inference."""
    import re

    if not re.fullmatch(r"[0-9a-f]{32}", job_id):
        raise HTTPException(status_code=400, detail="Invalid job ID.")

    if model_size not in {"base", "small"}:
        raise HTTPException(
            status_code=400,
            detail="Supported local Whisper models are: base, small.",
        )

    audio_path = JOB_DIR / job_id / "audio.wav"
    if not audio_path.is_file():
        raise HTTPException(
            status_code=404,
            detail="Extracted audio was not found for this job. Process the video first.",
        )

    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise HTTPException(
            status_code=503,
            detail="Local transcription is not installed. Install requirements-ml.txt first.",
        ) from exc

    if model_size not in _WHISPER_MODELS:
        try:
            _WHISPER_MODELS[model_size] = WhisperModel(
                model_size,
                device="cpu",
                compute_type="int8",
            )
        except Exception as exc:
            raise HTTPException(
                status_code=503,
                detail=f"Could not initialize the local Whisper model: {type(exc).__name__}",
            ) from exc

    try:
        segments, info = _WHISPER_MODELS[model_size].transcribe(
            str(audio_path),
            beam_size=5,
            vad_filter=True,
        )
        transcript_segments = [
            {
                "start": round(segment.start, 3),
                "end": round(segment.end, 3),
                "text": segment.text.strip(),
            }
            for segment in segments
        ]
    except Exception as exc:
        raise HTTPException(
            status_code=422,
            detail=f"Local transcription failed: {type(exc).__name__}",
        ) from exc

    transcript = {
        "job_id": job_id,
        "model": model_size,
        "device": "cpu",
        "language": info.language,
        "language_probability": round(float(info.language_probability), 4),
        "duration_seconds": round(float(info.duration), 3),
        "segments": transcript_segments,
    }
    transcript_path = audio_path.parent / "transcript.json"
    transcript_path.write_text(
        json.dumps(transcript, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    transcript["local_transcript"] = str(transcript_path)
    return transcript


def validate_job_id(job_id: str) -> None:
    import re

    if not re.fullmatch(r"[0-9a-f]{32}", job_id):
        raise HTTPException(status_code=400, detail="Invalid job ID.")


@app.get("/api/v1/videos/{job_id}")
def get_video_job_status(job_id: str) -> dict[str, Any]:
    """Return local processing artifacts available for a video job."""
    validate_job_id(job_id)
    job_dir = JOB_DIR / job_id
    source_files = list(job_dir.glob("source.*")) if job_dir.is_dir() else []
    audio_path = job_dir / "audio.wav"
    transcript_path = job_dir / "transcript.json"
    if not source_files:
        raise HTTPException(status_code=404, detail="Video job was not found.")

    return {
        "job_id": job_id,
        "status": (
            "transcribed" if transcript_path.is_file()
            else "audio_extracted" if audio_path.is_file()
            else "uploaded"
        ),
        "video_saved": True,
        "audio_extracted": audio_path.is_file(),
        "transcribed": transcript_path.is_file(),
        "cloud_processing": False,
    }


@app.get("/api/v1/videos/{job_id}/transcript")
def get_video_transcript(job_id: str) -> dict[str, Any]:
    """Return a previously generated local transcript."""
    validate_job_id(job_id)
    transcript_path = JOB_DIR / job_id / "transcript.json"
    if not transcript_path.is_file():
        raise HTTPException(status_code=404, detail="Transcript was not found for this job.")

    try:
        return json.loads(transcript_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=500, detail="Stored transcript could not be read.") from exc
