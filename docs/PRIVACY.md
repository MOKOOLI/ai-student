# AI Student — Privacy and Responsible Use

## Local-first default

The first version processes submitted files on the user's own computer. It must not silently upload recordings, transcripts or documents to a third-party service.

## Consent and rights

Users must have the right and appropriate permission to process course recordings, meetings, lectures and copyrighted materials. Live capture must be explicit and consent-based; it must never start covertly.

## Data minimization

- Keep only files needed for the requested task.
- Use temporary local workspaces for processing.
- Avoid collecting identity or analytics data in the first local release.
- Document deletion behavior before adding persistent user libraries.

## AI transparency

- Label generated summaries and interpretations as AI-generated.
- Preserve source timestamps and page references where available.
- Do not invent citations or claim that OCR/transcription is certain when it is not.
- Surface low-confidence or ambiguous extraction for human review.

## Cloud services

Cloud processing, hosted databases, analytics, authentication providers and paid APIs are out of scope until the owner explicitly approves each cost-bearing integration. Before any cloud feature is enabled, disclose the provider, data transferred, retention behavior and potential charges.

## Security

Never commit secrets, credentials, private recordings or personal learner data. Treat uploaded files as untrusted input.
