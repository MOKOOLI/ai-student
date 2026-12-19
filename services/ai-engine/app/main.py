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


RESEARCH_DIR = DATA_ROOT / "research"
MAX_RESEARCH_UPLOAD_BYTES = int(os.getenv("AI_STUDENT_MAX_RESEARCH_MB", "50")) * 1024 * 1024
MAX_RESEARCH_PAGES = int(os.getenv("AI_STUDENT_MAX_RESEARCH_PAGES", "300"))
MAX_RESEARCH_PAGE_CHARS = 30000
MAX_RESEARCH_TOTAL_CHARS = 2_000_000


RESEARCH_SECTION_ALIASES = {
    "abstract": "Abstract",
    "summary": "Abstract",
    "introduction": "Introduction",
    "background": "Introduction",
    "materials and methods": "Methods",
    "methods": "Methods",
    "methodology": "Methods",
    "study design": "Methods",
    "results": "Results",
    "findings": "Results",
    "discussion": "Discussion",
    "conclusion": "Conclusion",
    "conclusions": "Conclusion",
    "limitations": "Limitations",
    "references": "References",
    "bibliography": "References",
    "acknowledgements": "Acknowledgements",
    "acknowledgments": "Acknowledgements",
}


def extract_research_sections(pages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Detect common standalone paper headings; retain page provenance and heuristic limits."""
    sections: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    for page in pages:
        page_number = int(page.get("page_number", 0))
        page_text = str(page.get("text", ""))
        for raw_line in page_text.splitlines():
            line = raw_line.strip().strip("#").strip()
            if not line or len(line) > 90:
                if current is not None and line:
                    current["text"] += line + "\n"
                    current["page_end"] = page_number
                continue
            candidate = re.sub(r"^\s*(?:(?:\d+(?:\.\d+)*|[IVX]+)[.)]?\s+)", "", line)
            candidate = re.sub(r"\s*[:.]\s*$", "", candidate).casefold()
            label = RESEARCH_SECTION_ALIASES.get(candidate)
            if label:
                current = {
                    "section_id": f"section-{len(sections) + 1}",
                    "heading": label,
                    "heading_as_found": line,
                    "page_start": page_number,
                    "page_end": page_number,
                    "text": "",
                    "detection_method": "standalone_heading_heuristic",
                }
                sections.append(current)
            elif current is not None:
                current["text"] += line + "\n"
                current["page_end"] = page_number
    for section in sections:
        section["text"] = section["text"].strip()[:40000]
        section["character_count"] = len(section["text"])
    return sections


RESEARCH_MATRIX_CATEGORIES: dict[str, tuple[str, ...]] = {
    "study_design": ("randomized", "retrospective", "prospective", "cohort", "case-control", "cross-sectional", "in vitro", "in vivo", "phase i", "phase ii", "phase iii", "phase 1", "phase 2", "phase 3", "systematic review", "meta-analysis"),
    "population": ("patients", "participants", "subjects", "donors", "healthy volunteers", "mice", "rats", "children", "adults", "cell line"),
    "intervention": ("received", "treated with", "administered", "transplanted", "infused", "exposed to", "intervention"),
    "comparator": ("control group", "placebo", "compared with", "compared to", "versus", "vs.", "standard of care"),
    "outcomes": ("primary endpoint", "secondary endpoint", "outcome", "endpoint", "overall survival", "progression-free survival", "response rate", "adverse events"),
    "results": ("increased", "decreased", "improved", "reduced", "higher", "lower", "hazard ratio", "odds ratio", "confidence interval", "p <", "p=", "significant"),
    "limitations": ("limitation", "limitations", "limited by", "small sample", "underpowered", "cannot exclude", "not powered", "single-center", "single centre"),
}


def _normalize_research_text(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip().casefold()


def build_research_evidence_matrix(
    sections: list[dict[str, Any]],
    pages: list[dict[str, Any]] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """Collect keyword-triggered sentence evidence with exact-page matching when possible."""
    matrix: dict[str, list[dict[str, Any]]] = {key: [] for key in RESEARCH_MATRIX_CATEGORIES}
    seen: set[tuple[str, str, int]] = set()
    page_texts = [
        (int(page.get("page_number") or 0), _normalize_research_text(str(page.get("text", ""))))
        for page in (pages or [])
        if isinstance(page, dict)
    ]
    for section in sections:
        if not isinstance(section, dict):
            continue
        raw_text = str(section.get("text", ""))
        sentences = [part.strip() for part in re.split(r"(?<=[.!?])\s+|\n+", raw_text) if part.strip()]
        for sentence in sentences:
            normalized = sentence.casefold()
            for category, terms in RESEARCH_MATRIX_CATEGORIES.items():
                if not any(term in normalized for term in terms):
                    continue
                section_start = int(section.get("page_start") or 0)
                section_end = int(section.get("page_end") or section_start)
                normalized_sentence = _normalize_research_text(sentence)
                exact_pages = [
                    number for number, page_text in page_texts
                    if normalized_sentence and normalized_sentence in page_text
                ]
                if exact_pages:
                    page_start = page_end = exact_pages[0]
                    page_match_method = "exact_normalized_text_match"
                else:
                    page_start, page_end = section_start, section_end
                    page_match_method = "section_range_fallback"
                key = (category, sentence, page_start)
                if key in seen:
                    continue
                seen.add(key)
                matrix[category].append({
                    "text": sentence[:1600],
                    "section": str(section.get("heading", "Unknown")),
                    "heading_as_found": str(section.get("heading_as_found", "")),
                    "page_start": page_start,
                    "page_end": page_end,
                    "page_match_method": page_match_method,
                    "method": "keyword_triggered_sentence_extraction",
                })
                if len(matrix[category]) >= 30:
                    break
    return {key: value for key, value in matrix.items() if value}


def validate_document_id(document_id: str) -> None:
    if len(document_id) != 32 or any(ch not in "0123456789abcdef" for ch in document_id.lower()):
        raise HTTPException(status_code=400, detail="Invalid research document ID.")


@app.post("/api/v1/research/documents")
async def ingest_research_document(file: UploadFile = File(...)) -> dict[str, Any]:
    """Store a PDF locally and extract page-numbered text with explicit provenance."""
    RESEARCH_DIR.mkdir(parents=True, exist_ok=True)
    original_name = Path(file.filename or "document.pdf").name
    if Path(original_name).suffix.lower() != ".pdf":
        raise HTTPException(status_code=415, detail="Only PDF research documents are supported.")
    document_id = uuid.uuid4().hex
    document_dir = RESEARCH_DIR / document_id
    document_dir.mkdir(parents=True, exist_ok=False)
    pdf_path = document_dir / "source.pdf"
    total = 0
    digest = hashlib.sha256()
    try:
        with pdf_path.open("wb") as destination:
            while chunk := await file.read(1024 * 1024):
                total += len(chunk)
                if total > MAX_RESEARCH_UPLOAD_BYTES:
                    raise HTTPException(
                        status_code=413,
                        detail=f"PDF exceeds the {MAX_RESEARCH_UPLOAD_BYTES // (1024 * 1024)} MB research upload limit.",
                    )
                digest.update(chunk)
                destination.write(chunk)
    except Exception:
        shutil.rmtree(document_dir, ignore_errors=True)
        raise
    finally:
        await file.close()

    if total == 0:
        shutil.rmtree(document_dir, ignore_errors=True)
        raise HTTPException(status_code=400, detail="The uploaded PDF is empty.")
    try:
        raw = pdf_path.read_bytes()
        if not raw.startswith(b"%PDF-"):
            raise ValueError("Missing PDF file signature.")
        reader = PdfReader(io.BytesIO(raw), strict=False)
        if reader.is_encrypted:
            shutil.rmtree(document_dir, ignore_errors=True)
            raise HTTPException(status_code=422, detail="Encrypted PDFs are not supported. Upload an unlocked copy.")
        page_count = len(reader.pages)
        if page_count == 0:
            raise HTTPException(status_code=422, detail="The PDF contains no pages.")
        if page_count > MAX_RESEARCH_PAGES:
            raise HTTPException(
                status_code=413,
                detail=f"PDF has {page_count} pages; the limit is {MAX_RESEARCH_PAGES}.",
            )
        pages: list[dict[str, Any]] = []
        total_chars = 0
        for page_number, page in enumerate(reader.pages, start=1):
            try:
                extracted = (page.extract_text() or "").strip()
            except Exception:
                extracted = ""
            remaining = max(0, MAX_RESEARCH_TOTAL_CHARS - total_chars)
            bounded = extracted[:min(MAX_RESEARCH_PAGE_CHARS, remaining)]
            truncated = len(bounded) < len(extracted)
            total_chars += len(bounded)
            pages.append({
                "page_number": page_number,
                "text": bounded,
                "character_count": len(bounded),
                "text_truncated": truncated,
                "extraction_status": "text_extracted" if bounded else "no_text_detected",
            })
        searchable_pages = sum(1 for page in pages if page["text"])
        sections = extract_research_sections(pages)
        metadata = {
            "document_id": document_id,
            "filename": original_name,
            "file_size_bytes": total,
            "sha256": digest.hexdigest(),
            "page_count": page_count,
            "searchable_pages": searchable_pages,
            "scanned_or_empty_pages": page_count - searchable_pages,
            "extracted_characters": total_chars,
            "recognized_sections": len(sections),
            "created_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "extraction_method": "pypdf_page_text_extraction",
            "cloud_processing": False,
            "limitations": [
                "Text extraction does not perform OCR; scanned/image-only pages are reported without invented text.",
                "Tables, equations, columns and reading order may be imperfect in extracted PDF text.",
                "No paper metadata, DOI, authorship or scientific claims are inferred from the filename.",
            ],
        }
        (document_dir / "document.json").write_text(
            json.dumps({"metadata": metadata, "pages": pages, "sections": sections}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except HTTPException:
        shutil.rmtree(document_dir, ignore_errors=True)
        raise
    except Exception as exc:
        shutil.rmtree(document_dir, ignore_errors=True)
        raise HTTPException(status_code=422, detail="The uploaded file could not be read as a valid PDF.") from exc

    return {"status": "indexed", **metadata}


@app.get("/api/v1/research/documents")
def list_research_documents() -> dict[str, Any]:
    """List local research PDFs without returning their extracted full text."""
    if not RESEARCH_DIR.is_dir():
        return {"documents": [], "count": 0, "cloud_processing": False}
    documents = []
    for document_file in RESEARCH_DIR.glob("*/document.json"):
        try:
            stored = json.loads(document_file.read_text(encoding="utf-8"))
            metadata = stored.get("metadata", {})
            if isinstance(metadata, dict):
                documents.append(metadata)
        except (OSError, json.JSONDecodeError):
            continue
    documents.sort(key=lambda item: str(item.get("created_at", "")), reverse=True)
    return {"documents": documents, "count": len(documents), "cloud_processing": False}


@app.get("/api/v1/research/search")
def search_research_library(
    q: str = Query(..., min_length=2, max_length=120),
    max_results: int = Query(20, ge=1, le=100),
) -> dict[str, Any]:
    """Search extracted local PDF text and return page-level evidence snippets."""
    query = q.strip()
    if len(query) < 2:
        raise HTTPException(status_code=422, detail="Search query must contain at least two non-space characters.")
    if not RESEARCH_DIR.is_dir():
        return {"query": query, "results": [], "count": 0, "cloud_processing": False}
    needle = query.casefold()
    results: list[dict[str, Any]] = []
    for document_file in RESEARCH_DIR.glob("*/document.json"):
        if len(results) >= max_results:
            break
        try:
            stored = json.loads(document_file.read_text(encoding="utf-8"))
            metadata = stored.get("metadata", {})
            pages = stored.get("pages", [])
            if not isinstance(metadata, dict) or not isinstance(pages, list):
                continue
            for page in pages:
                if len(results) >= max_results:
                    break
                if not isinstance(page, dict):
                    continue
                page_text = str(page.get("text", ""))
                folded = page_text.casefold()
                start = folded.find(needle)
                if start < 0:
                    continue
                left = max(0, start - 240)
                right = min(len(page_text), start + len(query) + 360)
                excerpt = page_text[left:right]
                results.append({
                    "document_id": metadata.get("document_id", document_file.parent.name),
                    "filename": metadata.get("filename", "Research PDF"),
                    "page_number": page.get("page_number"),
                    "excerpt": ("…" if left else "") + excerpt + ("…" if right < len(page_text) else ""),
                    "match_count_on_page": folded.count(needle),
                    "match_type": "case_insensitive_substring",
                    "evidence_location": f"page {page.get('page_number')}",
                })
        except (OSError, json.JSONDecodeError):
            continue
    return {
        "query": query,
        "results": results,
        "count": len(results),
        "max_results": max_results,
        "method": "local_case_insensitive_substring_search",
        "cloud_processing": False,
        "limitations": [
            "Search is literal substring matching, not semantic or concept search.",
            "Only text extracted from PDFs is searchable; scanned pages without OCR are excluded.",
            "Results are capped and ordered by local document storage order, not relevance ranking.",
        ],
    }


@app.get("/api/v1/research/evidence-matrix/{document_id}")
def get_research_evidence_matrix(document_id: str) -> dict[str, Any]:
    """Return transparent, keyword-triggered evidence snippets grouped into study fields."""
    validate_document_id(document_id)
    path = RESEARCH_DIR / document_id / "document.json"
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Research document was not found.")
    try:
        stored = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=500, detail="Stored research document is invalid.") from exc
    sections = stored.get("sections", [])
    if not isinstance(sections, list):
        raise HTTPException(status_code=500, detail="Stored research sections have an unsupported structure.")
    matrix = build_research_evidence_matrix(sections, stored.get("pages", []))
    return {
        "document_id": document_id,
        "filename": stored.get("metadata", {}).get("filename", "Research PDF"),
        "matrix": matrix,
        "evidence_count": sum(len(items) for items in matrix.values()),
        "method": "keyword_triggered_sentence_extraction",
        "cloud_processing": False,
        "limitations": [
            "Fields contain sentences selected by transparent keyword triggers; they are not validated study annotations or AI-generated conclusions.",
            "A sentence may be relevant to more than one field, and keyword matches can be false positives or miss relevant evidence.",
            "Page references use an exact normalized text match against extracted page text when possible; otherwise they fall back to the detected section range.",
            "An absent field means no matching sentence was detected, not that the paper lacks that information.",
            "Verify every excerpt in the original PDF before using it in a review, manuscript, or clinical decision.",
        ],
    }


@app.get("/api/v1/research/evidence-compare")
def compare_research_evidence(
    document_ids: str = Query(..., min_length=1, max_length=329),
) -> dict[str, Any]:
    """Align extracted study-field evidence across 2–10 local PDFs without synthesizing findings."""
    ids = list(dict.fromkeys(item.strip().lower() for item in document_ids.split(",") if item.strip()))
    if len(ids) < 2 or len(ids) > 10:
        raise HTTPException(status_code=422, detail="Select between 2 and 10 distinct research documents.")
    for document_id in ids:
        validate_document_id(document_id)

    aligned: dict[str, list[dict[str, Any]]] = {key: [] for key in RESEARCH_MATRIX_CATEGORIES}
    documents: list[dict[str, Any]] = []
    for document_id in ids:
        path = RESEARCH_DIR / document_id / "document.json"
        if not path.is_file():
            raise HTTPException(status_code=404, detail=f"Research document {document_id} was not found.")
        try:
            stored = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise HTTPException(status_code=500, detail="A stored research document is invalid.") from exc
        metadata = stored.get("metadata", {})
        sections = stored.get("sections", [])
        pages = stored.get("pages", [])
        if not isinstance(metadata, dict) or not isinstance(sections, list) or not isinstance(pages, list):
            raise HTTPException(status_code=500, detail="A stored research document has an unsupported structure.")
        filename = str(metadata.get("filename", "Research PDF"))
        matrix = build_research_evidence_matrix(sections, pages)
        count = sum(len(items) for items in matrix.values())
        documents.append({
            "document_id": document_id,
            "filename": filename,
            "page_count": int(metadata.get("page_count") or len(pages)),
            "evidence_count": count,
        })
        for category, items in matrix.items():
            for item in items:
                aligned[category].append({
                    **item,
                    "document_id": document_id,
                    "filename": filename,
                })

    return {
        "documents": documents,
        "categories": {key: items for key, items in aligned.items() if items},
        "document_count": len(documents),
        "evidence_count": sum(len(items) for items in aligned.values()),
        "method": "per_document_keyword_triggered_sentence_alignment",
        "cloud_processing": False,
        "limitations": [
            "Evidence is grouped by keyword category only; snippets are not semantically equivalent or directly comparable measurements.",
            "No pooled effect, study-quality score, causal conclusion, ranking, or scientific consensus is calculated.",
            "An absent category means no matching sentence was extracted, not that the paper lacks the information.",
            "Page references use exact normalized text matching when possible and section-range fallback otherwise.",
            "Verify each excerpt and its context in the original PDF before scientific or clinical use.",
        ],
    }


@app.get("/api/v1/research/compare")
def compare_research_documents(
    document_ids: str = Query(..., min_length=1, max_length=329),
) -> dict[str, Any]:
    """Compare extracted sections across 2–10 local PDFs without generating scientific conclusions."""
    ids = list(dict.fromkeys(item.strip().lower() for item in document_ids.split(",") if item.strip()))
    if len(ids) < 2 or len(ids) > 10:
        raise HTTPException(status_code=422, detail="Select between 2 and 10 distinct research documents.")
    # Validate every supplied identifier before checking storage, so malformed IDs
    # consistently return 400 even when an earlier valid-looking ID is absent.
    for document_id in ids:
        validate_document_id(document_id)
    documents: list[dict[str, Any]] = []
    for document_id in ids:
        path = RESEARCH_DIR / document_id / "document.json"
        if not path.is_file():
            raise HTTPException(status_code=404, detail=f"Research document {document_id} was not found.")
        try:
            stored = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise HTTPException(status_code=500, detail="A stored research document is invalid.") from exc
        metadata = stored.get("metadata", {})
        sections = stored.get("sections", [])
        if not isinstance(metadata, dict) or not isinstance(sections, list):
            raise HTTPException(status_code=500, detail="A stored research document has an unsupported structure.")
        selected_sections = {}
        for section_name in ("Abstract", "Methods", "Results", "Discussion", "Conclusion", "Limitations"):
            matches = [section for section in sections if isinstance(section, dict) and section.get("heading") == section_name]
            if matches:
                selected_sections[section_name] = [
                    {
                        "text": str(section.get("text", ""))[:12000],
                        "page_start": section.get("page_start"),
                        "page_end": section.get("page_end"),
                        "heading_as_found": section.get("heading_as_found"),
                    }
                    for section in matches[:3]
                ]
        documents.append({
            "document_id": document_id,
            "filename": metadata.get("filename", "Research PDF"),
            "page_count": metadata.get("page_count"),
            "sections": selected_sections,
            "sections_detected": len(sections),
        })
    return {
        "documents": documents,
        "document_count": len(documents),
        "comparison_method": "heuristic_section_extraction",
        "cloud_processing": False,
        "limitations": [
            "This endpoint aligns extracted text under matching detected section headings; it does not judge study quality or reconcile scientific findings.",
            "Missing sections may reflect PDF layout or heading-detection limitations, not absence of that content in the paper.",
            "Only the first three occurrences per supported heading are returned, with each text excerpt capped at 12,000 characters.",
            "Verify every statement against the original PDF and its page-level evidence before citing or relying on it.",
        ],
    }


@app.get("/api/v1/research/documents/{document_id}")
def get_research_document(document_id: str) -> dict[str, Any]:
    """Return page-numbered extracted text for one locally stored research PDF."""
    validate_document_id(document_id)
    document_file = RESEARCH_DIR / document_id / "document.json"
    if not document_file.is_file():
        raise HTTPException(status_code=404, detail="Research document was not found.")
    try:
        stored = json.loads(document_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=500, detail="Stored research document is invalid.") from exc
    return {**stored, "cloud_processing": False}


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
    validate_job_id(job_id)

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


@app.post("/api/v1/videos/{job_id}/keyframes")
def extract_video_keyframes(
    job_id: str,
    interval_seconds: int = 30,
    max_frames: int = 120,
) -> dict[str, Any]:
    """Extract representative frames locally at a configurable interval."""
    validate_job_id(job_id)

    if interval_seconds < 5 or interval_seconds > 600:
        raise HTTPException(
            status_code=400,
            detail="interval_seconds must be between 5 and 600.",
        )
    if max_frames < 1 or max_frames > 300:
        raise HTTPException(
            status_code=400,
            detail="max_frames must be between 1 and 300.",
        )

    job_dir = JOB_DIR / job_id
    source_files = sorted(
        path for path in job_dir.glob("source.*")
        if path.suffix.lower() in ALLOWED_EXTENSIONS
    ) if job_dir.is_dir() else []
    if not source_files:
        raise HTTPException(status_code=404, detail="Source video was not found for this job.")

    executable = ffmpeg_path()
    if executable is None:
        raise HTTPException(status_code=503, detail="FFmpeg is required for key-frame extraction.")

    frames_dir = job_dir / "keyframes"
    frames_dir.mkdir(parents=True, exist_ok=True)
    for old_frame in frames_dir.glob("frame_*.jpg"):
        old_frame.unlink(missing_ok=True)

    output_pattern = frames_dir / "frame_%05d.jpg"
    command = [
        executable,
        "-nostdin",
        "-y",
        "-i",
        str(source_files[0]),
        "-vf",
        f"fps=1/{interval_seconds}",
        "-frames:v",
        str(max_frames),
        "-q:v",
        "3",
        str(output_pattern),
    ]
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=60 * 15,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise HTTPException(
            status_code=504,
            detail="Key-frame extraction exceeded the 15-minute processing limit.",
        ) from exc
    except OSError as exc:
        raise HTTPException(status_code=503, detail="FFmpeg could not be started.") from exc

    if completed.returncode != 0:
        raise HTTPException(
            status_code=422,
            detail={
                "message": "FFmpeg could not extract key frames from this video.",
                "diagnostic": completed.stderr[-2000:],
            },
        )

    frame_files = sorted(frames_dir.glob("frame_*.jpg"))
    if not frame_files:
        raise HTTPException(
            status_code=422,
            detail="No video frames were extracted. Check that the source contains video.",
        )

    frames = [
        {
            "file": frame.name,
            "timestamp_seconds": round(index * interval_seconds, 3),
            "local_path": str(frame),
        }
        for index, frame in enumerate(frame_files)
    ]
    (job_dir / "keyframes.json").write_text(
        json.dumps(
            {"interval_seconds": interval_seconds, "frames": frames},
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    return {
        "job_id": job_id,
        "status": "keyframes_extracted",
        "interval_seconds": interval_seconds,
        "frame_count": len(frames),
        "frames": frames,
        "cloud_processing": False,
    }


@app.post("/api/v1/videos/{job_id}/ocr")
def run_keyframe_ocr(
    job_id: str,
    language: str = "eng+fas",
) -> dict[str, Any]:
    """Run optional local Tesseract OCR over extracted key frames."""
    validate_job_id(job_id)
    supported_languages = {"eng", "fas", "eng+fas"}
    if language not in supported_languages:
        raise HTTPException(
            status_code=400,
            detail="Supported OCR languages are eng, fas, and eng+fas.",
        )

    frames_dir = JOB_DIR / job_id / "keyframes"
    frame_files = sorted(frames_dir.glob("frame_*.jpg")) if frames_dir.is_dir() else []
    if not frame_files:
        raise HTTPException(
            status_code=404,
            detail="No extracted key frames found. Extract key frames first.",
        )

    try:
        import pytesseract
        from PIL import Image
    except ImportError as exc:
        raise HTTPException(
            status_code=503,
            detail="OCR Python packages are not installed. Install requirements-ocr.txt.",
        ) from exc

    try:
        installed_languages = set(pytesseract.get_languages(config=""))
    except pytesseract.pytesseract.TesseractNotFoundError as exc:
        raise HTTPException(
            status_code=503,
            detail="Tesseract OCR engine is not installed or is not available in PATH.",
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail=f"Could not inspect local Tesseract installation: {type(exc).__name__}",
        ) from exc

    required_languages = set(language.split("+"))
    if not required_languages.issubset(installed_languages):
        missing = sorted(required_languages - installed_languages)
        raise HTTPException(
            status_code=503,
            detail={
                "message": "Required Tesseract language data is missing.",
                "missing_languages": missing,
                "installed_languages": sorted(installed_languages),
            },
        )

    results = []
    manifest_path = JOB_DIR / job_id / "keyframes.json"
    interval_seconds = 30
    if manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            interval_seconds = int(manifest.get("interval_seconds", 30))
        except (OSError, ValueError, json.JSONDecodeError):
            interval_seconds = 30
    for frame in frame_files:
        try:
            with Image.open(frame) as image:
                extracted_text = pytesseract.image_to_string(
                    image,
                    lang=language,
                    config="--psm 6",
                ).strip()
        except Exception as exc:
            raise HTTPException(
                status_code=422,
                detail=f"OCR failed for {frame.name}: {type(exc).__name__}",
            ) from exc

        try:
            frame_number = int(frame.stem.rsplit("_", 1)[1])
        except (IndexError, ValueError):
            frame_number = len(results) + 1
        results.append({
            "frame": frame.name,
            "timestamp_seconds": round((frame_number - 1) * interval_seconds, 3),
            "text": extracted_text,
        })

    output = {
        "job_id": job_id,
        "status": "ocr_completed",
        "language": language,
        "frame_count": len(results),
        "results": results,
        "cloud_processing": False,
    }
    output_path = JOB_DIR / job_id / "ocr.json"
    output_path.write_text(
        json.dumps(output, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    output["local_ocr_result"] = str(output_path)
    return output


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
    ocr_path = job_dir / "ocr.json"
    keyframes_dir = job_dir / "keyframes"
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
        "ocr_completed": ocr_path.is_file(),
        "ocr_frame_count": len(list(keyframes_dir.glob("frame_*.jpg"))) if ocr_path.is_file() and keyframes_dir.is_dir() else 0,
        "keyframe_count": len(list(keyframes_dir.glob("frame_*.jpg"))) if keyframes_dir.is_dir() else 0,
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


@app.get("/api/v1/videos/{job_id}/ocr")
def get_video_ocr(job_id: str) -> dict[str, Any]:
    """Return previously generated local OCR results."""
    validate_job_id(job_id)
    ocr_path = JOB_DIR / job_id / "ocr.json"
    if not ocr_path.is_file():
        raise HTTPException(status_code=404, detail="OCR results were not found for this job.")

    try:
        return json.loads(ocr_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=500, detail="Stored OCR results could not be read.") from exc



@app.get("/api/v1/videos/{job_id}/timeline")
def get_video_timeline(job_id: str) -> dict[str, Any]:
    """Combine speech and slide OCR as separate, independently timestamped events."""
    validate_job_id(job_id)
    job_dir = JOB_DIR / job_id
    source_files = [
        path for path in job_dir.glob("source.*")
        if path.suffix.lower() in ALLOWED_EXTENSIONS
    ] if job_dir.is_dir() else []
    if not source_files:
        raise HTTPException(status_code=404, detail="Video job was not found.")

    transcript_path = job_dir / "transcript.json"
    ocr_path = job_dir / "ocr.json"
    events: list[dict[str, Any]] = []
    source_counts = {"speech": 0, "slide_ocr": 0}

    try:
        if transcript_path.is_file():
            transcript = json.loads(transcript_path.read_text(encoding="utf-8"))
            for index, segment in enumerate(transcript.get("segments", []), start=1):
                start_seconds = float(segment["start"])
                end_seconds = float(segment["end"])
                events.append({
                    "event_id": f"speech-{index:06d}",
                    "event_type": "speech",
                    "source": "transcript",
                    "source_label": "Speech transcript",
                    "timestamp_seconds": start_seconds,
                    "start_seconds": start_seconds,
                    "end_seconds": end_seconds,
                    "text": str(segment.get("text", "")).strip(),
                })
                source_counts["speech"] += 1

        if ocr_path.is_file():
            ocr_output = json.loads(ocr_path.read_text(encoding="utf-8"))
            for index, result in enumerate(ocr_output.get("results", []), start=1):
                timestamp = float(result["timestamp_seconds"])
                events.append({
                    "event_id": f"slide-ocr-{index:06d}",
                    "event_type": "slide_ocr",
                    "source": "ocr",
                    "source_label": "Slide text (OCR)",
                    "timestamp_seconds": timestamp,
                    "start_seconds": timestamp,
                    "end_seconds": timestamp,
                    "text": str(result.get("text", "")).strip(),
                    "frame": result.get("frame"),
                })
                source_counts["slide_ocr"] += 1
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=500,
            detail="Stored transcript or OCR data is invalid and could not be added to the timeline.",
        ) from exc

    events.sort(key=lambda event: (event["timestamp_seconds"], event["event_type"]))
    return {
        "job_id": job_id,
        "status": "timeline_ready",
        "event_count": len(events),
        "source_counts": source_counts,
        "timeline": events,
        "alignment_note": (
            "Speech and slide OCR retain separate source labels and timestamps. "
            "Temporal proximity does not imply that slide text was spoken or that "
            "the two events have been semantically matched."
        ),
        "cloud_processing": False,
    }


@app.get("/api/v1/videos/{job_id}/search")
def search_video_knowledge(
    job_id: str,
    q: str = Query(..., min_length=1, max_length=200),
    limit: int = Query(50, ge=1, le=100),
) -> dict[str, Any]:
    """Search saved speech and slide OCR text, preserving source and timestamps."""
    validate_job_id(job_id)
    query = q.strip()
    if not query:
        raise HTTPException(status_code=400, detail="Search query cannot be blank.")

    job_dir = JOB_DIR / job_id
    source_files = [
        path for path in job_dir.glob("source.*")
        if path.suffix.lower() in ALLOWED_EXTENSIONS
    ] if job_dir.is_dir() else []
    if not source_files:
        raise HTTPException(status_code=404, detail="Video job was not found.")

    matches: list[dict[str, Any]] = []
    query_folded = query.casefold()
    try:
        transcript_path = job_dir / "transcript.json"
        if transcript_path.is_file():
            transcript = json.loads(transcript_path.read_text(encoding="utf-8"))
            for index, segment in enumerate(transcript.get("segments", []), start=1):
                content = str(segment.get("text", "")).strip()
                if query_folded in content.casefold():
                    matches.append({
                        "result_id": f"speech-{index:06d}",
                        "source": "transcript",
                        "source_label": "Speech transcript",
                        "timestamp_seconds": float(segment["start"]),
                        "end_seconds": float(segment.get("end", segment["start"])),
                        "text": content,
                    })

        ocr_path = job_dir / "ocr.json"
        if ocr_path.is_file():
            ocr_output = json.loads(ocr_path.read_text(encoding="utf-8"))
            for index, result in enumerate(ocr_output.get("results", []), start=1):
                content = str(result.get("text", "")).strip()
                if query_folded in content.casefold():
                    timestamp = float(result["timestamp_seconds"])
                    matches.append({
                        "result_id": f"slide-ocr-{index:06d}",
                        "source": "ocr",
                        "source_label": "Slide text (OCR)",
                        "timestamp_seconds": timestamp,
                        "end_seconds": timestamp,
                        "text": content,
                        "frame": result.get("frame"),
                    })
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=500,
            detail="Stored transcript or OCR data is invalid and could not be searched.",
        ) from exc

    matches.sort(key=lambda item: (item["timestamp_seconds"], item["source"]))
    return {
        "job_id": job_id,
        "query": query,
        "match_count": len(matches),
        "results": matches[:limit],
        "limit": limit,
        "search_mode": "case_insensitive_substring",
        "note": "Results are literal text matches, not semantic answers or verified concept matches.",
        "cloud_processing": False,
    }

@app.get("/api/v1/videos/{job_id}/ask")
def ask_lecture(
    job_id: str,
    question: str = Query(..., min_length=1, max_length=500),
    limit: int = Query(5, ge=1, le=20),
) -> dict[str, Any]:
    """Return ranked source excerpts for a question; never invent a generated answer."""
    import re

    validate_job_id(job_id)
    cleaned_question = question.strip()
    if not cleaned_question:
        raise HTTPException(status_code=400, detail="Question cannot be blank.")

    job_dir = JOB_DIR / job_id
    source_files = [
        path for path in job_dir.glob("source.*")
        if path.suffix.lower() in ALLOWED_EXTENSIONS
    ] if job_dir.is_dir() else []
    if not source_files:
        raise HTTPException(status_code=404, detail="Video job was not found.")

    stop_words = {
        "a", "an", "and", "are", "as", "at", "be", "by", "can", "do", "does",
        "for", "from", "how", "i", "in", "is", "it", "of", "on", "or", "that",
        "the", "this", "to", "was", "what", "when", "where", "which", "who",
        "why", "with", "ی", "و", "از", "به", "در", "را", "که", "چی", "چه",
        "چگونه", "چرا", "است", "هست", "برای", "این", "آن", "یک", "های",
    }
    tokens = [token.casefold() for token in re.findall(r"[^\W_]+", cleaned_question, flags=re.UNICODE)
              if len(token) > 1 and token.casefold() not in stop_words]
    if not tokens:
        raise HTTPException(status_code=400, detail="Please include a meaningful topic word in your question.")

    evidence: list[dict[str, Any]] = []
    try:
        transcript_path = job_dir / "transcript.json"
        if transcript_path.is_file():
            transcript = json.loads(transcript_path.read_text(encoding="utf-8"))
            for index, segment in enumerate(transcript.get("segments", []), start=1):
                content = str(segment.get("text", "")).strip()
                folded = content.casefold()
                matched = sorted({token for token in tokens if token in folded})
                if matched:
                    evidence.append({
                        "result_id": f"speech-{index:06d}",
                        "source": "transcript",
                        "source_label": "Speech transcript",
                        "timestamp_seconds": float(segment["start"]),
                        "end_seconds": float(segment.get("end", segment["start"])),
                        "text": content,
                        "matched_terms": matched,
                        "score": len(matched) / len(set(tokens)) + (0.25 if cleaned_question.casefold() in folded else 0),
                    })

        ocr_path = job_dir / "ocr.json"
        if ocr_path.is_file():
            ocr_output = json.loads(ocr_path.read_text(encoding="utf-8"))
            for index, item in enumerate(ocr_output.get("results", []), start=1):
                content = str(item.get("text", "")).strip()
                folded = content.casefold()
                matched = sorted({token for token in tokens if token in folded})
                if matched:
                    timestamp = float(item["timestamp_seconds"])
                    evidence.append({
                        "result_id": f"slide-ocr-{index:06d}",
                        "source": "ocr",
                        "source_label": "Slide text (OCR)",
                        "timestamp_seconds": timestamp,
                        "end_seconds": timestamp,
                        "text": content,
                        "frame": item.get("frame"),
                        "matched_terms": matched,
                        "score": len(matched) / len(set(tokens)) + (0.25 if cleaned_question.casefold() in folded else 0),
                    })
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=500,
            detail="Stored transcript or OCR data is invalid and could not be searched.",
        ) from exc

    evidence.sort(key=lambda item: (-item["score"], item["timestamp_seconds"], item["source"]))
    results = evidence[:limit]
    for item in results:
        item.pop("score", None)
    return {
        "job_id": job_id,
        "question": cleaned_question,
        "status": "evidence_found" if results else "not_found_in_processed_material",
        "answer": None,
        "message": (
            "Relevant excerpts were found in the processed lecture. Review the cited moments below."
            if results else
            "I could not find supporting text in the processed transcript or slide text. No answer was generated."
        ),
        "results": results,
        "result_count": len(results),
        "matching_method": "ranked_keyword_overlap",
        "matched_terms": sorted({term for item in evidence for term in item["matched_terms"]}),
        "limitation": "This is evidence retrieval, not a generated or verified semantic answer. OCR and transcription may contain errors.",
        "cloud_processing": False,
    }

@app.get("/api/v1/videos/{job_id}/notes")
def export_lecture_notes(job_id: str):
    """Export processed lecture speech and slide text as a timestamped Markdown study note."""
    from fastapi.responses import PlainTextResponse

    validate_job_id(job_id)
    job_dir = JOB_DIR / job_id
    source_files = [
        path for path in job_dir.glob("source.*")
        if path.suffix.lower() in ALLOWED_EXTENSIONS
    ] if job_dir.is_dir() else []
    if not source_files:
        raise HTTPException(status_code=404, detail="Video job was not found.")

    entries: list[dict[str, Any]] = []
    try:
        transcript_path = job_dir / "transcript.json"
        if transcript_path.is_file():
            transcript = json.loads(transcript_path.read_text(encoding="utf-8"))
            for segment in transcript.get("segments", []):
                content = str(segment.get("text", "")).strip()
                if content:
                    entries.append({
                        "timestamp": float(segment["start"]),
                        "source": "Speech transcript",
                        "text": content,
                    })

        ocr_path = job_dir / "ocr.json"
        if ocr_path.is_file():
            ocr_output = json.loads(ocr_path.read_text(encoding="utf-8"))
            for item in ocr_output.get("results", []):
                content = str(item.get("text", "")).strip()
                if content:
                    entries.append({
                        "timestamp": float(item["timestamp_seconds"]),
                        "source": "Slide text (OCR)",
                        "text": content,
                        "frame": item.get("frame"),
                    })
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=500,
            detail="Stored transcript or OCR data is invalid and could not be exported.",
        ) from exc

    if not entries:
        raise HTTPException(
            status_code=409,
            detail="No processed transcript or slide text is available yet.",
        )

    entries.sort(key=lambda item: (item["timestamp"], item["source"]))
    lines = [
        "# AI Student — Lecture Notes",
        "",
        f"- Session ID: `{job_id}`",
        "- Generated from locally processed lecture material",
        "- Sources: speech transcript and slide OCR are kept distinct",
        "- Note: transcription and OCR may contain errors; verify important details against the original lecture.",
        "",
        "## Timestamped learning material",
        "",
    ]
    for entry in entries:
        seconds = max(0, int(entry["timestamp"]))
        timestamp = f"{seconds // 3600:02d}:{(seconds % 3600) // 60:02d}:{seconds % 60:02d}"
        lines.extend([
            f"### {timestamp} — {entry['source']}",
            "",
            entry["text"],
        ])
        if entry.get("frame"):
            lines.append(f"")
            lines.append(f"Frame: `{entry['frame']}`")
        lines.append("")

    lines.extend([
        "## Study prompts",
        "",
        "- Which ideas from the lecture need clarification?",
        "- Which statements should be checked against the original source?",
        "- What questions would help test understanding of this material?",
        "",
        "---",
        "This document contains extracted source text. It is not an AI-generated summary or a verified scientific interpretation.",
    ])
    markdown = "\n".join(lines)
    return PlainTextResponse(
        markdown,
        media_type="text/markdown",
        headers={"Content-Disposition": f'attachment; filename="ai-student-{job_id}.md"'},
    )


@app.get("/api/v1/videos/{job_id}/flashcards")
def generate_extractive_flashcards(job_id: str, limit: int = Query(20, ge=1, le=100)) -> dict[str, Any]:
    """Create transparent, extractive cloze cards from saved lecture text."""
    import re

    validate_job_id(job_id)
    job_dir = JOB_DIR / job_id
    source_files = [p for p in job_dir.glob("source.*") if p.suffix.lower() in ALLOWED_EXTENSIONS] if job_dir.is_dir() else []
    if not source_files:
        raise HTTPException(status_code=404, detail="Video job was not found.")

    entries: list[dict[str, Any]] = []
    try:
        transcript_path = job_dir / "transcript.json"
        if transcript_path.is_file():
            transcript = json.loads(transcript_path.read_text(encoding="utf-8"))
            for segment in transcript.get("segments", []):
                content = str(segment.get("text", "")).strip()
                if content:
                    entries.append({"timestamp_seconds": float(segment["start"]), "source": "transcript", "source_label": "Speech transcript", "text": content})
        ocr_path = job_dir / "ocr.json"
        if ocr_path.is_file():
            ocr_output = json.loads(ocr_path.read_text(encoding="utf-8"))
            for item in ocr_output.get("results", []):
                content = str(item.get("text", "")).strip()
                if content:
                    entries.append({"timestamp_seconds": float(item["timestamp_seconds"]), "source": "ocr", "source_label": "Slide text (OCR)", "text": content, "frame": item.get("frame")})
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=500, detail="Stored transcript or OCR data is invalid and cannot produce flashcards.") from exc

    if not entries:
        raise HTTPException(status_code=409, detail="Process lecture audio or slides before generating flashcards.")

    stop_words = {
        "about", "after", "again", "also", "among", "because", "before", "being", "between",
        "could", "during", "every", "first", "from", "have", "into", "itself", "more", "most",
        "other", "over", "should", "some", "such", "than", "that", "their", "there", "these",
        "they", "this", "those", "through", "under", "until", "using", "very", "were", "what",
        "when", "where", "which", "while", "with", "would", "your", "برای", "چگونه", "درباره",
        "است", "هست", "این", "آنها", "شود", "شده", "کردن",
    }
    cards: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for entry in sorted(entries, key=lambda item: item["timestamp_seconds"]):
        for sentence in re.split(r"(?<=[.!?؟])\s+|\n+", entry["text"]):
            sentence = sentence.strip(" \t-•")
            words = re.findall(r"[^\W_]+", sentence, flags=re.UNICODE)
            if len(words) < 6 or len(sentence) < 35:
                continue
            candidates = [w for w in words if len(w) >= 5 and w.casefold() not in stop_words and not w.isdigit()]
            if not candidates:
                continue
            answer = max(candidates, key=lambda w: (len(w), -words.index(w)))
            key = (entry["source"], sentence.casefold())
            if key in seen:
                continue
            seen.add(key)
            cloze = re.sub(re.escape(answer), "_____", sentence, count=1, flags=re.IGNORECASE)
            seconds = max(0, int(entry["timestamp_seconds"]))
            timestamp = f"{seconds // 3600:02d}:{(seconds % 3600) // 60:02d}:{seconds % 60:02d}"
            cards.append({
                "card_id": f"card-{hashlib.sha1((entry['source'] + '|' + sentence.casefold()).encode('utf-8')).hexdigest()[:16]}",
                "question": f"Complete the statement: {cloze}",
                "answer": answer,
                "source": entry["source"],
                "source_label": entry["source_label"],
                "timestamp_seconds": entry["timestamp_seconds"],
                "timestamp": timestamp,
                "evidence": sentence,
                "frame": entry.get("frame"),
                "generation_method": "extractive_cloze",
            })
            if len(cards) >= limit:
                break
        if len(cards) >= limit:
            break

    return {
        "job_id": job_id,
        "status": "generated" if cards else "insufficient_text",
        "generation_method": "extractive_cloze",
        "card_count": len(cards),
        "cards": cards,
        "cloud_processing": False,
        "limitation": "Cards are mechanically extracted from transcript/OCR sentences, not AI-validated questions. Review each answer and source timestamp; speech recognition and OCR may contain errors.",
    }


class FlashcardReviewRequest(BaseModel):
    card_id: str = Field(min_length=1, max_length=64)
    rating: int = Field(ge=0, le=3)


class QuizAttemptRequest(BaseModel):
    quiz_id: str = Field(min_length=1, max_length=80)
    selected_option_index: int = Field(ge=0, le=3)


class TutorRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    session_id: str | None = Field(default=None, min_length=32, max_length=32)


def _build_lecture_quiz(job_id: str, limit: int) -> list[dict[str, Any]]:
    cards = generate_extractive_flashcards(job_id, limit=100)["cards"]
    unique_answers = sorted({str(card["answer"]).strip() for card in cards if str(card["answer"]).strip()}, key=str.casefold)
    quiz: list[dict[str, Any]] = []
    for card in cards:
        correct = str(card["answer"]).strip()
        distractors = [item for item in unique_answers if item.casefold() != correct.casefold()]
        distractors.sort(key=lambda item: hashlib.sha1(f"{card['card_id']}|{item.casefold()}".encode("utf-8")).hexdigest())
        options = [correct, *distractors[:3]]
        if len(options) < 2:
            continue
        options.sort(key=lambda item: hashlib.sha1(f"{card['card_id']}|option|{item.casefold()}".encode("utf-8")).hexdigest())
        correct_index = next(index for index, option in enumerate(options) if option.casefold() == correct.casefold())
        quiz.append({
            "quiz_id": f"quiz-{card['card_id']}",
            "card_id": card["card_id"],
            "question": card["question"].replace("Complete the statement:", "Which term best completes the statement:"),
            "options": options,
            "correct_option_index": correct_index,
            "correct_answer": correct,
            "evidence": card["evidence"],
            "source": card["source"],
            "source_label": card["source_label"],
            "timestamp_seconds": card["timestamp_seconds"],
            "timestamp": card["timestamp"],
        })
        if len(quiz) >= limit:
            break
    return quiz


@app.get("/api/v1/videos/{job_id}/knowledge-graph")
def build_lecture_knowledge_graph(
    job_id: str,
    max_concepts: int = Query(60, ge=5, le=120),
) -> dict[str, Any]:
    """Build a transparent co-occurrence graph from terms and source excerpts.

    Edges mean only that two extracted terms occur in the same transcript/OCR
    segment. They do not imply causality, hierarchy, or semantic equivalence.
    """
    import re
    validate_job_id(job_id)
    job_dir = JOB_DIR / job_id
    source_files = [p for p in job_dir.glob("source.*") if p.suffix.lower() in ALLOWED_EXTENSIONS] if job_dir.is_dir() else []
    if not source_files:
        raise HTTPException(status_code=404, detail="Video job was not found.")

    cards = generate_extractive_flashcards(job_id, limit=100)["cards"]
    if not cards:
        raise HTTPException(status_code=409, detail="Process lecture audio or slides before building a knowledge graph.")

    concept_counts: dict[str, dict[str, Any]] = {}
    for card in cards:
        term = str(card["answer"]).strip()
        key = term.casefold()
        if not key:
            continue
        node = concept_counts.setdefault(key, {
            "id": "concept-" + hashlib.sha1(key.encode("utf-8")).hexdigest()[:14],
            "label": term,
            "mentions": 0,
            "sources": set(),
            "evidence": [],
        })
        node["mentions"] += 1
        node["sources"].add(card["source"])
        if len(node["evidence"]) < 3:
            node["evidence"].append({
                "timestamp_seconds": card["timestamp_seconds"],
                "source": card["source_label"],
                "text": card["evidence"][:700],
                "frame": card.get("frame"),
            })

    ranked = sorted(concept_counts.values(), key=lambda n: (-n["mentions"], n["label"].casefold()))[:max_concepts]
    selected = {n["label"].casefold(): n for n in ranked}
    evidence_segments: list[dict[str, Any]] = []
    try:
        transcript_path = job_dir / "transcript.json"
        if transcript_path.is_file():
            transcript = json.loads(transcript_path.read_text(encoding="utf-8"))
            for item in transcript.get("segments", []):
                content = str(item.get("text", "")).strip()
                if content:
                    evidence_segments.append({"timestamp_seconds": float(item["start"]), "source": "speech transcript", "text": content})
        ocr_path = job_dir / "ocr.json"
        if ocr_path.is_file():
            ocr = json.loads(ocr_path.read_text(encoding="utf-8"))
            for item in ocr.get("results", []):
                content = str(item.get("text", "")).strip()
                if content:
                    evidence_segments.append({"timestamp_seconds": float(item["timestamp_seconds"]), "source": "slide OCR", "text": content, "frame": item.get("frame")})
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=500, detail="Stored lecture evidence is invalid.") from exc

    edge_map: dict[tuple[str, str], dict[str, Any]] = {}
    for segment in evidence_segments:
        lowered = segment["text"].casefold()
        present = [key for key in selected if re.search(r"(?<!\w)" + re.escape(key) + r"(?!\w)", lowered)]
        present = sorted(set(present))
        for left_index, left in enumerate(present):
            for right in present[left_index + 1:]:
                pair = (left, right)
                edge = edge_map.setdefault(pair, {
                    "id": "edge-" + hashlib.sha1((left + "|" + right).encode("utf-8")).hexdigest()[:14],
                    "source": selected[left]["id"],
                    "target": selected[right]["id"],
                    "relation": "co-mentioned",
                    "evidence": [],
                    "weight": 0,
                })
                edge["weight"] += 1
                if len(edge["evidence"]) < 3:
                    edge["evidence"].append({
                        "timestamp_seconds": segment["timestamp_seconds"],
                        "source": segment["source"],
                        "text": segment["text"][:700],
                        "frame": segment.get("frame"),
                    })

    nodes = [{
        **{key: value for key, value in node.items() if key != "sources"},
        "sources": sorted(node["sources"]),
    } for node in ranked]
    edges = sorted(edge_map.values(), key=lambda e: (-e["weight"], e["id"]))[:200]
    return {
        "job_id": job_id,
        "status": "generated",
        "nodes": nodes,
        "edges": edges,
        "concept_count": len(nodes),
        "relationship_count": len(edges),
        "method": "extractive_term_cooccurrence",
        "cloud_processing": False,
        "limitations": [
            "Concept labels are extracted mechanically from lecture text and may include noisy OCR or speech-recognition terms.",
            "A co-mentioned edge means only that both terms appeared in the same source segment; it does not establish a causal, hierarchical, or semantic relationship.",
            "This first graph covers one lecture only and does not yet merge concepts across documents or learner sessions.",
        ],
    }


@app.get("/api/v1/knowledge-graph")
def build_learner_knowledge_graph(
    max_jobs: int = Query(50, ge=1, le=100),
    max_concepts: int = Query(120, ge=5, le=300),
) -> dict[str, Any]:
    """Aggregate lecture graphs into a learner-wide, provenance-preserving graph.

    Identical normalized labels are merged across lectures. Co-mentioned edges
    are aggregated only from within-lecture evidence; this endpoint does not
    infer relationships merely because concepts occur in different lectures.
    """
    ensure_workspace()
    eligible_job_dirs = sorted(
        (
            path for path in JOB_DIR.iterdir()
            if path.is_dir()
            and len(path.name) == 32
            and all(char in "0123456789abcdef" for char in path.name)
            and any(
                source.is_file() and source.suffix.lower() in ALLOWED_EXTENSIONS
                for source in path.glob("source.*")
            )
        ),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    job_dirs = eligible_job_dirs[:max_jobs]

    merged_nodes: dict[str, dict[str, Any]] = {}
    merged_edges: dict[tuple[str, str], dict[str, Any]] = {}
    processed_jobs: list[str] = []
    skipped_jobs: list[dict[str, str]] = []

    for job_dir in job_dirs:
        try:
            graph = build_lecture_knowledge_graph(job_dir.name, max_concepts=120)
        except HTTPException as exc:
            skipped_jobs.append({
                "job_id": job_dir.name,
                "reason": "lecture_graph_unavailable",
                "detail": str(exc.detail)[:180],
            })
            continue

        processed_jobs.append(job_dir.name)
        local_id_to_key: dict[str, str] = {}
        for node in graph["nodes"]:
            key = str(node["label"]).strip().casefold()
            if not key:
                continue
            local_id_to_key[node["id"]] = key
            merged = merged_nodes.setdefault(key, {
                "id": "concept-" + hashlib.sha1(key.encode("utf-8")).hexdigest()[:14],
                "label": node["label"],
                "lecture_count": 0,
                "mention_count": 0,
                "job_ids": [],
                "sources": set(),
                "evidence": [],
            })
            merged["lecture_count"] += 1
            merged["mention_count"] += int(node.get("mentions", 0))
            merged["job_ids"].append(job_dir.name)
            merged["sources"].update(node.get("sources", []))
            for evidence in node.get("evidence", [])[:3]:
                if len(merged["evidence"]) < 8:
                    merged["evidence"].append({
                        **evidence,
                        "job_id": job_dir.name,
                    })

        for edge in graph["edges"]:
            left = local_id_to_key.get(edge["source"])
            right = local_id_to_key.get(edge["target"])
            if not left or not right or left == right:
                continue
            pair = tuple(sorted((left, right)))
            merged = merged_edges.setdefault(pair, {
                "id": "edge-" + hashlib.sha1((pair[0] + "|" + pair[1]).encode("utf-8")).hexdigest()[:14],
                "source": "concept-" + hashlib.sha1(pair[0].encode("utf-8")).hexdigest()[:14],
                "target": "concept-" + hashlib.sha1(pair[1].encode("utf-8")).hexdigest()[:14],
                "relation": "co-mentioned-within-lecture",
                "lecture_count": 0,
                "weight": 0,
                "job_ids": [],
                "evidence": [],
            })
            merged["lecture_count"] += 1
            merged["weight"] += int(edge.get("weight", 0))
            merged["job_ids"].append(job_dir.name)
            for evidence in edge.get("evidence", [])[:3]:
                if len(merged["evidence"]) < 8:
                    merged["evidence"].append({
                        **evidence,
                        "job_id": job_dir.name,
                    })

    ranked_nodes = sorted(
        merged_nodes.values(),
        key=lambda node: (-node["lecture_count"], -node["mention_count"], node["label"].casefold()),
    )[:max_concepts]
    selected_ids = {node["id"] for node in ranked_nodes}
    nodes = [{
        **node,
        "job_ids": sorted(set(node["job_ids"])),
        "sources": sorted(node["sources"]),
    } for node in ranked_nodes]
    edges = [
        {
            **edge,
            "job_ids": sorted(set(edge["job_ids"])),
        }
        for edge in merged_edges.values()
        if edge["source"] in selected_ids and edge["target"] in selected_ids
    ]
    edges.sort(key=lambda edge: (-edge["lecture_count"], -edge["weight"], edge["id"]))
    edges = edges[:500]

    return {
        "status": "generated",
        "scope": "learner_local_library",
        "processed_lecture_count": len(processed_jobs),
        "available_lecture_count": len(eligible_job_dirs),
        "processed_job_ids": processed_jobs,
        "skipped_lectures": skipped_jobs,
        "concept_count": len(nodes),
        "relationship_count": len(edges),
        "nodes": nodes,
        "edges": edges,
        "method": "cross_lecture_label_merge_and_within_lecture_cooccurrence",
        "cloud_processing": False,
        "limitations": [
            "Concepts are merged by normalized exact text labels; synonyms and translations are not resolved.",
            "A relationship is counted only when both concepts co-occur in the same transcript/OCR segment within a lecture.",
            "A co-mentioned relationship is not evidence of causality, hierarchy, semantic equivalence, or a relationship across lectures.",
            "Only the most recently modified eligible local lecture folders up to max_jobs are considered.",
            "This is an evidence index, not a validated measure of learner knowledge or mastery.",
        ],
    }


@app.get("/api/v1/videos/{job_id}/quiz")
def generate_lecture_quiz(job_id: str, limit: int = Query(10, ge=1, le=50)) -> dict[str, Any]:
    """Build deterministic multiple-choice questions from source-grounded lecture cards."""
    validate_job_id(job_id)
    quiz = _build_lecture_quiz(job_id, limit)
    return {
        "job_id": job_id,
        "status": "generated" if quiz else "insufficient_distinct_answers",
        "question_count": len(quiz),
        "questions": [
            {key: value for key, value in item.items() if key not in {"correct_option_index", "correct_answer"}}
            for item in quiz
        ],
        "generation_method": "extractive_answer_pool",
        "cloud_processing": False,
        "limitation": "Distractors are other extracted terms from the same lecture, not AI-validated alternatives. Review the evidence before using the quiz for assessment.",
    }


@app.post("/api/v1/videos/{job_id}/quiz/attempts")
def submit_quiz_attempt(job_id: str, payload: QuizAttemptRequest) -> dict[str, Any]:
    """Check one selected answer against the locally regenerated source-grounded answer key."""
    validate_job_id(job_id)
    quiz = _build_lecture_quiz(job_id, 100)
    item = next((question for question in quiz if question["quiz_id"] == payload.quiz_id), None)
    if item is None:
        raise HTTPException(status_code=404, detail="Quiz question was not found in this lecture.")
    if payload.selected_option_index >= len(item["options"]):
        raise HTTPException(status_code=422, detail="Selected option is outside this question's choices.")

    is_correct = payload.selected_option_index == item["correct_option_index"]
    attempts_path = JOB_DIR / job_id / "quiz_attempts.json"
    try:
        attempts = json.loads(attempts_path.read_text(encoding="utf-8")) if attempts_path.is_file() else []
        if not isinstance(attempts, list):
            raise ValueError("Quiz attempts must be a JSON list.")
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        raise HTTPException(status_code=500, detail="Saved quiz attempts are invalid.") from exc

    record = {
        "quiz_id": item["quiz_id"],
        "card_id": item["card_id"],
        "selected_option_index": payload.selected_option_index,
        "correct_option_index": item["correct_option_index"],
        "is_correct": is_correct,
        "submitted_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    }
    attempts.append(record)
    attempts_path.write_text(json.dumps(attempts[-1000:], ensure_ascii=False, indent=2), encoding="utf-8")
    return {
        **record,
        "correct_answer": item["correct_answer"],
        "evidence": item["evidence"],
        "source_label": item["source_label"],
        "timestamp_seconds": item["timestamp_seconds"],
        "cloud_processing": False,
    }


@app.get("/api/v1/learning-analytics")
def get_learner_learning_analytics(
    max_jobs: int = Query(50, ge=1, le=100),
    max_concepts: int = Query(100, ge=5, le=300),
) -> dict[str, Any]:
    """Aggregate observed review and quiz signals across local lecture jobs.

    This endpoint reports activity counters and due dates only. It deliberately
    does not convert sparse behavioral data into a mastery or ability score.
    """
    ensure_workspace()
    eligible = sorted(
        (
            path for path in JOB_DIR.iterdir()
            if path.is_dir()
            and len(path.name) == 32
            and all(char in "0123456789abcdef" for char in path.name)
            and any(
                source.is_file() and source.suffix.lower() in ALLOWED_EXTENSIONS
                for source in path.glob("source.*")
            )
        ),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    selected_jobs = eligible[:max_jobs]
    now = datetime.now(timezone.utc)
    concepts: dict[str, dict[str, Any]] = {}
    processed_jobs: list[str] = []
    skipped_jobs: list[dict[str, str]] = []
    totals = {
        "flashcards": 0,
        "review_events": 0,
        "due_flashcards": 0,
        "quiz_attempts": 0,
        "incorrect_quiz_attempts": 0,
    }

    for job_dir in selected_jobs:
        job_id = job_dir.name
        try:
            cards = generate_extractive_flashcards(job_id, limit=100)["cards"]
            review_path = job_dir / "flashcard_reviews.json"
            attempts_path = job_dir / "quiz_attempts.json"
            reviews = json.loads(review_path.read_text(encoding="utf-8")) if review_path.is_file() else {}
            attempts = json.loads(attempts_path.read_text(encoding="utf-8")) if attempts_path.is_file() else []
            if not isinstance(reviews, dict) or not isinstance(attempts, list):
                raise ValueError("Saved learning progress has an invalid shape.")

            card_lookup: dict[str, str] = {}
            for card in cards:
                card_id = str(card["card_id"])
                key = str(card["answer"]).strip().casefold()
                if not key:
                    continue
                card_lookup[card_id] = key
                signal = concepts.setdefault(key, {
                    "concept_id": "concept-" + hashlib.sha1(key.encode("utf-8")).hexdigest()[:14],
                    "label": str(card["answer"]).strip(),
                    "lecture_count": 0,
                    "job_ids": [],
                    "flashcard_count": 0,
                    "review_events": 0,
                    "ratings": {"again": 0, "hard": 0, "good": 0, "easy": 0},
                    "due_flashcards": 0,
                    "quiz_attempts": 0,
                    "incorrect_quiz_attempts": 0,
                    "last_reviewed_at": None,
                })
                signal["flashcard_count"] += 1
                if job_id not in signal["job_ids"]:
                    signal["job_ids"].append(job_id)

            job_due = 0
            job_review_events = 0
            for card_id, state in reviews.items():
                key = card_lookup.get(str(card_id))
                if key is None:
                    continue
                if not isinstance(state, dict):
                    raise ValueError("A saved flashcard review record is invalid.")
                signal = concepts[key]
                rating = state.get("last_rating")
                rating_names = {0: "again", 1: "hard", 2: "good", 3: "easy"}
                if rating in rating_names:
                    signal["ratings"][rating_names[rating]] += 1
                    signal["review_events"] += 1
                    job_review_events += 1
                last_reviewed = state.get("last_reviewed_at")
                if last_reviewed:
                    if not isinstance(last_reviewed, str):
                        raise ValueError("A saved review timestamp is invalid.")
                    if not signal["last_reviewed_at"] or last_reviewed > signal["last_reviewed_at"]:
                        signal["last_reviewed_at"] = last_reviewed
                due_at = state.get("due_at")
                if due_at:
                    parsed_due = datetime.fromisoformat(str(due_at).replace("Z", "+00:00"))
                    if parsed_due.tzinfo is None:
                        parsed_due = parsed_due.replace(tzinfo=timezone.utc)
                    if parsed_due <= now:
                        signal["due_flashcards"] += 1
                        job_due += 1

            job_attempts = 0
            job_incorrect = 0
            for attempt in attempts:
                if not isinstance(attempt, dict):
                    raise ValueError("A saved quiz attempt is invalid.")
                key = card_lookup.get(str(attempt.get("card_id", "")))
                if key is None:
                    continue
                signal = concepts[key]
                signal["quiz_attempts"] += 1
                job_attempts += 1
                if attempt.get("is_correct") is False:
                    signal["incorrect_quiz_attempts"] += 1
                    job_incorrect += 1

            for signal in concepts.values():
                if job_id in signal["job_ids"]:
                    signal["lecture_count"] += 1

            totals["flashcards"] += len(cards)
            totals["review_events"] += job_review_events
            totals["due_flashcards"] += job_due
            totals["quiz_attempts"] += job_attempts
            totals["incorrect_quiz_attempts"] += job_incorrect
            processed_jobs.append(job_id)
        except (HTTPException, OSError, json.JSONDecodeError, TypeError, ValueError, KeyError) as exc:
            skipped_jobs.append({
                "job_id": job_id,
                "reason": "learning_data_unavailable_or_invalid",
                "detail": str(getattr(exc, "detail", exc))[:160],
            })

    ranked = sorted(
        concepts.values(),
        key=lambda item: (
            -item["incorrect_quiz_attempts"],
            -item["due_flashcards"],
            -item["review_events"],
            item["label"].casefold(),
        ),
    )[:max_concepts]
    for item in ranked:
        item["job_ids"] = sorted(item["job_ids"])
        item["signal"] = (
            "repeated_quiz_errors" if item["incorrect_quiz_attempts"] >= 2
            else "quiz_error_recorded" if item["incorrect_quiz_attempts"] > 0
            else "review_due" if item["due_flashcards"] > 0
            else "practice_recorded" if item["review_events"] or item["quiz_attempts"]
            else "no_recorded_practice"
        )

    return {
        "status": "generated",
        "scope": "learner_local_library",
        "processed_lecture_count": len(processed_jobs),
        "available_lecture_count": len(eligible),
        "processed_job_ids": processed_jobs,
        "skipped_lectures": skipped_jobs,
        "summary": totals,
        "concept_count": len(ranked),
        "concepts": ranked,
        "method": "observed_flashcard_reviews_and_quiz_attempts",
        "cloud_processing": False,
        "limitations": [
            "Signals describe recorded review ratings and quiz attempts, not actual understanding or durable retention.",
            "A concept's extracted label may be noisy; inspect its source lecture before drawing conclusions.",
            "No mastery percentage, ability score, or causal diagnosis is inferred.",
            "Only the most recently modified eligible local lecture folders up to max_jobs are considered.",
            "Only the latest saved rating per flashcard is available; rating counts are not a complete event history.",
        ],
    }


@app.get("/api/v1/videos/{job_id}/study-plan")
def get_adaptive_study_plan(
    job_id: str,
    days: int = Query(7, ge=1, le=30),
    minutes_per_day: int = Query(30, ge=10, le=240),
) -> dict[str, Any]:
    """Build a transparent local study plan from due reviews and actual quiz mistakes."""
    validate_job_id(job_id)
    cards = generate_extractive_flashcards(job_id, limit=100)["cards"]
    job_dir = JOB_DIR / job_id
    review_path = job_dir / "flashcard_reviews.json"
    attempts_path = job_dir / "quiz_attempts.json"

    try:
        reviews = json.loads(review_path.read_text(encoding="utf-8")) if review_path.is_file() else {}
        attempts = json.loads(attempts_path.read_text(encoding="utf-8")) if attempts_path.is_file() else []
        if not isinstance(reviews, dict) or not isinstance(attempts, list):
            raise ValueError("Saved learning progress has an invalid shape.")
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        raise HTTPException(status_code=500, detail="Saved learning progress is invalid.") from exc

    now = datetime.now(timezone.utc)
    due_cards: list[dict[str, Any]] = []
    new_cards: list[dict[str, Any]] = []
    for card in cards:
        state = reviews.get(card["card_id"], {})
        if not isinstance(state, dict) or not state.get("due_at"):
            continue
        try:
            due_at = datetime.fromisoformat(str(state["due_at"]).replace("Z", "+00:00"))
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=500, detail="A saved flashcard due date is invalid.") from exc
        if due_at <= now:
            due_cards.append(card)

    reviewed_ids = set(reviews.keys())
    new_cards = [card for card in cards if card["card_id"] not in reviewed_ids]
    failed_quiz_ids = list(dict.fromkeys(
        str(item.get("quiz_id"))
        for item in attempts
        if isinstance(item, dict) and item.get("is_correct") is False and item.get("quiz_id")
    ))
    due_cards.sort(key=lambda card: (0 if card["card_id"] in reviewed_ids else 1, card["timestamp_seconds"]))
    new_cards.sort(key=lambda card: card["timestamp_seconds"])

    daily = []
    for offset in range(days):
        day = now + timedelta(days=offset)
        daily.append({
            "date": day.date().isoformat(),
            "day_number": offset + 1,
            "capacity_minutes": minutes_per_day,
            "estimated_minutes": 0,
            "tasks": [],
        })

    def schedule(kind: str, title: str, items: list[Any], minutes_each: int) -> None:
        cursor = 0
        for day in daily:
            remaining = minutes_per_day - day["estimated_minutes"]
            count = min(len(items) - cursor, remaining // minutes_each)
            if count <= 0:
                continue
            selected = items[cursor:cursor + count]
            day["tasks"].append({
                "kind": kind,
                "title": title,
                "item_count": count,
                "estimated_minutes": count * minutes_each,
                "source_ids": [
                    item["card_id"] if isinstance(item, dict) else item
                    for item in selected
                ],
            })
            day["estimated_minutes"] += count * minutes_each
            cursor += count
            if cursor >= len(items):
                break

    schedule("review_due", "Review due flashcards", due_cards, 2)
    schedule("retry_mistakes", "Retry missed quiz questions", failed_quiz_ids, 4)
    schedule("learn_new", "Learn new flashcards", new_cards, 2)

    scheduled_due = sum(task["item_count"] for day in daily for task in day["tasks"] if task["kind"] == "review_due")
    scheduled_retries = sum(task["item_count"] for day in daily for task in day["tasks"] if task["kind"] == "retry_mistakes")
    scheduled_new = sum(task["item_count"] for day in daily for task in day["tasks"] if task["kind"] == "learn_new")
    return {
        "job_id": job_id,
        "status": "generated",
        "horizon_days": days,
        "minutes_per_day": minutes_per_day,
        "progress": {
            "total_flashcards": len(cards),
            "due_flashcards": len(due_cards),
            "new_flashcards": len(new_cards),
            "missed_quiz_questions": len(failed_quiz_ids),
        },
        "scheduled": {
            "due_flashcards": scheduled_due,
            "quiz_retries": scheduled_retries,
            "new_flashcards": scheduled_new,
        },
        "unscheduled": {
            "due_flashcards": len(due_cards) - scheduled_due,
            "quiz_retries": len(failed_quiz_ids) - scheduled_retries,
            "new_flashcards": len(new_cards) - scheduled_new,
        },
        "days": daily,
        "planning_method": "due_reviews_then_missed_quizzes_then_new_cards",
        "cloud_processing": False,
        "limitation": "This transparent heuristic plan uses saved flashcard reviews and quiz attempts. It is not a validated mastery model and does not infer learning from passive video views.",
    }


@app.get("/api/v1/videos/{job_id}/flashcards/review")
def get_flashcard_review_queue(job_id: str) -> dict[str, Any]:
    """Return source-grounded cards with locally persisted spaced-repetition state."""
    validate_job_id(job_id)
    cards_response = generate_extractive_flashcards(job_id, limit=100)
    cards = cards_response["cards"]
    review_path = JOB_DIR / job_id / "flashcard_reviews.json"
    try:
        reviews = json.loads(review_path.read_text(encoding="utf-8")) if review_path.is_file() else {}
        if not isinstance(reviews, dict):
            raise ValueError("Review state must be a JSON object.")
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        raise HTTPException(status_code=500, detail="Saved flashcard review state is invalid.") from exc

    now = datetime.now(timezone.utc)
    queue = []
    for card in cards:
        state = reviews.get(card["card_id"], {})
        due_at = state.get("due_at") if isinstance(state, dict) else None
        is_due = not due_at
        if due_at:
            try:
                is_due = datetime.fromisoformat(due_at.replace("Z", "+00:00")) <= now
            except (AttributeError, TypeError, ValueError):
                raise HTTPException(status_code=500, detail="A saved flashcard due date is invalid.")
        queue.append({
            **card,
            "review": {
                "repetitions": int(state.get("repetitions", 0)) if isinstance(state, dict) else 0,
                "interval_days": float(state.get("interval_days", 0)) if isinstance(state, dict) else 0,
                "ease_factor": float(state.get("ease_factor", 2.5)) if isinstance(state, dict) else 2.5,
                "due_at": due_at,
                "due": is_due,
                "last_rating": state.get("last_rating") if isinstance(state, dict) else None,
            },
        })
    due_cards = [card for card in queue if card["review"]["due"]]
    return {
        "job_id": job_id,
        "card_count": len(queue),
        "due_count": len(due_cards),
        "cards": due_cards,
        "all_cards": queue,
        "schedule": "local_sm2_inspired_v1",
        "cloud_processing": False,
    }


@app.post("/api/v1/videos/{job_id}/flashcards/review")
def review_flashcard(job_id: str, payload: FlashcardReviewRequest) -> dict[str, Any]:
    """Persist a learner rating and schedule the next local review."""
    validate_job_id(job_id)
    cards_response = generate_extractive_flashcards(job_id, limit=100)
    known_ids = {card["card_id"] for card in cards_response["cards"]}
    if payload.card_id not in known_ids:
        raise HTTPException(status_code=404, detail="Flashcard was not found in this lecture.")
    review_path = JOB_DIR / job_id / "flashcard_reviews.json"
    try:
        reviews = json.loads(review_path.read_text(encoding="utf-8")) if review_path.is_file() else {}
        if not isinstance(reviews, dict):
            raise ValueError("Review state must be a JSON object.")
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        raise HTTPException(status_code=500, detail="Saved flashcard review state is invalid.") from exc

    previous = reviews.get(payload.card_id, {})
    repetitions = int(previous.get("repetitions", 0)) if isinstance(previous, dict) else 0
    interval = float(previous.get("interval_days", 0)) if isinstance(previous, dict) else 0
    ease = float(previous.get("ease_factor", 2.5)) if isinstance(previous, dict) else 2.5
    now = datetime.now(timezone.utc)
    if payload.rating == 0:  # Again
        repetitions = 0
        interval = 0
        due = now + timedelta(minutes=10)
    elif payload.rating == 1:  # Hard
        interval = max(1, interval * 1.2) if interval else 1
        repetitions += 1
        ease = max(1.3, ease - 0.15)
        due = now + timedelta(days=interval)
    elif payload.rating == 2:  # Good
        interval = 1 if repetitions == 0 else 3 if repetitions == 1 else max(1, interval * ease)
        repetitions += 1
        due = now + timedelta(days=interval)
    else:  # Easy
        interval = 4 if repetitions == 0 else max(4, interval * ease * 1.3)
        repetitions += 1
        ease = min(3.0, ease + 0.15)
        due = now + timedelta(days=interval)

    state = {
        "repetitions": repetitions,
        "interval_days": round(interval, 3),
        "ease_factor": round(ease, 3),
        "due_at": due.isoformat().replace("+00:00", "Z"),
        "last_reviewed_at": now.isoformat().replace("+00:00", "Z"),
        "last_rating": payload.rating,
    }
    reviews[payload.card_id] = state
    review_path.write_text(json.dumps(reviews, ensure_ascii=False, indent=2), encoding="utf-8")
    return {
        "job_id": job_id,
        "card_id": payload.card_id,
        "review": state,
        "rating_label": ["again", "hard", "good", "easy"][payload.rating],
        "cloud_processing": False,
    }





def _local_ollama_config() -> tuple[str, str]:
    """Return a loopback-only Ollama endpoint and configured model."""
    provider = os.getenv("AI_STUDENT_LLM_PROVIDER", "none").strip().lower()
    if provider != "ollama":
        raise HTTPException(
            status_code=503,
            detail="Local AI model is not enabled. Set AI_STUDENT_LLM_PROVIDER=ollama to opt in.",
        )
    base_url = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434").strip().rstrip("/")
    parsed = urllib.parse.urlparse(base_url)
    if (
        parsed.scheme != "http"
        or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}
        or parsed.username is not None
        or parsed.password is not None
        or parsed.path not in {"", "/"}
        or parsed.query
        or parsed.fragment
    ):
        raise HTTPException(
            status_code=500,
            detail="Ollama must use a plain HTTP loopback URL for local-only processing.",
        )
    model = os.getenv("OLLAMA_MODEL", "").strip()
    if not model:
        raise HTTPException(
            status_code=503,
            detail="Set OLLAMA_MODEL to the exact model tag installed in your local Ollama instance.",
        )
    return base_url, model


@app.get("/api/v1/llm/status")
def local_llm_status() -> dict[str, Any]:
    """Report configuration only; do not contact any model or cloud service."""
    provider = os.getenv("AI_STUDENT_LLM_PROVIDER", "none").strip().lower()
    if provider != "ollama":
        return {
            "provider": "none",
            "enabled": False,
            "available": False,
            "message": "Local model integration is optional and currently disabled.",
            "cloud_processing": False,
        }
    try:
        base_url, model = _local_ollama_config()
    except HTTPException as exc:
        return {
            "provider": "ollama",
            "enabled": True,
            "available": False,
            "message": str(exc.detail),
            "cloud_processing": False,
        }
    return {
        "provider": "ollama",
        "enabled": True,
        "available": None,
        "base_url": base_url,
        "model": model,
        "message": "Configured for local Ollama. Availability is checked when a study guide is requested.",
        "cloud_processing": False,
    }


@app.post("/api/v1/videos/{job_id}/tutor")
def personal_tutor(job_id: str, payload: TutorRequest) -> dict[str, Any]:
    """Answer lecture questions with a loopback-only model and server-selected evidence."""
    import re

    validate_job_id(job_id)
    question = payload.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Question cannot be blank.")
    job_dir = JOB_DIR / job_id
    if not any(path.is_file() for path in job_dir.glob("source.*")):
        raise HTTPException(status_code=404, detail="Video job was not found.")

    stop_words = {
        "a", "an", "and", "are", "as", "at", "be", "by", "can", "do", "does",
        "for", "from", "how", "i", "in", "is", "it", "of", "on", "or", "that",
        "the", "this", "to", "was", "what", "when", "where", "which", "who",
        "why", "with", "ی", "و", "از", "به", "در", "را", "که", "چی", "چه",
        "چگونه", "چرا", "است", "هست", "برای", "این", "آن", "یک", "های",
    }
    tokens = [t.casefold() for t in re.findall(r"[^\W_]+", question, flags=re.UNICODE)
              if len(t) > 1 and t.casefold() not in stop_words]
    if not tokens:
        raise HTTPException(status_code=400, detail="Please include a meaningful topic word.")

    evidence: list[dict[str, Any]] = []
    try:
        transcript_path = job_dir / "transcript.json"
        if transcript_path.is_file():
            transcript = json.loads(transcript_path.read_text(encoding="utf-8"))
            for index, segment in enumerate(transcript.get("segments", []), start=1):
                content = str(segment.get("text", "")).strip()
                matched = sorted({t for t in tokens if t in content.casefold()})
                if matched:
                    evidence.append({
                        "evidence_id": f"E{len(evidence) + 1}",
                        "source": "speech transcript",
                        "timestamp_seconds": float(segment["start"]),
                        "text": content[:1800],
                        "matched_terms": matched,
                    })
        ocr_path = job_dir / "ocr.json"
        if ocr_path.is_file():
            ocr = json.loads(ocr_path.read_text(encoding="utf-8"))
            for index, item in enumerate(ocr.get("results", []), start=1):
                content = str(item.get("text", "")).strip()
                matched = sorted({t for t in tokens if t in content.casefold()})
                if matched:
                    evidence.append({
                        "evidence_id": f"E{len(evidence) + 1}",
                        "source": "slide OCR",
                        "timestamp_seconds": float(item["timestamp_seconds"]),
                        "text": content[:1800],
                        "frame": item.get("frame"),
                        "matched_terms": matched,
                    })
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=500, detail="Stored lecture evidence is invalid.") from exc

    evidence.sort(key=lambda item: (-len(item["matched_terms"]), item["timestamp_seconds"]))
    evidence = evidence[:8]
    if not evidence:
        raise HTTPException(status_code=409, detail="No matching evidence was found in the processed lecture. No answer was generated.")

    base_url, model = _local_ollama_config()
    sessions_path = job_dir / "tutor_sessions.json"
    try:
        sessions = json.loads(sessions_path.read_text(encoding="utf-8")) if sessions_path.is_file() else {}
        if not isinstance(sessions, dict):
            raise ValueError("Invalid tutor session store")
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        raise HTTPException(status_code=500, detail="Saved tutor sessions are invalid.") from exc

    session_id = payload.session_id or uuid.uuid4().hex
    session = sessions.get(session_id, {"messages": []})
    if not isinstance(session, dict) or not isinstance(session.get("messages", []), list):
        raise HTTPException(status_code=500, detail="Saved tutor session is invalid.")
    history = session.get("messages", [])[-8:]
    evidence_text = "\n".join(
        f"[{item['evidence_id']} | {item['timestamp_seconds']:.1f}s | {item['source']}] {item['text']}"
        for item in evidence
    )
    history_text = "\n".join(
        f"{m.get('role', 'user')}: {str(m.get('content', ''))[:1200]}"
        for m in history if isinstance(m, dict)
    )
    prompt = (
        "You are a careful personal tutor. Answer the learner's latest question using ONLY the "
        "provided lecture evidence and short conversation history. Do not use outside knowledge. "
        "If the evidence does not establish an answer, say exactly what is missing and ask a useful "
        "clarifying question. Explain clearly, define only terms supported by the evidence, and "
        "distinguish transcript from slide OCR. Never invent timestamps, sources, experiments, or facts. "
        "Do not create citations; the application attaches evidence separately. Reply in the same language "
        "as the learner.\n\nCONVERSATION:\n" + history_text +
        "\n\nLECTURE EVIDENCE:\n" + evidence_text +
        "\n\nLATEST QUESTION:\n" + question
    )
    request = urllib.request.Request(
        f"{base_url}/api/generate",
        data=json.dumps({"model": model, "prompt": prompt, "stream": False,
                         "options": {"temperature": 0.1}}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            result = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"Local Ollama returned HTTP {exc.code}.") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise HTTPException(status_code=503, detail="Local Ollama is unavailable. Start it and verify the configured model.") from exc
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise HTTPException(status_code=502, detail="Local Ollama returned an invalid response.") from exc

    answer = str(result.get("response", "")).strip()
    if not answer:
        raise HTTPException(status_code=502, detail="Local tutor model returned an empty answer.")
    now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    messages = history + [
        {"role": "user", "content": question, "created_at": now},
        {"role": "assistant", "content": answer, "created_at": now,
         "evidence_ids": [item["evidence_id"] for item in evidence]},
    ]
    sessions[session_id] = {"messages": messages[-20:], "updated_at": now}
    sessions_path.write_text(json.dumps(sessions, ensure_ascii=False, indent=2), encoding="utf-8")
    return {
        "job_id": job_id,
        "session_id": session_id,
        "answer": answer,
        "evidence": evidence,
        "history": messages[-20:],
        "model": model,
        "provider": "ollama",
        "cloud_processing": False,
        "limitation": "Answers are generated locally from keyword-retrieved lecture excerpts. The model may misinterpret evidence; verify important claims against the cited source moments.",
    }


@app.post("/api/v1/videos/{job_id}/study-guide")
def generate_local_study_guide(job_id: str) -> dict[str, Any]:
    """Generate a source-grounded study guide using an explicitly configured local Ollama model."""
    validate_job_id(job_id)
    job_dir = JOB_DIR / job_id
    source_files = [
        path for path in job_dir.glob("source.*")
        if path.suffix.lower() in ALLOWED_EXTENSIONS
    ] if job_dir.is_dir() else []
    if not source_files:
        raise HTTPException(status_code=404, detail="Video job was not found.")

    base_url, model = _local_ollama_config()
    evidence: list[dict[str, Any]] = []
    try:
        transcript_path = job_dir / "transcript.json"
        if transcript_path.is_file():
            transcript = json.loads(transcript_path.read_text(encoding="utf-8"))
            for segment in transcript.get("segments", []):
                content = str(segment.get("text", "")).strip()
                if content:
                    evidence.append({
                        "timestamp": float(segment["start"]),
                        "source": "speech",
                        "text": content,
                    })
        ocr_path = job_dir / "ocr.json"
        if ocr_path.is_file():
            ocr_output = json.loads(ocr_path.read_text(encoding="utf-8"))
            for item in ocr_output.get("results", []):
                content = str(item.get("text", "")).strip()
                if content:
                    evidence.append({
                        "timestamp": float(item["timestamp_seconds"]),
                        "source": "slide OCR",
                        "text": content,
                    })
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=500,
            detail="Stored transcript or OCR data is invalid and cannot be summarized.",
        ) from exc

    if not evidence:
        raise HTTPException(
            status_code=409,
            detail="Process the lecture audio or slides before generating a study guide.",
        )

    evidence.sort(key=lambda item: item["timestamp"])
    source_lines = []
    remaining = 14000
    for item in evidence:
        seconds = max(0, int(item["timestamp"]))
        timestamp = f"{seconds // 3600:02d}:{(seconds % 3600) // 60:02d}:{seconds % 60:02d}"
        line = f"[{timestamp} | {item['source']}] {item['text']}"
        if len(line) > remaining:
            if remaining > 80:
                source_lines.append(line[:remaining] + " [source excerpt truncated]")
            break
        source_lines.append(line)
        remaining -= len(line) + 1

    prompt = (
        "You are a careful study assistant. Create a useful study guide using ONLY the "
        "lecture evidence below. Do not add outside facts, fill gaps, or invent definitions. "
        "If evidence is incomplete or unclear, say so. Keep speech transcript and slide OCR "
        "distinctions visible. For every substantive claim, append one or more exact source "
        "citations copied from the evidence labels, such as [00:01:20 | speech] or "
        "[00:02:00 | slide OCR]. If a claim cannot be cited, omit it. Do not claim that OCR "
        "text was spoken by the lecturer. Write Markdown with sections: Overview, Key concepts, "
        "Important details, Questions for self-check, and Unclear points to verify. "
        "Make the guide concise and preserve technical terms.\n\n"
        "LECTURE EVIDENCE:\n" + "\n".join(source_lines)
    )
    payload = json.dumps({
        "model": model,
        "prompt": prompt,
        "stream": False,
        "options": {"temperature": 0.2},
    }).encode("utf-8")
    request = urllib.request.Request(
        f"{base_url}/api/generate",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=180) as response:
            result = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Local Ollama returned HTTP {exc.code}. Check the installed model and Ollama logs.",
        ) from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise HTTPException(
            status_code=503,
            detail="Could not reach local Ollama. Start Ollama and verify the configured model is installed.",
        ) from exc
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise HTTPException(
            status_code=502,
            detail="Local Ollama returned an invalid response.",
        ) from exc

    generated = str(result.get("response", "")).strip()
    if not generated:
        raise HTTPException(status_code=502, detail="Local model returned an empty study guide.")
    return {
        "status": "generated",
        "provider": "ollama",
        "model": model,
        "study_guide_markdown": generated,
        "source_count": len(evidence),
        "source_types": ["speech", "slide OCR"],
        "cloud_processing": False,
        "limitation": (
            "This guide is AI-generated from local transcript/OCR evidence. Citations are "
            "model-produced and must be checked against the original lecture; OCR and speech "
            "recognition can contain errors."
        ),
    }
