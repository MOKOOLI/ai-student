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
    assert blocks[0]["text"] == "First concept\\nSecond concept"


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
