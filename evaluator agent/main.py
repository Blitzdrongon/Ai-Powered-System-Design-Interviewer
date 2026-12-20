import json
import os
import sys
import time
from pathlib import Path

from dotenv import load_dotenv
from langchain_google_genai import ChatGoogleGenerativeAI
from pydantic import ValidationError

if __package__:
    from .diagnostics import configure_logging, error_details, stage
    from .report_schema import EvaluationReport
    from .scoring import CONFIG_PATH, calculate_overall_score
else:
    from diagnostics import configure_logging, error_details, stage
    from report_schema import EvaluationReport
    from scoring import CONFIG_PATH, calculate_overall_score

BASE_DIR = Path(__file__).parent
if not __package__:
    sys.path.insert(0, str(BASE_DIR.parent))
from gemini_keys import configured_keys, next_key, is_quota_error, mark_quota_exhausted
REQUIRED_INPUT_KEYS = [
    "interview_transcript",
    "vision_agent_analysis",
    "question_and_context",
]


class EvaluatorError(Exception):
    """A problem we can explain to the user in plain language."""


def hide_secrets(text):
    """Remove the API key from any text before we print it."""
    for key in configured_keys():
        text = text.replace(key, "[HIDDEN]")
    return text


def check_environment():
    """Make sure the API key and model name exist in .env."""
    if not configured_keys():
        raise EvaluatorError("GOOGLE_API_KEY is missing. Add it to your .env file.")
    if not os.getenv("GEMINI_MODEL"):
        raise EvaluatorError("GEMINI_MODEL is missing. Add it to your .env file.")


def load_json_file(path):
    """Read a JSON file, with clear messages if it is missing or broken."""
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        raise EvaluatorError(f"Could not find the file: {path}")
    except json.JSONDecodeError as error:
        raise EvaluatorError(
            f"{Path(path).name} is not valid JSON "
            f"(line {error.lineno}, column {error.colno}): {error.msg}"
        )


def validate_interview_input(data):
    """Check that the interview input has everything the agent needs."""
    if not isinstance(data, dict):
        raise EvaluatorError("The interview input must be a JSON object.")
    missing = [key for key in REQUIRED_INPUT_KEYS if key not in data]
    if missing:
        raise EvaluatorError(f"The interview input is missing: {', '.join(missing)}")
    transcript = data["interview_transcript"]
    if not isinstance(transcript, str) or not transcript.strip():
        raise EvaluatorError("The interview transcript is empty, so nothing can be evaluated.")


def build_system_prompt(config):
    """Write the instructions the agent follows, using the rubric from the config."""
    rubric_lines = "\n".join(
        f"- {c['name']} (weight {c['weight']}%): {c['description']}"
        for c in config["categories"]
    )
    return f"""You are an expert system design interviewer evaluating a candidate.
You will receive a JSON object with three parts: the interview transcript,
an analysis of the candidate's diagram written by a separate Vision Agent,
and the interview question with its context.

Rubric categories:
{rubric_lines}

Rules you must follow:
1. Score each of the 5 categories from 0 to 10, or use null if it cannot be assessed from the input. If the input is too thin to judge a category, use null instead of a generous score.
2. Evidence must be short exact quotes copied from the input. Never invent evidence, and never change the wording of a quote.
3. Missing information is NOT proof of poor performance. When information is missing, use null and explain why in that category's limitations.
4. For technical_accuracy, problem_solving, communication and question_relevance, use the candidate's own words as evidence. Never use the interviewer's words as evidence of how the candidate performed.
5. For diagram_reasoning, the Vision Agent analysis is the only description of the diagram, so its observations may be used as evidence about the diagram itself. Also use any candidate statements that refer to the diagram. If the input does not show how the candidate explained or walked through the diagram, say so in that category's limitations. If no diagram analysis was provided, use null.
6. Every category needs an explanation. Use limitations only when something important is missing or uncertain, otherwise use null.
7. Give strengths, weaknesses, specific improvement recommendations, and a personalized study plan based on the gaps you found. Put each improvement recommendation in its own separate list item.
8. Leave overall_score as null. It is calculated by separate code.
9. In the report-level limitations list, note anything that limits how reliable the evaluation is (for example a short transcript or a brief diagram analysis).
10. Write everything in English only.
11. Use only the provided input. Do not use any tools to look anything up."""


def evaluate(interview_data, config):
    """Generate one structured response without a tool or repair loop."""
    configure_logging()
    timeout = min(float(os.getenv("EVAL_MODEL_TIMEOUT_S", "120")),
                  float(os.getenv("EVAL_TIMEOUT_S", "180")) * 0.8)
    if timeout <= 0:
        raise EvaluatorError("Evaluation timeouts must be positive.")
    user_message = "Evaluate this interview:\n" + json.dumps(interview_data, indent=2)
    deadline = time.monotonic() + timeout
    attempted = set()
    try:
        for _ in configured_keys():
            key = next_key(exclude=attempted)
            attempted.add(key)
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("Evaluation request budget expired")
            model = ChatGoogleGenerativeAI(model=os.getenv("GEMINI_MODEL"),
                                          google_api_key=key, timeout=remaining, max_retries=1)
            agent = model.with_structured_output(EvaluationReport, method="json_schema")
            try:
                with stage("model_request", model=os.getenv("GEMINI_MODEL"), timeout_s=remaining):
                    result = agent.invoke([
                        {"role": "system", "content": build_system_prompt(config)},
                        {"role": "user", "content": user_message},
                    ], automatic_function_calling={"disable": True})
                break
            except Exception as error:
                if not is_quota_error(error):
                    raise
                mark_quota_exhausted(key)
                if len(attempted) == len(configured_keys()):
                    raise
        else:
            raise EvaluatorError("GOOGLE_API_KEY or GEMINI_API_KEYS is missing.")
    except Exception as error:
        raise EvaluatorError(error_details(error)) from error

    # Check the agent's answer against our blueprint
    try:
        with stage("report_validation"):
            report = EvaluationReport.model_validate(result)
    except ValidationError as error:
        raise EvaluatorError(
            error_details(error)
        ) from error

    # Calculate the overall score with our own code, not the AI
    scores = {item.category: item.score for item in report.category_scores}
    with stage("score_calculation", assessed=sum(value is not None for value in scores.values())):
        report.overall_score = calculate_overall_score(scores, config)
    return report


def main():
    load_dotenv(override=True)

    try:
        check_environment()
        config = load_json_file(CONFIG_PATH)
        interview_data = load_json_file(BASE_DIR / "interview_input.json")
        validate_interview_input(interview_data)

        print("Evaluating... this can take up to a minute or two.")
        report = evaluate(interview_data, config)

        output_path = BASE_DIR / "evaluation_report.json"
        output_path.write_text(report.model_dump_json(indent=2), encoding="utf-8")
    except EvaluatorError as error:
        print(f"\nERROR: {error}")
        sys.exit(1)

    print("\nScores:")
    for item in report.category_scores:
        print(f"  {item.category}: {item.score}")
    print(f"Overall score: {report.overall_score}")
    print(f"\nFull report saved to: {output_path}")


if __name__ == "__main__":
    main()
