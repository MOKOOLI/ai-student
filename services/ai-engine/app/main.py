from __future__ import annotations

import hashlib
import io
import json
import math
import os
import re
from datetime import datetime, timedelta, timezone
from functools import lru_cache
import shutil
import stat
import subprocess
import threading
import tempfile
import zipfile
import uuid
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path, PurePosixPath
from typing import Any

from pydantic import BaseModel, Field
from pypdf import PdfReader
from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.responses import PlainTextResponse, StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
from app.document_ingestion import DOCUMENTS_DIR, _read_stored_document, router as document_router
from app.learning_workbench import router as learning_workbench_router

APP_ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = Path(os.getenv("AI_STUDENT_DATA_DIR", str(APP_ROOT / "data"))).resolve()
UPLOAD_DIR = DATA_ROOT / "uploads"
JOB_DIR = DATA_ROOT / "jobs"
RESEARCH_DIR = DATA_ROOT / "research"
MAX_RESEARCH_BYTES = int(os.getenv("AI_STUDENT_MAX_RESEARCH_MB", "50")) * 1024 * 1024
MAX_RESEARCH_PAGES = int(os.getenv("AI_STUDENT_MAX_RESEARCH_PAGES", "300"))
MAX_STORED_RESEARCH_BYTES = 8 * 1024 * 1024
MAX_STORED_VIDEO_ARTIFACT_BYTES = 5 * 1024 * 1024
MAX_RESEARCH_INDEX_DOCUMENTS = 200
MAX_RESEARCH_INDEX_CHARACTERS = 20_000_000
MAX_UPLOAD_BYTES = int(os.getenv("AI_STUDENT_MAX_UPLOAD_MB", "1024")) * 1024 * 1024
SEMANTIC_MODEL_NAME = os.getenv("AI_STUDENT_SEMANTIC_MODEL", "intfloat/multilingual-e5-small")
SEMANTIC_SEARCH_ENABLED = os.getenv("AI_STUDENT_SEMANTIC_SEARCH", "false").strip().lower() in {"1", "true", "yes", "on"}
_RESEARCH_VECTOR_CACHE: tuple[str, list[list[float]]] | None = None
ALLOWED_EXTENSIONS = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v"}

app = FastAPI(
    title="AI Student Local Engine",
    description="Local-first API for multimodal learning workflows.",
    version="0.1.0",
)
app.include_router(document_router)
app.include_router(learning_workbench_router)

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



_RESEARCH_SECTION_HEADINGS = {
    "abstract": "Abstract",
    "introduction": "Introduction",
    "background": "Introduction",
    "methods": "Methods",
    "materials and methods": "Methods",
    "methodology": "Methods",
    "results": "Results",
    "discussion": "Discussion",
    "conclusion": "Conclusion",
    "conclusions": "Conclusion",
    "limitations": "Limitations",
    "references": "References",
}


def extract_research_sections(pages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Detect explicit standalone paper headings while retaining page provenance."""
    sections: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    for page in pages:
        page_number = int(page.get("page_number", 0) or 0)
        for raw_line in str(page.get("text", "")).splitlines():
            line = raw_line.strip()
            normalized = " ".join(line.casefold().replace("&", "and").split())
            heading = _RESEARCH_SECTION_HEADINGS.get(normalized)
            if heading:
                if current is not None:
                    current["text"] = "\n".join(current.pop("_lines")).strip()
                    sections.append(current)
                current = {
                    "heading": heading,
                    "heading_as_found": line,
                    "page_start": page_number,
                    "page_end": page_number,
                    "detection_method": "standalone_heading_heuristic",
                    "_lines": [],
                }
            elif current is not None and line:
                current["_lines"].append(line)
                current["page_end"] = page_number
    if current is not None:
        current["text"] = "\n".join(current.pop("_lines")).strip()
        if current["text"]:
            sections.append(current)
    return [section for section in sections if section.get("text")]


def _research_document_path(document_id: str) -> Path:
    if len(document_id) != 32 or any(char not in "0123456789abcdef" for char in document_id.lower()):
        raise HTTPException(status_code=400, detail="Invalid research document ID.")
    return RESEARCH_DIR / document_id / "document.json"


def _load_research_document(document_id: str) -> dict[str, Any]:
    path = _research_document_path(document_id)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Research document was not found.")
    try:
        if path.stat().st_size > MAX_STORED_RESEARCH_BYTES:
            raise HTTPException(status_code=500, detail="Stored research document exceeds the safety limit.")
        stored = json.loads(path.read_text(encoding="utf-8"))
    except HTTPException:
        raise
    except (OSError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise HTTPException(status_code=500, detail="Stored research document is invalid.") from exc
    if not isinstance(stored, dict) or not isinstance(stored.get("metadata"), dict):
        raise HTTPException(status_code=500, detail="Stored research document has invalid metadata.")
    pages, sections = stored.get("pages"), stored.get("sections", [])
    if not isinstance(pages, list) or len(pages) > MAX_RESEARCH_PAGES or not isinstance(sections, list) or len(sections) > 2_000:
        raise HTTPException(status_code=500, detail="Stored research document has invalid page or section data.")
    total_characters = 0
    for page in pages:
        if not isinstance(page, dict) or not isinstance(page.get("text", ""), str):
            raise HTTPException(status_code=500, detail="Stored research page data is invalid.")
        total_characters += len(page.get("text", ""))
        if total_characters > 2_000_000:
            raise HTTPException(status_code=500, detail="Stored research text exceeds the safety limit.")
    if any(not isinstance(section, dict) or not isinstance(section.get("text", ""), str) for section in sections):
        raise HTTPException(status_code=500, detail="Stored research sections are invalid.")
    return stored


def _validate_research_selection(document_ids: str) -> list[str]:
    ids = [item.strip() for item in document_ids.split(",") if item.strip()]
    if not 2 <= len(ids) <= 10:
        raise HTTPException(status_code=422, detail="Select between 2 and 10 research documents.")
    for document_id in ids:
        if len(document_id) != 32 or any(char not in "0123456789abcdef" for char in document_id.lower()):
            raise HTTPException(status_code=400, detail="One or more research document IDs are invalid.")
    return ids


def _research_sentences(text: str) -> list[str]:
    import re
    return [part.strip() for part in re.split(r"(?<=[.!?])\s+", text) if part.strip()]


def _research_evidence_item(sentence: str, section: dict[str, Any], pages: list[dict[str, Any]]) -> dict[str, Any]:
    import re
    normalized = lambda value: " ".join(re.findall(r"\w+", value.casefold()))
    needle = normalized(sentence)
    match = next((page for page in pages if needle and needle in normalized(str(page.get("text", "")))), None)
    item = {
        "section": section.get("heading"),
        "page_start": int(section.get("page_start", 1) or 1),
        "page_end": int(section.get("page_end", section.get("page_start", 1)) or 1),
        "text": sentence,
    }
    if match is not None:
        item["page_start"] = item["page_end"] = int(match.get("page_number", item["page_start"]))
        item["page_match_method"] = "exact_normalized_text_match"
    else:
        item["page_match_method"] = "section_range_fallback"
    return item


def _build_research_evidence_matrix(document: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    import re
    patterns = {
        "study_design": r"\b(prospective|retrospective|randomi[sz]ed|cohort|case[- ]control|cross[- ]sectional|phase [1-4]|systematic review|meta-analysis)\b",
        "population": r"\b(patients?|participants?|subjects?|children|adults|donors?|recipients?)\b",
        "intervention": r"\b(received|treated|infusion|administered|transplantation|therapy|intervention|cells? were)\b",
        "comparator": r"\b(control group|placebo|standard of care|comparator|compared with|versus|\bvs\.?)\b",
        "outcomes": r"\b(primary endpoint|secondary endpoint|overall response|progression[- ]free survival|overall survival|event[- ]free survival|adverse events?|outcome)\b",
        "results": r"\b(hazard ratio|confidence interval|increased|decreased|improved|reduced|response rate|survival|viability)\b",
        "limitations": r"\b(limitation|small sample|single[- ]center|single[- ]centre|bias|underpowered|however)\b",
    }
    matrix: dict[str, list[dict[str, Any]]] = {}
    pages = document.get("pages", []) if isinstance(document.get("pages", []), list) else []
    for section in document.get("sections", []) if isinstance(document.get("sections", []), list) else []:
        if not isinstance(section, dict):
            continue
        for sentence in _research_sentences(str(section.get("text", ""))):
            for category, pattern in patterns.items():
                if re.search(pattern, sentence, flags=re.IGNORECASE):
                    matrix.setdefault(category, []).append(_research_evidence_item(sentence, section, pages))
    return matrix


@app.post("/api/v1/research/documents")
async def ingest_research_document(file: UploadFile = File(...)) -> dict[str, Any]:
    filename = Path(file.filename or "research.pdf").name
    if Path(filename).suffix.lower() != ".pdf":
        await file.close()
        raise HTTPException(status_code=415, detail="Only PDF research documents are supported.")
    raw = await file.read(MAX_RESEARCH_BYTES + 1)
    await file.close()
    if not raw:
        raise HTTPException(status_code=400, detail="The uploaded PDF is empty.")
    if len(raw) > MAX_RESEARCH_BYTES:
        raise HTTPException(status_code=413, detail="The PDF exceeds the configured upload limit.")
    if not raw.startswith(b"%PDF-"):
        raise HTTPException(status_code=422, detail="The uploaded file does not have a valid PDF signature.")
    try:
        reader = PdfReader(io.BytesIO(raw), strict=False)
        if getattr(reader, "is_encrypted", False):
            raise HTTPException(status_code=422, detail="Encrypted PDFs are not supported.")
        page_count = len(reader.pages)
        if page_count > MAX_RESEARCH_PAGES:
            raise HTTPException(status_code=413, detail="The PDF exceeds the configured page limit.")
        pages = []
        for page_number, page in enumerate(reader.pages, start=1):
            extracted = page.extract_text() or ""
            extracted = str(extracted).strip()
            pages.append({
                "page_number": page_number,
                "text": extracted,
                "character_count": len(extracted),
                "extraction_status": "text_extracted" if extracted else "no_text_detected",
            })
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=422, detail="The PDF could not be parsed.") from exc
    searchable_pages = sum(1 for page in pages if page["text"])
    document_id = uuid.uuid4().hex
    metadata = {
        "document_id": document_id,
        "filename": filename,
        "format": "pdf",
        "file_size_bytes": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "page_count": page_count,
        "searchable_pages": searchable_pages,
        "scanned_or_empty_pages": page_count - searchable_pages,
        "created_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "extraction_method": "pypdf",
        "cloud_processing": False,
    }
    document = {
        "metadata": metadata,
        "pages": pages,
        "sections": extract_research_sections(pages),
        "limitations": [
            "Text extraction does not OCR scanned or image-only pages.",
            "Section headings are detected heuristically and may not match nonstandard paper layouts.",
            "Extracted text and evidence categories require verification against the original PDF.",
        ],
    }
    directory = RESEARCH_DIR / document_id
    directory.mkdir(parents=True, exist_ok=False)
    _write_json_atomically(directory / "document.json", document, error_detail="Could not safely save the indexed research document.")
    return {"status": "indexed", **metadata}


@app.get("/api/v1/research/documents")
def list_research_documents() -> dict[str, Any]:
    documents = []
    if RESEARCH_DIR.is_dir():
        paths = sorted(RESEARCH_DIR.glob("*/document.json"), key=lambda item: item.parent.name)[:MAX_RESEARCH_INDEX_DOCUMENTS]
        for path in paths:
            try:
                documents.append(_load_research_document(path.parent.name)["metadata"])
            except HTTPException:
                continue
    documents.sort(key=lambda item: str(item.get("created_at", "")), reverse=True)
    return {"documents": documents, "count": len(documents), "cloud_processing": False}


@app.get("/api/v1/research/documents/{document_id}")
def read_research_document(document_id: str) -> dict[str, Any]:
    return {**_load_research_document(document_id), "cloud_processing": False}


@lru_cache(maxsize=1)
def _load_research_embedding_model() -> Any:
    from fastembed import TextEmbedding
    return TextEmbedding(model_name=SEMANTIC_MODEL_NAME)


def _semantic_search_scores(query: str, corpus: list[dict[str, Any]]) -> tuple[list[float] | None, str | None]:
    global _RESEARCH_VECTOR_CACHE
    if not SEMANTIC_SEARCH_ENABLED:
        return None, "disabled_by_configuration"
    try:
        model = _load_research_embedding_model()
        digest = hashlib.sha256()
        for item in corpus:
            digest.update(str(item.get("document_id", "")).encode("utf-8"))
            digest.update(b"zero")
            digest.update(str(item.get("location", "")).encode("utf-8"))
            digest.update(b"zero")
            digest.update(str(item.get("text", "")).encode("utf-8"))
        fingerprint = digest.hexdigest()
        if _RESEARCH_VECTOR_CACHE is None or _RESEARCH_VECTOR_CACHE[0] != fingerprint:
            vectors = [[float(value) for value in vector] for vector in model.embed([f"passage: {item['text']}" for item in corpus])]
            if len(vectors) != len(corpus):
                return None, "embedding_count_mismatch"
            _RESEARCH_VECTOR_CACHE = (fingerprint, vectors)
        query_vector = [float(value) for value in next(iter(model.query_embed(f"query: {query}")))]
        scores = []
        for vector in _RESEARCH_VECTOR_CACHE[1]:
            if len(vector) != len(query_vector):
                return None, "embedding_dimension_mismatch"
            dot = sum(a * b for a, b in zip(query_vector, vector))
            qnorm = math.sqrt(sum(value * value for value in query_vector))
            vnorm = math.sqrt(sum(value * value for value in vector))
            scores.append(dot / (qnorm * vnorm) if qnorm and vnorm else 0.0)
        return scores, None
    except ImportError:
        return None, "optional_fastembed_dependency_missing"
    except Exception as exc:
        return None, f"local_embedding_unavailable:{type(exc).__name__}"


@app.get("/api/v1/research/search")
def search_research_documents(
    q: str = Query(..., min_length=2, max_length=120),
    max_results: int = Query(20, ge=1, le=100),
    mode: str = Query("bm25", pattern="^(bm25|hybrid)$"),
) -> dict[str, Any]:
    """Search extracted PDF and Office text with BM25 and optional local semantic reranking."""
    query = q.strip()
    query_terms = list(dict.fromkeys(re.findall(r"[^\W_]+", query.casefold(), flags=re.UNICODE)))
    if not query_terms:
        raise HTTPException(status_code=422, detail="Search query must contain at least one searchable word.")

    corpus: list[dict[str, Any]] = []
    indexed_characters = 0
    if RESEARCH_DIR.is_dir():
        paths = sorted(RESEARCH_DIR.glob("*/document.json"), key=lambda item: item.parent.name)[:MAX_RESEARCH_INDEX_DOCUMENTS]
        for path in paths:
            try:
                stored = _load_research_document(path.parent.name)
                metadata = stored["metadata"]
                sections = stored.get("sections", [])
                for page in stored["pages"]:
                    content = page.get("text", "").strip()
                    if indexed_characters + len(content) > MAX_RESEARCH_INDEX_CHARACTERS:
                        break
                    indexed_characters += len(content)
                    tokens = re.findall(r"[^\W_]+", content.casefold(), flags=re.UNICODE)
                    if not tokens:
                        continue
                    page_number = int(page.get("page_number", 1) or 1)
                    section_name = next((
                        str(section.get("heading")) for section in sections
                        if isinstance(section, dict)
                        and int(section.get("page_start", 1) or 1) <= page_number
                        <= int(section.get("page_end", section.get("page_start", 1)) or 1)
                    ), None)
                    corpus.append({
                        "document_id": metadata.get("document_id", path.parent.name),
                        "filename": metadata.get("filename", "research.pdf"),
                        "format": "pdf",
                        "source_type": "research_pdf",
                        "location": f"page {page_number}",
                        "page_number": page_number,
                        "section": section_name,
                        "office_source_type": None,
                        "source_index": None,
                        "row_index": None,
                        "shape_index": None,
                        "text": content,
                        "tokens": tokens,
                    })
                    if len(corpus) >= 10000:
                        break
            except (OSError, json.JSONDecodeError, AttributeError, TypeError, ValueError, HTTPException):
                continue
            if len(corpus) >= 10000:
                break

    if len(corpus) < 10000 and DOCUMENTS_DIR.is_dir():
        for path in sorted(DOCUMENTS_DIR.glob("*.json"), key=lambda item: item.name)[:500]:
            try:
                stored = _read_stored_document(path)
                metadata, blocks = stored["metadata"], stored["blocks"]
                for block in blocks:
                    content = block.get("text", "").strip()
                    if indexed_characters + len(content) > MAX_RESEARCH_INDEX_CHARACTERS:
                        break
                    indexed_characters += len(content)
                    tokens = re.findall(r"[^\W_]+", content.casefold(), flags=re.UNICODE)
                    if not tokens:
                        continue
                    source_type = str(block.get("source_type", ""))
                    source_index = block.get("source_index")
                    row_index = block.get("row_index")
                    shape_index = block.get("shape_index")
                    if source_type == "paragraph":
                        location = f"paragraph {source_index or '—'}"
                    elif source_type == "table_row":
                        location = f"table {source_index or '—'}, row {row_index or '—'}"
                    elif source_type == "slide_text":
                        location = f"slide {source_index or '—'}, shape {shape_index or '—'}"
                    elif source_type == "slide_table_row":
                        location = f"slide {source_index or '—'}, shape {shape_index or '—'}, row {row_index or '—'}"
                    else:
                        location = "Office document block"
                    corpus.append({
                        "document_id": metadata.get("document_id", path.stem),
                        "filename": metadata.get("filename", path.stem),
                        "format": metadata.get("format", Path(str(metadata.get("filename", path.name))).suffix.lstrip(".").lower()),
                        "source_type": "office_document",
                        "location": location,
                        "page_number": None,
                        "section": block.get("heading_level"),
                        "office_source_type": source_type,
                        "source_index": source_index,
                        "row_index": row_index,
                        "shape_index": shape_index,
                        "text": content,
                        "tokens": tokens,
                    })
                    if len(corpus) >= 10000:
                        break
            except (OSError, json.JSONDecodeError, AttributeError, TypeError, ValueError, HTTPException):
                continue
            if len(corpus) >= 10000:
                break

    if not corpus:
        return {
            "query": query, "results": [], "count": 0,
            "method": "local_bm25_hybrid_library_search",
            "corpus_units": 0, "cloud_processing": False,
            "limitations": [
                "BM25 is lexical retrieval, not semantic or embedding-based retrieval.",
                "Only extracted text is searchable; scanned PDF images, embedded Office images and speaker notes are excluded.",
            ],
        }

    for item in corpus:
        frequencies: dict[str, int] = {}
        for token in item["tokens"]:
            frequencies[token] = frequencies.get(token, 0) + 1
        item["term_frequencies"] = frequencies
    corpus_size = len(corpus)
    average_length = sum(len(item["tokens"]) for item in corpus) / corpus_size or 1.0
    document_frequency = {
        term: sum(1 for item in corpus if item["term_frequencies"].get(term, 0) > 0)
        for term in query_terms
    }
    inverse_document_frequency = {
        term: math.log(1.0 + (corpus_size - frequency + 0.5) / (frequency + 0.5))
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
        if query.casefold() in item["text"].casefold():
            score *= 1.15
        ranked.append((score, item, matched_terms))

    ranked.sort(key=lambda entry: (
        -entry[0],
        str(entry[1]["filename"]).casefold(),
        str(entry[1]["location"]),
    ))
    semantic_scores: list[float] | None = None
    semantic_fallback_reason: str | None = None
    retrieval_mode = "bm25"
    hybrid_ranked = []
    if mode == "hybrid":
        semantic_scores, semantic_fallback_reason = _semantic_search_scores(query, corpus)
        if semantic_scores is not None:
            retrieval_mode = "hybrid_bm25_semantic_rrf"
            bm25_rank = {id(item): rank for rank, (_, item, _) in enumerate(ranked, start=1)}
            semantic_order = sorted(range(len(corpus)), key=lambda i: -semantic_scores[i])
            semantic_rank = {index: rank for rank, index in enumerate(semantic_order, start=1)}
            bm25_values = {id(item): score for score, item, _ in ranked}
            matched_values = {id(item): terms for _, item, terms in ranked}
            for index, item in enumerate(corpus):
                lexical_rank = bm25_rank.get(id(item), len(corpus) + index + 1)
                fused = 1.0 / (60 + lexical_rank) + 1.0 / (60 + semantic_rank[index])
                hybrid_ranked.append((fused, item, matched_values.get(id(item), []), semantic_scores[index], bm25_values.get(id(item), 0.0)))
            hybrid_ranked.sort(key=lambda entry: -entry[0])
    if retrieval_mode == "hybrid_bm25_semantic_rrf":
        selected = hybrid_ranked[:max_results]
    else:
        selected = [(score, item, terms, None, score) for score, item, terms in ranked[:max_results]]
    results = []
    for score, item, matched_terms, semantic_score, bm25_score in selected:
        content = item["text"]
        positions = [content.casefold().find(term) for term in matched_terms]
        positions = [position for position in positions if position >= 0]
        position = min(positions) if positions else 0
        left, right = max(0, position - 180), min(len(content), position + 260)
        results.append({
            "document_id": item["document_id"],
            "filename": item["filename"],
            "format": item["format"],
            "source_type": item["source_type"],
            "page_number": item["page_number"],
            "section": item["section"],
            "office_source_type": item["office_source_type"],
            "source_index": item["source_index"],
            "row_index": item["row_index"],
            "shape_index": item["shape_index"],
            "evidence_location": item["location"],
            "excerpt": ("…" if left else "") + content[left:right] + ("…" if right < len(content) else ""),
            "match_count_on_page": len(matched_terms),
            "matched_terms": matched_terms,
            "score": round(score, 6),
            "bm25_score": round(bm25_score, 6),
            "semantic_score": round(semantic_score, 6) if semantic_score is not None else None,
            "match_type": "hybrid_semantic" if semantic_score is not None else "bm25_lexical",
        })
    return {
        "query": query,
        "results": results,
        "count": len(results),
        "corpus_units": corpus_size,
        "method": "local_bm25_hybrid_library_search",
        "retrieval_mode": retrieval_mode,
        "semantic_enabled": semantic_scores is not None,
        "semantic_model": SEMANTIC_MODEL_NAME if semantic_scores is not None else None,
        "semantic_fallback_reason": semantic_fallback_reason,
        "cloud_processing": False,
        "limitations": [
            "BM25 is lexical retrieval, not semantic or embedding-based retrieval; related concepts without shared terms may not match.",
            "Only extracted text is searchable; scanned PDF images, embedded Office images and speaker notes are excluded.",
            "Scores rank matches within this indexed corpus and are not probabilities or measures of scientific evidence quality.",
        ],
    }


@app.get("/api/v1/research/compare")
def compare_research_documents(document_ids: str = Query(...)) -> dict[str, Any]:
    ids = _validate_research_selection(document_ids)
    documents = []
    for document_id in ids:
        stored = _load_research_document(document_id)
        sections_by_heading: dict[str, list[dict[str, Any]]] = {}
        for section in stored.get("sections", []):
            sections_by_heading.setdefault(str(section.get("heading", "Other")), []).append(section)
        documents.append({
            "document_id": document_id,
            "filename": stored.get("metadata", {}).get("filename", "research.pdf"),
            "sections": sections_by_heading,
        })
    return {
        "document_count": len(documents),
        "documents": documents,
        "limitations": ["This comparison aligns extracted sections only; it does not judge study quality or synthesize scientific conclusions."],
        "cloud_processing": False,
    }


@app.get("/api/v1/research/evidence-matrix/{document_id}")
def research_evidence_matrix(document_id: str) -> dict[str, Any]:
    stored = _load_research_document(document_id)
    matrix = _build_research_evidence_matrix(stored)
    metadata = stored.get("metadata", {})
    limitations = [
        "These are keyword-triggered excerpts, not validated study annotations.",
        "Absent fields indicate that no matching text was detected; an absent field is not proof that the information is absent from the paper.",
        "Page numbers use exact normalized text matching when possible; otherwise section page ranges are used.",
    ]
    return {
        "document_id": document_id,
        "filename": metadata.get("filename", "research.pdf"),
        "matrix": matrix,
        "evidence_count": sum(len(items) for items in matrix.values()),
        "limitations": limitations,
        "cloud_processing": False,
    }


@app.get("/api/v1/research/evidence-compare")
def compare_research_evidence(document_ids: str = Query(...)) -> dict[str, Any]:
    ids = _validate_research_selection(document_ids)
    categories: dict[str, list[dict[str, Any]]] = {}
    for document_id in ids:
        stored = _load_research_document(document_id)
        metadata = stored.get("metadata", {})
        matrix = _build_research_evidence_matrix(stored)
        for category, items in matrix.items():
            for item in items:
                categories.setdefault(category, []).append({
                    **item,
                    "document_id": document_id,
                    "filename": metadata.get("filename", "research.pdf"),
                })
    return {
        "document_count": len(ids),
        "evidence_count": sum(len(items) for items in categories.values()),
        "categories": categories,
        "limitations": [
            "Evidence excerpts remain separate by document; No pooled effect or combined scientific conclusion is calculated.",
            "Keyword categories are not validated study annotations.",
        ],
        "cloud_processing": False,
    }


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


MAX_BACKUP_FILES = 5_000
MAX_BACKUP_BYTES = 2 * 1024 * 1024 * 1024
_BACKUP_EXCLUDED_DIRS = {"__pycache__", ".cache", "cache", "tmp", "temp"}


def _backup_file_inventory() -> list[tuple[Path, str, int]]:
    """Return safe, bounded regular files below the local data root."""
    root = DATA_ROOT.resolve()
    if not root.exists():
        return []
    inventory: list[tuple[Path, str, int]] = []
    total_bytes = 0
    for candidate in sorted(root.rglob("*")):
        if candidate.is_symlink() or not candidate.is_file():
            continue
        relative = candidate.relative_to(root)
        if any(part in _BACKUP_EXCLUDED_DIRS or part.startswith(".") for part in relative.parts):
            continue
        if candidate.name.endswith((".tmp", ".lock")):
            continue
        resolved = candidate.resolve()
        if not resolved.is_relative_to(root):
            continue
        size = candidate.stat().st_size
        if len(inventory) >= MAX_BACKUP_FILES:
            raise HTTPException(status_code=413, detail="Local backup contains too many files; reduce the data set and retry.")
        if total_bytes + size > MAX_BACKUP_BYTES:
            raise HTTPException(status_code=413, detail="Local backup exceeds the 2 GiB safety limit.")
        inventory.append((candidate, "data/" + relative.as_posix(), size))
        total_bytes += size
    return inventory


def _backup_archive_stream(inventory: list[tuple[Path, str, int]]):
    """Build a temporary ZIP and stream it without retaining a backup in app data."""
    with tempfile.TemporaryDirectory(prefix="ai-student-backup-") as temporary_dir:
        archive_path = Path(temporary_dir) / "ai-student-backup.zip"
        manifest_files: list[dict[str, Any]] = []
        with zipfile.ZipFile(archive_path, mode="w", compression=zipfile.ZIP_STORED, allowZip64=True) as archive:
            for source, archive_name, expected_size in inventory:
                resolved_source = source.resolve()
                if source.is_symlink() or not resolved_source.is_relative_to(DATA_ROOT.resolve()):
                    raise RuntimeError("A local data path changed while the backup was being created.")
                digest = hashlib.sha256()
                written = 0
                with resolved_source.open("rb") as input_file, archive.open(archive_name, "w") as output_file:
                    while True:
                        chunk = input_file.read(1024 * 1024)
                        if not chunk:
                            break
                        written += len(chunk)
                        if written > expected_size or written > MAX_BACKUP_BYTES:
                            raise RuntimeError("A local data file changed while the backup was being created.")
                        digest.update(chunk)
                        output_file.write(chunk)
                if written != expected_size:
                    raise RuntimeError("A local data file changed while the backup was being created.")
                manifest_files.append({
                    "path": archive_name,
                    "size_bytes": written,
                    "sha256": digest.hexdigest(),
                })
            manifest = {
                "format": "ai-student-local-backup",
                "format_version": 1,
                "created_at": datetime.now(timezone.utc).isoformat(),
                "file_count": len(manifest_files),
                "total_size_bytes": sum(item["size_bytes"] for item in manifest_files),
                "files": manifest_files,
                "restore_note": "This archive is an export only. Review its contents before any manual restore.",
            }
            archive.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
        with archive_path.open("rb") as completed:
            while True:
                chunk = completed.read(1024 * 1024)
                if not chunk:
                    break
                yield chunk


@app.get("/api/v1/data/backup")
def download_local_data_backup() -> StreamingResponse:
    """Export local learning data as a bounded, checksummed ZIP archive."""
    inventory = _backup_file_inventory()
    headers = {
        "Content-Disposition": 'attachment; filename="ai-student-local-backup.zip"',
        "Cache-Control": "no-store, max-age=0",
        "Pragma": "no-cache",
        "X-Content-Type-Options": "nosniff",
    }
    return StreamingResponse(
        _backup_archive_stream(inventory),
        media_type="application/zip",
        headers=headers,
    )


MAX_BACKUP_ARCHIVE_BYTES = MAX_BACKUP_BYTES + 16 * 1024 * 1024
MAX_BACKUP_MANIFEST_BYTES = 8 * 1024 * 1024
_BACKUP_RESTORE_LOCK = threading.Lock()
_WINDOWS_RESERVED_NAMES = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{index}" for index in range(1, 10)),
    *(f"LPT{index}" for index in range(1, 10)),
}


def _validated_backup_entries(archive: zipfile.ZipFile) -> tuple[dict[str, Any], list[tuple[zipfile.ZipInfo, str, int, str]]]:
    infos = archive.infolist()
    if len(infos) < 1 or len(infos) > MAX_BACKUP_FILES + 1:
        raise HTTPException(status_code=422, detail="Backup archive has an invalid number of entries.")
    names = [info.filename for info in infos]
    if len(names) != len(set(names)) or names.count("manifest.json") != 1:
        raise HTTPException(status_code=422, detail="Backup archive contains duplicate paths or no unique manifest.")
    manifest_info = next(info for info in infos if info.filename == "manifest.json")
    manifest_mode = (manifest_info.external_attr >> 16) & 0xFFFF
    if (
        manifest_info.file_size > MAX_BACKUP_MANIFEST_BYTES
        or manifest_info.flag_bits & 0x1
        or manifest_info.is_dir()
        or stat.S_IFMT(manifest_mode) not in {0, stat.S_IFREG}
        or manifest_info.compress_type not in {zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED}
    ):
        raise HTTPException(status_code=422, detail="Backup manifest is too large, encrypted, linked or unsupported.")
    try:
        with archive.open(manifest_info, "r") as source:
            manifest_bytes = source.read(MAX_BACKUP_MANIFEST_BYTES + 1)
        if len(manifest_bytes) > MAX_BACKUP_MANIFEST_BYTES:
            raise HTTPException(status_code=422, detail="Backup manifest exceeds the safety limit.")
        manifest = json.loads(manifest_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError, zipfile.BadZipFile, RuntimeError) as exc:
        raise HTTPException(status_code=422, detail="Backup manifest is invalid or corrupted.") from exc
    if not isinstance(manifest, dict) or manifest.get("format") != "ai-student-local-backup" or type(manifest.get("format_version")) is not int or manifest.get("format_version") != 1:
        raise HTTPException(status_code=422, detail="Unsupported backup format or version.")
    entries = manifest.get("files")
    if not isinstance(entries, list) or len(entries) > MAX_BACKUP_FILES:
        raise HTTPException(status_code=422, detail="Backup manifest has an invalid file list.")
    if type(manifest.get("file_count")) is not int or manifest["file_count"] != len(entries):
        raise HTTPException(status_code=422, detail="Backup manifest file count does not match.")
    if type(manifest.get("total_size_bytes")) is not int or manifest["total_size_bytes"] < 0:
        raise HTTPException(status_code=422, detail="Backup manifest total size is invalid.")
    if manifest["total_size_bytes"] > MAX_BACKUP_BYTES:
        raise HTTPException(status_code=413, detail="Backup expands beyond the 2 GiB safety limit.")

    info_by_name = {info.filename: info for info in infos if info.filename != "manifest.json"}
    if len(info_by_name) != len(entries):
        raise HTTPException(status_code=422, detail="Backup contains files not declared in its manifest.")
    validated: list[tuple[zipfile.ZipInfo, str, int, str]] = []
    seen_paths: set[str] = set()
    total_size = 0
    for item in entries:
        if not isinstance(item, dict):
            raise HTTPException(status_code=422, detail="Backup manifest contains an invalid file entry.")
        name = item.get("path")
        size = item.get("size_bytes")
        digest = item.get("sha256")
        if not isinstance(name, str) or len(name) > 1024 or not name.startswith("data/") or "\\" in name:
            raise HTTPException(status_code=422, detail="Backup contains an unsafe file path.")
        relative = PurePosixPath(name)
        parts = relative.parts
        if relative.is_absolute() or relative.as_posix() != name or len(parts) < 2 or parts[0] != "data" or any(part in {"", ".", ".."} for part in parts):
            raise HTTPException(status_code=422, detail="Backup contains a path traversal attempt.")
        for part in parts[1:]:
            if part.endswith((".", " ")) or ":" in part or any(ord(char) < 32 for char in part):
                raise HTTPException(status_code=422, detail="Backup contains a path not portable to Windows.")
            if part.split(".", 1)[0].upper() in _WINDOWS_RESERVED_NAMES:
                raise HTTPException(status_code=422, detail="Backup contains a reserved Windows path.")
        folded = "/".join(parts).casefold()
        if folded in seen_paths:
            raise HTTPException(status_code=422, detail="Backup contains case-insensitive duplicate paths.")
        seen_paths.add(folded)
        if type(size) is not int or size < 0 or not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise HTTPException(status_code=422, detail="Backup manifest contains invalid size or checksum metadata.")
        info = info_by_name.get(name)
        if info is None or info.is_dir() or info.file_size != size or info.flag_bits & 0x1:
            raise HTTPException(status_code=422, detail="Backup archive entries do not match the manifest.")
        unix_mode = (info.external_attr >> 16) & 0xFFFF
        if stat.S_IFMT(unix_mode) not in {0, stat.S_IFREG}:
            raise HTTPException(status_code=422, detail="Backup archive contains a link or non-regular file.")
        if info.compress_type not in {zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED}:
            raise HTTPException(status_code=422, detail="Backup archive uses an unsupported compression method.")
        total_size += size
        if total_size > MAX_BACKUP_BYTES:
            raise HTTPException(status_code=413, detail="Backup expands beyond the 2 GiB safety limit.")
        validated.append((info, name, size, digest))
    for folded_path in seen_paths:
        segments = folded_path.split("/")
        if any("/".join(segments[:index]) in seen_paths for index in range(2, len(segments))):
            raise HTTPException(status_code=422, detail="Backup contains a file and a nested path with the same name.")
    if total_size != manifest["total_size_bytes"] or set(info_by_name) != {item[1] for item in validated}:
        raise HTTPException(status_code=422, detail="Backup manifest totals or paths do not match the archive.")
    return manifest, validated


def _restore_backup_archive(archive_path: Path, staging_root: Path) -> dict[str, Any]:
    try:
        with zipfile.ZipFile(archive_path, "r") as archive:
            manifest, entries = _validated_backup_entries(archive)
            restored: list[tuple[Path, Path]] = []
            for info, archive_name, expected_size, expected_digest in entries:
                relative_parts = PurePosixPath(archive_name).parts[1:]
                staged_path = staging_root.joinpath(*relative_parts)
                staged_path.parent.mkdir(parents=True, exist_ok=True)
                digest = hashlib.sha256()
                written = 0
                try:
                    with archive.open(info, "r") as source, staged_path.open("xb") as target:
                        while True:
                            chunk = source.read(1024 * 1024)
                            if not chunk:
                                break
                            written += len(chunk)
                            if written > expected_size or written > MAX_BACKUP_BYTES:
                                raise HTTPException(status_code=422, detail="Backup file expanded beyond its declared size.")
                            digest.update(chunk)
                            target.write(chunk)
                except (zipfile.BadZipFile, RuntimeError, OSError) as exc:
                    raise HTTPException(status_code=422, detail="Backup contains a corrupted or unreadable file.") from exc
                if written != expected_size or digest.hexdigest() != expected_digest:
                    raise HTTPException(status_code=422, detail="Backup file checksum or size verification failed.")
                restored.append((staged_path, DATA_ROOT.joinpath(*relative_parts)))
    except zipfile.BadZipFile as exc:
        raise HTTPException(status_code=422, detail="Uploaded file is not a valid ZIP backup.") from exc

    created_files: list[Path] = []
    created_dirs: list[Path] = []
    root = DATA_ROOT.resolve()
    root.mkdir(parents=True, exist_ok=True)
    try:
        for _, destination in restored:
            if not destination.parent.resolve().is_relative_to(root):
                raise HTTPException(status_code=422, detail="Backup destination escapes the local data directory.")
            current = destination.parent
            missing: list[Path] = []
            while current != root and not current.exists():
                missing.append(current)
                current = current.parent
            if current.is_symlink() or (current.exists() and not current.is_dir()) or not current.resolve().is_relative_to(root):
                raise HTTPException(status_code=409, detail="A destination directory is not a safe directory inside local storage.")
            probe = destination.parent
            while probe != root:
                if probe.is_symlink():
                    raise HTTPException(status_code=409, detail="A destination directory is a symbolic link.")
                probe = probe.parent
            if destination.exists() or destination.is_symlink():
                raise HTTPException(status_code=409, detail="Restore would overwrite existing data; move or remove conflicting files first.")
        try:
            for staged_path, destination in restored:
                parent = destination.parent
                missing: list[Path] = []
                cursor = parent
                while cursor != root and not cursor.exists():
                    missing.append(cursor)
                    cursor = cursor.parent
                for directory in reversed(missing):
                    was_missing = not directory.exists()
                    directory.mkdir(exist_ok=True)
                    if was_missing:
                        created_dirs.append(directory)
                resolved_parent = parent.resolve()
                if not resolved_parent.is_relative_to(root):
                    raise HTTPException(status_code=409, detail="A destination directory changed during restore.")
                probe = parent
                while probe != root:
                    if probe.is_symlink() or (probe.exists() and not probe.is_dir()):
                        raise HTTPException(status_code=409, detail="A destination directory changed during restore.")
                    probe = probe.parent
                if destination.exists() or destination.is_symlink():
                    raise HTTPException(status_code=409, detail="A destination file appeared during restore; no existing file was overwritten.")
                os.replace(staged_path, destination)
                created_files.append(destination)
        except Exception as exc:
            for created_file in reversed(created_files):
                try:
                    created_file.unlink(missing_ok=True)
                except OSError:
                    pass
            for created_dir in reversed(created_dirs):
                try:
                    created_dir.rmdir()
                except OSError:
                    pass
            if isinstance(exc, OSError):
                raise HTTPException(status_code=500, detail="Restore failed; newly created files were rolled back where possible.") from exc
            raise
    except Exception:
        raise
    return {
        "restored": True,
        "file_count": len(restored),
        "total_size_bytes": manifest["total_size_bytes"],
        "created_at": manifest.get("created_at"),
        "overwrite": False,
    }


@app.post("/api/v1/data/restore")
async def restore_local_data_backup(file: UploadFile = File(...)) -> dict[str, Any]:
    """Validate and merge a local backup without overwriting existing files."""
    if not file.filename or Path(file.filename).suffix.lower() != ".zip":
        raise HTTPException(status_code=415, detail="Please select an AI Student ZIP backup.")
    if not _BACKUP_RESTORE_LOCK.acquire(blocking=False):
        raise HTTPException(status_code=409, detail="Another backup restore is already running.")
    try:
        parent = DATA_ROOT.parent
        parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="ai-student-restore-", dir=str(parent)) as temporary_dir:
            archive_path = Path(temporary_dir) / "uploaded-backup.zip"
            uploaded_bytes = 0
            with archive_path.open("xb") as destination:
                while True:
                    chunk = await file.read(1024 * 1024)
                    if not chunk:
                        break
                    uploaded_bytes += len(chunk)
                    if uploaded_bytes > MAX_BACKUP_ARCHIVE_BYTES:
                        raise HTTPException(status_code=413, detail="Backup upload exceeds the 2 GiB safety limit.")
                    destination.write(chunk)
            if uploaded_bytes == 0:
                raise HTTPException(status_code=422, detail="Backup file is empty.")
            staging_root = Path(temporary_dir) / "staged-data"
            staging_root.mkdir()
            return _restore_backup_archive(archive_path, staging_root)
    finally:
        await file.close()
        _BACKUP_RESTORE_LOCK.release()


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
    _write_json_atomically(transcript_path, transcript, error_detail="Could not safely save the lecture transcript.")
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
    _write_json_atomically(
        job_dir / "keyframes.json",
        {"interval_seconds": interval_seconds, "frames": frames},
        error_detail="Could not safely save extracted key-frame metadata.",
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
            manifest = _read_bounded_json_file(manifest_path, error_detail="Stored keyframe manifest is invalid.", artifact_type="keyframes")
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
    _write_json_atomically(output_path, output, error_detail="Could not safely save OCR results.")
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
        return _read_bounded_json_file(transcript_path, error_detail="Stored transcript is invalid.", artifact_type="transcript")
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
        return _read_bounded_json_file(ocr_path, error_detail="Stored OCR results are invalid.", artifact_type="ocr")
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
            transcript = _read_bounded_json_file(transcript_path, error_detail="Stored transcript is invalid.", artifact_type="transcript")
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
            ocr_output = _read_bounded_json_file(ocr_path, error_detail="Stored OCR results are invalid.", artifact_type="ocr")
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
            transcript = _read_bounded_json_file(transcript_path, error_detail="Stored transcript is invalid.", artifact_type="transcript")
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
            ocr_output = _read_bounded_json_file(ocr_path, error_detail="Stored OCR results are invalid.", artifact_type="ocr")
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
            transcript = _read_bounded_json_file(transcript_path, error_detail="Stored transcript is invalid.", artifact_type="transcript")
            for index, segment in enumerate(transcript.get("segments", []), start=1):
                if len(evidence) >= 2_000:
                    break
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
            ocr_output = _read_bounded_json_file(ocr_path, error_detail="Stored OCR results are invalid.", artifact_type="ocr")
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

@app.get("/api/v1/videos/{job_id}/notes/structured")
def get_structured_lecture_notes(job_id: str) -> dict[str, Any]:
    """Return heuristic topic-grouped notes while preserving timestamped source provenance."""
    validate_job_id(job_id)
    job_dir = JOB_DIR / job_id
    source_files = [path for path in job_dir.glob("source.*") if path.suffix.lower() in ALLOWED_EXTENSIONS] if job_dir.is_dir() else []
    if not source_files:
        raise HTTPException(status_code=404, detail="Video job was not found.")
    entries: list[dict[str, Any]] = []
    try:
        transcript_path = job_dir / "transcript.json"
        if transcript_path.is_file():
            transcript = _read_bounded_json_file(transcript_path, error_detail="Stored transcript is invalid.", artifact_type="transcript")
            for index, segment in enumerate(transcript.get("segments", []), start=1):
                content = str(segment.get("text", "")).strip()
                if content:
                    entries.append({"evidence_id": f"speech-{index:06d}", "timestamp_seconds": float(segment["start"]), "end_seconds": float(segment.get("end", segment["start"])), "source_type": "transcript", "source_label": "Speech transcript", "text": content})
        ocr_path = job_dir / "ocr.json"
        if ocr_path.is_file():
            ocr_output = _read_bounded_json_file(ocr_path, error_detail="Stored OCR results are invalid.", artifact_type="ocr")
            for index, item in enumerate(ocr_output.get("results", []), start=1):
                content = str(item.get("text", "")).strip()
                if content:
                    timestamp = float(item["timestamp_seconds"])
                    entries.append({"evidence_id": f"slide-ocr-{index:06d}", "timestamp_seconds": timestamp, "end_seconds": timestamp, "source_type": "ocr", "source_label": "Slide text (OCR)", "text": content, "frame": item.get("frame")})
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=500, detail="Stored transcript or OCR data is invalid and could not be structured.") from exc
    if not entries:
        raise HTTPException(status_code=409, detail="No processed transcript or slide text is available yet.")
    entries.sort(key=lambda item: (item["timestamp_seconds"], item["source_type"]))
    # A long pause is a transparent organizational heuristic, not semantic topic detection.
    groups: list[list[dict[str, Any]]] = []
    for entry in entries:
        if not groups or entry["timestamp_seconds"] - groups[-1][-1]["timestamp_seconds"] > 180:
            groups.append([entry])
        else:
            groups[-1].append(entry)
    sections = []
    for index, group in enumerate(groups, start=1):
        title_source = next((item["text"] for item in group if item["source_type"] == "ocr" and len(item["text"]) >= 4), group[0]["text"])
        heading = " ".join(title_source.split())
        if len(heading) > 90:
            heading = heading[:87].rstrip() + "..."
        sections.append({"section_id": f"section-{index:03d}", "title": heading, "start_seconds": group[0]["timestamp_seconds"], "end_seconds": max(item["end_seconds"] for item in group), "evidence_count": len(group), "evidence": group})
    return {"job_id": job_id, "status": "structured", "section_count": len(sections), "evidence_count": len(entries), "sections": sections, "organization_method": "timestamp_gap_heuristic", "limitations": ["Section boundaries are estimated from pauses longer than three minutes; they are not semantic topic boundaries.", "Section titles reuse extracted OCR or transcript text and are not AI-generated summaries.", "Speech transcript and slide OCR remain distinct evidence types; nearby slide text is not assumed to have been spoken.", "Transcription and OCR may contain errors. Verify important statements against the original video."], "cloud_processing": False}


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
            transcript = _read_bounded_json_file(transcript_path, error_detail="Stored transcript is invalid.", artifact_type="transcript")
            for segment in transcript.get("segments", []):
                if len(entries) >= 2_000:
                    break
                content = str(segment.get("text", "")).strip()
                if content:
                    entries.append({
                        "timestamp": float(segment["start"]),
                        "source": "Speech transcript",
                        "text": content,
                    })

        ocr_path = job_dir / "ocr.json"
        if ocr_path.is_file():
            ocr_output = _read_bounded_json_file(ocr_path, error_detail="Stored OCR results are invalid.", artifact_type="ocr")
            for item in ocr_output.get("results", []):
                if len(entries) >= 2_000:
                    break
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
            transcript = _read_bounded_json_file(transcript_path, error_detail="Stored transcript is invalid.", artifact_type="transcript")
            for segment in transcript.get("segments", []):
                content = str(segment.get("text", "")).strip()
                if content:
                    entries.append({"timestamp_seconds": float(segment["start"]), "source": "transcript", "source_label": "Speech transcript", "text": content})
        ocr_path = job_dir / "ocr.json"
        if ocr_path.is_file():
            ocr_output = _read_bounded_json_file(ocr_path, error_detail="Stored OCR results are invalid.", artifact_type="ocr")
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


class ExamGenerateRequest(BaseModel):
    question_count: int = Field(default=5, ge=1, le=10)
    difficulty: str = Field(default="medium", pattern="^(easy|medium|hard)$")


class ExamAttemptRequest(BaseModel):
    session_id: str = Field(min_length=32, max_length=32)
    question_id: str = Field(min_length=1, max_length=64)
    selected_option_index: int = Field(ge=0, le=3)


class LibraryExamGenerateRequest(ExamGenerateRequest):
    max_lectures: int = Field(default=30, ge=2, le=100)


class TutorRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    session_id: str | None = Field(default=None, min_length=32, max_length=32)
    include_research: bool = False


class LibraryTutorRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    session_id: str | None = Field(default=None, min_length=32, max_length=32)
    max_lectures: int = Field(default=50, ge=1, le=100)


class LibraryPracticeStartRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    max_lectures: int = Field(default=30, ge=1, le=100)


class LibraryPracticeStepRequest(BaseModel):
    session_id: str = Field(min_length=32, max_length=32)
    learner_step: str = Field(min_length=1, max_length=2000)


class LibraryPracticeSolutionRequest(BaseModel):
    session_id: str = Field(min_length=32, max_length=32)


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
            transcript = _read_bounded_json_file(transcript_path, error_detail="Stored transcript is invalid.", artifact_type="transcript")
            for item in transcript.get("segments", []):
                content = str(item.get("text", "")).strip()
                if content:
                    evidence_segments.append({"timestamp_seconds": float(item["start"]), "source": "speech transcript", "text": content})
        ocr_path = job_dir / "ocr.json"
        if ocr_path.is_file():
            ocr = _read_bounded_json_file(ocr_path, error_detail="Stored OCR results are invalid.", artifact_type="ocr")
            for item in ocr.get("results", []):
                if len(evidence_segments) >= 2_000:
                    break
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
    max_jobs: int = Query(20, ge=1, le=100),
    max_concepts: int = Query(60, ge=5, le=120),
) -> dict[str, Any]:
    """Merge per-lecture extracted concepts while preserving lecture provenance."""
    candidates = []
    if JOB_DIR.is_dir():
        for folder in JOB_DIR.iterdir():
            if folder.is_dir() and any(
                source.suffix.lower() in ALLOWED_EXTENSIONS
                for source in folder.glob("source.*")
            ):
                candidates.append(folder)
    candidates.sort(key=lambda folder: folder.stat().st_mtime, reverse=True)

    nodes_by_label: dict[str, dict[str, Any]] = {}
    edges_by_pair: dict[tuple[str, str], dict[str, Any]] = {}
    processed_job_ids: list[str] = []
    for folder in candidates[:max_jobs]:
        job_id = folder.name
        try:
            graph = build_lecture_knowledge_graph(job_id, max_concepts=max_concepts)
        except HTTPException as exc:
            if exc.status_code in {404, 409}:
                continue
            raise
        processed_job_ids.append(job_id)
        local_labels: dict[str, str] = {}
        for node in graph.get("nodes", []):
            label = str(node.get("label", "")).strip()
            key = label.casefold()
            if not key:
                continue
            local_labels[str(node.get("id"))] = key
            merged = nodes_by_label.setdefault(key, {
                "id": "learner-concept-" + hashlib.sha1(key.encode("utf-8")).hexdigest()[:14],
                "label": label,
                "mentions": 0,
                "job_ids": set(),
                "sources": set(),
                "evidence": [],
            })
            merged["mentions"] += int(node.get("mentions", 0) or 0)
            merged["job_ids"].add(job_id)
            merged["sources"].update(node.get("sources", []))
            for evidence in node.get("evidence", []):
                if len(merged["evidence"]) < 12:
                    merged["evidence"].append({"job_id": job_id, **evidence})
        for edge in graph.get("edges", []):
            left = local_labels.get(str(edge.get("source")))
            right = local_labels.get(str(edge.get("target")))
            if not left or not right or left == right:
                continue
            pair = tuple(sorted((left, right)))
            merged_edge = edges_by_pair.setdefault(pair, {
                "id": "learner-edge-" + hashlib.sha1("|".join(pair).encode("utf-8")).hexdigest()[:14],
                "source": nodes_by_label[left]["id"],
                "target": nodes_by_label[right]["id"],
                "relation": "co-mentioned-within-lecture",
                "weight": 0,
                "evidence": [],
            })
            merged_edge["weight"] += int(edge.get("weight", 0) or 0)
            for evidence in edge.get("evidence", []):
                if len(merged_edge["evidence"]) < 12:
                    merged_edge["evidence"].append({"job_id": job_id, **evidence})

    ranked_nodes = sorted(
        nodes_by_label.values(),
        key=lambda item: (-len(item["job_ids"]), -item["mentions"], item["label"].casefold()),
    )[:max_concepts]
    included_ids = {item["id"] for item in ranked_nodes}
    ranked_edges = [
        edge for edge in edges_by_pair.values()
        if edge["source"] in included_ids and edge["target"] in included_ids
    ]
    ranked_edges.sort(key=lambda item: (-item["weight"], item["id"]))
    nodes = [{
        **{key: value for key, value in item.items() if key not in {"job_ids", "sources"}},
        "job_ids": sorted(item["job_ids"]),
        "sources": sorted(item["sources"]),
        "lecture_count": len(item["job_ids"]),
    } for item in ranked_nodes]
    return {
        "scope": "learner_local_library",
        "processed_lecture_count": len(processed_job_ids),
        "available_lecture_count": len(candidates),
        "processed_job_ids": processed_job_ids,
        "nodes": nodes,
        "edges": ranked_edges[:300],
        "concept_count": len(nodes),
        "relationship_count": min(len(ranked_edges), 300),
        "method": "merged_extractive_term_cooccurrence",
        "cloud_processing": False,
        "limitations": [
            "Concepts are merged by case-insensitive exact label only; synonyms and translations are not inferred.",
            "Edges represent co-mentions within one lecture only and are not evidence of causality, hierarchy, or semantic equivalence.",
            "Extracted concepts may contain speech-recognition or OCR errors; verify them against source material.",
        ],
    }


@app.get("/api/v1/research-knowledge-graph")
def build_research_knowledge_graph(
    max_jobs: int = Query(20, ge=1, le=100),
    max_documents: int = Query(30, ge=1, le=100),
    max_concepts: int = Query(80, ge=5, le=160),
) -> dict[str, Any]:
    """Merge exact-label terms across lecture segments and research PDF pages.

    Relationships remain source-unit co-mentions; shared labels are not semantic
    equivalence, synonym, causal, or scientific relationships.
    """
    nodes_by_label: dict[str, dict[str, Any]] = {}
    edges_by_key: dict[tuple[str, str, str], dict[str, Any]] = {}
    processed_job_ids: list[str] = []
    processed_documents: list[str] = []

    def add_node(label: str, source_type: str, evidence: dict[str, Any], source_id: str) -> str:
        key = label.casefold().strip()
        if not key:
            return ""
        node = nodes_by_label.setdefault(key, {
            "id": "research-concept-" + hashlib.sha1(key.encode("utf-8")).hexdigest()[:14],
            "label": label,
            "mentions": 0,
            "source_types": set(),
            "job_ids": set(),
            "document_ids": set(),
            "office_document_ids": set(),
            "evidence": [],
        })
        node["mentions"] += 1
        node["source_types"].add(source_type)
        if source_type == "lecture":
            node["job_ids"].add(source_id)
        elif source_type == "office_document":
            node["document_ids"].add(source_id)
            node["office_document_ids"].add(source_id)
        else:
            node["document_ids"].add(source_id)
        if len(node["evidence"]) < 12:
            node["evidence"].append({"source_type": source_type, **evidence})
        return key

    def add_edge(left: str, right: str, relation: str, evidence: dict[str, Any]) -> None:
        if not left or not right or left == right:
            return
        pair = tuple(sorted((left, right)))
        edge_key = (pair[0], pair[1], relation)
        edge = edges_by_key.setdefault(edge_key, {
            "id": "research-edge-" + hashlib.sha1("|".join(edge_key).encode("utf-8")).hexdigest()[:14],
            "source": nodes_by_label[pair[0]]["id"],
            "target": nodes_by_label[pair[1]]["id"],
            "relation": relation,
            "weight": 0,
            "evidence": [],
        })
        edge["weight"] += 1
        if len(edge["evidence"]) < 12:
            edge["evidence"].append(evidence)

    lecture_candidates = []
    if JOB_DIR.is_dir():
        for folder in JOB_DIR.iterdir():
            if folder.is_dir() and any(
                source.suffix.lower() in ALLOWED_EXTENSIONS
                for source in folder.glob("source.*")
            ):
                lecture_candidates.append(folder)
    lecture_candidates.sort(key=lambda folder: folder.stat().st_mtime, reverse=True)

    for folder in lecture_candidates[:max_jobs]:
        job_id = folder.name
        try:
            graph = build_lecture_knowledge_graph(job_id, max_concepts=max_concepts)
        except HTTPException as exc:
            if exc.status_code in {404, 409}:
                continue
            raise
        processed_job_ids.append(job_id)
        local_keys: dict[str, str] = {}
        for node in graph.get("nodes", []):
            label = str(node.get("label", "")).strip()
            key = add_node(label, "lecture", {
                "job_id": job_id,
                **(node.get("evidence", [{}])[0] if node.get("evidence") else {}),
            }, job_id)
            if key:
                local_keys[str(node.get("id"))] = key
        for edge in graph.get("edges", []):
            left = local_keys.get(str(edge.get("source")))
            right = local_keys.get(str(edge.get("target")))
            if left and right:
                for item in edge.get("evidence", [])[:12]:
                    add_edge(left, right, "co-mentioned-within-lecture-segment", {
                        "job_id": job_id, **item,
                    })

    stop_words = {
        "about", "after", "again", "also", "among", "because", "before", "being", "between",
        "could", "during", "every", "first", "from", "have", "into", "itself", "more", "most",
        "other", "over", "should", "some", "such", "than", "that", "their", "there", "these",
        "they", "this", "those", "through", "under", "until", "using", "very", "were", "what",
        "when", "where", "which", "while", "with", "would", "your", "therefore", "however",
        "because", "between", "within", "without", "using", "used", "based", "result", "results",
        "method", "methods", "study", "studies", "paper", "figure", "table", "abstract",
        "introduction", "discussion", "conclusion", "references", "برای", "چگونه", "درباره",
        "است", "هست", "این", "آنها", "شود", "شده", "کردن", "برای", "همچنین", "میباشد",
    }
    document_paths = sorted(
        RESEARCH_DIR.glob("*/document.json"),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    ) if RESEARCH_DIR.is_dir() else []
    for path in document_paths[:max_documents]:
        try:
            stored = _load_research_document(path.parent.name)
            metadata = stored["metadata"]
            document_id = str(metadata.get("document_id", path.parent.name))
            if len(document_id) != 32 or any(char not in "0123456789abcdef" for char in document_id.lower()):
                continue
            filename = str(metadata.get("filename", "research.pdf"))
            sections = stored.get("sections", []) if isinstance(stored.get("sections", []), list) else []
            pages = stored.get("pages", []) if isinstance(stored.get("pages", []), list) else []
            processed_documents.append(document_id)
            for page in pages:
                if not isinstance(page, dict):
                    continue
                content = str(page.get("text", "")).strip()
                if not content:
                    continue
                page_number = int(page.get("page_number", 1) or 1)
                section_name = next((
                    str(section.get("heading")) for section in sections
                    if isinstance(section, dict)
                    and int(section.get("page_start", 1) or 1) <= page_number
                    <= int(section.get("page_end", section.get("page_start", 1)) or 1)
                ), None)
                tokens = [
                    token.casefold() for token in re.findall(r"[^\W_]+", content, flags=re.UNICODE)
                    if len(token) >= 6 and not token.isdigit() and token.casefold() not in stop_words
                ]
                frequencies: dict[str, int] = {}
                for token in tokens:
                    frequencies[token] = frequencies.get(token, 0) + 1
                selected_terms = sorted(frequencies, key=lambda term: (-frequencies[term], term))[:12]
                page_keys = []
                for term in selected_terms:
                    key = add_node(term, "research_paper", {
                        "document_id": document_id,
                        "filename": filename,
                        "page_number": page_number,
                        "section": section_name,
                        "source": "research PDF",
                        "text": content[:700],
                    }, document_id)
                    if key:
                        page_keys.append(key)
                page_evidence = {
                    "source_type": "research_paper",
                    "document_id": document_id,
                    "filename": filename,
                    "page_number": page_number,
                    "section": section_name,
                    "source": "research PDF",
                    "text": content[:700],
                }
                for left_index, left in enumerate(sorted(set(page_keys))):
                    for right in sorted(set(page_keys))[left_index + 1:]:
                        add_edge(left, right, "co-mentioned-on-research-page", page_evidence)
        except (OSError, json.JSONDecodeError, AttributeError, TypeError, ValueError, HTTPException):
            continue

    office_paths = sorted(
        DOCUMENTS_DIR.glob("*.json"),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    ) if DOCUMENTS_DIR.is_dir() else []
    processed_office_documents: list[str] = []
    office_relation_by_block = {
        "paragraph": "co-mentioned-in-office-paragraph",
        "table_row": "co-mentioned-in-office-table-row",
        "slide_text": "co-mentioned-in-office-slide-shape",
        "slide_table_row": "co-mentioned-in-office-slide-table-row",
    }
    for path in office_paths[:max_documents]:
        try:
            stored = _read_stored_document(path)
            metadata, blocks = stored["metadata"], stored["blocks"]
            document_id = str(metadata.get("document_id", path.stem))
            if len(document_id) != 32 or any(char not in "0123456789abcdef" for char in document_id.lower()):
                continue
            filename = str(metadata.get("filename", path.stem))
            document_format = str(metadata.get("format", Path(filename).suffix.lstrip(".").lower()))
            processed_office_documents.append(document_id)
            for block in blocks:
                if not isinstance(block, dict):
                    continue
                content = str(block.get("text", "")).strip()
                source_type = str(block.get("source_type", ""))
                relation = office_relation_by_block.get(source_type)
                if not content or relation is None:
                    continue
                tokens = [
                    token.casefold() for token in re.findall(r"[^\W_]+", content, flags=re.UNICODE)
                    if len(token) >= 6 and not token.isdigit() and token.casefold() not in stop_words
                ]
                frequencies: dict[str, int] = {}
                for token in tokens:
                    frequencies[token] = frequencies.get(token, 0) + 1
                selected_terms = sorted(frequencies, key=lambda term: (-frequencies[term], term))[:12]
                block_keys = []
                evidence = {
                    "document_id": document_id,
                    "filename": filename,
                    "format": document_format,
                    "office_source_type": source_type,
                    "source_index": block.get("source_index"),
                    "row_index": block.get("row_index"),
                    "shape_index": block.get("shape_index"),
                    "heading_level": block.get("heading_level"),
                    "source": "Office document",
                    "text": content[:700],
                }
                for term in selected_terms:
                    key = add_node(term, "office_document", evidence, document_id)
                    if key:
                        block_keys.append(key)
                unique_keys = sorted(set(block_keys))
                for left_index, left in enumerate(unique_keys):
                    for right in unique_keys[left_index + 1:]:
                        add_edge(left, right, relation, evidence)
        except (OSError, json.JSONDecodeError, AttributeError, TypeError, ValueError, HTTPException):
            continue

    ranked_nodes = sorted(
        nodes_by_label.values(),
        key=lambda item: (
            -len(item["source_types"]),
            -len(item["job_ids"]) - len(item["document_ids"]),
            -item["mentions"],
            item["label"].casefold(),
        ),
    )[:max_concepts]
    included_ids = {item["id"] for item in ranked_nodes}
    ranked_edges = [
        edge for edge in edges_by_key.values()
        if edge["source"] in included_ids and edge["target"] in included_ids
    ]
    ranked_edges.sort(key=lambda item: (-item["weight"], item["id"]))
    nodes = [{
        **{key: value for key, value in item.items() if key not in {"source_types", "job_ids", "document_ids", "office_document_ids"}},
        "source_types": sorted(item["source_types"]),
        "job_ids": sorted(item["job_ids"]),
        "document_ids": sorted(item["document_ids"]),
        "office_document_ids": sorted(item["office_document_ids"]),
        "lecture_count": len(item["job_ids"]),
        "research_document_count": len(item["document_ids"]) - len(item["office_document_ids"]),
        "office_document_count": len(item["office_document_ids"]),
        "cross_source": len(item["source_types"]) > 1,
    } for item in ranked_nodes]
    return {
        "scope": "learner_lectures_and_research_library",
        "processed_lecture_count": len(processed_job_ids),
        "available_lecture_count": len(lecture_candidates),
        "processed_document_count": len(processed_documents),
        "available_document_count": len(document_paths),
        "processed_job_ids": processed_job_ids,
        "processed_document_ids": processed_documents,
        "processed_office_document_count": len(processed_office_documents),
        "available_office_document_count": len(office_paths),
        "processed_office_document_ids": processed_office_documents,
        "nodes": nodes,
        "edges": ranked_edges[:400],
        "concept_count": len(nodes),
        "relationship_count": min(len(ranked_edges), 400),
        "cross_source_concept_count": sum(1 for node in nodes if node["cross_source"]),
        "method": "exact_label_merge_with_source_unit_cooccurrence",
        "cloud_processing": False,
        "limitations": [
            "Lecture concept labels reuse the existing extractive flashcard heuristic; paper terms are frequent page-level tokens, not validated scientific concepts.",
            "Cross-source matches use case-insensitive exact labels only; synonyms, translations, abbreviations, and scientific equivalence are not inferred.",
            "Edges indicate co-mentions within one lecture segment, PDF page, or Office paragraph/table row/slide block; they do not establish causality, hierarchy, or semantic relationships.",
            "Research-page term extraction may include generic or noisy tokens; inspect filename, page, section, and excerpt before relying on a match.",
            "Scanned or image-only PDF pages without extracted text are not represented.",
            "Office terms are frequent extracted block tokens; embedded images, diagrams, speaker notes, and visual page layout are not analyzed.",
        ],
    }



@app.get("/api/v1/learning-analytics")
def get_learner_learning_analytics(
    max_jobs: int = Query(20, ge=1, le=100),
    max_concepts: int = Query(60, ge=5, le=120),
) -> dict[str, Any]:
    """Aggregate observed review and quiz activity without inferring mastery."""
    candidates = []
    if JOB_DIR.is_dir():
        for folder in JOB_DIR.iterdir():
            if folder.is_dir() and any(
                source.suffix.lower() in ALLOWED_EXTENSIONS
                for source in folder.glob("source.*")
            ):
                candidates.append(folder)
    candidates.sort(key=lambda folder: folder.stat().st_mtime, reverse=True)

    now = datetime.now(timezone.utc)
    concepts: dict[str, dict[str, Any]] = {}
    processed_job_ids: list[str] = []
    review_events = due_flashcards = quiz_attempt_count = incorrect_attempt_count = 0
    flashcard_count = exam_attempt_count = incorrect_exam_attempt_count = 0
    for folder in candidates[:max_jobs]:
        job_id = folder.name
        cards = generate_extractive_flashcards(job_id, limit=100).get("cards", [])
        if not cards:
            continue
        processed_job_ids.append(job_id)
        card_by_id = {str(card["card_id"]): card for card in cards}
        review_path = folder / "flashcard_reviews.json"
        attempts_path = folder / "quiz_attempts.json"
        reviews = _read_flashcard_review_state(review_path)
        attempts = _read_quiz_attempt_history(attempts_path)

        for card in cards:
            label = str(card.get("answer", "")).strip()
            key = label.casefold()
            if not key:
                continue
            concept = concepts.setdefault(key, {
                "label": label,
                "job_ids": set(),
                "ratings": {"again": 0, "hard": 0, "good": 0, "easy": 0},
                "flashcard_count": 0,
                "review_events": 0,
                "last_reviewed_at": None,
                "quiz_attempts": 0,
                "incorrect_quiz_attempts": 0,
                "exam_attempts": 0,
                "incorrect_exam_attempts": 0,
                "due_reviews": 0,
            })
            concept["job_ids"].add(job_id)
            concept["flashcard_count"] += 1
            flashcard_count += 1

        for card_id, state in reviews.items():
            if not isinstance(state, dict):
                continue
            card = card_by_id.get(str(card_id))
            if not card:
                continue
            review_events += 1
            label = str(card.get("answer", "")).strip()
            concept = concepts.get(label.casefold())
            if concept is None:
                continue
            concept["review_events"] += 1
            reviewed_at = state.get("last_reviewed_at")
            if reviewed_at and (concept["last_reviewed_at"] is None or str(reviewed_at) > concept["last_reviewed_at"]):
                concept["last_reviewed_at"] = str(reviewed_at)
            rating_names = {0: "again", 1: "hard", 2: "good", 3: "easy"}
            rating = state.get("last_rating")
            if rating in rating_names:
                concept["ratings"][rating_names[rating]] += 1
            due_at_value = state.get("due_at")
            if due_at_value:
                try:
                    due_at = datetime.fromisoformat(str(due_at_value).replace("Z", "+00:00"))
                except (TypeError, ValueError) as exc:
                    raise HTTPException(status_code=500, detail="A saved flashcard due date is invalid.") from exc
                if due_at <= now:
                    due_flashcards += 1
                    concept["due_reviews"] += 1

        for attempt in attempts:
            if not isinstance(attempt, dict):
                continue
            quiz_attempt_count += 1
            card = card_by_id.get(str(attempt.get("card_id", "")))
            if not card:
                continue
            concept = concepts.get(str(card.get("answer", "")).strip().casefold())
            if concept is None:
                continue
            concept["quiz_attempts"] += 1
            if attempt.get("is_correct") is False:
                incorrect_attempt_count += 1
                concept["incorrect_quiz_attempts"] += 1

        exam_sessions = _read_exam_sessions(folder)
        for session in exam_sessions:
            if not isinstance(session, dict):
                continue
            question_by_id = {
                str(question.get("question_id")): question
                for question in session.get("questions", [])
                if isinstance(question, dict)
            }
            evidence_by_id = session.get("evidence", {})
            if not isinstance(evidence_by_id, dict):
                evidence_by_id = {}
            for attempt in session.get("attempts", []):
                if not isinstance(attempt, dict):
                    continue
                exam_attempt_count += 1
                if attempt.get("is_correct") is False:
                    incorrect_exam_attempt_count += 1
                question = question_by_id.get(str(attempt.get("question_id", "")), {})
                evidence_ids = question.get("evidence_ids", []) if isinstance(question, dict) else []
                evidence_text = " ".join(
                    str(evidence_by_id.get(evidence_id, {}).get("text", ""))
                    for evidence_id in evidence_ids
                    if isinstance(evidence_by_id.get(evidence_id), dict)
                ).casefold()
                # Link an exam result to a flashcard concept only when its cited source
                # excerpt explicitly contains that concept label; do not infer synonyms.
                matched_labels = {
                    str(card.get("answer", "")).strip().casefold()
                    for card in cards
                    if len(str(card.get("answer", "")).strip()) >= 4
                    and str(card.get("answer", "")).strip().casefold() in evidence_text
                }
                for label in matched_labels:
                    concept = concepts.get(label)
                    if concept is None:
                        continue
                    concept["exam_attempts"] += 1
                    if attempt.get("is_correct") is False:
                        concept["incorrect_exam_attempts"] += 1

    # Include cross-lecture exams in the same observed-activity totals. Concept
    # attribution remains conservative: a cited excerpt must literally contain
    # an existing extracted flashcard label; otherwise the result stays unlinked.
    library_exam_attempt_count = incorrect_library_exam_attempt_count = 0
    unlinked_library_exam_attempt_count = 0
    for session in _read_library_exam_sessions():
        questions = session.get("questions", [])
        evidence_by_id = session.get("evidence", {})
        attempts = session.get("attempts", [])
        if not isinstance(questions, list) or not isinstance(evidence_by_id, dict) or not isinstance(attempts, list):
            continue
        question_by_id = {
            str(question.get("question_id")): question
            for question in questions if isinstance(question, dict)
        }
        for attempt in attempts:
            if not isinstance(attempt, dict):
                continue
            question = question_by_id.get(str(attempt.get("question_id", "")))
            if not isinstance(question, dict):
                continue
            evidence_ids = question.get("evidence_ids", [])
            if not isinstance(evidence_ids, list) or not evidence_ids:
                unlinked_library_exam_attempt_count += 1
                continue
            cited_items = [
                evidence_by_id.get(evidence_id)
                for evidence_id in evidence_ids
                if isinstance(evidence_id, str) and isinstance(evidence_by_id.get(evidence_id), dict)
            ]
            if not cited_items:
                unlinked_library_exam_attempt_count += 1
                continue
            library_exam_attempt_count += 1
            exam_attempt_count += 1
            is_incorrect = attempt.get("is_correct") is False
            if is_incorrect:
                incorrect_library_exam_attempt_count += 1
                incorrect_exam_attempt_count += 1
            evidence_text = " ".join(str(item.get("text", "")) for item in cited_items).casefold()
            matched_labels = {
                label for label in concepts
                if len(label) >= 4 and label in evidence_text
            }
            if not matched_labels:
                unlinked_library_exam_attempt_count += 1
            for label in matched_labels:
                concept = concepts.get(label)
                if concept is not None:
                    concept["exam_attempts"] += 1
                    if is_incorrect:
                        concept["incorrect_exam_attempts"] += 1

    ranked = sorted(
        concepts.values(),
        key=lambda item: (-len(item["job_ids"]), -(item["incorrect_exam_attempts"] + item["incorrect_quiz_attempts"]), item["label"].casefold()),
    )[:max_concepts]
    output_concepts = []
    for item in ranked:
        if item["incorrect_exam_attempts"] >= 2:
            signal = "repeated_exam_errors"
        elif item["incorrect_quiz_attempts"] >= 2:
            signal = "repeated_quiz_errors"
        elif item["due_reviews"]:
            signal = "due_for_review"
        else:
            signal = "activity_observed"
        output_concepts.append({
            "concept_id": hashlib.sha256(item["label"].casefold().encode("utf-8")).hexdigest()[:16],
            "label": item["label"],
            "lecture_count": len(item["job_ids"]),
            "job_ids": sorted(item["job_ids"]),
            "flashcard_count": item["flashcard_count"],
            "review_events": item["review_events"],
            "last_reviewed_at": item["last_reviewed_at"],
            "ratings": item["ratings"],
            "quiz_attempts": item["quiz_attempts"],
            "incorrect_quiz_attempts": item["incorrect_quiz_attempts"],
            "exam_attempts": item["exam_attempts"],
            "incorrect_exam_attempts": item["incorrect_exam_attempts"],
            "due_flashcards": item["due_reviews"],
            "signal": signal,
        })
    return {
        "scope": "learner_local_library",
        "processed_lecture_count": len(processed_job_ids),
        "available_lecture_count": len(candidates),
        "summary": {
            "flashcards": flashcard_count,
            "review_events": review_events,
            "due_flashcards": due_flashcards,
            "quiz_attempts": quiz_attempt_count,
            "incorrect_quiz_attempts": incorrect_attempt_count,
            "exam_attempts": exam_attempt_count,
            "incorrect_exam_attempts": incorrect_exam_attempt_count,
            "library_exam_attempts": library_exam_attempt_count,
            "incorrect_library_exam_attempts": incorrect_library_exam_attempt_count,
            "unlinked_library_exam_attempts": unlinked_library_exam_attempt_count,
        },
        "concepts": output_concepts,
        "skipped_lectures": [],
        "cloud_processing": False,
        "limitations": [
            "These metrics describe observed study activity, not validated knowledge or retention.",
            "AI Examiner attempts are linked to concepts only when cited source text explicitly contains the extracted flashcard label; synonyms and semantic equivalence are not inferred.",
            "No mastery percentage or predicted learning outcome is calculated.",
        ],
    }


@app.get("/api/v1/learning-report")
def export_learning_report(
    days: int = Query(7, ge=1, le=30),
    minutes_per_day: int = Query(30, ge=10, le=240),
    max_jobs: int = Query(50, ge=1, le=100),
    max_concepts: int = Query(100, ge=5, le=120),
) -> PlainTextResponse:
    """Export a local, source-traceable learner report as Markdown."""
    analytics = get_learner_learning_analytics(
        max_jobs=max_jobs,
        max_concepts=max_concepts,
    )
    diagnostics = get_learning_diagnostics(
        max_jobs=max_jobs,
        max_concepts=max_concepts,
    )
    plan = get_library_adaptive_study_plan(
        days=days,
        minutes_per_day=minutes_per_day,
        max_jobs=max_jobs,
    )

    def clean(value: Any) -> str:
        return str(value if value is not None else "—").replace("|", "\\|").replace("\r", " ").replace("\n", " ")

    lines = [
        "# AI Student — Learning Report",
        "",
        f"Generated (UTC): {datetime.now(timezone.utc).isoformat()}",
        "",
        "## Library overview",
        "",
        f"- Lectures processed: {analytics['processed_lecture_count']} / {analytics['available_lecture_count']}",
        f"- Flashcards: {analytics['summary']['flashcards']}",
        f"- Due reviews: {analytics['summary']['due_flashcards']}",
        f"- Quiz attempts: {analytics['summary']['quiz_attempts']} ({analytics['summary']['incorrect_quiz_attempts']} incorrect)",
        f"- AI Examiner attempts: {analytics['summary']['exam_attempts']} ({analytics['summary']['incorrect_exam_attempts']} incorrect)",
        "",
        "## Concept diagnostics",
        "",
        "| Concept | Signal | Activity sample | Source coverage | Quiz / exam errors | Due cards |",
        "|---|---|---|---:|---:|---:|",
    ]
    for item in diagnostics["diagnostics"]:
        evidence = item["evidence_counts"]
        coverage = item["coverage"]
        lines.append(
            f"| {clean(item['label'])} | {clean(item['signal'])} | {clean(item['confidence'])} | "
            f"{coverage['lecture_count']} lectures / {coverage['flashcard_count']} cards | "
            f"{evidence['incorrect_quiz_attempts']} / {evidence['incorrect_ai_exam_attempts']} | "
            f"{evidence['due_flashcards']} |"
        )
        lines.append(f"  - Interpretation: {clean(item['interpretation'])}")
        lines.append(f"  - Recommended actions: {clean('; '.join(item['recommended_actions']))}")
        lines.append(f"  - Source lecture IDs: {clean(', '.join(coverage['job_ids']))}")
        lines.append("")

    lines.extend([
        "## Cross-lecture study plan",
        "",
        f"- Horizon: {plan['horizon_days']} days",
        f"- Daily budget: {plan['minutes_per_day']} minutes across the entire library",
        f"- Lectures included: {plan['processed_lecture_count']} / {plan['available_lecture_count']}",
        f"- Scheduled tasks: {sum(plan['scheduled'].values())}",
        "",
    ])
    for day in plan["days"]:
        lines.append(f"### Day {day['day_number']} — {day['date']} ({day['estimated_minutes']}/{day['capacity_minutes']} min)")
        if not day["tasks"]:
            lines.append("- No tasks scheduled.")
        for task in day["tasks"]:
            lines.append(
                f"- {clean(task['title'])}: {task['item_count']} items, {task['estimated_minutes']} min "
                f"(lecture {clean(task['job_id'])}; IDs: {clean(', '.join(task['source_ids']))})"
            )
        lines.append("")

    if plan["skipped_lectures"]:
        lines.extend(["## Skipped lectures", ""])
        for item in plan["skipped_lectures"]:
            lines.append(f"- {clean(item['job_id'])}: {clean(item['detail'])}")
        lines.append("")

    limitations = list(dict.fromkeys(
        analytics["limitations"] + diagnostics["limitations"] + plan["limitations"]
    ))
    lines.extend(["## Interpretation and limitations", ""])
    lines.extend(f"- {clean(item)}" for item in limitations)
    lines.extend([
        "",
        "This report is generated from saved local learning records. It does not calculate a mastery score or predict examination performance.",
        "",
    ])
    return PlainTextResponse(
        content="\n".join(lines),
        media_type="text/markdown",
        headers={"Content-Disposition": 'attachment; filename="ai-student-learning-report.md"'},
    )


@app.get("/api/v1/learning-diagnostics")
def get_learning_diagnostics(
    max_jobs: int = Query(20, ge=1, le=100),
    max_concepts: int = Query(60, ge=5, le=120),
) -> dict[str, Any]:
    """Describe evidence-backed learning signals without estimating mastery."""
    analytics = get_learner_learning_analytics(max_jobs=max_jobs, max_concepts=max_concepts)
    diagnostics = []
    for concept in analytics["concepts"]:
        quiz_attempts = int(concept["quiz_attempts"])
        exam_attempts = int(concept["exam_attempts"])
        incorrect_quiz = int(concept["incorrect_quiz_attempts"])
        incorrect_exam = int(concept["incorrect_exam_attempts"])
        review_events = int(concept["review_events"])
        due_reviews = int(concept["due_flashcards"])
        incorrect = incorrect_quiz + incorrect_exam
        positive_reviews = int(concept["ratings"].get("good", 0)) + int(concept["ratings"].get("easy", 0))
        observed = quiz_attempts + exam_attempts + review_events

        if observed < 2:
            confidence = "sparse"
        elif observed < 5:
            confidence = "limited"
        else:
            confidence = "broader_activity_sample"

        if incorrect and positive_reviews:
            signal = "mixed_signals"
            interpretation = "Incorrect retrieval attempts and positive review ratings both appear in the saved activity. The records do not establish why they differ."
            actions = ["Revisit the cited source moments", "Try a fresh source-grounded question", "Check whether the flashcard wording is clear"]
        elif incorrect >= 2:
            signal = "repeated_retrieval_errors"
            interpretation = "Multiple incorrect quiz or AI exam attempts were recorded for this exact extracted label. This is an observed retrieval difficulty signal, not proof of a conceptual gap."
            actions = ["Review the source evidence", "Retry missed questions after a short delay"]
        elif due_reviews:
            signal = "review_due"
            interpretation = "One or more flashcards linked to this exact label are due for review."
            actions = ["Complete the due flashcard reviews"]
        elif observed < 2:
            signal = "insufficient_evidence"
            interpretation = "Too little saved activity exists to characterize this concept."
            actions = ["Complete a source-grounded quiz or flashcard review"]
        else:
            signal = "activity_without_repeated_errors"
            interpretation = "Study activity is recorded, but the available signals do not show repeated incorrect retrieval attempts."
            actions = ["Continue spaced review", "Use a fresh question to check recall"]

        diagnostics.append({
            "concept_id": concept["concept_id"],
            "label": concept["label"],
            "signal": signal,
            "confidence": confidence,
            "coverage": {
                "lecture_count": int(concept["lecture_count"]),
                "flashcard_count": int(concept["flashcard_count"]),
                "job_ids": list(concept["job_ids"]),
                "last_reviewed_at": concept["last_reviewed_at"],
                "review_rating_counts": dict(concept["ratings"]),
            },
            "evidence_counts": {
                "quiz_attempts": quiz_attempts,
                "incorrect_quiz_attempts": incorrect_quiz,
                "ai_exam_attempts": exam_attempts,
                "incorrect_ai_exam_attempts": incorrect_exam,
                "review_events": review_events,
                "due_flashcards": due_reviews,
                "positive_review_ratings": positive_reviews,
            },
            "interpretation": interpretation,
            "recommended_actions": actions,
        })

    return {
        "scope": analytics["scope"],
        "processed_lecture_count": analytics["processed_lecture_count"],
        "available_lecture_count": analytics["available_lecture_count"],
        "diagnostic_count": len(diagnostics),
        "diagnostics": diagnostics,
        "cloud_processing": False,
        "limitations": [
            "Confidence labels describe the amount of recorded activity, not statistical confidence or probability.",
            "Incorrect answers may reflect recall, question wording, attention, or source-extraction errors; this endpoint cannot distinguish those causes.",
            "Review ratings and quiz or exam attempts may disagree; mixed signals are shown rather than averaged into a score.",
            "Concept links use the existing exact extracted-label matching rules; synonyms and scientific equivalence are not inferred.",
            "No mastery score, diagnosis of ability, or prediction of exam performance is produced.",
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
    attempts = _read_quiz_attempt_history(attempts_path)

    record = {
        "quiz_id": item["quiz_id"],
        "card_id": item["card_id"],
        "selected_option_index": payload.selected_option_index,
        "correct_option_index": item["correct_option_index"],
        "is_correct": is_correct,
        "submitted_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    }
    attempts.append(record)
    _write_json_atomically(attempts_path, attempts[-1000:], error_detail="Could not safely save quiz attempts.")
    return {
        **record,
        "correct_answer": item["correct_answer"],
        "evidence": item["evidence"],
        "source_label": item["source_label"],
        "timestamp_seconds": item["timestamp_seconds"],
        "cloud_processing": False,
    }



def _exam_source_evidence(job_id: str) -> list[dict[str, Any]]:
    """Load bounded, timestamped source excerpts; IDs are generated by the server."""
    job_dir = JOB_DIR / job_id
    if not any(path.is_file() for path in job_dir.glob("source.*")):
        raise HTTPException(status_code=404, detail="Video job was not found.")
    evidence: list[dict[str, Any]] = []
    try:
        transcript_path = job_dir / "transcript.json"
        if transcript_path.is_file():
            transcript = _read_bounded_json_file(transcript_path, error_detail="Stored transcript is invalid.", artifact_type="transcript")
            for segment in transcript.get("segments", []):
                if len(evidence) >= 2_000:
                    break
                content = str(segment.get("text", "")).strip()
                if content:
                    evidence.append({
                        "evidence_id": f"S{len(evidence) + 1}",
                        "source": "speech transcript",
                        "timestamp_seconds": max(0.0, float(segment["start"])),
                        "text": content[:1200],
                    })
        ocr_path = job_dir / "ocr.json"
        if ocr_path.is_file():
            ocr = _read_bounded_json_file(ocr_path, error_detail="Stored OCR results are invalid.", artifact_type="ocr")
            for item in ocr.get("results", []):
                if len(evidence) >= 2_000:
                    break
                content = str(item.get("text", "")).strip()
                if content:
                    evidence.append({
                        "evidence_id": f"S{len(evidence) + 1}",
                        "source": "slide OCR",
                        "timestamp_seconds": max(0.0, float(item["timestamp_seconds"])),
                        "text": content[:1200],
                        "frame": item.get("frame"),
                    })
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=500, detail="Stored lecture evidence is invalid.") from exc
    evidence.sort(key=lambda item: item["timestamp_seconds"])
    # Re-number after sorting so every citation remains stable in this exam session.
    for index, item in enumerate(evidence, start=1):
        item["evidence_id"] = f"S{index}"
    return evidence[:60]



def _validate_tutor_session_store(value: Any) -> dict[str, dict[str, Any]]:
    """Validate bounded local tutor history before it enters a model prompt."""
    if not isinstance(value, dict) or len(value) > 100:
        raise ValueError("Tutor session store must contain at most 100 sessions.")
    for session_id, session in value.items():
        if (
            not isinstance(session_id, str) or len(session_id) != 32
            or any(char not in "0123456789abcdef" for char in session_id.lower())
            or not isinstance(session, dict)
        ):
            raise ValueError("Tutor session record has an invalid identity or shape.")
        messages = session.get("messages", [])
        if not isinstance(messages, list) or len(messages) > 200:
            raise ValueError("Tutor session history must contain at most 200 messages.")
        for message in messages:
            if not isinstance(message, dict):
                raise ValueError("Tutor message must be an object.")
            role, content = message.get("role", "user"), message.get("content", "")
            if not isinstance(role, str) or role not in {"user", "assistant"} or not isinstance(content, str) or len(content) > 12_000:
                raise ValueError("Tutor message role or content is invalid.")
            evidence_ids = message.get("evidence_ids", [])
            if not isinstance(evidence_ids, list) or len(evidence_ids) > 60 or any(
                not isinstance(item, str) or len(item) > 80 for item in evidence_ids
            ):
                raise ValueError("Tutor message evidence references are invalid.")
    return value


def _read_tutor_session_store(path: Path, *, error_detail: str) -> dict[str, dict[str, Any]]:
    """Read a bounded tutor history and validate every message before prompt construction."""
    try:
        if not path.is_file():
            return {}
        if path.stat().st_size > 5 * 1024 * 1024:
            raise ValueError("Tutor session store exceeds 5 MiB.")
        return _validate_tutor_session_store(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError, ValueError) as exc:
        raise HTTPException(status_code=500, detail=error_detail) from exc



def _read_exam_sessions(job_dir: Path) -> list[dict[str, Any]]:
    path = job_dir / "exam_sessions.json"
    try:
        if path.is_file() and path.stat().st_size > 5 * 1024 * 1024:
            raise ValueError("Exam session store exceeds 5 MiB.")
        value = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else []
        if not isinstance(value, list) or len(value) > 20:
            raise ValueError("Exam sessions must be a list of at most 20 records.")
        if any(not isinstance(item, dict) or not isinstance(item.get("session_id"), str)
               or not isinstance(item.get("questions"), list)
               or not isinstance(item.get("attempts", []), list)
               for item in value):
            raise ValueError("Exam session has an invalid shape.")
        return value
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        raise HTTPException(status_code=500, detail="Saved exam sessions are invalid.") from exc


@app.post("/api/v1/videos/{job_id}/exam")
def generate_ai_exam(job_id: str, payload: ExamGenerateRequest) -> dict[str, Any]:
    """Generate an adaptive-style, source-grounded exam with a local Ollama model."""
    validate_job_id(job_id)
    evidence = _exam_source_evidence(job_id)
    if len(evidence) < 2:
        raise HTTPException(status_code=409, detail="Process more lecture speech or slide text before creating an exam.")
    base_url, model = _local_ollama_config()
    evidence_payload = [
        {key: item[key] for key in ("evidence_id", "source", "timestamp_seconds", "text")}
        for item in evidence
    ]
    prompt = (
        "Create a rigorous educational multiple-choice exam using ONLY the source excerpts below. "
        "Do not use outside knowledge. Each question must test a concept explicitly supported by one "
        "or more supplied excerpts. Return ONLY valid JSON with this exact shape: "
        '{"questions":[{"question":"...","options":["...","...","...","..."],'
        '"correct_option_index":0,"explanation":"...","evidence_ids":["S1"]}]}. '
        "Produce exactly the requested number of questions. Options must be four distinct, plausible "
        "choices; exactly one is correct. Explanations must be concise and supported by cited excerpts. "
        "Never invent evidence IDs. Avoid asking about details absent from the excerpts. "
        f"Difficulty: {payload.difficulty}. Number of questions: {payload.question_count}.\n\n"
        "SOURCE EXCERPTS:\n" + json.dumps(evidence_payload, ensure_ascii=False)
    )
    request_payload = json.dumps({
        "model": model,
        "prompt": prompt,
        "stream": False,
        "format": "json",
        "options": {"temperature": 0.15},
    }).encode("utf-8")
    request = urllib.request.Request(
        f"{base_url}/api/generate",
        data=request_payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=180) as response:
            result = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"Local Ollama returned HTTP {exc.code}. Check the installed model and Ollama logs.") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise HTTPException(status_code=503, detail="Could not reach local Ollama. Start Ollama and verify the configured model is installed.") from exc
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise HTTPException(status_code=502, detail="Local Ollama returned an invalid response.") from exc

    try:
        generated = json.loads(str(result.get("response", "")))
        raw_questions = generated.get("questions")
        if not isinstance(raw_questions, list) or len(raw_questions) != payload.question_count:
            raise ValueError("Question count mismatch.")
        evidence_by_id = {item["evidence_id"]: item for item in evidence}
        questions: list[dict[str, Any]] = []
        for index, item in enumerate(raw_questions, start=1):
            if not isinstance(item, dict):
                raise ValueError("Question must be an object.")
            question = str(item.get("question", "")).strip()
            options = item.get("options")
            correct_index = item.get("correct_option_index")
            explanation = str(item.get("explanation", "")).strip()
            evidence_ids = item.get("evidence_ids")
            if (
                not question or len(question) > 1000
                or not isinstance(options, list) or len(options) != 4
                or any(not isinstance(option, str) or not option.strip() or len(option) > 400 for option in options)
                or len({option.strip().casefold() for option in options}) != 4
                or not isinstance(correct_index, int) or isinstance(correct_index, bool) or not 0 <= correct_index < 4
                or not explanation or len(explanation) > 1600
                or not isinstance(evidence_ids, list) or not evidence_ids
                or any(evidence_id not in evidence_by_id for evidence_id in evidence_ids)
            ):
                raise ValueError("Generated question failed schema or evidence validation.")
            unique_ids = list(dict.fromkeys(evidence_ids))
            questions.append({
                "question_id": f"exam-q{index}-{uuid.uuid4().hex[:8]}",
                "question": question,
                "options": [option.strip() for option in options],
                "correct_option_index": correct_index,
                "explanation": explanation,
                "evidence_ids": unique_ids,
            })
    except (json.JSONDecodeError, AttributeError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=502, detail="Local model output failed exam validation. Try again or use the extractive quiz.") from exc

    session_id = uuid.uuid4().hex
    session = {
        "session_id": session_id,
        "difficulty": payload.difficulty,
        "model": model,
        "created_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "questions": questions,
        "evidence": evidence_by_id,
        "attempts": [],
    }
    job_dir = JOB_DIR / job_id
    sessions = _read_exam_sessions(job_dir)
    sessions.append(session)
    _write_json_atomically(job_dir / "exam_sessions.json", sessions[-20:], error_detail="Could not safely save exam sessions.")
    return {
        "status": "generated",
        "session_id": session_id,
        "difficulty": payload.difficulty,
        "question_count": len(questions),
        "questions": [
            {key: value for key, value in item.items() if key not in {"correct_option_index", "explanation"}}
            for item in questions
        ],
        "provider": "ollama",
        "model": model,
        "cloud_processing": False,
        "limitation": "Questions are locally AI-generated and schema/evidence-checked, but not psychometrically validated. Verify all content against the original lecture.",
    }


def _read_library_exam_sessions() -> list[dict[str, Any]]:
    """Read the bounded local cross-lecture exam store and reject malformed records."""
    path = DATA_ROOT / "library_exam_sessions.json"
    try:
        if not path.is_file():
            return []
        if path.stat().st_size > 5 * 1024 * 1024:
            raise ValueError("Library exam session store exceeds the 5 MiB safety limit.")
        value = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(value, list) or len(value) > 100:
            raise ValueError("Library exam sessions must be a list of at most 100 records.")
        for session in value:
            if not isinstance(session, dict):
                raise ValueError("Library exam session must be an object.")
            if (
                not isinstance(session.get("session_id"), str)
                or not isinstance(session.get("questions"), list)
                or not isinstance(session.get("attempts", []), list)
                or not isinstance(session.get("evidence", {}), dict)
            ):
                raise ValueError("Library exam session has an invalid shape.")
        return value
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        raise HTTPException(status_code=500, detail="Saved library exam sessions are invalid.") from exc


@app.post("/api/v1/library/exam")
def generate_library_exam(payload: LibraryExamGenerateRequest) -> dict[str, Any]:
    """Generate one source-grounded exam spanning multiple recent local lectures."""
    candidates = []
    if JOB_DIR.is_dir():
        for folder in JOB_DIR.iterdir():
            if folder.is_dir() and any(
                source.suffix.lower() in ALLOWED_EXTENSIONS
                for source in folder.glob("source.*")
            ):
                candidates.append(folder)
    candidates.sort(key=lambda folder: folder.stat().st_mtime, reverse=True)
    selected = candidates[:payload.max_lectures]
    evidence: list[dict[str, Any]] = []
    included_lecture_ids: list[str] = []
    skipped_lectures = 0

    for folder in selected:
        if len(evidence) >= 100:
            break
        try:
            lecture_evidence = _exam_source_evidence(folder.name)
        except HTTPException:
            skipped_lectures += 1
            continue
        remaining_capacity = 100 - len(evidence)
        selected_evidence = lecture_evidence[:min(8, remaining_capacity)]
        if not selected_evidence:
            continue
        lecture_number = len(included_lecture_ids) + 1
        included_lecture_ids.append(folder.name)
        for item in selected_evidence:
            evidence.append({
                **item,
                "evidence_id": f"L{lecture_number}-S{item['evidence_id'][1:]}",
                "job_id": folder.name,
            })
    if len(included_lecture_ids) < 2 or len(evidence) < 4:
        raise HTTPException(
            status_code=409,
            detail="At least two processed lectures with transcript or slide evidence are required for a library-wide exam.",
        )
    evidence = evidence[:100]
    evidence_by_id = {item["evidence_id"]: item for item in evidence}
    base_url, model = _local_ollama_config()
    evidence_payload = [
        {key: item[key] for key in ("evidence_id", "job_id", "source", "timestamp_seconds", "text")}
        for item in evidence
    ]
    prompt = (
        "Create a rigorous cross-lecture educational multiple-choice exam using ONLY the supplied "
        "source excerpts. The excerpts come from multiple lectures: deliberately test connections "
        "and comparisons only when the cited excerpts support them, and never blend conflicting "
        "claims. Return ONLY valid JSON with this exact shape: "
        '{"questions":[{"question":"...","options":["...","...","...","..."],'
        '"correct_option_index":0,"explanation":"...","evidence_ids":["L1-S1"]}]}. '
        "Produce exactly the requested number of questions. Each question must cite one or more "
        "valid evidence IDs, with four distinct plausible choices and exactly one correct answer. "
        "Never invent lecture IDs, evidence IDs, facts, or citations. If the excerpts do not support "
        "a useful question, avoid that topic. "
        f"Difficulty: {payload.difficulty}. Number of questions: {payload.question_count}.\n\n"
        "SOURCE EXCERPTS:\n" + json.dumps(evidence_payload, ensure_ascii=False)
    )
    request = urllib.request.Request(
        f"{base_url}/api/generate",
        data=json.dumps({"model": model, "prompt": prompt, "stream": False,
                         "format": "json", "options": {"temperature": 0.12}}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=180) as response:
            result = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"Local Ollama returned HTTP {exc.code}.") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise HTTPException(status_code=503, detail="Could not reach local Ollama. Start Ollama and verify the configured model.") from exc
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise HTTPException(status_code=502, detail="Local Ollama returned an invalid response.") from exc

    try:
        generated = json.loads(str(result.get("response", "")))
        raw_questions = generated.get("questions")
        if not isinstance(raw_questions, list) or len(raw_questions) != payload.question_count:
            raise ValueError("Question count mismatch.")
        questions = []
        for index, item in enumerate(raw_questions, start=1):
            if not isinstance(item, dict):
                raise ValueError("Question must be an object.")
            question = str(item.get("question", "")).strip()
            options = item.get("options")
            correct_index = item.get("correct_option_index")
            explanation = str(item.get("explanation", "")).strip()
            evidence_ids = item.get("evidence_ids")
            if (
                not question or len(question) > 1000
                or not isinstance(options, list) or len(options) != 4
                or any(not isinstance(option, str) or not option.strip() or len(option) > 400 for option in options)
                or len({option.strip().casefold() for option in options}) != 4
                or not isinstance(correct_index, int) or isinstance(correct_index, bool) or not 0 <= correct_index < 4
                or not explanation or len(explanation) > 1600
                or not isinstance(evidence_ids, list) or not evidence_ids
                or any(evidence_id not in evidence_by_id for evidence_id in evidence_ids)
            ):
                raise ValueError("Generated question failed schema or evidence validation.")
            questions.append({
                "question_id": f"library-exam-q{index}-{uuid.uuid4().hex[:8]}",
                "question": question,
                "options": [option.strip() for option in options],
                "correct_option_index": correct_index,
                "explanation": explanation,
                "evidence_ids": list(dict.fromkeys(evidence_ids)),
            })
        cited_lecture_ids = {
            evidence_by_id[evidence_id]["job_id"]
            for question in questions
            for evidence_id in question["evidence_ids"]
        }
        if len(cited_lecture_ids) < 2:
            raise ValueError("The generated exam did not cite multiple lectures.")
    except (json.JSONDecodeError, AttributeError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=502, detail="Local model output failed library exam validation. Try again.") from exc

    covered_lecture_ids = [
        lecture_id for lecture_id in included_lecture_ids
        if lecture_id in cited_lecture_ids
    ]
    session_id = uuid.uuid4().hex
    session = {
        "session_id": session_id,
        "difficulty": payload.difficulty,
        "model": model,
        "created_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "questions": questions,
        "evidence": evidence_by_id,
        "lecture_ids": covered_lecture_ids,
        "attempts": [],
    }
    sessions = _read_library_exam_sessions()
    sessions.append(session)
    DATA_ROOT.mkdir(parents=True, exist_ok=True)
    _write_json_atomically(DATA_ROOT / "library_exam_sessions.json", sessions[-100:], error_detail="Could not safely save library exam sessions.")
    return {
        "status": "generated",
        "session_id": session_id,
        "difficulty": payload.difficulty,
        "question_count": len(questions),
        "lecture_count": len(covered_lecture_ids),
        "lecture_ids": covered_lecture_ids,
        "questions": [
            {key: value for key, value in item.items() if key not in {"correct_option_index", "explanation"}}
            for item in questions
        ],
        "provider": "ollama",
        "model": model,
        "cloud_processing": False,
        "limitation": "Questions are locally AI-generated and evidence-checked, not psychometrically validated. Keyword-free exam generation relies on the selected excerpts; verify each answer against the cited lecture moments.",
    }


@app.post("/api/v1/library/exam/attempts")
def submit_library_exam_attempt(payload: ExamAttemptRequest) -> dict[str, Any]:
    """Grade a library exam answer and reveal its answer key only after submission."""
    sessions = _read_library_exam_sessions()
    session = next((item for item in sessions if item.get("session_id") == payload.session_id), None)
    if session is None:
        raise HTTPException(status_code=404, detail="Library exam session was not found.")
    question = next((item for item in session.get("questions", []) if item.get("question_id") == payload.question_id), None)
    if question is None:
        raise HTTPException(status_code=404, detail="Library exam question was not found.")
    if payload.selected_option_index >= len(question.get("options", [])):
        raise HTTPException(status_code=422, detail="Selected option is outside this question's choices.")
    if any(item.get("question_id") == payload.question_id for item in session.get("attempts", [])):
        raise HTTPException(status_code=409, detail="This library exam question has already been submitted.")
    is_correct = payload.selected_option_index == question["correct_option_index"]
    evidence = [session["evidence"][key] for key in question["evidence_ids"]]
    attempt = {
        "question_id": payload.question_id,
        "selected_option_index": payload.selected_option_index,
        "is_correct": is_correct,
        "submitted_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    }
    session.setdefault("attempts", []).append(attempt)
    _write_json_atomically(DATA_ROOT / "library_exam_sessions.json", sessions[-100:], error_detail="Could not safely save library exam sessions.")
    return {
        **attempt,
        "correct_option_index": question["correct_option_index"],
        "correct_answer": question["options"][question["correct_option_index"]],
        "explanation": question["explanation"],
        "evidence": evidence,
        "cloud_processing": False,
    }


@app.post("/api/v1/videos/{job_id}/exam/attempts")
def submit_ai_exam_attempt(job_id: str, payload: ExamAttemptRequest) -> dict[str, Any]:
    """Grade an exam response without ever exposing answer keys before submission."""
    validate_job_id(job_id)
    job_dir = JOB_DIR / job_id
    sessions = _read_exam_sessions(job_dir)
    session = next((item for item in sessions if item.get("session_id") == payload.session_id), None)
    if session is None:
        raise HTTPException(status_code=404, detail="Exam session was not found.")
    question = next((item for item in session.get("questions", []) if item.get("question_id") == payload.question_id), None)
    if question is None:
        raise HTTPException(status_code=404, detail="Exam question was not found.")
    if payload.selected_option_index >= len(question.get("options", [])):
        raise HTTPException(status_code=422, detail="Selected option is outside this question's choices.")
    prior = next((item for item in session.get("attempts", []) if item.get("question_id") == payload.question_id), None)
    if prior is not None:
        raise HTTPException(status_code=409, detail="This exam question has already been submitted.")
    is_correct = payload.selected_option_index == question["correct_option_index"]
    evidence = [session["evidence"][key] for key in question["evidence_ids"]]
    attempt = {
        "question_id": payload.question_id,
        "selected_option_index": payload.selected_option_index,
        "is_correct": is_correct,
        "submitted_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    }
    session.setdefault("attempts", []).append(attempt)
    _write_json_atomically(job_dir / "exam_sessions.json", sessions[-20:], error_detail="Could not safely save exam sessions.")
    return {
        **attempt,
        "correct_option_index": question["correct_option_index"],
        "correct_answer": question["options"][question["correct_option_index"]],
        "explanation": question["explanation"],
        "evidence": evidence,
        "cloud_processing": False,
    }


@app.get("/api/v1/study-plan")
def get_library_adaptive_study_plan(
    days: int = Query(7, ge=1, le=30),
    minutes_per_day: int = Query(30, ge=10, le=240),
    max_jobs: int = Query(20, ge=1, le=100),
) -> dict[str, Any]:
    """Build one capacity-aware study plan across the learner's local lecture library."""
    candidates = []
    if JOB_DIR.is_dir():
        for folder in JOB_DIR.iterdir():
            if folder.is_dir() and any(
                source.suffix.lower() in ALLOWED_EXTENSIONS
                for source in folder.glob("source.*")
            ):
                candidates.append(folder)
    candidates.sort(key=lambda folder: folder.stat().st_mtime, reverse=True)

    queues: dict[str, list[dict[str, Any]]] = {
        "review_due": [],
        "retry_mistakes": [],
        "retry_exam_mistakes": [],
        "learn_new": [],
    }
    totals = {
        "total_flashcards": 0,
        "due_flashcards": 0,
        "new_flashcards": 0,
        "missed_quiz_questions": 0,
        "missed_ai_exam_questions": 0,
    }
    processed_job_ids: list[str] = []
    skipped_lectures: list[dict[str, str]] = []

    for folder in candidates[:max_jobs]:
        job_id = folder.name
        try:
            plan = get_adaptive_study_plan(
                job_id=job_id,
                days=days,
                minutes_per_day=minutes_per_day,
            )
        except HTTPException as exc:
            skipped_lectures.append({
                "job_id": job_id,
                "reason": "saved_learning_data_unavailable",
                "detail": str(exc.detail),
            })
            continue

        processed_job_ids.append(job_id)
        for key in totals:
            totals[key] += int(plan["progress"].get(key, 0))

        for day in plan["days"]:
            for task in day["tasks"]:
                kind = task["kind"]
                if kind not in queues:
                    continue
                for source_id in task["source_ids"]:
                    queues[kind].append({
                        "job_id": job_id,
                        "source_id": str(source_id),
                    })

    # Add failed cross-lecture exam questions to the same capacity-aware retry
    # queue, retaining a stable session/question locator and a real source lecture.
    processed_set = set(processed_job_ids)
    for session in _read_library_exam_sessions():
        question_by_id = {
            str(question.get("question_id")): question
            for question in session.get("questions", [])
            if isinstance(question, dict)
        }
        evidence_by_id = session.get("evidence", {})
        if not isinstance(evidence_by_id, dict):
            continue
        for attempt in session.get("attempts", []):
            if not isinstance(attempt, dict) or attempt.get("is_correct") is not False:
                continue
            question_id = str(attempt.get("question_id", ""))
            question = question_by_id.get(question_id)
            if not question:
                continue
            evidence_ids = question.get("evidence_ids", [])
            if not isinstance(evidence_ids, list):
                continue
            source_jobs = []
            for evidence_id in evidence_ids:
                if not isinstance(evidence_id, str):
                    continue
                evidence_item = evidence_by_id.get(evidence_id)
                if isinstance(evidence_item, dict):
                    source_job = str(evidence_item.get("job_id", ""))
                    if source_job in processed_set and source_job not in source_jobs:
                        source_jobs.append(source_job)
            if not source_jobs:
                continue
            totals["missed_ai_exam_questions"] += 1
            queues["retry_exam_mistakes"].append({
                "job_id": source_jobs[0],
                "source_id": f"library-exam:{session.get('session_id', 'unknown')}:{question_id}",
            })

    now = datetime.now(timezone.utc)
    daily = [{
        "date": (now + timedelta(days=offset)).date().isoformat(),
        "day_number": offset + 1,
        "capacity_minutes": minutes_per_day,
        "estimated_minutes": 0,
        "tasks": [],
    } for offset in range(days)]

    minutes_per_item = {
        "review_due": 2,
        "retry_mistakes": 4,
        "retry_exam_mistakes": 5,
        "learn_new": 2,
    }
    titles = {
        "review_due": "Review due flashcards",
        "retry_mistakes": "Retry missed quiz questions",
        "retry_exam_mistakes": "Revisit missed AI exam questions",
        "learn_new": "Learn new flashcards",
    }
    cursors = {kind: 0 for kind in queues}
    for day in daily:
        for kind in ("review_due", "retry_mistakes", "retry_exam_mistakes", "learn_new"):
            remaining = minutes_per_day - day["estimated_minutes"]
            capacity = remaining // minutes_per_item[kind]
            while capacity > 0 and cursors[kind] < len(queues[kind]):
                first = queues[kind][cursors[kind]]
                job_id = first["job_id"]
                same_job_items = []
                while (
                    cursors[kind] < len(queues[kind])
                    and queues[kind][cursors[kind]]["job_id"] == job_id
                    and len(same_job_items) < capacity
                ):
                    same_job_items.append(queues[kind][cursors[kind]]["source_id"])
                    cursors[kind] += 1
                if not same_job_items:
                    break
                estimate = len(same_job_items) * minutes_per_item[kind]
                day["tasks"].append({
                    "kind": kind,
                    "title": titles[kind],
                    "job_id": job_id,
                    "item_count": len(same_job_items),
                    "estimated_minutes": estimate,
                    "source_ids": same_job_items,
                })
                day["estimated_minutes"] += estimate
                capacity = (minutes_per_day - day["estimated_minutes"]) // minutes_per_item[kind]

    scheduled_by_kind = {
        kind: sum(
            task["item_count"]
            for day in daily
            for task in day["tasks"]
            if task["kind"] == kind
        )
        for kind in queues
    }
    scheduled = {
        "due_flashcards": scheduled_by_kind["review_due"],
        "quiz_retries": scheduled_by_kind["retry_mistakes"],
        "ai_exam_retries": scheduled_by_kind["retry_exam_mistakes"],
        "new_flashcards": scheduled_by_kind["learn_new"],
    }
    unscheduled = {
        "due_flashcards": totals["due_flashcards"] - scheduled["due_flashcards"],
        "quiz_retries": totals["missed_quiz_questions"] - scheduled["quiz_retries"],
        "ai_exam_retries": totals["missed_ai_exam_questions"] - scheduled["ai_exam_retries"],
        "new_flashcards": totals["new_flashcards"] - scheduled["new_flashcards"],
    }
    return {
        "scope": "learner_local_library",
        "status": "generated",
        "horizon_days": days,
        "minutes_per_day": minutes_per_day,
        "processed_lecture_count": len(processed_job_ids),
        "available_lecture_count": len(candidates),
        "processed_job_ids": processed_job_ids,
        "skipped_lectures": skipped_lectures,
        "progress": totals,
        "scheduled": scheduled,
        "unscheduled": unscheduled,
        "days": daily,
        "planning_method": "library_wide_priority_queue_due_reviews_then_missed_quizzes_then_missed_ai_exam_questions_then_new_cards",
        "cloud_processing": False,
        "limitations": [
            "The plan aggregates saved local activity from the most recently updated lecture folders; it does not infer learning from passive video views.",
            "A shared daily time budget is enforced across lectures, rather than granting every lecture its own full daily capacity.",
            "Task estimates are transparent heuristics, not measured completion times or a validated mastery model.",
            "Lectures with unreadable saved learning data are listed as skipped instead of silently treated as complete.",
        ],
    }


@app.get("/api/v1/study-plan/calendar.ics")
def export_library_study_calendar(
    days: int = Query(7, ge=1, le=30),
    minutes_per_day: int = Query(30, ge=10, le=240),
    max_jobs: int = Query(50, ge=1, le=100),
) -> PlainTextResponse:
    """Export the local library study plan as all-day calendar placeholders."""
    plan = get_library_adaptive_study_plan(
        days=days,
        minutes_per_day=minutes_per_day,
        max_jobs=max_jobs,
    )

    def escape_ics(value: Any) -> str:
        return (
            str(value if value is not None else "")
            .replace("\\", "\\\\")
            .replace("\r\n", "\n")
            .replace("\r", "\n")
            .replace("\n", "\\n")
            .replace(",", "\\,")
            .replace(";", "\\;")
        )

    def fold_ics_line(line: str) -> str:
        parts: list[str] = []
        current = ""
        for character in line:
            candidate = current + character
            if current and len(candidate.encode("utf-8")) > 73:
                parts.append(current)
                current = " " + character
            else:
                current = candidate
        parts.append(current)
        return "\r\n".join(parts)

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//AI Student//Local Study Planner//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        "X-WR-CALNAME:AI Student Study Plan",
        "X-WR-CALDESC:Local study tasks; all-day placeholders without assigned start times.",
    ]
    event_count = 0
    for day in plan["days"]:
        start_date = datetime.fromisoformat(str(day["date"])).date()
        start_value = start_date.strftime("%Y%m%d")
        end_value = (start_date + timedelta(days=1)).strftime("%Y%m%d")
        for task in day["tasks"]:
            source_ids = ", ".join(str(item) for item in task.get("source_ids", []))
            description = (
                f"All-day placeholder: choose a start time manually. "
                f"Estimated effort: {task['estimated_minutes']} minutes. "
                f"Lecture ID: {task['job_id']}. Source IDs: {source_ids}. "
                "This plan is heuristic and does not represent measured completion time."
            )
            lines.extend([
                "BEGIN:VEVENT",
                f"UID:{uuid.uuid4().hex}@ai-student.local",
                f"DTSTAMP:{stamp}",
                f"DTSTART;VALUE=DATE:{start_value}",
                f"DTEND;VALUE=DATE:{end_value}",
                f"SUMMARY:{escape_ics(task['title'])}",
                f"DESCRIPTION:{escape_ics(description)}",
                "STATUS:TENTATIVE",
                "TRANSP:TRANSPARENT",
                "END:VEVENT",
            ])
            event_count += 1
    lines.extend([
        f"X-AI-STUDENT-EVENT-COUNT:{event_count}",
        f"X-AI-STUDENT-LECTURES-PROCESSED:{plan['processed_lecture_count']}",
        "END:VCALENDAR",
    ])
    content = "\r\n".join(
        part for line in lines for part in fold_ics_line(line).split("\r\n")
    ) + "\r\n"
    return PlainTextResponse(
        content=content,
        media_type="text/calendar; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="ai-student-study-plan.ics"'},
    )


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

    reviews = _read_flashcard_review_state(review_path)
    attempts = _read_quiz_attempt_history(attempts_path)
    exam_sessions = _read_exam_sessions(job_dir)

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
    failed_exam_ids = list(dict.fromkeys(
        f"{session.get('session_id')}:{attempt.get('question_id')}"
        for session in exam_sessions if isinstance(session, dict)
        for attempt in session.get("attempts", []) if isinstance(attempt, dict)
        and attempt.get("is_correct") is False and attempt.get("question_id")
        and session.get("session_id")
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
    schedule("retry_exam_mistakes", "Revisit missed AI exam questions", failed_exam_ids, 5)
    schedule("learn_new", "Learn new flashcards", new_cards, 2)

    scheduled_due = sum(task["item_count"] for day in daily for task in day["tasks"] if task["kind"] == "review_due")
    scheduled_retries = sum(task["item_count"] for day in daily for task in day["tasks"] if task["kind"] == "retry_mistakes")
    scheduled_exam_retries = sum(task["item_count"] for day in daily for task in day["tasks"] if task["kind"] == "retry_exam_mistakes")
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
            "missed_ai_exam_questions": len(failed_exam_ids),
        },
        "scheduled": {
            "due_flashcards": scheduled_due,
            "quiz_retries": scheduled_retries,
            "ai_exam_retries": scheduled_exam_retries,
            "new_flashcards": scheduled_new,
        },
        "unscheduled": {
            "due_flashcards": len(due_cards) - scheduled_due,
            "quiz_retries": len(failed_quiz_ids) - scheduled_retries,
            "ai_exam_retries": len(failed_exam_ids) - scheduled_exam_retries,
            "new_flashcards": len(new_cards) - scheduled_new,
        },
        "days": daily,
        "planning_method": "due_reviews_then_missed_quizzes_then_missed_ai_exam_questions_then_new_cards",
        "cloud_processing": False,
        "limitation": "This transparent heuristic plan uses saved flashcard reviews, quiz attempts, and submitted AI exam mistakes. It is not a validated mastery model and does not infer learning from passive video views.",
    }


def _read_flashcard_review_state(path: Path) -> dict[str, dict[str, Any]]:
    """Load bounded spaced-repetition state and reject malformed or non-finite values."""
    try:
        if not path.is_file():
            return {}
        if path.stat().st_size > 2 * 1024 * 1024:
            raise ValueError("Flashcard review state exceeds 2 MiB.")
        value = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(value, dict) or len(value) > 100:
            raise ValueError("Flashcard review state must contain at most 100 cards.")
        for card_id, state in value.items():
            if not isinstance(card_id, str) or not card_id or len(card_id) > 160 or not isinstance(state, dict):
                raise ValueError("Flashcard review record has an invalid shape.")
            repetitions, interval, ease = state.get("repetitions", 0), state.get("interval_days", 0), state.get("ease_factor", 2.5)
            if isinstance(repetitions, bool) or not isinstance(repetitions, int) or not 0 <= repetitions <= 10000:
                raise ValueError("Flashcard repetition count is invalid.")
            if isinstance(interval, bool) or not isinstance(interval, (int, float)) or not math.isfinite(interval) or not 0 <= interval <= 36500:
                raise ValueError("Flashcard interval is invalid.")
            if isinstance(ease, bool) or not isinstance(ease, (int, float)) or not math.isfinite(ease) or not 1.0 <= ease <= 4.0:
                raise ValueError("Flashcard ease factor is invalid.")
            for key in ("due_at", "last_reviewed_at"):
                stamp = state.get(key)
                if stamp is not None:
                    if not isinstance(stamp, str) or datetime.fromisoformat(stamp.replace("Z", "+00:00")).tzinfo is None:
                        raise ValueError("Flashcard timestamp is invalid.")
            rating = state.get("last_rating")
            if rating is not None and (isinstance(rating, bool) or not isinstance(rating, int) or rating not in range(4)):
                raise ValueError("Flashcard rating is invalid.")
        return value
    except (OSError, json.JSONDecodeError, ValueError, OverflowError) as exc:
        raise HTTPException(status_code=500, detail="Saved flashcard review state is invalid.") from exc


def _read_quiz_attempt_history(path: Path) -> list[dict[str, Any]]:
    """Load a bounded quiz history without silently accepting malformed attempts."""
    try:
        if not path.is_file():
            return []
        if path.stat().st_size > 5 * 1024 * 1024:
            raise ValueError("Quiz attempt history exceeds 5 MiB.")
        value = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(value, list) or len(value) > 1000:
            raise ValueError("Quiz attempt history must contain at most 1000 records.")
        for attempt in value:
            index = attempt.get("selected_option_index") if isinstance(attempt, dict) else None
            if not isinstance(attempt, dict) or not isinstance(attempt.get("quiz_id"), str) or not isinstance(attempt.get("is_correct"), bool) or (index is not None and (isinstance(index, bool) or not isinstance(index, int) or index < 0)):
                raise ValueError("Quiz attempt record has an invalid shape.")
        return value
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        raise HTTPException(status_code=500, detail="Saved quiz attempts are invalid.") from exc


@app.get("/api/v1/videos/{job_id}/flashcards/review")
def get_flashcard_review_queue(job_id: str) -> dict[str, Any]:
    """Return source-grounded cards with locally persisted spaced-repetition state."""
    validate_job_id(job_id)
    cards_response = generate_extractive_flashcards(job_id, limit=100)
    cards = cards_response["cards"]
    review_path = JOB_DIR / job_id / "flashcard_reviews.json"
    reviews = _read_flashcard_review_state(review_path)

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
    reviews = _read_flashcard_review_state(review_path)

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
    _write_json_atomically(review_path, reviews, max_bytes=2 * 1024 * 1024, error_detail="Could not safely save flashcard review state.")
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


@app.post("/api/v1/library/tutor")
def library_personal_tutor(payload: LibraryTutorRequest) -> dict[str, Any]:
    """Answer across the learner's local lecture library using selected source excerpts."""
    import re

    question = payload.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Question cannot be blank.")
    stop_words = {
        "a", "an", "and", "are", "as", "at", "be", "by", "can", "do", "does",
        "for", "from", "how", "i", "in", "is", "it", "of", "on", "or", "that",
        "the", "this", "to", "was", "what", "when", "where", "which", "who",
        "why", "with", "ی", "و", "از", "به", "در", "را", "که", "چی", "چه",
        "چگونه", "چرا", "است", "هست", "برای", "این", "آن", "یک", "های",
    }
    tokens = [
        token.casefold()
        for token in re.findall(r"[^\W_]+", question, flags=re.UNICODE)
        if len(token) > 1 and token.casefold() not in stop_words
    ]
    if not tokens:
        raise HTTPException(status_code=400, detail="Please include a meaningful topic word.")

    candidates = []
    if JOB_DIR.is_dir():
        for folder in JOB_DIR.iterdir():
            if folder.is_dir() and any(
                source.suffix.lower() in ALLOWED_EXTENSIONS
                for source in folder.glob("source.*")
            ):
                candidates.append(folder)
    candidates.sort(key=lambda folder: folder.stat().st_mtime, reverse=True)
    selected = candidates[:payload.max_lectures]
    evidence: list[dict[str, Any]] = []
    skipped_lectures = 0

    for folder in selected:
        job_id = folder.name
        for filename, collection, source_name in (
            ("transcript.json", "segments", "speech transcript"),
            ("ocr.json", "results", "slide OCR"),
        ):
            path = folder / filename
            if not path.is_file():
                continue
            try:
                artifact_type = "transcript" if collection == "segments" else "ocr"
                stored = _read_bounded_json_file(path, artifact_type=artifact_type)
                records = stored.get(collection, [])
                if not isinstance(records, list):
                    raise ValueError("Invalid evidence collection")
                for record in records:
                    if len(evidence) >= 2_000:
                        break
                    if not isinstance(record, dict):
                        continue
                    content = str(record.get("text", "")).strip()
                    matched = sorted({token for token in tokens if token in content.casefold()})
                    if not matched:
                        continue
                    timestamp = float(record.get("start", record.get("timestamp_seconds", 0)) or 0)
                    evidence.append({
                        "evidence_id": f"L{len(evidence) + 1}",
                        "job_id": job_id,
                        "source": source_name,
                        "timestamp_seconds": timestamp,
                        "text": content[:1800],
                        "matched_terms": matched,
                    })
            except (OSError, json.JSONDecodeError, TypeError, ValueError, HTTPException):
                skipped_lectures += 1
                continue
            if len(evidence) >= 2_000:
                break

    evidence.sort(key=lambda item: (-len(item["matched_terms"]), item["job_id"], item["timestamp_seconds"]))
    evidence = evidence[:16]
    if not evidence:
        raise HTTPException(
            status_code=409,
            detail="No matching evidence was found in the selected local lectures. No answer was generated.",
        )

    base_url, model = _local_ollama_config()
    DATA_ROOT.mkdir(parents=True, exist_ok=True)
    sessions_path = DATA_ROOT / "library_tutor_sessions.json"
    sessions = _read_tutor_session_store(
        sessions_path, error_detail="Saved library tutor sessions are invalid."
    )

    session_id = payload.session_id or uuid.uuid4().hex
    session = sessions.get(session_id, {"messages": []})
    if not isinstance(session, dict) or not isinstance(session.get("messages", []), list):
        raise HTTPException(status_code=500, detail="Saved library tutor session is invalid.")
    history = session.get("messages", [])[-8:]
    evidence_text = "\n".join(
        f"[{item['evidence_id']} | lecture {item['job_id']} | {item['timestamp_seconds']:.1f}s | "
        f"{item['source']} | matched: {', '.join(item['matched_terms'])}] {item['text']}"
        for item in evidence
    )
    history_text = "\n".join(
        f"{message.get('role', 'user')}: {str(message.get('content', ''))[:1200]}"
        for message in history if isinstance(message, dict)
    )
    prompt = (
        "You are a careful cross-lecture personal tutor. Answer the latest question using ONLY "
        "the supplied excerpts and short conversation history. Sources may come from different "
        "lectures; keep them distinct and never merge contradictory statements into one fact. "
        "Do not use outside knowledge. If evidence is insufficient or conflicting, say so explicitly. "
        "Explain clearly in the learner's language. Never invent lecture IDs, timestamps, quotations, "
        "or citations. The application attaches evidence separately.\n\nCONVERSATION:\n"
        + history_text + "\n\nLOCAL LECTURE EVIDENCE:\n" + evidence_text
        + "\n\nLATEST QUESTION:\n" + question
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
    _write_json_atomically(sessions_path, sessions, error_detail="Could not safely save tutor sessions.")
    return {
        "session_id": session_id,
        "answer": answer,
        "evidence": evidence,
        "history": messages[-20:],
        "model": model,
        "provider": "ollama",
        "processed_lecture_count": len(selected),
        "available_lecture_count": len(candidates),
        "skipped_lecture_count": skipped_lectures,
        "cloud_processing": False,
        "limitation": "Answers use keyword-retrieved transcript/OCR excerpts from recent local lectures. Retrieval can miss synonyms and relevant passages; verify important claims against each original lecture.",
    }



_JSON_WRITE_LOCK = threading.RLock()


def _write_json_atomically(path: Path, value: Any, *, max_bytes: int = 5 * 1024 * 1024, error_detail: str = "Could not safely save local learning data.") -> None:
    """Write bounded JSON with serialized in-process replacement and atomic destination updates."""
    path.parent.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(value, ensure_ascii=False, indent=2)
    if len(serialized.encode("utf-8")) > max_bytes:
        raise HTTPException(status_code=413, detail="Local learning data exceeds its safety limit.")
    temporary = path.with_name(f"{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        with _JSON_WRITE_LOCK:
            temporary.write_text(serialized, encoding="utf-8")
            os.replace(temporary, path)
    except OSError as exc:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass
        raise HTTPException(status_code=500, detail=error_detail) from exc


def _read_bounded_json_file(
    path: Path,
    *,
    max_bytes: int | None = None,
    error_detail: str = "Stored local artifact is invalid.",
    artifact_type: str | None = None,
) -> dict[str, Any]:
    """Read a bounded JSON object without trusting files in the local data directory."""
    if max_bytes is None:
        max_bytes = MAX_STORED_VIDEO_ARTIFACT_BYTES
    try:
        if path.stat().st_size > max_bytes:
            raise HTTPException(status_code=500, detail=f"{error_detail} File exceeds the safety limit.")
        raw = path.read_bytes()
        if len(raw) > max_bytes:
            raise HTTPException(status_code=500, detail=f"{error_detail} File exceeds the safety limit.")
        value = json.loads(raw.decode("utf-8"))
    except HTTPException:
        raise
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=500, detail=error_detail) from exc
    if not isinstance(value, dict):
        raise HTTPException(status_code=500, detail=error_detail)

    def invalid_shape() -> None:
        raise HTTPException(status_code=500, detail=error_detail)

    if artifact_type == "transcript" and "segments" in value:
        segments = value["segments"]
        if not isinstance(segments, list) or len(segments) > 100_000:
            invalid_shape()
        for segment in segments:
            if not isinstance(segment, dict) or not isinstance(segment.get("text"), str) or len(segment["text"]) > 20_000:
                invalid_shape()
            for field in ("start", "end"):
                if field == "end" and field not in segment:
                    continue
                number = segment.get(field)
                if isinstance(number, bool) or not isinstance(number, (int, float)) or not math.isfinite(number) or number < 0:
                    invalid_shape()
            if "end" in segment and segment["end"] < segment["start"]:
                invalid_shape()
    elif artifact_type == "ocr" and "results" in value:
        results = value["results"]
        if not isinstance(results, list) or len(results) > 10_000:
            invalid_shape()
        for result in results:
            if not isinstance(result, dict) or not isinstance(result.get("text"), str) or len(result["text"]) > 20_000:
                invalid_shape()
            timestamp = result.get("timestamp_seconds")
            if isinstance(timestamp, bool) or not isinstance(timestamp, (int, float)) or not math.isfinite(timestamp) or timestamp < 0:
                invalid_shape()
            frame_name = result.get("frame")
            if frame_name is not None and (not isinstance(frame_name, str) or Path(frame_name).name != frame_name):
                invalid_shape()
    elif artifact_type == "keyframes":
        interval = value.get("interval_seconds", 30)
        frames = value.get("frames", [])
        if isinstance(interval, bool) or not isinstance(interval, (int, float)) or not math.isfinite(interval) or not 1 <= interval <= 3600:
            invalid_shape()
        if not isinstance(frames, list) or len(frames) > 120:
            invalid_shape()
        for frame in frames:
            if not isinstance(frame, dict) or not isinstance(frame.get("file"), str) or Path(frame["file"]).name != frame["file"]:
                invalid_shape()
            timestamp = frame.get("timestamp_seconds")
            if isinstance(timestamp, bool) or not isinstance(timestamp, (int, float)) or not math.isfinite(timestamp) or timestamp < 0:
                invalid_shape()
    return value


def _read_library_practice_sessions() -> dict[str, dict[str, Any]]:
    path = DATA_ROOT / "library_practice_sessions.json"
    try:
        if not path.is_file():
            return {}
        if path.stat().st_size > 5 * 1024 * 1024:
            raise ValueError("Practice session store exceeds 5 MiB.")
        value = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(value, dict) or len(value) > 100:
            raise ValueError("Practice session store must contain at most 100 sessions.")
        for session_id, session in value.items():
            evidence = session.get("evidence", []) if isinstance(session, dict) else []
            attempts = session.get("attempts", []) if isinstance(session, dict) else []
            if (
                not isinstance(session_id, str) or not re.fullmatch(r"[0-9a-f]{32}", session_id)
                or not isinstance(session, dict)
                or session.get("session_id") != session_id
                or session.get("stage") not in ("awaiting_step", "solution_revealed")
                or not isinstance(session.get("question"), str) or not session["question"].strip()
                or len(session["question"]) > 2000
                or not isinstance(session.get("hint"), str) or len(session["hint"]) > 12000
                or not isinstance(evidence, list) or not 1 <= len(evidence) <= 16
                or any(
                    not isinstance(item, dict)
                    or not isinstance(item.get("evidence_id"), str)
                    or not re.fullmatch(r"P[1-9][0-9]?", item["evidence_id"])
                    or not isinstance(item.get("job_id"), str)
                    or not re.fullmatch(r"[0-9a-f]{32}", item["job_id"])
                    or not isinstance(item.get("source"), str) or len(item["source"]) > 80
                    or isinstance(item.get("timestamp_seconds"), bool)
                    or not isinstance(item.get("timestamp_seconds"), (int, float))
                    or not math.isfinite(item["timestamp_seconds"])
                    or item["timestamp_seconds"] < 0
                    or not isinstance(item.get("text"), str) or len(item["text"]) > 1800
                    or not isinstance(item.get("matched_terms", []), list)
                    or len(item.get("matched_terms", [])) > 20
                    or any(not isinstance(term, str) or len(term) > 80 for term in item.get("matched_terms", []))
                    for item in evidence
                )
                or not isinstance(attempts, list) or len(attempts) > 8
                or any(
                    not isinstance(item, dict)
                    or not isinstance(item.get("learner_step"), str)
                    or not item["learner_step"].strip() or len(item["learner_step"]) > 2000
                    or not isinstance(item.get("feedback"), str)
                    or not item["feedback"].strip() or len(item["feedback"]) > 12000
                    for item in attempts
                )
                or (
                    session.get("stage") == "solution_revealed"
                    and (not isinstance(session.get("solution"), str) or not session["solution"].strip() or len(session["solution"]) > 12000)
                )
            ):
                raise ValueError("Practice session has an invalid shape or state.")
        return value
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        raise HTTPException(status_code=500, detail="Saved practice sessions are invalid.") from exc


def _write_library_practice_sessions(sessions: dict[str, dict[str, Any]]) -> None:
    """Persist bounded practice state with unique temporary files and atomic replacement."""
    if len(sessions) > 100:
        raise HTTPException(status_code=413, detail="Practice session store reached its 100-session limit.")
    path = DATA_ROOT / "library_practice_sessions.json"
    DATA_ROOT.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(sessions, ensure_ascii=False, indent=2)
    if len(serialized.encode("utf-8")) > 5 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Practice session store exceeds the 5 MiB safety limit.")
    temporary = path.with_name(f"{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        with _JSON_WRITE_LOCK:
            temporary.write_text(serialized, encoding="utf-8")
            os.replace(temporary, path)
    except OSError as exc:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass
        raise HTTPException(status_code=500, detail="Could not safely save practice sessions.") from exc


def _practice_session_summary(session: dict[str, Any]) -> dict[str, Any]:
    return {
        "session_id": session["session_id"],
        "question": session["question"],
        "stage": session["stage"],
        "attempt_count": len(session.get("attempts", [])),
        "evidence_count": len(session.get("evidence", [])),
        "created_at": session.get("created_at"),
        "updated_at": session.get("updated_at"),
    }


@app.get("/api/v1/library/practice/sessions")
def list_library_practice_sessions(limit: int = Query(10, ge=1, le=50)) -> dict[str, Any]:
    sessions = _read_library_practice_sessions()
    ordered = sorted(
        sessions.values(),
        key=lambda item: str(item.get("updated_at", item.get("created_at", ""))),
        reverse=True,
    )[:limit]
    return {
        "sessions": [_practice_session_summary(item) for item in ordered],
        "count": len(ordered),
        "cloud_processing": False,
    }


@app.get("/api/v1/library/practice/sessions/{session_id}")
def get_library_practice_session(session_id: str) -> dict[str, Any]:
    if not re.fullmatch(r"[0-9a-f]{32}", session_id):
        raise HTTPException(status_code=400, detail="Invalid practice session ID.")
    session = _read_library_practice_sessions().get(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Practice session was not found.")
    return {**session, "cloud_processing": False}


@app.delete("/api/v1/library/practice/sessions/{session_id}")
def delete_library_practice_session(session_id: str) -> dict[str, Any]:
    if not re.fullmatch(r"[0-9a-f]{32}", session_id):
        raise HTTPException(status_code=400, detail="Invalid practice session ID.")
    sessions = _read_library_practice_sessions()
    if session_id not in sessions:
        raise HTTPException(status_code=404, detail="Practice session was not found.")
    sessions.pop(session_id)
    _write_library_practice_sessions(sessions)
    return {"status": "deleted", "session_id": session_id, "cloud_processing": False}


def _collect_library_practice_evidence(question: str, max_lectures: int) -> tuple[list[dict[str, Any]], int, int]:
    import re

    stop_words = {
        "a", "an", "and", "are", "as", "at", "be", "by", "can", "do", "does",
        "for", "from", "how", "i", "in", "is", "it", "of", "on", "or", "that",
        "the", "this", "to", "was", "what", "when", "where", "which", "who",
        "why", "with", "ی", "و", "از", "به", "در", "را", "که", "چی", "چه",
        "چگونه", "چرا", "است", "هست", "برای", "این", "آن", "یک", "های",
    }
    tokens = [
        token.casefold()
        for token in re.findall(r"[^\W_]+", question, flags=re.UNICODE)
        if len(token) > 1 and token.casefold() not in stop_words
    ]
    if not tokens:
        raise HTTPException(status_code=400, detail="Please include a meaningful topic word.")

    candidates = []
    if JOB_DIR.is_dir():
        for folder in JOB_DIR.iterdir():
            if folder.is_dir() and any(
                source.suffix.lower() in ALLOWED_EXTENSIONS
                for source in folder.glob("source.*")
            ):
                candidates.append(folder)
    candidates.sort(key=lambda folder: folder.stat().st_mtime, reverse=True)
    selected = candidates[:max_lectures]
    evidence: list[dict[str, Any]] = []
    skipped = 0
    for folder in selected:
        for filename, collection, source_name in (
            ("transcript.json", "segments", "speech transcript"),
            ("ocr.json", "results", "slide OCR"),
        ):
            path = folder / filename
            if not path.is_file():
                continue
            try:
                artifact_type = "transcript" if collection == "segments" else "ocr"
                stored = _read_bounded_json_file(path, artifact_type=artifact_type)
                records = stored.get(collection, [])
                if not isinstance(records, list):
                    raise ValueError("Invalid evidence collection.")
                for record in records:
                    if len(evidence) >= 2_000:
                        break
                    if not isinstance(record, dict):
                        continue
                    content = str(record.get("text", "")).strip()
                    matched = sorted({token for token in tokens if token in content.casefold()})[:20]
                    if not matched:
                        continue
                    timestamp = float(record.get("start", record.get("timestamp_seconds", 0)) or 0)
                    evidence.append({
                        "job_id": folder.name,
                        "source": source_name,
                        "timestamp_seconds": timestamp,
                        "text": content[:1800],
                        "matched_terms": matched,
                    })
            except (OSError, json.JSONDecodeError, TypeError, ValueError, HTTPException):
                skipped += 1
                continue
            if len(evidence) >= 2_000:
                break
    evidence.sort(key=lambda item: (-len(item["matched_terms"]), item["job_id"], item["timestamp_seconds"]))
    evidence = evidence[:16]
    for index, item in enumerate(evidence, start=1):
        item["evidence_id"] = f"P{index}"
    return evidence, len(selected), skipped


def _run_practice_prompt(prompt: str) -> tuple[str, str]:
    base_url, model = _local_ollama_config()
    request = urllib.request.Request(
        f"{base_url}/api/generate",
        data=json.dumps({
            "model": model,
            "prompt": prompt,
            "stream": False,
            "options": {"temperature": 0.1},
        }).encode("utf-8"),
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
    if not isinstance(result, dict):
        raise HTTPException(status_code=502, detail="Local practice model returned an invalid response shape.")
    answer = str(result.get("response", "")).strip()
    if not answer or len(answer) > 12000:
        raise HTTPException(status_code=502, detail="Local practice model returned an empty or oversized response.")
    return answer, model


def _practice_evidence_text(evidence: list[dict[str, Any]]) -> str:
    return "\n".join(
        f"[{item['evidence_id']} | lecture {item['job_id']} | {item['timestamp_seconds']:.1f}s | {item['source']}] {item['text']}"
        for item in evidence
    )


@app.post("/api/v1/library/practice")
def start_library_practice(payload: LibraryPracticeStartRequest) -> dict[str, Any]:
    """Start a staged, source-grounded problem-solving session with one local hint."""
    question = payload.question.strip()
    evidence, processed_count, skipped_count = _collect_library_practice_evidence(
        question, payload.max_lectures
    )
    if not evidence:
        raise HTTPException(
            status_code=409,
            detail="No matching lecture evidence was found. No practice prompt was generated.",
        )
    evidence_text = _practice_evidence_text(evidence)
    prompt = (
        "You are a Socratic study coach. Use ONLY the supplied local lecture excerpts. "
        "Give one short orienting hint that helps the learner begin reasoning. Do NOT give "
        "the final answer, a worked solution, or the decisive conclusion. Ask the learner "
        "to write the first intermediate step in their own words. If the excerpts do not "
        "support the problem, say what evidence is missing instead of using outside knowledge. "
        "Do not invent facts, citations, lecture IDs or timestamps. Reply in the learner's language.\n\n"
        f"PROBLEM:\n{question}\n\nSOURCE EXCERPTS:\n{evidence_text}"
    )
    hint, model = _run_practice_prompt(prompt)
    session_id = uuid.uuid4().hex
    sessions = _read_library_practice_sessions()
    now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    sessions[session_id] = {
        "session_id": session_id,
        "question": question,
        "stage": "awaiting_step",
        "hint": hint,
        "evidence": evidence,
        "attempts": [],
        "model": model,
        "created_at": now,
        "updated_at": now,
    }
    sessions = dict(list(sessions.items())[-100:])
    _write_library_practice_sessions(sessions)
    return {
        "session_id": session_id,
        "stage": "awaiting_step",
        "hint": hint,
        "question": question,
        "evidence": evidence,
        "processed_lecture_count": processed_count,
        "skipped_lecture_count": skipped_count,
        "model": model,
        "cloud_processing": False,
        "limitation": "Hints and feedback are locally AI-generated and evidence-bounded, but are not independently validated solutions. Verify reasoning against the cited source moments.",
    }


@app.post("/api/v1/library/practice/step")
def submit_library_practice_step(payload: LibraryPracticeStepRequest) -> dict[str, Any]:
    """Evaluate an intermediate learner step without immediately revealing the solution."""
    sessions = _read_library_practice_sessions()
    session = sessions.get(payload.session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Practice session was not found.")
    if session.get("stage") != "awaiting_step":
        raise HTTPException(status_code=409, detail="This practice session is no longer accepting intermediate steps.")
    attempts = session.get("attempts", [])
    if len(attempts) >= 8:
        raise HTTPException(status_code=409, detail="This practice session reached its eight-step limit.")
    evidence = session.get("evidence", [])
    if not evidence:
        raise HTTPException(status_code=409, detail="This practice session has no saved source evidence.")
    latest_step = payload.learner_step.strip()
    prompt = (
        "You are a Socratic study coach. Evaluate the learner's latest intermediate step using "
        "ONLY the supplied lecture excerpts. Identify what is supported, what is missing, and "
        "one specific next reasoning move. Do NOT reveal the final answer or a complete worked "
        "solution. If the step is unsupported by the excerpts, say so clearly. Do not infer "
        "correctness beyond the evidence. Reply in the learner's language.\n\n"
        f"PROBLEM:\n{session.get('question', '')}\n\nPREVIOUS STEPS:\n"
        + "\n".join(str(item.get("learner_step", "")) for item in attempts)
        + f"\n\nLATEST LEARNER STEP:\n{latest_step}\n\nSOURCE EXCERPTS:\n"
        + _practice_evidence_text(evidence)
    )
    feedback, model = _run_practice_prompt(prompt)
    now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    attempts.append({
        "learner_step": latest_step,
        "feedback": feedback,
        "submitted_at": now,
    })
    session["attempts"] = attempts[-8:]
    session["stage"] = "awaiting_step"
    session["updated_at"] = now
    sessions[payload.session_id] = session
    _write_library_practice_sessions(sessions)
    return {
        "session_id": payload.session_id,
        "stage": session["stage"],
        "step_count": len(session["attempts"]),
        "feedback": feedback,
        "evidence": evidence,
        "can_reveal_solution": True,
        "cloud_processing": False,
    }


@app.post("/api/v1/library/practice/solution")
def reveal_library_practice_solution(payload: LibraryPracticeSolutionRequest) -> dict[str, Any]:
    """Reveal a source-bounded worked explanation only after a learner attempt."""
    sessions = _read_library_practice_sessions()
    session = sessions.get(payload.session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Practice session was not found.")
    if session.get("stage") == "solution_revealed":
        raise HTTPException(status_code=409, detail="The worked solution has already been revealed for this practice session.")
    if session.get("stage") != "awaiting_step":
        raise HTTPException(status_code=409, detail="This practice session is not ready for a worked solution.")
    if not session.get("attempts"):
        raise HTTPException(status_code=409, detail="Submit at least one intermediate step before requesting a worked solution.")
    evidence = session.get("evidence", [])
    if not evidence:
        raise HTTPException(status_code=409, detail="This practice session has no saved source evidence.")
    prompt = (
        "You are a careful worked-solution tutor. Explain a complete step-by-step solution "
        "using ONLY the supplied lecture excerpts. Separate directly supported facts from any "
        "calculation or logical deduction. If the source does not contain enough information "
        "to solve the problem, explicitly stop and identify the missing premise; never fill gaps "
        "with outside knowledge. Address the learner's submitted work constructively. Cite no "
        "invented evidence IDs, page numbers, or timestamps. Reply in the learner's language.\n\n"
        f"PROBLEM:\n{session.get('question', '')}\n\nLEARNER WORK:\n"
        + "\n".join(str(item.get("learner_step", "")) for item in session.get("attempts", []))
        + "\n\nSOURCE EXCERPTS:\n" + _practice_evidence_text(evidence)
    )
    solution, model = _run_practice_prompt(prompt)
    now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    session["stage"] = "solution_revealed"
    session["solution"] = solution
    session["updated_at"] = now
    sessions[payload.session_id] = session
    _write_library_practice_sessions(sessions)
    return {
        "session_id": payload.session_id,
        "stage": "solution_revealed",
        "solution": solution,
        "evidence": evidence,
        "model": model,
        "cloud_processing": False,
        "limitation": "The solution is AI-generated from retrieved excerpts and is not independently validated. Check calculations and important claims against the original lecture.",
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
            transcript = _read_bounded_json_file(transcript_path, error_detail="Stored transcript is invalid.", artifact_type="transcript")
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
            ocr = _read_bounded_json_file(ocr_path, error_detail="Stored OCR results are invalid.", artifact_type="ocr")
            for index, item in enumerate(ocr.get("results", []), start=1):
                if len(evidence) >= 2_000:
                    break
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

    lecture_evidence_count = len(evidence)
    research_document_count = 0
    research_index_characters = 0
    if payload.include_research and RESEARCH_DIR.is_dir():
        research_paths = sorted(RESEARCH_DIR.glob("*/document.json"), key=lambda item: item.parent.name)[:MAX_RESEARCH_INDEX_DOCUMENTS]
        for path in research_paths:
            try:
                stored = _load_research_document(path.parent.name)
                metadata = stored["metadata"]
                document_id = str(metadata.get("document_id", path.parent.name))
                if len(document_id) != 32 or any(char not in "0123456789abcdef" for char in document_id.lower()):
                    continue
                research_document_count += 1
                sections = stored.get("sections", []) if isinstance(stored.get("sections", []), list) else []
                for page in stored["pages"]:
                    if len(evidence) >= 2_000:
                        break
                    content = page.get("text", "").strip()
                    if research_index_characters + len(content) > MAX_RESEARCH_INDEX_CHARACTERS:
                        break
                    research_index_characters += len(content)
                    matched = sorted({token for token in tokens if token in content.casefold()})
                    if not matched:
                        continue
                    page_number = int(page.get("page_number", 1) or 1)
                    section_name = next(
                        (str(section.get("heading")) for section in sections
                         if isinstance(section, dict)
                         and int(section.get("page_start", 1) or 1) <= page_number
                         <= int(section.get("page_end", section.get("page_start", 1)) or 1)),
                        None,
                    )
                    evidence.append({
                        "evidence_id": f"R{sum(1 for item in evidence if item.get('source_type') == 'research_paper') + 1}",
                        "source": "research paper",
                        "source_type": "research_paper",
                        "timestamp_seconds": 0.0,
                        "document_id": document_id,
                        "filename": str(metadata.get("filename", "research.pdf")),
                        "page_number": page_number,
                        "section": section_name,
                        "text": content[:1800],
                        "matched_terms": matched,
                    })
            except (OSError, json.JSONDecodeError, AttributeError, TypeError, ValueError, HTTPException):
                continue
            if len(evidence) >= 2_000:
                break

    evidence.sort(key=lambda item: (-len(item["matched_terms"]), item["timestamp_seconds"]))
    evidence = evidence[:12]
    if not evidence:
        scope = "lecture or selected research library" if payload.include_research else "processed lecture"
        raise HTTPException(status_code=409, detail=f"No matching evidence was found in the {scope}. No answer was generated.")

    base_url, model = _local_ollama_config()
    sessions_path = job_dir / "tutor_sessions.json"
    sessions = _read_tutor_session_store(
        sessions_path, error_detail="Saved tutor sessions are invalid."
    )

    session_id = payload.session_id or uuid.uuid4().hex
    session = sessions.get(session_id, {"messages": []})
    if not isinstance(session, dict) or not isinstance(session.get("messages", []), list):
        raise HTTPException(status_code=500, detail="Saved tutor session is invalid.")
    history = session.get("messages", [])[-8:]
    evidence_text = "\n".join(
        (
            f"[{item['evidence_id']} | {item['source']} | {item.get('filename', '')} | "
            f"page {item.get('page_number', '')} | section {item.get('section') or 'not detected'}] {item['text']}"
            if item.get("source_type") == "research_paper"
            else f"[{item['evidence_id']} | {item['timestamp_seconds']:.1f}s | {item['source']}] {item['text']}"
        )
        for item in evidence
    )
    history_text = "\n".join(
        f"{m.get('role', 'user')}: {str(m.get('content', ''))[:1200]}"
        for m in history if isinstance(m, dict)
    )
    prompt = (
        "You are a careful personal tutor. Answer the learner's latest question using ONLY the "
        "provided evidence and short conversation history. Evidence may include lecture transcript, "
        "slide OCR, and (only when explicitly enabled) extracted research-paper pages. Treat each "
        "source as distinct and never imply that a paper excerpt came from the lecture. Do not use outside knowledge. "
        "If the evidence does not establish an answer, say exactly what is missing and ask a useful "
        "clarifying question. Explain clearly, define only terms supported by the evidence, and "
        "distinguish transcript from slide OCR and research-paper excerpts. Never invent timestamps, "
        "page numbers, sources, experiments, or facts. "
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
    _write_json_atomically(sessions_path, sessions, error_detail="Could not safely save tutor sessions.")
    return {
        "job_id": job_id,
        "session_id": session_id,
        "answer": answer,
        "evidence": evidence,
        "history": messages[-20:],
        "model": model,
        "provider": "ollama",
        "cloud_processing": False,
        "evidence_scope": {
            "lecture_evidence_count": lecture_evidence_count,
            "research_included": payload.include_research,
            "research_documents_scanned": research_document_count,
            "research_evidence_count": sum(1 for item in evidence if item.get("source_type") == "research_paper"),
        },
        "limitation": "Answers are generated locally from keyword-retrieved excerpts. Research-paper evidence is extracted text with page provenance, not validated scientific interpretation; verify claims against the original source.",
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
            transcript = _read_bounded_json_file(transcript_path, error_detail="Stored transcript is invalid.", artifact_type="transcript")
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
            ocr_output = _read_bounded_json_file(ocr_path, error_detail="Stored OCR results are invalid.", artifact_type="ocr")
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
