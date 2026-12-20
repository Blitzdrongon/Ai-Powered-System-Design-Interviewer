import json
import subprocess
import sys
from pathlib import Path

from evidence_check import find_unsupported_evidence

BASE_DIR = Path(__file__).parent

CONFIG_FILE = "evaluator_config.json"
INPUT_FILE = "interview_input_system_design.json"
REPORT_FILE = "evaluation_report_system_design.json"


def load(name):
    """Read a JSON file from the project folder."""
    path = BASE_DIR / name
    if not path.exists():
        print(f"Could not find {name}. Check that it is in the evaluator agent folder.")
        sys.exit(1)
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def pause(title):
    """Wait for Enter, so you can explain each section before it appears."""
    input(f"\n>>> Press Enter to show: {title} ")
    print()


def main():
    config = load(CONFIG_FILE)
    interview = load(INPUT_FILE)
    report = load(REPORT_FILE)

    print("=" * 60)
    print("EVALUATOR AGENT DEMO")
    print("Multimodal System Design Interviewer and Evaluator")
    print("=" * 60)

    # 1. The rubric
    pause("1. The grading rubric")
    for category in config["categories"]:
        print(f"  {category['name']}: {category['weight']}%")

    # 2. The input
    pause("2. The interview (input)")
    print("Question:", interview["question_and_context"]["question"])
    print("Role:", interview["question_and_context"]["role"])
    print("\nTranscript:")
    for turn in interview["interview_transcript"]:
        print(f"  {turn['speaker']}: {turn['text']}")
    print("\nDiagram analysis (from the Vision Agent):")
    print(" ", interview["vision_agent_analysis"]["summary"])
    for note in interview["vision_agent_analysis"]["observations"]:
        print("  -", note)

    # 3. The result
    pause("3. The report produced by the agent")
    print("Scores:")
    for item in report["category_scores"]:
        print(f"  {item['category']}: {item['score']}")
    print("Overall score:", report["overall_score"])
    print("\nStrengths:")
    for text in report["strengths"]:
        print("  +", text)
    print("\nWeaknesses:")
    for text in report["weaknesses"]:
        print("  -", text)
    print("\nLimitations noted by the agent:")
    for text in report["limitations"]:
        print("  *", text)

    # 4. One category in detail
    pause("4. Evidence behind one score")
    first = report["category_scores"][0]
    print(f"Category: {first['category']}  |  Score: {first['score']}")
    print("Evidence quotes:")
    for quote in first["evidence"]:
        print(f'  "{quote}"')
    print("Explanation:", first["explanation"])

    # 5. The evidence check
    pause("5. Checking that every evidence quote is real")
    problems = find_unsupported_evidence(report, interview)
    if problems:
        print("Evidence NOT found in the input:")
        for category, quote in problems:
            print(f"  [{category}] {quote}")
    else:
        print("All evidence quotes were found in the input.")

    # 6. The automated tests
    pause("6. The automated tests")
    subprocess.run([sys.executable, "-m", "unittest"], cwd=BASE_DIR)

    print("\nDemo finished.")


if __name__ == "__main__":
    main()