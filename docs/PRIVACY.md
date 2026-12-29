# AI Student — Privacy and Responsible Use

## Local-first default

The first version processes submitted files on the user's own computer. It must not silently upload recordings, transcripts or documents to a third-party service.

## Consent and rights

Users must have the right and appropriate permission to process course recordings, meetings, lectures and copyrighted materials. Live capture must be explicit and consent-based; it must never start covertly.

## Data minimization

- Keep only files needed for the requested task.
- Use temporary local workspaces for processing.
- Avoid collecting identity or analytics data in the first local release.
- Persist only the learner state needed to resume an explicitly started workflow; disclose the local storage location and provide a deletion path.

## AI transparency

- Label generated summaries and interpretations as AI-generated.
- Preserve source timestamps and page references where available.
- Do not invent citations or claim that OCR/transcription is certain when it is not.
- Surface low-confidence or ambiguous extraction for human review.

## Cloud services

Cloud processing, hosted databases, analytics, authentication providers and paid APIs are out of scope until the owner explicitly approves each cost-bearing integration. Before any cloud feature is enabled, disclose the provider, data transferred, retention behavior and potential charges.

## Security

Never commit secrets, credentials, private recordings or personal learner data. Treat uploaded files as untrusted input.


## Local learning-session persistence

The source-grounded guided-practice feature stores its question, selected lecture excerpts, learner-submitted intermediate steps, model feedback, and (only after the learner requests it) the worked explanation in the local AI Student data directory under `library_practice_sessions.json`. The store is bounded to 100 sessions and 5 MiB. It is not uploaded or synced. The workbench exposes controls to list, resume, and delete individual practice sessions through the local API. Users can also back up or remove the local data directory themselves.

Other workbench passage-processing endpoints do not persist the submitted passage. Optional WAV synthesis uses an installed operating-system speech voice, writes the generated audio only to a temporary directory, reads the bytes for the response, and deletes the temporary file. The browser may retain the returned audio blob URL in memory while the page is open; it is not saved to the AI Student data directory unless the user explicitly downloads it.

## Optional local speech voices

The optional pyttsx3 integration enumerates and uses voices installed in the operating system. AI Student does not download speech voices or send narration text to a hosted speech provider. Voice identifiers and names are read from the local speech engine only when the learner opens the Audio Learning tool.
