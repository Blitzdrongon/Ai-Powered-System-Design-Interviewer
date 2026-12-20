import json
from pathlib import Path

from evidence_check import find_unsupported_evidence
from main import EvaluatorError
from pipeline import run_evaluation

BASE_DIR = Path(__file__).parent


def main():
    with open(BASE_DIR / "interview_input_system_design.json", encoding="utf-8") as f:
        data = json.load(f)

    print("Evaluating the system design sample... this can take a minute or two.")
    try:
        # The same call your teammates' code would make
        report = run_evaluation(
            data["interview_transcript"],
            data["vision_agent_analysis"],
            data["question_and_context"],
        )
    except EvaluatorError as error:
        print(f"\nERROR: {error}")
        return

    output_path = BASE_DIR / "evaluation_report_system_design.json"
    output_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    print("\nScores:")
    for item in report["category_scores"]:
        print(f"  {item['category']}: {item['score']}")
    print(f"Overall score: {report['overall_score']}")

    problems = find_unsupported_evidence(report, data)
    if problems:
        print("\nEvidence NOT found in the input:")
        for category, quote in problems:
            print(f"  [{category}] {quote}")
    else:
        print("\nAll evidence quotes were found in the input.")

    print(f"\nFull report saved to: {output_path}")


if __name__ == "__main__":
    main()