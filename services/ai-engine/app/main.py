from __future__ import annotations

import hashlib
import io
import json
import os
import re
from datetime import datetime, timedelta, timezone
import shutil
import subprocess
import uuid
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field
from pypdf import PdfReader
from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from app.document_ingestion import router as document_router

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
app.include_router(document_router)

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