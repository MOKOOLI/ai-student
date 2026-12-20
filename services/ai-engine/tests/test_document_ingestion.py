import io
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
