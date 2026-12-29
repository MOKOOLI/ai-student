from io import BytesIO
import sys
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.learning_workbench import AudioSynthesisRequest

from fastapi.testclient import TestClient
from pptx import Presentation

from app.main import app

client = TestClient(app)


def test_problem_solver_returns_guided_steps_without_claiming_solution():
    response = client.post("/api/v1/workbench/problem-solver", json={
        "problem": "Explain why this reaction rate changes with temperature.",
        "context": "The experiment uses three controlled temperatures.",
        "learner_level": "advanced",
    })
    assert response.status_code == 200
    body = response.json()
    assert [step["step"] for step in body["workflow"]] == [1, 2, 3, 4, 5]
    assert body["context_supplied"] is True
    assert body["generation_method"] == "deterministic_scaffold"
    assert "does not solve" in body["limitation"]


def test_problem_solver_rejects_too_short_problem():
    response = client.post("/api/v1/workbench/problem-solver", json={"problem": "why?"})
    assert response.status_code == 422


def test_language_coach_builds_source_grounded_cloze_exercises():
    response = client.post("/api/v1/workbench/language-coach", json={
        "text": "Mitochondria generate cellular energy. Enzymes accelerate biochemical reactions. Cells maintain homeostasis.",
        "target_language": "English",
        "exercise_count": 2,
    })
    assert response.status_code == 200
    body = response.json()
    assert body["exercise_count"] == 2
    assert "________" in body["exercises"][0]["prompt"]
    assert body["exercises"][0]["source_sentence"]


def test_language_coach_rejects_oversized_exercise_count():
    response = client.post("/api/v1/workbench/language-coach", json={
        "text": "This is a sufficiently long sentence with several words for testing.",
        "target_language": "English",
        "exercise_count": 99,
    })
    assert response.status_code == 422



def test_language_coach_checks_answers_with_unicode_and_punctuation_normalization():
    correct = client.post("/api/v1/workbench/language-coach/check", json={
        "expected_answer": "Mitochondria",
        "learner_answer": "  MITOCHONDRIA!  ",
    })
    assert correct.status_code == 200
    assert correct.json()["is_correct"] is True
    assert correct.json()["stored"] is False
    assert "Mitochondria" not in correct.text

    incorrect = client.post("/api/v1/workbench/language-coach/check", json={
        "expected_answer": "homeostasis",
        "learner_answer": "homeostatic",
    })
    assert incorrect.status_code == 200
    assert incorrect.json()["is_correct"] is False
    assert "does not evaluate" not in incorrect.json()["limitation"]


def test_language_coach_answer_check_rejects_blank_and_oversized_answers():
    blank = client.post("/api/v1/workbench/language-coach/check", json={
        "expected_answer": "mitochondria", "learner_answer": "   ",
    })
    assert blank.status_code == 422
    oversized = client.post("/api/v1/workbench/language-coach/check", json={
        "expected_answer": "mitochondria", "learner_answer": "x" * 201,
    })
    assert oversized.status_code == 422


def test_presentation_outline_keeps_source_excerpts():
    response = client.post("/api/v1/workbench/presentation-outline", json={
        "title": "Cell Biology",
        "text": "Cells contain a membrane. Mitochondria generate ATP. Ribosomes synthesize proteins. DNA stores genetic information.",
        "slide_count": 5,
    })
    assert response.status_code == 200
    body = response.json()
    assert body["editable"] is True
    assert body["source_traceable"] is True
    assert any(slide["source_excerpt"] for slide in body["slides"])


def test_presentation_outline_respects_minimum_slide_limit_and_keeps_conclusion():
    response = client.post("/api/v1/workbench/presentation-outline", json={
        "title": "Short deck",
        "text": "A sufficiently long source sentence contains a useful concept for a short slide deck.",
        "slide_count": 3,
    })
    assert response.status_code == 200
    body = response.json()
    assert body["slide_count"] == 3
    assert len(body["slides"]) == 3
    assert body["slides"][-1]["kind"] == "conclusion"


def test_audio_script_is_segmented_and_does_not_claim_audio_created():
    response = client.post("/api/v1/workbench/audio-script", json={
        "title": "Revision",
        "text": "Active recall strengthens memory. Spaced practice distributes learning over time. Retrieval practice reveals gaps in understanding.",
        "max_chunks": 4,
    })
    assert response.status_code == 200
    body = response.json()
    assert body["format"] == "tts_ready_text"
    assert body["chunks"]
    assert body["audio_file_created"] is False


def test_performance_reports_ratios_and_no_mastery_score():
    response = client.post("/api/v1/workbench/performance", json={
        "reviews_due": 10, "reviews_completed": 8,
        "quiz_attempts": 5, "quiz_correct": 4,
        "exam_attempts": 0, "exam_correct": 0,
    })
    assert response.status_code == 200
    body = response.json()
    assert body["activity"]["review_completion_ratio"] == 0.8
    assert body["activity"]["quiz_accuracy"] == 0.8
    assert body["activity"]["exam_accuracy"] is None
    assert body["mastery_score"] is None


def test_performance_rejects_impossible_correct_counts():
    response = client.post("/api/v1/workbench/performance", json={
        "quiz_attempts": 2, "quiz_correct": 3,
    })
    assert response.status_code == 422


def test_workbench_endpoints_are_registered():
    # Inspect the generated OpenAPI schema instead of app.routes: recent
    # FastAPI versions may include lazy router wrappers without a .path.
    paths = set(app.openapi()["paths"])
    assert {
        "/api/v1/workbench/problem-solver",
        "/api/v1/workbench/language-coach",
        "/api/v1/workbench/language-coach/check",
        "/api/v1/workbench/presentation-outline",
        "/api/v1/workbench/audio-script",
        "/api/v1/workbench/performance",
        "/api/v1/workbench/audio-voices",
        "/api/v1/workbench/audio-wav",
        "/api/v1/workbench/audio-revisions",
        "/api/v1/workbench/audio-revisions/{revision_id}/audio",
    }.issubset(paths)


def test_performance_rejects_more_completed_reviews_than_due():
    response = client.post("/api/v1/workbench/performance", json={
        "reviews_due": 2, "reviews_completed": 3,
    })
    assert response.status_code == 422
    assert "reviews_completed cannot exceed reviews_due" in str(response.json()["detail"])


def test_presentation_export_returns_an_editable_powerpoint_file():
    response = client.post("/api/v1/workbench/presentation-pptx", json={
        "title": "Cell Biology",
        "text": "Cells contain a membrane. Mitochondria generate ATP. Ribosomes synthesize proteins.",
        "slide_count": 4,
    })
    assert response.status_code == 200
    assert response.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.presentationml.presentation"
    )
    deck = Presentation(BytesIO(response.content))
    assert len(deck.slides) == 4
    assert deck.slides[0].shapes.title.text == "Cell Biology"
    assert "Source excerpt:" in " ".join(
        shape.text for slide in deck.slides for shape in slide.shapes if shape.has_text_frame
    )


def _valid_test_wav():
    payload = b"\x00\x00\x00\x00"
    fmt = b"fmt " + (16).to_bytes(4, "little") + (1).to_bytes(2, "little") + (1).to_bytes(2, "little") + (8000).to_bytes(4, "little") + (16000).to_bytes(4, "little") + (2).to_bytes(2, "little") + (16).to_bytes(2, "little")
    data = b"data" + len(payload).to_bytes(4, "little") + payload
    body = b"WAVE" + fmt + data
    return b"RIFF" + len(body).to_bytes(4, "little") + body


class _FakeSpeechEngine:
    def __init__(self):
        self.properties = {}
        self.output_path = None

    def getProperty(self, name):
        if name == "voices":
            return [SimpleNamespace(id="local-voice-1", name="Offline Test Voice")]
        return self.properties.get(name)

    def setProperty(self, name, value):
        self.properties[name] = value

    def save_to_file(self, text, path):
        assert text.strip()
        self.output_path = path

    def runAndWait(self):
        with open(self.output_path, "wb") as audio_file:
            audio_file.write(_valid_test_wav())

    def stop(self):
        pass


def test_local_audio_voices_are_listed_without_cloud_processing(monkeypatch):
    engine = _FakeSpeechEngine()
    monkeypatch.setitem(sys.modules, "pyttsx3", SimpleNamespace(init=lambda: engine))
    response = client.get("/api/v1/workbench/audio-voices")
    assert response.status_code == 200
    body = response.json()
    assert body["voices"] == [{"id": "local-voice-1", "name": "Offline Test Voice"}]
    assert body["cloud_processing"] is False


def test_local_audio_synthesis_returns_wav_and_cleans_temporary_file(monkeypatch, tmp_path):
    engine = _FakeSpeechEngine()
    monkeypatch.setitem(sys.modules, "pyttsx3", SimpleNamespace(init=lambda: engine))
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    response = client.post("/api/v1/workbench/audio-wav", json={
        "text": "This is a short offline speech synthesis test.",
        "voice_id": "local-voice-1",
        "rate": 180,
        "volume": 0.8,
    })
    assert response.status_code == 200
    assert response.headers["content-type"] == "audio/wav"
    assert response.headers["cache-control"] == "no-store, max-age=0"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert 'filename="ai-student-audio.wav"' in response.headers["content-disposition"]
    assert response.content[:4] == b"RIFF"
    assert response.content[8:12] == b"WAVE"
    assert list(tmp_path.iterdir()) == []
    assert engine.properties["rate"] == 180
    assert engine.properties["volume"] == 0.8


def test_local_audio_synthesis_rejects_unknown_voice(monkeypatch):
    engine = _FakeSpeechEngine()
    monkeypatch.setitem(sys.modules, "pyttsx3", SimpleNamespace(init=lambda: engine))
    response = client.post("/api/v1/workbench/audio-wav", json={
        "text": "This is a short offline speech synthesis test.",
        "voice_id": "not-installed",
    })
    assert response.status_code == 422


def test_local_audio_synthesis_reports_optional_dependency(monkeypatch):
    monkeypatch.setitem(sys.modules, "pyttsx3", None)
    response = client.get("/api/v1/workbench/audio-voices")
    assert response.status_code == 503
    assert "requirements-audio.txt" in response.json()["detail"]


def test_local_audio_synthesis_rejects_oversized_text():
    response = client.post("/api/v1/workbench/audio-wav", json={"text": "x" * 6001})
    assert response.status_code == 422


def test_audio_script_chunks_never_exceed_local_tts_character_limit():
    response = client.post("/api/v1/workbench/audio-script", json={
        "title": "Long source",
        "text": "A" * 7000,
        "max_chunks": 2,
    })
    assert response.status_code == 200
    chunks = response.json()["chunks"]
    assert len(chunks) == 2
    assert all(0 < len(chunk["text"]) <= 6000 for chunk in chunks)
    assert "".join(chunk["text"] for chunk in chunks) == "A" * 7000


def test_audio_script_rejects_chunk_limit_that_would_drop_source_content():
    response = client.post("/api/v1/workbench/audio-script", json={
        "title": "Long source",
        "text": "A" * 13000,
        "max_chunks": 2,
    })
    assert response.status_code == 422
    assert "needs at least 3 audio chunks" in response.json()["detail"]


def test_local_audio_synthesis_rejects_blank_text_and_non_finite_volume():
    blank = client.post("/api/v1/workbench/audio-wav", json={"text": "   "})
    assert blank.status_code == 422
    with pytest.raises(ValidationError):
        AudioSynthesisRequest(
            text="This is a short offline speech synthesis test.",
            volume=float("nan"),
        )



def test_audio_revision_library_saves_lists_downloads_and_deletes_locally(monkeypatch, tmp_path):
    engine = _FakeSpeechEngine()
    monkeypatch.setitem(sys.modules, "pyttsx3", SimpleNamespace(init=lambda: engine))
    import app.learning_workbench as workbench
    monkeypatch.setattr(workbench, "_AUDIO_LIBRARY_DIR", tmp_path / "audio_revisions")
    payload = {"title": "Cell biology review", "source_title": "Lecture 4", "chunk_index": 2,
        "text": "Mitochondria generate cellular energy.", "voice_id": "local-voice-1", "rate": 175, "volume": 0.9}
    saved = client.post("/api/v1/workbench/audio-revisions", json=payload)
    assert saved.status_code == 201
    metadata = saved.json()
    assert metadata["title"] == "Cell biology review" and metadata["source_title"] == "Lecture 4"
    assert metadata["chunk_index"] == 2 and metadata["cloud_processing"] is False and metadata["sha256"]
    listed = client.get("/api/v1/workbench/audio-revisions")
    assert listed.status_code == 200 and listed.json()["count"] == 1
    downloaded = client.get(f"/api/v1/workbench/audio-revisions/{metadata['revision_id']}/audio")
    assert downloaded.status_code == 200 and downloaded.content[:4] == b"RIFF" and downloaded.content[8:12] == b"WAVE"
    deleted = client.delete(f"/api/v1/workbench/audio-revisions/{metadata['revision_id']}")
    assert deleted.status_code == 200 and deleted.json()["deleted"] is True
    assert client.get(f"/api/v1/workbench/audio-revisions/{metadata['revision_id']}/audio").status_code == 404
    assert list((tmp_path / "audio_revisions").iterdir()) == []


def test_audio_revision_library_rejects_invalid_ids_and_malformed_requests(monkeypatch, tmp_path):
    import app.learning_workbench as workbench
    monkeypatch.setattr(workbench, "_AUDIO_LIBRARY_DIR", tmp_path / "audio_revisions")
    assert client.get("/api/v1/workbench/audio-revisions/not-an-id/audio").status_code == 400
    assert client.delete("/api/v1/workbench/audio-revisions/not-an-id").status_code == 400
    assert client.post("/api/v1/workbench/audio-revisions", json={"title": "Bad", "text": "x" * 6001}).status_code == 422


def test_audio_revision_integrity_failure_is_rejected(monkeypatch, tmp_path):
    engine = _FakeSpeechEngine()
    monkeypatch.setitem(sys.modules, "pyttsx3", SimpleNamespace(init=lambda: engine))
    import app.learning_workbench as workbench
    monkeypatch.setattr(workbench, "_AUDIO_LIBRARY_DIR", tmp_path / "audio_revisions")
    saved = client.post("/api/v1/workbench/audio-revisions", json={"title": "Integrity", "text": "A short audio revision integrity test."})
    assert saved.status_code == 201
    revision_id = saved.json()["revision_id"]
    (tmp_path / "audio_revisions" / f"{revision_id}.wav").write_bytes(b"corrupt")
    assert client.get(f"/api/v1/workbench/audio-revisions/{revision_id}/audio").status_code == 500


def test_audio_revision_library_enforces_item_and_storage_quotas(monkeypatch, tmp_path):
    engine = _FakeSpeechEngine()
    monkeypatch.setitem(sys.modules, "pyttsx3", SimpleNamespace(init=lambda: engine))
    import app.learning_workbench as workbench
    monkeypatch.setattr(workbench, "_AUDIO_LIBRARY_DIR", tmp_path / "audio_revisions")
    monkeypatch.setattr(workbench, "_AUDIO_REVISION_MAX_ITEMS", 0)
    full = client.post("/api/v1/workbench/audio-revisions", json={"title": "Quota", "text": "A valid audio quota test passage."})
    assert full.status_code == 413
    assert not (tmp_path / "audio_revisions").exists() or list((tmp_path / "audio_revisions").iterdir()) == []

    monkeypatch.setattr(workbench, "_AUDIO_REVISION_MAX_ITEMS", 100)
    monkeypatch.setattr(workbench, "_AUDIO_REVISION_MAX_TOTAL_BYTES", 1)
    too_large = client.post("/api/v1/workbench/audio-revisions", json={"title": "Quota", "text": "A valid audio quota test passage."})
    assert too_large.status_code == 413
    assert list((tmp_path / "audio_revisions").iterdir()) == []
