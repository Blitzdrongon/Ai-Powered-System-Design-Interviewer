"""Repeat fixed interviews through the app's evaluator. Only --live calls Gemini."""

import argparse
import csv
import hashlib
import json
import os
import statistics
import time
from datetime import datetime, timezone
from importlib import import_module
from pathlib import Path

HERE = Path(__file__).resolve().parent
AGENT = HERE.parent / "evaluator agent"


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def load_cases(include_all):
    sample = read_json(AGENT / "interview_input_system_design.json")
    cases = {"url_shortener": {
        "transcript": sample["interview_transcript"],
        "vision_analysis": sample["vision_agent_analysis"],
        "question_and_context": sample["question_and_context"],
    }}
    if include_all:
        cases.update(read_json(HERE / "extra_cases.json"))
    return cases


def measure(values):
    """One interview, one score. A null is an abstention, never a zero."""
    numbers = [v for v in values if v is not None]
    enough = len(numbers) >= 2
    return {
        "scored": len(numbers),
        "nulls": len(values) - len(numbers),
        "changed_assessability": 0 < len(numbers) < len(values),
        "mean": round(statistics.mean(numbers), 4) if numbers else None,
        "sample_sd": round(statistics.stdev(numbers), 4) if enough else None,
        "range": round(max(numbers) - min(numbers), 4) if enough else None,
    }


def summarize(records, cases, runs, categories):
    rows = []
    for case in cases:
        successes = [r["scores"] for r in records if r["case"] == case and "scores" in r]
        for metric in ["overall", *categories]:
            values = [s[metric] for s in successes]
            rows.append({"case": case, "metric": metric, "planned": runs,
                         "successful": len(successes), **measure(values)})

    # Compare the same number of repeats. Failed or unscorable runs cannot help a case pass.
    complete = [r for r in rows if r["metric"] == "overall" and r["scored"] == runs]
    total = {
        "planned": len(cases) * runs,
        "attempted": len(records),
        "successful": sum("scores" in r for r in records),
        "cases": len(cases),
        "complete_overall_cases": len(complete),
        "within_one_point": sum(r["range"] <= 1 for r in complete),
    }
    return rows, total


def demo_scores():
    """Invented category scores for learning the math, using the real weighting code."""
    scoring = import_module("evaluator agent.scoring")
    config = scoring.load_config()
    for technical in (6, 7, 8):
        scores = dict(technical_accuracy=technical, problem_solving=7, communication=7,
                      diagram_reasoning=7, question_relevance=7)
        scores["overall"] = scoring.calculate_overall_score(scores, config)
        yield scores


def extract_scores(report):
    scores = {item["category"]: item["score"] for item in report["category_scores"]}
    return {"overall": report["overall_score"], **scores}


def run(cases, runs, evaluate, folder, delay):
    """Append after every attempt so a later failure does not lose earlier scores."""
    records = []
    failures = 0
    with (folder / "runs.jsonl").open("w", encoding="utf-8") as log:
        for case, inputs in cases.items():
            for repeat in range(1, runs + 1):
                if records:
                    time.sleep(delay)
                record = {"case": case, "repeat": repeat}
                print(f"{case} {repeat}/{runs}", flush=True)
                start = time.monotonic()
                try:
                    record["scores"] = evaluate(**inputs)
                    failures = 0
                except Exception as error:
                    # Provider exception messages can contain credentials or interview text.
                    record["error"] = type(error).__name__
                    failures += 1
                record["seconds"] = round(time.monotonic() - start, 3)
                log.write(json.dumps(record) + "\n")
                log.flush()
                records.append(record)
                print(record.get("scores", record.get("error")))
                if failures >= 2:
                    print("Stopping after two consecutive failures. Check evaluator diagnostics.")
                    return records
    return records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--demo", action="store_true", help="three simulated results, offline")
    mode.add_argument("--live", action="store_true", help="send inputs to the configured Gemini API")
    parser.add_argument("--all", action="store_true", help="include nine more synthetic cases")
    parser.add_argument("--runs", type=int, default=3, help="repeats per interview (default 3)")
    parser.add_argument("--delay", type=float, default=2, help="seconds between evaluations")
    args = parser.parse_args()
    if args.runs < 2 or not 0 <= args.delay <= 86400:
        parser.error("Use at least two runs and a delay between 0 and 86400 seconds.")
    if args.demo and (args.all or args.runs != 3):
        parser.error("The offline demo uses one example with three fixed scores.")

    cases = load_cases(args.all)
    mode_name = "demo" if args.demo else "live"
    metadata = {"mode": mode_name, "runs_per_case": args.runs}
    if args.demo:
        print("SIMULATED scores only. No API calls.")
        simulated = demo_scores()
        def evaluate(**inputs):
            return next(simulated)
    else:
        print(f"{len(cases)} cases x {args.runs} repeats = {len(cases)*args.runs} evaluations. "
              "Provider retries and key rotation can add API requests.")
        pipeline = import_module("evaluator agent.pipeline")
        for base in (HERE.parent, AGENT):
            pipeline.load_dotenv(base / ".env")
        for inputs in cases.values():
            pipeline.validate_interview_input({
                "interview_transcript": pipeline.transcript_to_text(inputs["transcript"]),
                "vision_agent_analysis": inputs["vision_analysis"],
                "question_and_context": inputs["question_and_context"],
            })
        try:
            pipeline.check_environment()
        except pipeline.EvaluatorError as error:
            parser.error(str(error))
        print("Local configuration present. API access and quota have not been tested.")
        if not args.live:
            print("Preview only. No API calls. Add --live to execute.")
            return 0
        metadata.update(model=os.environ["GEMINI_MODEL"], delay_seconds=args.delay)
        os.environ.setdefault("EVAL_LOG_LEVEL", "WARNING")
        def evaluate(**inputs):
            return extract_scores(pipeline.run_evaluation(**inputs))

    now = datetime.now(timezone.utc)
    folder = HERE / "results" / f"{mode_name}-{now:%Y%m%dT%H%M%S%fZ}"
    folder.mkdir(parents=True)
    print(f"Results: {folder}")
    config = read_json(AGENT / "evaluator_config.json")
    categories = [c["name"] for c in config["categories"]]
    metadata.update(started_utc=now.isoformat(), cases=list(cases), rubric=config,
                    inputs_sha256=hashlib.sha256(json.dumps(cases).encode()).hexdigest(),
                    evaluator_sha256=hashlib.sha256((AGENT / "main.py").read_bytes()).hexdigest())
    (folder / "settings.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    records = run(cases, args.runs, evaluate, folder, 0 if args.demo else args.delay)
    rows, total = summarize(records, cases, args.runs, categories)
    with (folder / "metrics.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    (folder / "summary.json").write_text(json.dumps(total, indent=2), encoding="utf-8")
    for row in rows:
        if row["metric"] == "overall":
            print(f"{row['case']}: scored {row['scored']}/{args.runs}, "
                  f"mean={row['mean']}, sample SD={row['sample_sd']}, range={row['range']}")
    print(f"Successful reports: {total['successful']}/{total['planned']} planned. "
          f"Complete cases with range <= 1: {total['within_one_point']}/{total['complete_overall_cases']}.")
    return int(total["successful"] != total["planned"] or not total["complete_overall_cases"])


if __name__ == "__main__":
    raise SystemExit(main())
