from __future__ import annotations

import hashlib
import io
import json
import math
import os
import re
import threading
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
MAX_ZIP_ENTRIES = 5_000
MAX_ZIP_EXPANSION_RATIO = 1_000
MAX_STORED_DOCUMENT_BYTES = 8 * 1024 * 1024
MAX_INDEXED_DOCUMENTS = 500
_DOCUMENT_WRITE_LOCK = threading.RLock()



MAX_OCR_IMAGE_BYTES = 15 * 1024 * 1024
MAX_OCR_IMAGE_PIXELS = 20_000_000
MAX_OCR_TEXT_CHARACTERS = 500_000
OCR_TIMEOUT_SECONDS = 30


def _ocr_image_blocks(raw: bytes, language: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Run bounded optional local OCR and preserve image/line provenance."""
    try:
        from PIL import Image, ImageOps, UnidentifiedImageError
        import pytesseract
    except ImportError as exc:
        raise HTTPException(status_code=503, detail="Local image OCR is unavailable. Install the optional OCR requirements and Tesseract executable.") from exc
    try:
        with Image.open(io.BytesIO(raw)) as source:
            width, height = source.size
            if width < 1 or height < 1 or width * height > MAX_OCR_IMAGE_PIXELS:
                raise HTTPException(status_code=413, detail="The image dimensions exceed the local OCR safety limit.")
            if getattr(source, "n_frames", 1) != 1:
                raise HTTPException(status_code=415, detail="Animated and multi-frame images are not supported for OCR.")
            source.verify()
        with Image.open(io.BytesIO(raw)) as source:
            image = ImageOps.exif_transpose(source).convert("RGB")
            image.load()
    except HTTPException:
        raise
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise HTTPException(status_code=422, detail="The uploaded file is not a supported, valid image.") from exc
    try:
        version = str(pytesseract.get_tesseract_version())
        data = pytesseract.image_to_data(image, lang=language, output_type=pytesseract.Output.DICT, timeout=OCR_TIMEOUT_SECONDS)
    except Exception as exc:
        name = type(exc).__name__
        if "NotFound" in name:
            raise HTTPException(status_code=503, detail="Tesseract is not installed or is not available on PATH.") from exc
        if isinstance(exc, RuntimeError) and "timeout" in str(exc).casefold():
            raise HTTPException(status_code=504, detail="Local OCR exceeded its 30-second processing limit.") from exc
        raise HTTPException(status_code=503, detail="Local OCR could not process this image. Check Tesseract and the selected language pack.") from exc
    keys = ("text", "conf", "block_num", "par_num", "line_num")
    if not isinstance(data, dict) or any(not isinstance(data.get(key), list) for key in keys):
        raise HTTPException(status_code=502, detail="The local OCR engine returned an invalid result.")
    lengths = {len(data[key]) for key in keys}
    if len(lengths) != 1 or (lengths and next(iter(lengths)) > 100_000):
        raise HTTPException(status_code=502, detail="The local OCR engine returned an oversized or inconsistent result.")
    lines: dict[tuple[int, int, int], list[tuple[str, float]]] = {}
    for i, raw_word in enumerate(data["text"]):
        word = str(raw_word).strip()
        try:
            confidence = float(data["conf"][i])
            key = (int(data["block_num"][i]), int(data["par_num"][i]), int(data["line_num"][i]))
        except (TypeError, ValueError, OverflowError):
            continue
        if not word or not math.isfinite(confidence) or confidence < 0:
            continue
        lines.setdefault(key, []).append((word, confidence))
    blocks = []
    total_chars = 0
    for line_index, (_, words) in enumerate(sorted(lines.items()), start=1):
        line = " ".join(word for word, _ in words)
        remaining = MAX_OCR_TEXT_CHARACTERS - total_chars
        if remaining <= 0:
            break
        line = line[:remaining]
        if line:
            blocks.append({
                "source_type": "image_ocr_line",
                "source_index": 1,
                "line_index": line_index,
                "ocr_confidence": round(sum(score for _, score in words) / len(words), 2),
                "text": line,
                "text_origin": "local_ocr_uncertain",
            })
            total_chars += len(line)
    confidences = [score for words in lines.values() for _, score in words]
    return blocks, {
        "engine": "tesseract", "engine_version": version[:80], "language": language,
        "image_width": width, "image_height": height,
        "mean_word_confidence": round(sum(confidences) / len(confidences), 2) if confidences else None,
        "cloud_processing": False,
    }


@router.post("/ocr")
async def ingest_image_with_local_ocr(
    file: UploadFile = File(...),
    language: str = Query("eng", min_length=3, max_length=40, pattern="^[A-Za-z_+]+$"),
) -> dict[str, Any]:
    """Index a single raster image using optional local Tesseract OCR."""
    original_name = Path(file.filename or "image").name
    raw = await file.read(MAX_OCR_IMAGE_BYTES + 1)
    await file.close()
    if not raw:
        raise HTTPException(status_code=400, detail="The uploaded image is empty.")
    if len(raw) > MAX_OCR_IMAGE_BYTES:
        raise HTTPException(status_code=413, detail="The image exceeds the 15 MiB local OCR upload limit.")
    blocks, ocr_metadata = _ocr_image_blocks(raw, language)
    if not blocks:
        raise HTTPException(status_code=422, detail="No readable text was detected in the image.")
    document_id = uuid.uuid4().hex
    metadata = {
        "document_id": document_id, "filename": original_name, "format": "image",
        "file_size_bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
        "block_count": len(blocks), "extracted_characters": sum(len(block["text"]) for block in blocks),
        "created_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "extraction_method": "local_tesseract_ocr", "ocr": ocr_metadata,
        "limitations": [
            "OCR text is uncertain and must be checked against the original image.",
            "OCR confidence is a heuristic, not a calibrated probability of correctness.",
            "No cloud processing or remote OCR service is used.",
        ],
        "cloud_processing": False,
    }
    _write_document_atomically(DOCUMENTS_DIR / f"{document_id}.json", {"metadata": metadata, "blocks": blocks})
    return {"status": "indexed", **metadata}


MAX_PDF_OCR_BYTES = 30 * 1024 * 1024
MAX_PDF_OCR_PAGES = 20
MAX_PDF_PAGE_COUNT = 1_000


def _render_pdf_page_for_ocr(pdf_document: Any, page_number: int) -> bytes:
    """Render one PDF page to a bounded JPEG without retaining page bitmaps."""
    page = pdf_document[page_number]
    bitmap = None
    try:
        width, height = page.get_size()
        if not math.isfinite(width) or not math.isfinite(height) or width <= 0 or height <= 0:
            raise HTTPException(status_code=422, detail="The PDF contains a page with invalid dimensions.")
        scale = min(1.5, math.sqrt(MAX_OCR_IMAGE_PIXELS / (width * height)))
        if not math.isfinite(scale) or scale <= 0:
            raise HTTPException(status_code=413, detail="The PDF page exceeds the local OCR rendering limit.")
        bitmap = page.render(scale=scale, rotation=0)
        image = bitmap.to_pil().convert("RGB")
        if image.width * image.height > MAX_OCR_IMAGE_PIXELS:
            raise HTTPException(status_code=413, detail="Rendered PDF page exceeds the local OCR pixel limit.")
        output = io.BytesIO()
        image.save(output, format="JPEG", quality=82, optimize=True)
        rendered = output.getvalue()
        if not rendered or len(rendered) > MAX_OCR_IMAGE_BYTES:
            raise HTTPException(status_code=413, detail="Rendered PDF page exceeds the local OCR image-size limit.")
        return rendered
    finally:
        if bitmap is not None:
            close_bitmap = getattr(bitmap, "close", None)
            if callable(close_bitmap):
                close_bitmap()
        close_page = getattr(page, "close", None)
        if callable(close_page):
            close_page()


@router.post("/pdf-ocr")
async def ingest_scanned_pdf_with_local_ocr(
    file: UploadFile = File(...),
    language: str = Query("eng", min_length=3, max_length=40, pattern="^[A-Za-z_+]+$"),
    start_page: int = Query(1, ge=1, le=MAX_PDF_PAGE_COUNT),
    max_pages: int = Query(10, ge=1, le=MAX_PDF_OCR_PAGES),
) -> dict[str, Any]:
    """Rasterize and OCR a bounded page range from a PDF using local tools only."""
    original_name = Path(file.filename or "document.pdf").name
    if Path(original_name).suffix.casefold() != ".pdf":
        await file.close()
        raise HTTPException(status_code=415, detail="Only PDF files are supported by this OCR endpoint.")
    raw = await file.read(MAX_PDF_OCR_BYTES + 1)
    await file.close()
    if not raw:
        raise HTTPException(status_code=400, detail="The uploaded PDF is empty.")
    if len(raw) > MAX_PDF_OCR_BYTES:
        raise HTTPException(status_code=413, detail="The PDF exceeds the 30 MiB local OCR upload limit.")
    if not raw.startswith(b"%PDF-"):
        raise HTTPException(status_code=422, detail="The uploaded file is not a valid PDF.")
    try:
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(raw), strict=True)
        if reader.is_encrypted:
            raise HTTPException(status_code=415, detail="Password-protected PDFs are not supported by local OCR.")
        page_count = len(reader.pages)
        if page_count < 1:
            raise HTTPException(status_code=422, detail="The PDF contains no pages.")
        if page_count > MAX_PDF_PAGE_COUNT:
            raise HTTPException(status_code=413, detail="The PDF exceeds the 1,000-page safety limit.")
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=422, detail="The uploaded PDF could not be safely parsed.") from exc
    if start_page > page_count:
        raise HTTPException(status_code=422, detail="The requested start page is beyond the end of the PDF.")

    try:
        import pypdfium2 as pdfium
    except ImportError as exc:
        raise HTTPException(status_code=503, detail="PDF page rendering is unavailable. Install the optional OCR requirements.") from exc

    last_page = min(page_count, start_page + max_pages - 1)
    pdf_document = None
    blocks: list[dict[str, Any]] = []
    page_results = []
    total_chars = 0
    try:
        pdf_document = pdfium.PdfDocument(raw)
        for page_number in range(start_page - 1, last_page):
            rendered = _render_pdf_page_for_ocr(pdf_document, page_number)
            page_blocks, page_metadata = _ocr_image_blocks(rendered, language)
            page_text = 0
            for block in page_blocks:
                remaining = MAX_OCR_TEXT_CHARACTERS - total_chars
                if remaining <= 0:
                    break
                text = str(block.get("text", ""))[:remaining]
                if not text:
                    continue
                blocks.append({
                    "source_type": "pdf_ocr_line",
                    "source_index": page_number + 1,
                    "line_index": block.get("line_index"),
                    "ocr_confidence": block.get("ocr_confidence"),
                    "text_origin": "local_ocr_uncertain",
                    "text": text,
                })
                total_chars += len(text)
                page_text += len(text)
            page_results.append({
                "page_number": page_number + 1,
                "line_count": sum(1 for block in blocks if block["source_index"] == page_number + 1),
                "extracted_characters": page_text,
                "mean_word_confidence": page_metadata.get("mean_word_confidence"),
            })
            if total_chars >= MAX_OCR_TEXT_CHARACTERS:
                break
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=422, detail="A PDF page could not be rendered for local OCR.") from exc
    finally:
        if pdf_document is not None:
            close_document = getattr(pdf_document, "close", None)
            if callable(close_document):
                close_document()

    if not blocks:
        raise HTTPException(status_code=422, detail="No readable text was detected in the selected PDF pages.")
    document_id = uuid.uuid4().hex
    metadata = {
        "document_id": document_id,
        "filename": original_name,
        "format": "pdf",
        "file_size_bytes": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "block_count": len(blocks),
        "extracted_characters": total_chars,
        "created_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "extraction_method": "local_pdfium_tesseract_ocr",
        "ocr": {
            "engine": "tesseract",
            "renderer": "pypdfium2",
            "language": language,
            "total_pages": page_count,
            "start_page": start_page,
            "processed_pages": len(page_results),
            "pages": page_results,
            "cloud_processing": False,
        },
        "limitations": [
            "Only the selected page range is rasterized; at most 20 pages per request.",
            "OCR text and confidence are heuristic and must be checked against the original PDF.",
            "No cloud processing or remote OCR service is used.",
        ],
        "cloud_processing": False,
    }
    _write_document_atomically(DOCUMENTS_DIR / f"{document_id}.json", {"metadata": metadata, "blocks": blocks})
    return {"status": "indexed", **metadata}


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
            entries = archive.infolist()
            if len(entries) > MAX_ZIP_ENTRIES:
                raise HTTPException(status_code=413, detail="The document contains too many internal entries.")
            if sum(item.file_size for item in entries) > MAX_ZIP_UNCOMPRESSED:
                raise HTTPException(status_code=413, detail="Expanded document content exceeds the safety limit.")
            if any(item.flag_bits & 0x1 for item in entries):
                raise ValueError("Encrypted Office documents are not supported.")
            if any(item.file_size > 0 and item.compress_size == 0 for item in entries):
                raise ValueError("Invalid compressed entry metadata.")
            if any(item.compress_size and item.file_size / item.compress_size > MAX_ZIP_EXPANSION_RATIO for item in entries):
                raise HTTPException(status_code=413, detail="A compressed document entry exceeds the expansion-ratio safety limit.")
            names = set(archive.namelist())
            if "[Content_Types].xml" not in names:
                raise ValueError("Missing Office Open XML content types.")
    except HTTPException:
        raise
    except (OSError, zipfile.BadZipFile, ValueError) as exc:
        raise HTTPException(status_code=422, detail="The uploaded file is not a valid Office Open XML document.") from exc


def _write_document_atomically(path: Path, value: dict[str, Any]) -> None:
    """Persist bounded document JSON without exposing partially-written files."""
    serialized = json.dumps(value, ensure_ascii=False, indent=2)
    if len(serialized.encode("utf-8")) > MAX_STORED_DOCUMENT_BYTES:
        raise HTTPException(status_code=413, detail="The extracted document exceeds the storage safety limit.")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f"{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        with _DOCUMENT_WRITE_LOCK:
            temporary.write_text(serialized, encoding="utf-8")
            os.replace(temporary, path)
    except OSError as exc:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass
        raise HTTPException(status_code=500, detail="The document could not be safely stored locally.") from exc


def _read_stored_document(path: Path) -> dict[str, Any]:
    try:
        if path.stat().st_size > MAX_STORED_DOCUMENT_BYTES:
            raise HTTPException(status_code=500, detail="Stored document exceeds the safety limit.")
        stored = json.loads(path.read_text(encoding="utf-8"))
    except HTTPException:
        raise
    except (OSError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise HTTPException(status_code=500, detail="Stored document is invalid.") from exc
    if not isinstance(stored, dict) or not isinstance(stored.get("metadata"), dict) or not isinstance(stored.get("blocks"), list):
        raise HTTPException(status_code=500, detail="Stored document has an invalid structure.")
    if len(stored["blocks"]) > 50_000 or any(not isinstance(block, dict) or not isinstance(block.get("text", ""), str) for block in stored["blocks"]):
        raise HTTPException(status_code=500, detail="Stored document blocks are invalid.")
    return stored


def _iter_document_paths() -> list[Path]:
    if not DOCUMENTS_DIR.is_dir():
        return []
    paths = sorted(DOCUMENTS_DIR.glob("*.json"), key=lambda item: item.name)
    if len(paths) > MAX_INDEXED_DOCUMENTS:
        paths = paths[:MAX_INDEXED_DOCUMENTS]
    return paths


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
            "Only Office text and table rows are extracted; embedded images, diagrams, audio and video are not OCR-processed.",
            "DOCX paragraph and table order is retained by content type, not reconstructed as a unified visual page layout.",
            "PPTX extraction preserves slide and shape indices; speaker notes and embedded objects are not included.",
        ],
    }
    _write_document_atomically(DOCUMENTS_DIR / f"{document_id}.json", {"metadata": metadata, "blocks": bounded_blocks})
    return {"status": "indexed", **metadata}


@router.get("")
def list_documents() -> dict[str, Any]:
    documents = []
    for path in _iter_document_paths():
        try:
            metadata = _read_stored_document(path).get("metadata")
            documents.append(metadata)
        except HTTPException:
            continue
    documents.sort(key=lambda item: str(item.get("created_at", "")), reverse=True)
    return {"documents": documents, "count": len(documents), "cloud_processing": False}


def _search_tokens(value: str) -> list[str]:
    """Tokenize Unicode words consistently for local lexical retrieval."""
    return re.findall(r"[^\W_]+", value.casefold(), flags=re.UNICODE)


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
    indexed_characters = 0
    for path in _iter_document_paths():
        try:
            stored = _read_stored_document(path)
            metadata, blocks = stored["metadata"], stored["blocks"]
            for block in blocks:
                text = block.get("text", "").strip()
                if not text:
                    continue
                if indexed_characters + len(text) > 20_000_000:
                    break
                indexed_characters += len(text)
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
        except HTTPException:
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
    stored = _read_stored_document(path)
    return {**stored, "cloud_processing": False}
