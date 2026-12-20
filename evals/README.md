# Lesson 1 — Does the same interview get the same score?

Run these PowerShell commands from the project root. No voice server, database,
or new dependency is needed. This exercise evaluates **score repeatability**.
It cannot establish whether a score is fair, correct, or supported by the feedback.

## 1. Learn the math offline

```powershell
.\.venv\Scripts\python.exe -m evals.consistency --demo
```

Open [consistency.py](consistency.py) at `demo_scores`. We simulate three
technical accuracy scores (6, 7, 8) and keep every other category at 7.
The project's [scoring function](../evaluator%20agent/scoring.py) gives technical
accuracy 30% of the total when all categories have scores. So the first overall
score is 0.30 × 6 + 0.70 × 7 = 6.7.

| Metric | Run 1 | Run 2 | Run 3 | Mean | Sample SD | Range |
|---|---:|---:|---:|---:|---:|---:|
| Technical accuracy | 6 | 7 | 8 | 7 | 1 | 2 |
| Overall | 6.7 | 7 | 7.3 | 7 | 0.3 | 0.6 |

Follow `measure` in the code.

1. Mean is the average. It tells us where the scores are centered.
2. Range is highest minus lowest. Here 7.3 − 6.7 = 0.6 points.
3. Sample standard deviation (SD) estimates typical variation in score points.
   Subtract the mean from each score, square each difference, add them, divide
   by the number of scores minus one, and take the square root.
   Here √((0.09 + 0 + 0.09) / 2) = 0.3 points. Smaller means less variation.

**Try this.** Open the demo folder printed by the command and find the two rows
above in `metrics.csv`. Why does a two-point swing look smaller in the overall
score? Try changing the simulated technical scores to (7, 7, 7) and predict the
SD before rerunning. Restore the original values before running tests.

## 2. Freeze the input and preview the budget

```powershell
.\.venv\Scripts\python.exe -m evals.consistency
```

Read the [URL shortener interview](../evaluator%20agent/interview_input_system_design.json).
`load_cases` holds the transcript, saved vision analysis and question context
fixed. We don't rerun transcription or vision because changes there would make
it hard to isolate evaluator variation. Keep the model, prompt, rubric and code
unchanged throughout. The evaluator uses the model's default sampling settings.

Preview checks local configuration only. The existing evaluator reads
`GEMINI_MODEL` and credentials such as `GOOGLE_API_KEY` from your environment
or local .env files. Keep keys out of Git, shared logs and screenshots.

## 3. Run one live pilot when ready to spend quota

```powershell
.\.venv\Scripts\python.exe -m evals.consistency --live
```

This sends the sample to Gemini three times through the same
[pipeline](../evaluator%20agent/pipeline.py) used by the app. Each evaluation
generates a complete report. Provider retries and key rotation can add requests.
The runner waits two seconds between evaluations. Use `--delay 15` for more
spacing. This is pacing, not a guarantee against rate limits. Two consecutive
errors stop the batch. Inspect the evaluator diagnostics if that happens.

## 4. Read the results

Each execution creates a separate local folder under `evals/results/`.
Keep demo outputs separate from live evidence.

| File | Question to answer |
|---|---|
| settings.json | Which cases, model (live), rubric and input version did I use? |
| runs.jsonl | What did each attempt score? Each line is one attempt, including failures. |
| metrics.csv | Which categories varied most within each interview? |
| summary.json | How many evaluations succeeded and how many cases stayed within one point? |

Check `successful` first. An API failure gives no report. A successful report
can still have a blank score (`null`) when there is insufficient evidence.
The app rescales weights over assessed categories. A change in which categories
were assessed can move the overall score even if the other scores stay fixed.
Look for `changed_assessability=True`. A missing diagram should consistently
lead to null diagram scores. An SD or range based on fewer than two numbers
is undefined, so its CSV cell is empty. With partial data, statistics describe
only the available numeric scores.

## 5. Expand after the pilot

```powershell
# Preview only
.\.venv\Scripts\python.exe -m evals.consistency --all --runs 5
# Separate live experiment, 50 planned evaluations
.\.venv\Scripts\python.exe -m evals.consistency --all --runs 5 --live
```

This adds [nine synthetic mini-interviews](extra_cases.json), including missing
diagrams, a contradiction and sparse answers. Review the cases before sending.
The pilot is separate, so running both live commands plans 53 evaluations.

`summarize` measures each case separately. Pooling all 50 scores would mix
differences in candidate performance with randomness in repeated grading.
Use a preselected tolerance of one point on the 0–10 scale for this exercise.
This is a project choice, not an industry standard. A case qualifies when its
highest and lowest overall scores differ by **at most 1.0** across all repeats.
Only cases with every overall score present enter that fraction. If none qualify
for inclusion, the rate is undefined. Always report coverage alongside it.
Compare experiments using the same number of repeats, since more repeats give
more opportunities to observe a large range.

Example reporting template for live results only

> On 10 sample interviews with five repeats each, ___/50 planned evaluations
> returned valid reports. ___/10 interviews had all five overall scores.
> Of those, ___/___ stayed within a one-point range. The most variable
> category was ___, with a sample SD of ___ points on case ___.

This is a small synthetic pilot. Keep its scope visible when sharing results.

## Check the implementation offline

```powershell
.\.venv\Scripts\python.exe -m pytest -q evals
```

The integration test replaces the Gemini client with a mock and checks that the
app sends identical messages and recomputes the overall score on each repeat.
