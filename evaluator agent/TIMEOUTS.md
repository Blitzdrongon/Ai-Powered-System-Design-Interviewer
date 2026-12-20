# Evaluation request limits

## Diagnostic logs

Logs appear in the console and `data/evaluation.log` (relative to the project root).
Files rotate at 2 MB with three backups. Set `EVAL_LOG_FILE` to change the path and
`EVAL_LOG_LEVEL=DEBUG` to include stack filenames/line numbers without exception payloads.
Each evaluation line has a timestamp, level, session ID, stage, and stage timing.
Stages cover interview loading, input/config validation, Gemini request, report
validation, deterministic scoring, evidence checks, and database writes.
Validation failures list field locations and schema rules without input values.
Provider failures log exception types rather than raw responses that may contain
credentials or interview text. Logs include counts, not transcripts or diagrams.

After restarting, confirm the startup line says
`pipeline=single_structured_response`. Tracebacks through Deep Agent after this
change indicate an older running process. Restart that evaluation API process.

## Limits

The evaluator uses one Gemini structured-output request, preserving the existing rubric, Pydantic validation, evidence checks, and deterministic weighted score. It no longer runs a Deep Agent tool/planning loop for report generation.

- `EVAL_MODEL_TIMEOUT_S`: model HTTP request timeout in seconds, default 120.
- `EVAL_TIMEOUT_S`: outer API generation deadline, default 180.
- The model timeout is capped at 80% of the outer deadline.
- The installed langchain-google-genai SDK maps `max_retries=1` to one total HTTP attempt. Provider errors and invalid reports fail explicitly rather than silently retrying.
- An outer timeout stores an actionable error instead of the empty string produced by `TimeoutError`. The dashboard displays the saved error.
- Repeated retry requests while a report is running reuse that evaluation.

Restart the evaluation API after updating code. Existing failed reports are not automatically regenerated; use Retry evaluation in the dashboard. The saved interview is reused.

The outer asyncio deadline cannot kill a Python worker thread. The shorter model HTTP timeout bounds ordinary network waits; a provider/SDK stall may still require restarting the service. Timing logs identify the model, configured timeout, and elapsed duration without logging interview content or API keys.
