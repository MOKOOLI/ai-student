# Temporary dependency security exception

## Pillow — CVE-2026-137940

- Affected version in the OCR extra: Pillow 13.0.0.
- Impact: crafted TIFF input can trigger a process crash through an integer divide/modulo edge case in `ImageMath`.
- Current use: the OCR endpoint processes FFmpeg-generated JPEG keyframes; the application does not accept TIFF uploads or call Pillow `ImageMath` operations.
- Upstream status: Pillow 13.1.0 is documented as the fix, but it is not released yet as of 2026-12-22. See the [upstream advisory](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9) and [Pillow release schedule](https://github.com/python-pillow/Pillow/issues/10276).
- Temporary handling: `pip-audit` ignores only `CVE-2026-137940`; every other advisory in the scanned base, development, ML and OCR requirements remains blocking.
- Exit condition: remove the ignore immediately after Pillow 13.1.0 or a vendor-confirmed patched release is available, update the OCR requirement, and require a clean audit.

This is a documented, time-bounded medium-severity exception, not a claim that the installed version is vulnerability-free.
