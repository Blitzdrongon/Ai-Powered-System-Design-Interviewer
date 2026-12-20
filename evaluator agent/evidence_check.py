import json
from pathlib import Path

BASE_DIR = Path(__file__).parent


def _all_strings(value):
    """Walk through the input and yield every piece of text in it."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from _all_strings(v)
    elif isinstance(value, list):
        for v in value:
            yield from _all_strings(v)


def _normalize(text):
    """Lowercase and collapse extra spaces so tiny formatting differences don't matter."""
    return " ".join(str(text).lower().split())


def find_unsupported_evidence(report, interview_data):
    """
    report: the evaluation report as a dictionary
    interview_data: the interview input as a dictionary

    Returns a list of (category, quote) pairs whose quote does NOT appear
    anywhere in the interview input.
    """
    source_text = _normalize(" ".join(_all_strings(interview_data)))
    problems = []
    for item in report["category_scores"]:
        for quote in item["evidence"]:
            cleaned = _normalize(quote).strip(" .,;:\"'")
            if cleaned not in source_text:
                problems.append((item["category"], quote))
    return problems


if __name__ == "__main__":
    with open(BASE_DIR / "interview_input.json", encoding="utf-8") as f:
        interview_data = json.load(f)
    with open(BASE_DIR / "evaluation_report.json", encoding="utf-8") as f:
        report = json.load(f)

    for item in report["category_scores"]:
        print(f"{item['category']}: {len(item['evidence'])} evidence items")

    problems = find_unsupported_evidence(report, interview_data)
    if problems:
        print("\nEvidence NOT found in the input:")
        for category, quote in problems:
            print(f"  [{category}] {quote}")
    else:
        print("\nAll evidence quotes were found in the input.")