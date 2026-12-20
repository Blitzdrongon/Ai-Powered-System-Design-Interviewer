# Evaluation dashboard

Standalone React/TypeScript frontend owned by the evaluator. No API keys belong in this app. It renders saved evaluation JSON; it does not call an LLM.

## Run

From the project root, keep the evaluation API running:

```powershell
uv run python -m uvicorn simple_voice_interview.evaluation_api:app --host 127.0.0.1 --port 8082
```

In another terminal:

```powershell
cd "D:\ai-powered system design interviewer and evl project\evaluator agent\frontend"
npm install
npm run dev
```

Open http://localhost:5174. Enter an interview room ID, or finish an interview in the original frontend (port 5173). End Interview opens `/report/<room>` here. Restart the interview frontend after pulling these changes.

Optional `.env` values (see `.env.example`): `VITE_EVAL_API_URL`, `VITE_INTERVIEW_URL`. In the interview frontend, `VITE_REPORT_DASHBOARD_URL` overrides the dashboard address (default http://localhost:5174). These are public build-time URLs, never credentials. The two frontends have independent packages; no nested git repository is needed.

## Behavior

- Dashboard home lists interview history from `GET /interviews` with room search, status filters, and 12-item pages. Filters/page persist in the URL. Refresh history fetches current statuses. Existing saved interviews appear automatically.
- History combines session metadata with saved evaluation summaries, newest first. It never triggers model work. Opening a pending report uses the existing recovery flow. Dates show session start time, or report-update time when session metadata is unavailable.
- This local MVP lists the configured databases' history, shared across users of this server. It does not yet have user accounts or per-user history isolation.

- Polls GET `/evaluation/{room}` sequentially every two seconds; aborts on navigation or a five-minute deadline. Missing rooms are allowed a 60-second save grace period.
- Retry generation POSTs `/retry/{room}` only when evaluation failed. Check again only refreshes the saved status.
- Displays scores without recomputing them; uses returned rubric weights. Missing diagram scores remain "Not assessed", not zero. Vision feedback appears in the evaluator's diagram-reasoning dimension; raw vision analysis is not included in the report API response.
- Evidence disclosures mark unsupported quotes. Study-plan checkboxes persist in this browser per room. JSON export and browser Print / Save PDF are available.
- No placeholder scores, sample reports, or history are presented as real interview data.

## Validate

```powershell
npm run build
npx playwright install chromium
npm test
```

Browser tests mock the API; they don't call paid model services. Production hosting needs an SPA fallback to index.html for `/report/*`, the configured API origin in CORS, and the three public URLs set for the deployment.
