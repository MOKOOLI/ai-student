"""Deterministic, local-first learning workbench endpoints.

These helpers structure learner-provided material; they do not claim model-generated
answers, language proficiency, psychometric validity, or mastery.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import threading
import uuid
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse
from pptx import Presentation
from pydantic import BaseModel, Field, FiniteFloat

router = APIRouter(prefix="/api/v1/workbench", tags=["learning-workbench"])

_SENTENCE_SPLIT = re.compile(r"(?<=[.!?؟])\s+")
_WORD = re.compile(r"[^\W_]+", re.UNICODE)
_TTS_LOCK = threading.Lock()
_AUDIO_LIBRARY_LOCK = threading.RLock()
_AUDIO_LIBRARY_DIR = Path(os.getenv("AI_STUDENT_DATA_DIR", str(Path(__file__).resolve().parents[1] / "data"))).resolve() / "audio_revisions"
_AUDIO_REVISION_MAX_ITEMS = 100
_AUDIO_REVISION_MAX_TOTAL_BYTES = 250 * 1024 * 1024
_AUDIO_REVISION_MAX_ITEM_BYTES = 25 * 1024 * 1024


class SourceTextRequest(BaseModel):
    text: str = Field(min_length=40, max_length=30_000)
    title: str = Field(default="Untitled learning material", min_length=1, max_length=160)


class ProblemRequest(BaseModel):
    problem: str = Field(min_length=8, max_length=2_000)
    context: str = Field(default="", max_length=8_000)
    learner_level: str = Field(default="intermediate", pattern="^(beginner|intermediate|advanced)$")


class LanguageRequest(BaseModel):
    text: str = Field(min_length=40, max_length=12_000)
    target_language: str = Field(min_length=2, max_length=40)
    native_language: str = Field(default="", max_length=40)
    exercise_count: int = Field(default=5, ge=1, le=12)




class LanguageAnswerCheckRequest(BaseModel):
    expected_answer: str = Field(min_length=1, max_length=200)
    learner_answer: str = Field(min_length=1, max_length=200)


def _normalize_language_answer(value: str) -> str:
    import unicodedata

    normalized = unicodedata.normalize("NFKC", value).casefold()
    return re.sub(r"\s+", " ", re.sub(r"[^\w]+", " ", normalized, flags=re.UNICODE)).strip()


class PresentationRequest(SourceTextRequest):
    slide_count: int = Field(default=8, ge=3, le=20)


class AudioScriptRequest(SourceTextRequest):
    max_chunks: int = Field(default=8, ge=2, le=20)


class AudioSynthesisRequest(BaseModel):
    text: str = Field(min_length=1, max_length=6_000)
    voice_id: str | None = Field(default=None, max_length=512)
    rate: int = Field(default=170, ge=100, le=250)
    volume: FiniteFloat = Field(default=1.0, ge=0.1, le=1.0)


class AudioRevisionRequest(AudioSynthesisRequest):
    title: str = Field(default="مرور شنیداری", min_length=1, max_length=160)
    source_title: str = Field(default="", max_length=160)
    chunk_index: int = Field(default=1, ge=1, le=20)

class PerformanceRequest(BaseModel):
    reviews_due: int = Field(default=0, ge=0, le=100_000)
    reviews_completed: int = Field(default=0, ge=0, le=100_000)
    quiz_attempts: int = Field(default=0, ge=0, le=100_000)
    quiz_correct: int = Field(default=0, ge=0, le=100_000)
    exam_attempts: int = Field(default=0, ge=0, le=100_000)
    exam_correct: int = Field(default=0, ge=0, le=100_000)
    study_minutes: int = Field(default=0, ge=0, le=1_000_000)


def _sentences(text: str) -> list[str]:
    return [part.strip() for part in _SENTENCE_SPLIT.split(text.strip()) if len(part.strip()) >= 12]


def _words(text: str) -> list[str]:
    return _WORD.findall(text)


@router.post("/problem-solver")
def structure_problem(payload: ProblemRequest) -> dict[str, Any]:
    """Return a guided reasoning scaffold, never a fabricated solution."""
    level_prompts = {
        "beginner": ["Define every unfamiliar term", "Identify the known information", "Work through one small example"],
        "intermediate": ["State assumptions explicitly", "Choose a suitable method", "Check the result against the constraints"],
        "advanced": ["Compare at least two approaches", "Test edge cases and counterexamples", "Analyze limitations and alternative explanations"],
    }
    context_present = bool(payload.context.strip())
    return {
        "problem": payload.problem.strip(),
        "learner_level": payload.learner_level,
        "workflow": [
            {"step": 1, "title": "Restate", "prompt": "Rewrite the problem in one precise sentence."},
            {"step": 2, "title": "Extract", "prompt": "Separate known facts, unknowns, constraints, and units."},
            {"step": 3, "title": "Plan", "prompt": level_prompts[payload.learner_level][0]},
            {"step": 4, "title": "Solve", "prompt": level_prompts[payload.learner_level][1]},
            {"step": 5, "title": "Verify", "prompt": level_prompts[payload.learner_level][2]},
        ],
        "provided_context": payload.context.strip(),
        "context_supplied": context_present,
        "clarifying_questions": [
            "What exact result or format is expected?",
            "Which assumptions or constraints must be respected?",
            "What would count as an independently checkable answer?",
        ],
        "next_action": "Write your attempt for each step, then compare it with the original problem constraints.",
        "generation_method": "deterministic_scaffold",
        "cloud_processing": False,
        "limitation": "This endpoint structures reasoning; it does not solve the problem or verify domain-specific correctness.",
    }


@router.post("/language-coach")
def build_language_exercises(payload: LanguageRequest) -> dict[str, Any]:
    """Create retrieval exercises from supplied text without claiming translation quality."""
    sentences = _sentences(payload.text)
    exercises = []
    for index, sentence in enumerate(sentences[: payload.exercise_count]):
        tokens = _words(sentence)
        if len(tokens) < 4:
            continue
        answer = max(tokens, key=lambda token: (len(token), token.casefold()))
        masked = re.sub(re.escape(answer), "________", sentence, count=1, flags=re.IGNORECASE)
        exercises.append({
            "id": f"language-{index + 1}",
            "type": "active_recall_cloze",
            "prompt": masked,
            "answer": answer,
            "source_sentence": sentence,
            "self_check": "Explain the sentence in your own words and create a new example using the answer.",
        })
    return {
        "target_language": payload.target_language,
        "native_language": payload.native_language or None,
        "exercise_count": len(exercises),
        "exercises": exercises,
        "practice_loop": ["Attempt without looking", "Reveal and compare", "Explain the meaning aloud", "Create a new sentence", "Review again later"],
        "generation_method": "source_grounded_cloze",
        "cloud_processing": False,
        "limitation": "Cloze selection is a deterministic length-based heuristic, not grammar-aware; verify vocabulary and meaning in context.",
    }


@router.post("/language-coach/check")
def check_language_answer(payload: LanguageAnswerCheckRequest) -> dict[str, Any]:
    """Check a cloze response deterministically without storing learner text."""
    expected = _normalize_language_answer(payload.expected_answer)
    submitted = _normalize_language_answer(payload.learner_answer)
    if not expected or not submitted:
        from fastapi import HTTPException
        raise HTTPException(status_code=422, detail="A non-empty answer is required.")
    correct = submitted == expected
    return {
        "is_correct": correct,
        "feedback": "پاسخ درست است؛ حالا جمله را با واژهٔ هدف توضیح بده." if correct else "هنوز دقیقاً مطابق پاسخ تمرین نیست؛ دوباره به جمله و بافت آن توجه کن.",
        "comparison": "unicode_nfkc_casefold_punctuation_insensitive",
        "cloud_processing": False,
        "stored": False,
        "limitation": "این فقط تطبیق واژهٔ جای‌خالی است؛ کیفیت ترجمه، دستور زبان یا درک کلی زبان را ارزیابی نمی‌کند.",
    }


@router.post("/presentation-outline")
def create_presentation_outline(payload: PresentationRequest) -> dict[str, Any]:
    """Turn supplied material into a source-traceable editable slide outline."""
    sentences = _sentences(payload.text)
    if not sentences:
        sentences = [payload.text.strip()]
    count = payload.slide_count
    body_slots = max(0, count - 3)
    chunk_size = max(1, (len(sentences) + body_slots - 1) // body_slots) if body_slots else 1
    groups = [sentences[i:i + chunk_size] for i in range(0, len(sentences), chunk_size)][:body_slots]
    slides = [
        {"slide": 1, "kind": "title", "title": payload.title, "key_points": [], "source_excerpt": None},
        {"slide": 2, "kind": "objectives", "title": "Learning objectives", "key_points": [
            "Define the central question", "Explain the key evidence", "Summarize implications and limitations"
        ], "source_excerpt": None},
    ]
    for index, group in enumerate(groups, start=1):
        excerpt = " ".join(group).strip()
        if excerpt:
            title = (group[0][:72].rstrip(" .:;") or f"Key idea {index}")
            slides.append({
                "slide": len(slides) + 1,
                "kind": "content",
                "title": title,
                "key_points": group[:4],
                "source_excerpt": excerpt[:1_200],
            })
    slides.append({
        "slide": len(slides) + 1,
        "kind": "conclusion",
        "title": "Take-home messages",
        "key_points": ["Summarize supported conclusions", "Separate evidence from interpretation", "List unresolved questions"],
        "source_excerpt": None,
    })
    return {
        "title": payload.title,
        "slides": slides[: payload.slide_count],
        "slide_count": min(len(slides), payload.slide_count),
        "editable": True,
        "source_traceable": True,
        "cloud_processing": False,
        "limitation": "This is an outline, not a rendered slide deck; verify claims and add citations/visuals before presenting.",
    }


@router.post("/presentation-pptx")
def export_presentation_pptx(payload: PresentationRequest) -> StreamingResponse:
    """Render the source-traceable outline as an editable, in-memory PowerPoint file."""
    outline = create_presentation_outline(payload)
    presentation = Presentation()
    for item in outline["slides"]:
        slide = presentation.slides.add_slide(presentation.slide_layouts[1])
        slide.shapes.title.text = item["title"][:180]
        body = slide.placeholders[1].text_frame
        body.clear()
        for point in item["key_points"]:
            paragraph = body.add_paragraph()
            paragraph.text = str(point)[:500]
            paragraph.level = 0
        excerpt = item.get("source_excerpt")
        if excerpt:
            paragraph = body.add_paragraph()
            paragraph.text = f"Source excerpt: {excerpt[:1200]}"
            paragraph.level = 0
        if not item["key_points"] and not excerpt:
            body.text = "Prepared locally by AI Student. Add your own speaker notes and visual material."
    buffer = BytesIO()
    presentation.save(buffer)
    buffer.seek(0)
    headers = {"Content-Disposition": 'attachment; filename="ai-student-presentation.pptx"'}
    return StreamingResponse(
        buffer,
        media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
        headers=headers,
    )

def _create_tts_engine() -> Any:
    try:
        import pyttsx3
    except ImportError as exc:
        from fastapi import HTTPException
        raise HTTPException(
            status_code=503,
            detail="Offline text-to-speech is optional. Install services/ai-engine/requirements-audio.txt and verify a local Windows speech voice.",
        ) from exc
    try:
        return pyttsx3.init()
    except Exception as exc:
        from fastapi import HTTPException
        raise HTTPException(
            status_code=503,
            detail="The local speech engine could not start. Verify that Windows has an installed speech voice.",
        ) from exc


def _list_tts_voices(engine: Any) -> list[dict[str, str]]:
    voices = []
    for voice in engine.getProperty("voices") or []:
        voice_id = str(getattr(voice, "id", "") or "")
        name = str(getattr(voice, "name", "") or voice_id)
        if voice_id and len(voice_id) <= 512:
            voices.append({"id": voice_id, "name": name[:120]})
    return voices[:100]


@router.get("/audio-voices")
def list_local_audio_voices() -> dict[str, Any]:
    """List installed OS speech voices without contacting a remote service."""
    with _TTS_LOCK:
        engine = _create_tts_engine()
        try:
            voices = _list_tts_voices(engine)
            return {
                "voices": voices,
                "voice_count": len(voices),
                "default_voice_available": bool(voices),
                "engine": "pyttsx3_local",
                "cloud_processing": False,
                "limitation": "Voice availability and language quality depend on speech voices installed on this computer.",
            }
        finally:
            try:
                engine.stop()
            except Exception:
                pass


def _synthesize_wav_bytes(payload: AudioSynthesisRequest) -> bytes:
    if not payload.text.strip():
        raise HTTPException(status_code=422, detail="Audio text cannot be blank.")
    with _TTS_LOCK:
        engine = _create_tts_engine()
        try:
            voices = _list_tts_voices(engine)
            if payload.voice_id and payload.voice_id not in {voice["id"] for voice in voices}:
                raise HTTPException(status_code=422, detail="The selected voice is not installed on this computer.")
            if payload.voice_id:
                engine.setProperty("voice", payload.voice_id)
            engine.setProperty("rate", payload.rate)
            engine.setProperty("volume", payload.volume)
            with tempfile.TemporaryDirectory(prefix="ai-student-tts-") as temporary_dir:
                output_path = Path(temporary_dir) / "speech.wav"
                try:
                    engine.save_to_file(payload.text, str(output_path))
                    engine.runAndWait()
                except Exception as exc:
                    raise HTTPException(status_code=503, detail="The local speech engine failed while creating audio.") from exc
                if not output_path.is_file():
                    raise HTTPException(status_code=502, detail="The local speech engine did not create an audio file.")
                size = output_path.stat().st_size
                if size < 44:
                    raise HTTPException(status_code=502, detail="The local speech engine returned an empty WAV file.")
                if size > _AUDIO_REVISION_MAX_ITEM_BYTES:
                    raise HTTPException(status_code=413, detail="The generated audio exceeds the 25 MiB limit.")
                audio = output_path.read_bytes()
                if audio[:4] != b"RIFF" or audio[8:12] != b"WAVE":
                    raise HTTPException(status_code=502, detail="The local speech engine returned an invalid WAV file.")
                return audio
        finally:
            try:
                engine.stop()
            except Exception:
                pass


def _audio_revision_paths(revision_id: str) -> tuple[Path, Path]:
    """Resolve an opaque ID only against existing, direct-child library entries.

    The request value is never used to construct a filesystem path. Matching
    directory entries are returned after their names have been compared to the
    strict UUID filename grammar.
    """
    if len(revision_id) != 32 or any(char not in "0123456789abcdef" for char in revision_id.lower()):
        raise HTTPException(status_code=400, detail="Invalid audio revision ID.")
    root = _AUDIO_LIBRARY_DIR.resolve()
    audio_path: Path | None = None
    metadata_path: Path | None = None
    try:
        for entry in root.iterdir():
            if entry.is_symlink() or not entry.is_file():
                continue
            if entry.name == f"{revision_id}.wav":
                audio_path = entry
            elif entry.name == f"{revision_id}.json":
                metadata_path = entry
    except FileNotFoundError:
        pass
    if audio_path is None or metadata_path is None:
        raise HTTPException(status_code=404, detail="Audio revision was not found.")
    if audio_path.parent.resolve() != root or metadata_path.parent.resolve() != root:
        raise HTTPException(status_code=400, detail="Invalid audio revision path.")
    return audio_path, metadata_path


def _read_audio_revision(revision_id: str) -> tuple[dict[str, Any], Path]:
    audio_path, metadata_path = _audio_revision_paths(revision_id)
    try:
        if audio_path.is_symlink() or metadata_path.is_symlink() or not audio_path.is_file() or not metadata_path.is_file():
            raise HTTPException(status_code=404, detail="Audio revision was not found.")
        if metadata_path.stat().st_size > 16_384 or audio_path.stat().st_size > _AUDIO_REVISION_MAX_ITEM_BYTES:
            raise HTTPException(status_code=500, detail="Stored audio revision exceeds safety limits.")
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        if not isinstance(metadata, dict) or metadata.get("revision_id") != revision_id:
            raise ValueError("invalid metadata")
        return metadata, audio_path
    except HTTPException:
        raise
    except (OSError, ValueError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise HTTPException(status_code=500, detail="Stored audio revision metadata is invalid.") from exc


@router.post("/audio-wav")
def synthesize_local_audio(payload: AudioSynthesisRequest) -> StreamingResponse:
    """Synthesize a short WAV clip using only an installed operating-system voice."""
    audio = _synthesize_wav_bytes(payload)
    return StreamingResponse(BytesIO(audio), media_type="audio/wav", headers={
        "Content-Disposition": 'attachment; filename="ai-student-audio.wav"',
        "Cache-Control": "no-store, max-age=0", "Pragma": "no-cache",
        "X-Content-Type-Options": "nosniff",
    })


@router.post("/audio-revisions", status_code=201)
def save_audio_revision(payload: AudioRevisionRequest) -> dict[str, Any]:
    """Synthesize and retain one bounded WAV revision in the local data directory."""
    with _AUDIO_LIBRARY_LOCK:
        _AUDIO_LIBRARY_DIR.mkdir(parents=True, exist_ok=True)
        existing_count = sum(1 for path in _AUDIO_LIBRARY_DIR.glob("*.json") if path.is_file() and not path.is_symlink())
        current_bytes = sum(path.stat().st_size for path in _AUDIO_LIBRARY_DIR.glob("*.wav") if path.is_file() and not path.is_symlink())
        if existing_count >= _AUDIO_REVISION_MAX_ITEMS:
            raise HTTPException(status_code=413, detail="Audio revision library is full (100 items); delete older revisions first.")
        if current_bytes >= _AUDIO_REVISION_MAX_TOTAL_BYTES:
            raise HTTPException(status_code=413, detail="Audio revision library reached its 250 MiB storage limit.")
    audio = _synthesize_wav_bytes(payload)
    revision_id = uuid.uuid4().hex
    metadata = {
        "revision_id": revision_id, "title": payload.title.strip(),
        "source_title": payload.source_title.strip() or None, "chunk_index": payload.chunk_index,
        "voice_id": payload.voice_id, "rate": payload.rate, "volume": payload.volume,
        "text_characters": len(payload.text), "audio_bytes": len(audio),
        "sha256": hashlib.sha256(audio).hexdigest(),
        "created_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "cloud_processing": False,
    }
    with _AUDIO_LIBRARY_LOCK:
        _AUDIO_LIBRARY_DIR.mkdir(parents=True, exist_ok=True)
        existing = list(_AUDIO_LIBRARY_DIR.glob("*.json"))
        total_bytes = sum(p.stat().st_size for p in _AUDIO_LIBRARY_DIR.glob("*.wav") if p.is_file() and not p.is_symlink())
        if len(existing) >= _AUDIO_REVISION_MAX_ITEMS:
            raise HTTPException(status_code=413, detail="Audio revision library is full (100 items); delete older revisions first.")
        if total_bytes + len(audio) > _AUDIO_REVISION_MAX_TOTAL_BYTES:
            raise HTTPException(status_code=413, detail="Audio revision library reached its 250 MiB storage limit.")
        # The ID is generated by uuid4 in this function, never supplied by a request.
        # Resolve new targets directly beneath the configured library root; the
        # existing-file resolver is intentionally reserved for read/delete paths.
        audio_path = _AUDIO_LIBRARY_DIR / f"{revision_id}.wav"
        metadata_path = _AUDIO_LIBRARY_DIR / f"{revision_id}.json"
        audio_tmp, metadata_tmp = _AUDIO_LIBRARY_DIR / f".{revision_id}.wav.tmp", _AUDIO_LIBRARY_DIR / f".{revision_id}.json.tmp"
        try:
            with audio_tmp.open("xb") as handle:
                handle.write(audio); handle.flush(); os.fsync(handle.fileno())
            with metadata_tmp.open("x", encoding="utf-8") as handle:
                json.dump(metadata, handle, ensure_ascii=False); handle.flush(); os.fsync(handle.fileno())
            os.replace(audio_tmp, audio_path)
            os.replace(metadata_tmp, metadata_path)
        except OSError as exc:
            for path in (audio_tmp, metadata_tmp, audio_path):
                try: path.unlink(missing_ok=True)
                except OSError: pass
            raise HTTPException(status_code=500, detail="Could not safely save the local audio revision.") from exc
    return metadata


@router.get("/audio-revisions")
def list_audio_revisions(limit: int = Query(50, ge=1, le=100)) -> dict[str, Any]:
    """List bounded local audio revision metadata without reading audio into memory."""
    items = []
    with _AUDIO_LIBRARY_LOCK:
        if _AUDIO_LIBRARY_DIR.is_dir() and not _AUDIO_LIBRARY_DIR.is_symlink():
            for path in _AUDIO_LIBRARY_DIR.glob("*.json"):
                try:
                    metadata, audio_path = _read_audio_revision(path.stem)
                    if audio_path.stat().st_size == metadata.get("audio_bytes"):
                        items.append(metadata)
                except HTTPException:
                    continue
    items.sort(key=lambda item: str(item.get("created_at", "")), reverse=True)
    return {"revisions": items[:limit], "count": len(items), "storage_limit_bytes": _AUDIO_REVISION_MAX_TOTAL_BYTES, "item_limit": _AUDIO_REVISION_MAX_ITEMS, "cloud_processing": False}


@router.get("/audio-revisions/{revision_id}/audio")
def download_audio_revision(revision_id: str) -> StreamingResponse:
    """Stream a saved WAV after validating its checksum and container signature."""
    metadata, audio_path = _read_audio_revision(revision_id)
    audio = audio_path.read_bytes()
    if len(audio) != metadata.get("audio_bytes") or hashlib.sha256(audio).hexdigest() != metadata.get("sha256"):
        raise HTTPException(status_code=500, detail="Stored audio revision failed its integrity check.")
    if audio[:4] != b"RIFF" or audio[8:12] != b"WAVE":
        raise HTTPException(status_code=500, detail="Stored audio revision is not a valid WAV file.")
    return StreamingResponse(BytesIO(audio), media_type="audio/wav", headers={
        "Content-Disposition": f'attachment; filename="{revision_id}.wav"',
        "Cache-Control": "no-store, max-age=0", "X-Content-Type-Options": "nosniff",
    })


@router.delete("/audio-revisions/{revision_id}")
def delete_audio_revision(revision_id: str) -> dict[str, Any]:
    """Delete one local audio revision and its metadata."""
    audio_path, metadata_path = _audio_revision_paths(revision_id)
    with _AUDIO_LIBRARY_LOCK:
        metadata, _ = _read_audio_revision(revision_id)
        try:
            audio_path.unlink(); metadata_path.unlink()
        except OSError as exc:
            raise HTTPException(status_code=500, detail="Could not completely delete the local audio revision.") from exc
    return {"deleted": True, "revision_id": revision_id, "title": metadata.get("title"), "cloud_processing": False}


@router.post("/audio-script")
def create_audio_script(payload: AudioScriptRequest) -> dict[str, Any]:
    """Create a listenable, segmented narration script from supplied material."""
    sentences = [part.strip() for part in _SENTENCE_SPLIT.split(payload.text.strip()) if part.strip()]
    if not sentences:
        sentences = [payload.text.strip()]
    fragments: list[str] = []
    for sentence in sentences:
        remaining = sentence.strip()
        while len(remaining) > 6000:
            split_at = remaining.rfind(" ", 0, 6000)
            split_at = split_at if split_at >= 3000 else 6000
            fragments.append(remaining[:split_at].strip())
            remaining = remaining[split_at:].strip()
        if remaining:
            fragments.append(remaining)
    chunks: list[str] = []
    current = ""
    for fragment in fragments:
        candidate = (current + " " + fragment).strip()
        if current and len(candidate) > 6000:
            chunks.append(current)
            current = fragment
        else:
            current = candidate
    if current:
        chunks.append(current)
    if len(chunks) > payload.max_chunks:
        from fastapi import HTTPException
        raise HTTPException(
            status_code=422,
            detail=f"This passage needs at least {len(chunks)} audio chunks. Increase the chunk limit or shorten the source text.",
        )
    return {
        "title": payload.title,
        "format": "tts_ready_text",
        "chunks": [
            {"index": index, "heading": f"Part {index}", "text": chunk, "estimated_seconds_at_150_wpm": max(1, round(len(_words(chunk)) / 2.5))}
            for index, chunk in enumerate(chunks, start=1)
        ],
        "intro": f"Welcome to {payload.title}. Listen for the main ideas, then pause and recall them.",
        "closing": "Pause the audio and summarize the three most important ideas from memory.",
        "audio_file_created": False,
        "cloud_processing": False,
        "limitation": "This endpoint prepares text for a local text-to-speech engine; it does not synthesize or store audio.",
    }


@router.post("/performance")
def summarize_performance(payload: PerformanceRequest) -> dict[str, Any]:
    """Report observed activity ratios with explicit denominators and no mastery score."""
    invalid = []
    if payload.reviews_completed > payload.reviews_due:
        invalid.append("reviews_completed cannot exceed reviews_due")
    if payload.quiz_correct > payload.quiz_attempts:
        invalid.append("quiz_correct cannot exceed quiz_attempts")
    if payload.exam_correct > payload.exam_attempts:
        invalid.append("exam_correct cannot exceed exam_attempts")
    if invalid:
        from fastapi import HTTPException
        raise HTTPException(status_code=422, detail=invalid)
    def ratio(numerator: int, denominator: int) -> float | None:
        return round(numerator / denominator, 4) if denominator else None
    return {
        "activity": {
            "study_minutes": payload.study_minutes,
            "reviews_due": payload.reviews_due,
            "reviews_completed": payload.reviews_completed,
            "review_completion_ratio": ratio(payload.reviews_completed, payload.reviews_due),
            "quiz_attempts": payload.quiz_attempts,
            "quiz_correct": payload.quiz_correct,
            "quiz_accuracy": ratio(payload.quiz_correct, payload.quiz_attempts),
            "exam_attempts": payload.exam_attempts,
            "exam_correct": payload.exam_correct,
            "exam_accuracy": ratio(payload.exam_correct, payload.exam_attempts),
        },
        "interpretation": "These are descriptive records of submitted activity only; they do not establish knowledge, retention, or causal improvement.",
        "suggested_next_steps": [
            "Complete overdue reviews if available",
            "Retry incorrect questions after a delay",
            "Explain one difficult concept without notes",
            "Compare performance across multiple sessions before drawing conclusions",
        ],
        "mastery_score": None,
        "cloud_processing": False,
    }
