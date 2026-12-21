from __future__ import annotations

import hashlib
import io
import json
import math
import os
import re
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, HTTPException, Query, UploadFile

router = APIRouter(prefix="/api/v1/documents", tags=["documents"])
DOCUMENTS_DIR = Path(os.getenv("AI_STUDENT_DATA_DIR", "data")).resolve() / "documents"
MAX_DOCUMENT_BYTES = int(os.getenv("AI_STUDENT_MAX_DOCUMENT_MB", "30")) * 1024 * 1024
MAX_DOCUMENT_TEXT = 2_000_000
MAX_ZIP_UNCOMPRESSED = 100 * 1024 * 1024


def _extract_docx(raw: bytes) -> list[dict[str, Any]]:
    from docx import Document

    document = Document(io.BytesIO(raw))
    blocks: list[dict[str, Any]] = []
    for index, paragraph in enumerate(document.paragraphs, start=1):
        text = paragraph.text.strip()
        if text:
            blocks.append({
                "source_type": "paragraph",
                "source_index": index,
                "heading_level": paragraph.style.name if paragraph.style else None,
                "text": text,
            })
    table_index = 0
    for table in document.tables:
        table_index += 1
        for row_index, row in enumerate(table.rows, start=1):
            cells = [cell.text.strip() for cell in row.cells]
            text = " | ".join(value for value in cells if value)
            if text:
                blocks.append({
                    "source_type": "table_row",
                    "source_index": table_index,
                    "row_index": row_index,
                    "text": text,
                })
    return blocks


def _extract_pptx(raw: bytes) -> list[dict[str, Any]]:
    from pptx import Presentation

    presentation = Presentation(io.BytesIO(raw))
    blocks: list[dict[str, Any]] = []
    for slide_number, slide in enumerate(presentation.slides, start=1):
        for shape_index, shape in enumerate(slide.shapes, start=1):
            if getattr(shape, "has_text_frame", False):
                text = "\n".join(
                    paragraph.text.strip()
                    for paragraph in shape.text_frame.paragraphs
                    if paragraph.text.strip()
                )
                if text:
                    blocks.append({
                        "source_type": "slide_text",
                        "source_index": slide_number,
                        "shape_index": shape_index,
                        "text": text,
                    })
            if getattr(shape, "has_table", False):
                for row_index, row in enumerate(shape.table.rows, start=1):
                    cells = [cell.text.strip() for cell in row.cells]
                    row_text = " | ".join(value for value in cells if value)
                    if row_text:
                        blocks.append({
                            "source_type": "slide_table_row",
                            "source_index": slide_number,
                            "shape_index": shape_index,
                            "row_index": row_index,
                            "text": row_text,
                        })
    return blocks


def _validate_zip(raw: bytes) -> None:
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            if sum(item.file_size for item in archive.infolist()) > MAX_ZIP_UNCOMPRESSED:
                raise HTTPException(status_code=413, detail="Expanded document content exceeds the safety limit.")
            names = set(archive.namelist())
            if not ({"[Content_Types].xml"} <= names):
                raise ValueError("Missing Office Open XML content types.")
    except HTTPException:
        raise
    except (OSError, zipfile.BadZipFile, ValueError) as exc:
        raise HTTPException(status_code=422, detail="The uploaded file is not a valid Office Open XML document.") from exc


@router.post("")
async def ingest_document(file: UploadFile = File(...)) -> dict[str, Any]:
    original_name = Path(file.filename or "document").name
    extension = Path(original_name).suffix.lower()
    if extension not in {".docx", ".pptx"}:
        raise HTTPException(status_code=415, detail="Only DOCX and PPTX files are supported by this endpoint.")
    raw = await file.read(MAX_DOCUMENT_BYTES + 1)
    await file.close()
    if not raw:
        raise HTTPException(status_code=400, detail="The uploaded document is empty.")
    if len(raw) > MAX_DOCUMENT_BYTES:
        raise HTTPException(status_code=413, detail="The document exceeds the configured upload limit.")
    if not raw.startswith(b"PK"):
        raise HTTPException(status_code=422, detail="The file does not have a valid Office Open XML container signature.")
    _validate_zip(raw)
    try:
        blocks = _extract_docx(raw) if extension == ".docx" else _extract_pptx(raw)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=422, detail="The Office document could not be parsed.") from exc

    total_chars = 0
    bounded_blocks = []
    for block in blocks:
        remaining = MAX_DOCUMENT_TEXT - total_chars
        if remaining <= 0:
            break
        text = str(block.get("text", ""))[:remaining]
        if text:
            bounded_blocks.append({**block, "text": text})
            total_chars += len(text)
    document_id = uuid.uuid4().hex
    metadata = {
        "document_id": document_id,
        "filename": original_name,
        "format": extension[1:],
        "file_size_bytes": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "block_count": len(bounded_blocks),
        "extracted_characters": total_chars,
        "created_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "extraction_method": "python-docx" if extension == ".docx" else "python-pptx",
        "cloud_processing": False,
        "limitations": [
            "Only document text and table rows are extracted; embedded images, diagrams, audio and video are not OCR-processed.",
            "DOCX paragraph and table order is retained by content type, not reconstructed as a unified visual page layout.",
            "PPTX extraction preserves slide and shape indices; speaker notes and embedded objects are not included.",
        ],
    }
    DOCUMENTS_DIR.mkdir(parents=True, exist_ok=True)
    (DOCUMENTS_DIR / f"{document_id}.json").write_text(
        json.dumps({"metadata": metadata, "blocks": bounded_blocks}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return {"status": "indexed", **metadata}


@router.get("")
def list_documents() -> dict[str, Any]:
    if not DOCUMENTS_DIR.is_dir():
        return {"documents": [], "count": 0, "cloud_processing": False}
    documents = []
    for path in DOCUMENTS_DIR.glob("*.json"):
        try:
            stored = json.loads(path.read_text(encoding="utf-8"))
            metadata = stored.get("metadata")
            if isinstance(metadata, dict):
                documents.append(metadata)
        except (OSError, json.JSONDecodeError):
            continue
    documents.sort(key=lambda item: str(item.get("created_at", "")), reverse=True)
    return {"documents": documents, "count": len(documents), "cloud_processing": False}


def _search_tokens(value: str) -> list[str]:
    """Tokenize Unicode words consistently for local lexical retrieval."""
    return re.findall(r"[^\\W_]+", value.casefold(), flags=re.UNICODE)


@router.get("/search")
def search_documents(
    q: str = Query(..., min_length=2, max_length=120),
    max_results: int = Query(20, ge=1, le=100),
) -> dict[str, Any]:
    query = q.strip()
    query_terms = list(dict.fromkeys(_search_tokens(query)))
    if not query_terms:
        raise HTTPException(status_code=422, detail="Search query must contain at least one searchable word.")

    corpus: list[dict[str, Any]] = []
    if DOCUMENTS_DIR.is_dir():
        for path in DOCUMENTS_DIR.glob("*.json"):
            try:
                stored = json.loads(path.read_text(encoding="utf-8"))
                metadata = stored.get("metadata", {})
                blocks = stored.get("blocks", [])
                if not isinstance(metadata, dict) or not isinstance(blocks, list):
                    continue
                for block in blocks:
                    if not isinstance(block, dict):
                        continue
                    text = str(block.get("text", "")).strip()
                    tokens = _search_tokens(text)
                    if not tokens:
                        continue
                    corpus.append({
                        "metadata": metadata,
                        "block": block,
                        "text": text,
                        "tokens": tokens,
                        "term_frequencies": {term: tokens.count(term) for term in set(tokens)},
                    })
            except (OSError, json.JSONDecodeError, AttributeError, TypeError):
                continue

    if not corpus:
        return {
            "query": query,
            "results": [],
            "count": 0,
            "method": "local_bm25_lexical_search",
            "cloud_processing": False,
            "limitations": ["Search is lexical rather than semantic.", "Only extracted text is searchable; embedded images and speaker notes are excluded."],
        }

    document_count = len(corpus)
    average_length = sum(len(item["tokens"]) for item in corpus) / document_count or 1.0
    document_frequency = {
        term: sum(1 for item in corpus if item["term_frequencies"].get(term, 0) > 0)
        for term in query_terms
    }
    inverse_document_frequency = {
        term: math.log(1.0 + (document_count - frequency + 0.5) / (frequency + 0.5))
        for term, frequency in document_frequency.items()
    }

    ranked: list[tuple[float, dict[str, Any], list[str]]] = []
    k1, b = 1.5, 0.75
    for item in corpus:
        length = len(item["tokens"])
        score = 0.0
        matched_terms = []
        for term in query_terms:
            frequency = item["term_frequencies"].get(term, 0)
            if not frequency:
                continue
            matched_terms.append(term)
            denominator = frequency + k1 * (1.0 - b + b * length / average_length)
            score += inverse_document_frequency[term] * (frequency * (k1 + 1.0)) / denominator
        if score <= 0:
            continue
        ranked.append((score, item, matched_terms))

    ranked.sort(key=lambda entry: (-entry[0], str(entry[1]["metadata"].get("filename", "")).casefold(), int(entry[1]["block"].get("source_index", 0) or 0)))
    results = []
    for score, item, matched_terms in ranked[:max_results]:
        text = item["text"]
        positions = [text.casefold().find(term) for term in matched_terms]
        positions = [position for position in positions if position >= 0]
        position = min(positions) if positions else 0
        left, right = max(0, position - 180), min(len(text), position + 260)
        metadata, block = item["metadata"], item["block"]
        results.append({
            "document_id": metadata.get("document_id"),
            "filename": metadata.get("filename", "document"),
            "format": metadata.get("format"),
            "source_type": block.get("source_type"),
            "source_index": block.get("source_index"),
            "row_index": block.get("row_index"),
            "shape_index": block.get("shape_index"),
            "excerpt": ("…" if left else "") + text[left:right] + ("…" if right < len(text) else ""),
            "match_type": "bm25_lexical",
            "matched_terms": matched_terms,
            "score": round(score, 6),
        })
    return {
        "query": query,
        "results": results,
        "count": len(results),
        "method": "local_bm25_lexical_search",
        "cloud_processing": False,
        "limitations": ["Search is lexical rather than semantic; related concepts without shared terms may not match.", "Only extracted text is searchable; embedded images and speaker notes are excluded."],
    }


@router.get("/{document_id}")
def read_document(document_id: str) -> dict[str, Any]:
    if len(document_id) != 32 or any(char not in "0123456789abcdef" for char in document_id.lower()):
        raise HTTPException(status_code=400, detail="Invalid document ID.")
    path = DOCUMENTS_DIR / f"{document_id}.json"
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Document was not found.")
    try:
        stored = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=500, detail="Stored document is invalid.") from exc
    return {**stored, "cloud_processing": False}
