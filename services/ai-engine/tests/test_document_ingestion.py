import io
import json
import zipfile

from fastapi.testclient import TestClient

from app import document_ingestion
from app import main


def _office_container() -> bytes:
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
    return output.getvalue()


def test_docx_upload_preserves_paragraph_provenance(tmp_path, monkeypatch):
    monkeypatch.setattr(document_ingestion, "DOCUMENTS_DIR", tmp_path / "documents")
    monkeypatch.setattr(
        document_ingestion,
        "_extract_docx",
        lambda raw: [
            {"source_type": "paragraph", "source_index": 3, "heading_level": "Heading 2", "text": "CAR T-cell manufacturing"},
            {"source_type": "table_row", "source_index": 1, "row_index": 2, "text": "Viability | 85%"},
        ],
    )
    response = TestClient(main.app).post(
        "/api/v1/documents",
        files={"file": ("lecture.docx", _office_container(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
    )
    body = response.json()
    assert response.status_code == 200
    assert body["status"] == "indexed"
    assert body["format"] == "docx"
    assert body["cloud_processing"] is False
    stored = TestClient(main.app).get(f"/api/v1/documents/{body['document_id']}").json()
    assert stored["blocks"][0]["source_index"] == 3
    assert stored["blocks"][1]["source_type"] == "table_row"


def test_pptx_upload_and_search_keep_slide_number(tmp_path, monkeypatch):
    monkeypatch.setattr(document_ingestion, "DOCUMENTS_DIR", tmp_path / "documents")
    monkeypatch.setattr(
        document_ingestion,
        "_extract_pptx",
        lambda raw: [{"source_type": "slide_text", "source_index": 7, "shape_index": 2, "text": "Hematopoietic stem cell transplantation"}],
    )
    client = TestClient(main.app)
    response = client.post(
        "/api/v1/documents",
        files={"file": ("slides.pptx", _office_container(), "application/vnd.openxmlformats-officedocument.presentationml.presentation")},
    )
    assert response.status_code == 200
    search = client.get("/api/v1/documents/search?q=stem%20cell")
    assert search.status_code == 200
    assert search.json()["results"][0]["source_index"] == 7
    assert search.json()["results"][0]["filename"] == "slides.pptx"


def test_document_ingestion_rejects_unsupported_and_invalid_files(tmp_path, monkeypatch):
    monkeypatch.setattr(document_ingestion, "DOCUMENTS_DIR", tmp_path / "documents")
    client = TestClient(main.app)
    unsupported = client.post("/api/v1/documents", files={"file": ("notes.txt", b"plain text", "text/plain")})
    invalid = client.post("/api/v1/documents", files={"file": ("notes.docx", b"not-a-zip", "application/octet-stream")})
    assert unsupported.status_code == 415
    assert invalid.status_code == 422
    assert client.get("/api/v1/documents").json()["count"] == 0


def test_docx_parser_extracts_real_paragraphs_and_table_rows():
    from docx import Document

    document = Document()
    document.add_heading("Cell Therapy Lecture", level=1)
    document.add_paragraph("CAR T-cell manufacturing starts with leukapheresis.")
    table = document.add_table(rows=1, cols=2)
    table.rows[0].cells[0].text = "Viability"
    table.rows[0].cells[1].text = "85%"
    output = io.BytesIO()
    document.save(output)

    blocks = document_ingestion._extract_docx(output.getvalue())
    assert any(block["source_type"] == "paragraph" and "leukapheresis" in block["text"] for block in blocks)
    assert any(block["source_type"] == "table_row" and "Viability | 85%" == block["text"] for block in blocks)


def test_pptx_parser_extracts_real_slide_text_and_table_rows():
    from pptx import Presentation
    from pptx.util import Inches

    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[6])
    textbox = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(5), Inches(1))
    textbox.text = "Hematopoietic stem cell transplantation"
    table_shape = slide.shapes.add_table(1, 2, Inches(1), Inches(2), Inches(5), Inches(1))
    table_shape.table.cell(0, 0).text = "CD34+"
    table_shape.table.cell(0, 1).text = "Cell dose"
    output = io.BytesIO()
    presentation.save(output)

    blocks = document_ingestion._extract_pptx(output.getvalue())
    assert any(block["source_type"] == "slide_text" and "Hematopoietic stem cell" in block["text"] for block in blocks)
    assert any(block["source_type"] == "slide_table_row" and "CD34+ | Cell dose" == block["text"] for block in blocks)


def test_pptx_parser_joins_text_frame_paragraphs_with_real_newlines():
    from pptx import Presentation
    from pptx.util import Inches

    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[6])
    textbox = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(5), Inches(2))
    frame = textbox.text_frame
    frame.text = "First concept"
    frame.add_paragraph().text = "Second concept"
    output = io.BytesIO()
    presentation.save(output)

    blocks = document_ingestion._extract_pptx(output.getvalue())
    assert blocks[0]["text"] == "First concept\nSecond concept"


def test_document_search_ranks_relevant_blocks_with_bm25(tmp_path, monkeypatch):
    monkeypatch.setattr(document_ingestion, "DOCUMENTS_DIR", tmp_path / "documents")
    directory = tmp_path / "documents"
    directory.mkdir()
    documents = [
        {
            "metadata": {"document_id": "a" * 32, "filename": "focused.docx", "format": "docx"},
            "blocks": [{
                "source_type": "paragraph",
                "source_index": 4,
                "text": "CAR T therapy uses engineered T cells. CAR T therapy requires careful cell manufacturing.",
            }],
        },
        {
            "metadata": {"document_id": "b" * 32, "filename": "general.pptx", "format": "pptx"},
            "blocks": [{
                "source_type": "slide_text",
                "source_index": 2,
                "text": "This lecture briefly mentions therapy and then discusses unrelated laboratory topics.",
            }],
        },
    ]
    for item in documents:
        (directory / f"{item['metadata']['document_id']}.json").write_text(
            json.dumps(item, ensure_ascii=False),
            encoding="utf-8",
        )

    response = TestClient(main.app).get("/api/v1/documents/search?q=CAR%20T%20therapy&max_results=10")
    body = response.json()

    assert response.status_code == 200
    assert body["method"] == "local_bm25_lexical_search"
    assert body["count"] == 2
    assert body["results"][0]["filename"] == "focused.docx"
    assert body["results"][0]["match_type"] == "bm25_lexical"
    assert body["results"][0]["matched_terms"] == ["car", "t", "therapy"]
    assert body["results"][0]["score"] > body["results"][1]["score"]


def test_document_search_returns_empty_for_nonmatching_query(tmp_path, monkeypatch):
    monkeypatch.setattr(document_ingestion, "DOCUMENTS_DIR", tmp_path / "documents")
    directory = tmp_path / "documents"
    directory.mkdir()
    stored = {
        "metadata": {"document_id": "c" * 32, "filename": "notes.docx", "format": "docx"},
        "blocks": [{"source_type": "paragraph", "source_index": 1, "text": "Stem cell expansion and cryopreservation."}],
    }
    (directory / f"{'c' * 32}.json").write_text(json.dumps(stored), encoding="utf-8")
    response = TestClient(main.app).get("/api/v1/documents/search?q=quantum%20gravity")
    assert response.status_code == 200
    assert response.json()["results"] == []


def test_document_ingestion_writes_atomic_json_and_cleans_temporary_files(tmp_path, monkeypatch):
    monkeypatch.setattr(document_ingestion, "DOCUMENTS_DIR", tmp_path / "documents")
    monkeypatch.setattr(
        document_ingestion,
        "_extract_docx",
        lambda raw: [{"source_type": "paragraph", "source_index": 1, "text": "Atomic persistence test"}],
    )
    client = TestClient(main.app)
    response = client.post(
        "/api/v1/documents",
        files={"file": ("safe.docx", _office_container(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
    )
    assert response.status_code == 200
    files = list((tmp_path / "documents").glob("*.json"))
    assert len(files) == 1
    assert json.loads(files[0].read_text(encoding="utf-8"))["blocks"][0]["text"] == "Atomic persistence test"
    assert list((tmp_path / "documents").glob("*.tmp")) == []


def test_document_ingestion_rejects_too_many_zip_entries(tmp_path, monkeypatch):
    monkeypatch.setattr(document_ingestion, "MAX_ZIP_ENTRIES", 0)
    response = TestClient(main.app).post(
        "/api/v1/documents",
        files={"file": ("too-many.docx", _office_container(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
    )
    assert response.status_code == 413


def test_document_ingestion_rejects_oversized_stored_json(tmp_path, monkeypatch):
    monkeypatch.setattr(document_ingestion, "DOCUMENTS_DIR", tmp_path / "documents")
    monkeypatch.setattr(document_ingestion, "MAX_STORED_DOCUMENT_BYTES", 32)
    path = tmp_path / "documents" / ("a" * 32 + ".json")
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"metadata": {}, "blocks": []}) + (" " * 64), encoding="utf-8")
    response = TestClient(main.app).get(f"/api/v1/documents/{'a' * 32}")
    assert response.status_code == 500


def test_document_ingestion_rejects_invalid_stored_structure(tmp_path, monkeypatch):
    monkeypatch.setattr(document_ingestion, "DOCUMENTS_DIR", tmp_path / "documents")
    path = tmp_path / "documents" / ("b" * 32 + ".json")
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"metadata": [], "blocks": "not-a-list"}), encoding="utf-8")
    response = TestClient(main.app).get(f"/api/v1/documents/{'b' * 32}")
    assert response.status_code == 500


def test_document_ingestion_list_and_search_skip_corrupt_files(tmp_path, monkeypatch):
    monkeypatch.setattr(document_ingestion, "DOCUMENTS_DIR", tmp_path / "documents")
    directory = tmp_path / "documents"
    directory.mkdir()
    (directory / ("c" * 32 + ".json")).write_text("{broken", encoding="utf-8")
    (directory / ("d" * 32 + ".json")).write_text(json.dumps({
        "metadata": {"document_id": "d" * 32, "filename": "valid.docx", "format": "docx"},
        "blocks": [{"source_type": "paragraph", "source_index": 1, "text": "Local-first learning retrieval"}],
    }), encoding="utf-8")
    client = TestClient(main.app)
    listed = client.get("/api/v1/documents")
    searched = client.get("/api/v1/documents/search?q=learning")
    assert listed.status_code == 200
    assert listed.json()["count"] == 1
    assert searched.status_code == 200
    assert searched.json()["results"][0]["filename"] == "valid.docx"


def test_document_ingestion_atomic_writer_preserves_previous_file_on_size_limit(tmp_path, monkeypatch):
    path = tmp_path / "document.json"
    path.write_text('{"valid": true}', encoding="utf-8")
    monkeypatch.setattr(document_ingestion, "MAX_STORED_DOCUMENT_BYTES", 8)
    from fastapi import HTTPException
    import pytest
    with pytest.raises(HTTPException) as exc:
        document_ingestion._write_document_atomically(path, {"blocks": ["too large"]})
    assert exc.value.status_code == 413
    assert json.loads(path.read_text(encoding="utf-8")) == {"valid": True}


def test_document_ingestion_atomic_writer_handles_concurrent_replacements(tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    path = tmp_path / "document.json"
    payloads = [{"metadata": {"writer": index}, "blocks": []} for index in range(12)]
    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(lambda value: document_ingestion._write_document_atomically(path, value), payloads))
    assert json.loads(path.read_text(encoding="utf-8")) in payloads
    assert list(tmp_path.glob("document.json.*.tmp")) == []



def test_document_ingestion_rejects_high_expansion_ratio(tmp_path, monkeypatch):
    import pytest
    from fastapi import HTTPException

    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr("word/document.xml", "A" * 100_000)
    monkeypatch.setattr(document_ingestion, "MAX_ZIP_EXPANSION_RATIO", 2)
    with pytest.raises(HTTPException) as exc:
        document_ingestion._validate_zip(output.getvalue())
    assert exc.value.status_code == 413


def _png_image_bytes() -> bytes:
    from PIL import Image
    output = io.BytesIO()
    Image.new("RGB", (8, 8), color="white").save(output, format="PNG")
    return output.getvalue()


def _mock_ocr_module(monkeypatch, *, words=None, failure=None):
    import sys
    import types
    module = types.SimpleNamespace()
    module.Output = types.SimpleNamespace(DICT="dict")
    module.get_tesseract_version = lambda: "5.3.0"
    if failure is not None:
        def fail(*args, **kwargs):
            raise failure
        module.image_to_data = fail
    else:
        values = words if words is not None else ["CAR", "T-cell", "manufacturing"]
        module.image_to_data = lambda *args, **kwargs: {
            "text": values, "conf": ["92"] * len(values),
            "block_num": ["1"] * len(values), "par_num": ["1"] * len(values),
            "line_num": ["1"] * len(values),
        }
    monkeypatch.setitem(sys.modules, "pytesseract", module)


def test_local_image_ocr_indexes_uncertain_text_with_provenance(tmp_path, monkeypatch):
    monkeypatch.setattr(document_ingestion, "DOCUMENTS_DIR", tmp_path / "documents")
    _mock_ocr_module(monkeypatch)
    client = TestClient(main.app)
    response = client.post("/api/v1/documents/ocr?language=eng", files={"file": ("slide.png", _png_image_bytes(), "image/png")})
    assert response.status_code == 200
    body = response.json()
    assert body["extraction_method"] == "local_tesseract_ocr"
    assert body["cloud_processing"] is False
    stored = client.get(f"/api/v1/documents/{body['document_id']}").json()
    assert stored["blocks"][0]["source_type"] == "image_ocr_line"
    assert stored["blocks"][0]["text_origin"] == "local_ocr_uncertain"
    assert stored["blocks"][0]["text"] == "CAR T-cell manufacturing"
    assert stored["metadata"]["ocr"]["engine"] == "tesseract"


def test_local_image_ocr_rejects_invalid_image(tmp_path, monkeypatch):
    monkeypatch.setattr(document_ingestion, "DOCUMENTS_DIR", tmp_path / "documents")
    _mock_ocr_module(monkeypatch)
    response = TestClient(main.app).post("/api/v1/documents/ocr", files={"file": ("fake.png", b"not-an-image", "image/png")})
    assert response.status_code == 422
    assert not (tmp_path / "documents").exists()


def test_local_image_ocr_rejects_oversized_dimensions(tmp_path, monkeypatch):
    monkeypatch.setattr(document_ingestion, "DOCUMENTS_DIR", tmp_path / "documents")
    monkeypatch.setattr(document_ingestion, "MAX_OCR_IMAGE_PIXELS", 16)
    _mock_ocr_module(monkeypatch)
    response = TestClient(main.app).post("/api/v1/documents/ocr", files={"file": ("large.png", _png_image_bytes(), "image/png")})
    assert response.status_code == 413


def test_local_image_ocr_reports_missing_tesseract(tmp_path, monkeypatch):
    monkeypatch.setattr(document_ingestion, "DOCUMENTS_DIR", tmp_path / "documents")
    _mock_ocr_module(monkeypatch, failure=RuntimeError("Tesseract executable not found"))
    response = TestClient(main.app).post("/api/v1/documents/ocr", files={"file": ("slide.png", _png_image_bytes(), "image/png")})
    assert response.status_code == 503


def test_local_image_ocr_rejects_empty_ocr_result(tmp_path, monkeypatch):
    monkeypatch.setattr(document_ingestion, "DOCUMENTS_DIR", tmp_path / "documents")
    _mock_ocr_module(monkeypatch, words=["", "", ""])
    response = TestClient(main.app).post("/api/v1/documents/ocr", files={"file": ("blank.png", _png_image_bytes(), "image/png")})
    assert response.status_code == 422
    assert not (tmp_path / "documents").exists()


def test_local_image_ocr_rejects_unsupported_language_identifier(tmp_path, monkeypatch):
    monkeypatch.setattr(document_ingestion, "DOCUMENTS_DIR", tmp_path / "documents")
    _mock_ocr_module(monkeypatch)
    response = TestClient(main.app).post("/api/v1/documents/ocr?language=../../eng", files={"file": ("slide.png", _png_image_bytes(), "image/png")})
    assert response.status_code == 422


def _make_test_pdf() -> bytes:
    from pypdf import PdfWriter
    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    writer.add_blank_page(width=612, height=792)
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


def _mock_pdfium(monkeypatch):
    import sys
    import types
    from PIL import Image

    class Bitmap:
        def to_pil(self):
            return Image.new("RGB", (32, 32), "white")
        def close(self):
            return None

    class Page:
        def get_size(self):
            return (612.0, 792.0)
        def render(self, scale, rotation):
            assert scale > 0 and scale <= 1.5
            return Bitmap()
        def close(self):
            return None

    class PdfDocument:
        def __init__(self, raw):
            self.pages = [Page(), Page()]
            self.closed = False
        def __getitem__(self, index):
            return self.pages[index]
        def close(self):
            self.closed = True

    monkeypatch.setitem(sys.modules, "pypdfium2", types.SimpleNamespace(PdfDocument=PdfDocument))


def test_scanned_pdf_ocr_indexes_selected_pages_with_page_provenance(tmp_path, monkeypatch):
    monkeypatch.setattr(document_ingestion, "DOCUMENTS_DIR", tmp_path / "documents")
    _mock_pdfium(monkeypatch)
    monkeypatch.setattr(
        document_ingestion,
        "_ocr_image_blocks",
        lambda raw, language: ([{
            "line_index": 1, "ocr_confidence": 91.0, "text": "Stem cell expansion",
        }], {"mean_word_confidence": 91.0}),
    )
    client = TestClient(main.app)
    response = client.post(
        "/api/v1/documents/pdf-ocr?language=eng&start_page=2&max_pages=1",
        files={"file": ("scanned.pdf", _make_test_pdf(), "application/pdf")},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["format"] == "pdf"
    assert body["extraction_method"] == "local_pdfium_tesseract_ocr"
    assert body["ocr"]["total_pages"] == 2
    assert body["ocr"]["processed_pages"] == 1
    stored = client.get(f"/api/v1/documents/{body['document_id']}").json()
    assert stored["blocks"][0]["source_type"] == "pdf_ocr_line"
    assert stored["blocks"][0]["source_index"] == 2
    assert stored["blocks"][0]["text_origin"] == "local_ocr_uncertain"


def test_scanned_pdf_ocr_rejects_non_pdf_and_bad_extension(tmp_path, monkeypatch):
    monkeypatch.setattr(document_ingestion, "DOCUMENTS_DIR", tmp_path / "documents")
    client = TestClient(main.app)
    bad_extension = client.post("/api/v1/documents/pdf-ocr", files={"file": ("notes.docx", b"%PDF-1.4", "application/pdf")})
    bad_signature = client.post("/api/v1/documents/pdf-ocr", files={"file": ("notes.pdf", b"not a pdf", "application/pdf")})
    assert bad_extension.status_code == 415
    assert bad_signature.status_code == 422


def test_scanned_pdf_ocr_rejects_out_of_range_start_page(tmp_path, monkeypatch):
    monkeypatch.setattr(document_ingestion, "DOCUMENTS_DIR", tmp_path / "documents")
    _mock_pdfium(monkeypatch)
    monkeypatch.setattr(document_ingestion, "_ocr_image_blocks", lambda raw, language: ([{"text": "page", "line_index": 1}], {"mean_word_confidence": 80}))
    response = TestClient(main.app).post(
        "/api/v1/documents/pdf-ocr?start_page=3",
        files={"file": ("scanned.pdf", _make_test_pdf(), "application/pdf")},
    )
    assert response.status_code == 422


def test_scanned_pdf_ocr_reports_missing_pdf_renderer(tmp_path, monkeypatch):
    import sys
    monkeypatch.setattr(document_ingestion, "DOCUMENTS_DIR", tmp_path / "documents")
    monkeypatch.delitem(sys.modules, "pypdfium2", raising=False)
    response = TestClient(main.app).post(
        "/api/v1/documents/pdf-ocr",
        files={"file": ("scanned.pdf", _make_test_pdf(), "application/pdf")},
    )
    assert response.status_code == 503
