# Integrated Learning Workbench

The local-first workbench adds five deterministic workflows under `/api/v1/workbench`.
They are intentionally source-grounded and do not require a cloud model or paid service.

| Endpoint | Purpose | Input | Output contract |
|---|---|---|---|
| `POST /problem-solver` | Scaffold problem decomposition | Problem, optional context, learner level | Five-step reasoning workflow and clarification prompts; no fabricated answer |
| `POST /language-coach` | Active-recall language practice | Learner-supplied passage and target language | Cloze exercises tied to original sentences |
| `POST /presentation-outline` | Draft an editable slide outline | Title and source passage | Slide sequence with source excerpts |
| `POST /presentation-pptx` | Export an editable PowerPoint deck | Same bounded presentation request | In-memory PPTX attachment; no persistent file storage |
| `POST /audio-script` | Prepare narrated study material | Title and source passage | Bounded TTS-ready text chunks; no audio file claim |
| `POST /performance` | Summarize activity | Review, quiz, exam, and study-minute counts | Ratios with explicit denominators; no mastery score |

## Safety and product boundaries

- All processing in these endpoints is deterministic and local to the API process.
- Request text and output sizes are bounded with Pydantic constraints.
- The language exercise selector is a transparent heuristic, not a grammar engine.
- Presentation content is an outline, not a rendered deck; verify claims and add citations.
- Audio output is a text script for a local TTS engine; synthesis is not performed here.
- Performance ratios describe recorded attempts only. They are not validated learning outcomes.
- The problem solver structures the learner's reasoning and does not invent a domain answer.
- These endpoints do not persist submitted text or create external network calls.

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
