# Integrated Learning Workbench

The local-first workbench adds five deterministic workflows under `/api/v1/workbench`.
They are intentionally source-grounded and do not require a cloud model or paid service.

| Endpoint | Purpose | Input | Output contract |
|---|---|---|---|
| `POST /problem-solver` | Scaffold problem decomposition | Problem, optional context, learner level | Five-step reasoning workflow and clarification prompts; no fabricated answer |
| `POST /language-coach` | Active-recall language practice | Learner-supplied passage and target language | Cloze exercises tied to original sentences |
| `POST /presentation-outline` | Draft an editable slide outline | Title and source passage | Slide sequence with source excerpts |
| `POST /presentation-pptx` | Export an editable PowerPoint deck | Same bounded presentation request | In-memory PPTX attachment; no persistent file storage |
| `POST /audio-script` | Prepare narrated study material | Title and source passage | Bounded TTS-ready text chunks |
| `GET /audio-voices` | Discover installed speech voices | None | Local OS voices only; optional dependency required |
| `POST /audio-wav` | Synthesize one short audio chunk | Text, optional voice ID, rate, volume | In-memory WAV attachment; temporary file is deleted before response |
| `POST /performance` | Summarize activity | Review, quiz, exam, and study-minute counts | Ratios with explicit denominators; no mastery score |

## Safety and product boundaries

- Deterministic workbench endpoints run locally; optional WAV synthesis uses an installed operating-system voice. The separate source-grounded practice workflow calls only the configured loopback Ollama model.
- Request text and output sizes are bounded with Pydantic constraints.
- The language exercise selector is a transparent heuristic, not a grammar engine.
- Presentation content is an outline, not a rendered deck; verify claims and add citations.
- Audio scripts are deterministic; optional WAV synthesis uses pyttsx3 and voices already installed on the operating system. No network fallback exists. Each synthesis request is capped at 6,000 characters and 25 MiB output; its temporary WAV is removed after bytes are read.
- Performance ratios describe recorded attempts only. They are not validated learning outcomes.
- The problem solver structures the learner's reasoning and does not invent a domain answer.
- Workbench text-generation and synthesis requests do not persist the submitted passage or call an external service. Guided practice intentionally persists the question, selected local evidence, learner steps and feedback in the bounded local session store so it can be resumed or deleted.

## Verification matrix

The dedicated test module checks endpoint registration, successful contracts, invalid input,
bounded exercise counts, source traceability, TTS honesty, zero-denominator behavior, and
impossible score rejection. Run from `services/ai-engine`:

```bash
pytest -q tests/test_learning_workbench.py
```

Hardware-bound Whisper, OCR, local Ollama model quality, and real TTS playback remain separate
owner-device acceptance checks. CI passing does not prove those integrations work on a
particular Windows installation.


## Frontend integration

The Persian RTL interface is available at `/workbench` and linked from the homepage navigation.
It provides five accessible workflows with explicit loading/error states, bounded form inputs,
answer reveal for active-recall exercises, a learner-controlled five-step checklist, editable
slide outline rendering, segmented narration text, and descriptive performance ratios.
The page calls only the local API base URL configured by `NEXT_PUBLIC_API_BASE_URL`.
It does not store submitted passages in browser storage or claim audio synthesis, validated
mastery, or model-generated problem solutions.

A Playwright smoke test covers route access, the problem-solving request, all five workflow
panels, and the basic interactive flow.


The PowerPoint export uses the already-required python-pptx dependency, creates the deck in memory, and returns it as an attachment. The browser downloads the generated file; the API does not write it to the server filesystem.


## Optional offline audio setup (Windows)

From the activated AI-engine virtual environment:

```powershell
python -m pip install -r requirements-audio.txt
```

Install or enable a Windows speech voice in the operating system language settings. Restart the AI engine, open the Audio Learning tab, and select one of the voices returned by the local engine. Persian synthesis quality depends on a Persian Windows voice being installed; the application does not download voices or call a cloud provider. If pyttsx3 or a compatible OS voice is unavailable, audio-script generation still works and WAV synthesis reports an actionable local dependency error.

## Practice session recovery

- `GET /api/v1/library/practice/sessions?limit=10` lists bounded session summaries without returning hint or answer content.
- `GET /api/v1/library/practice/sessions/{session_id}` restores one locally persisted session and its evidence.
- `DELETE /api/v1/library/practice/sessions/{session_id}` removes that session from local storage.
- The session store is validated, capped at 100 sessions / 5 MiB, and written with unique temporary files under the existing in-process write lock. The engine remains a single-user, single-process local service.
- The workbench offers resume and delete controls. Session evidence IDs are session-scoped; stable lecture IDs and timestamps are retained with each excerpt.
- Performance mode can load the actual learner-wide analytics and seven-day review plan. Manual activity entry remains separate and is never silently mixed with stored data.


## Persistent local audio revisions

The Audio Learning workbench can save a generated narration chunk to the local audio_revisions directory. Each item has source/title/chunk metadata, synthesis settings, UTC timestamp, byte count and SHA-256. The API supports bounded listing, verified WAV download and per-item deletion. Limits are 100 items, 25 MiB per item and 250 MiB total. Audio is synthesized only through installed OS voices; no remote TTS is used. Install the optional audio requirements and validate the installed voice's language and pronunciation locally. The revision library is stored under the configured AI_STUDENT_DATA_DIR (or the engine's local data directory).
