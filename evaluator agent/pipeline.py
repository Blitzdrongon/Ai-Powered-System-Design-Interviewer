from dotenv import load_dotenv

from pathlib import Path

if __package__:
    from .diagnostics import configure_logging, stage, logger
    from .main import EvaluatorError, check_environment, evaluate, load_json_file, validate_interview_input
    from .scoring import CONFIG_PATH
    from .evidence_check import find_unsupported_evidence
else:
    from diagnostics import configure_logging, stage, logger
    from main import EvaluatorError, check_environment, evaluate, load_json_file, validate_interview_input
    from scoring import CONFIG_PATH
    from evidence_check import find_unsupported_evidence


def transcript_to_text(transcript):
    """Accept the transcript as plain text or as a list of speaker turns."""
    if isinstance(transcript, str):
        return transcript
    if isinstance(transcript, list):
        lines = []
        for turn in transcript:
            if isinstance(turn, dict):
                speaker = turn.get("speaker", "Unknown")
                text = turn.get("text", "")
                lines.append(f"{speaker}: {text}")
            else:
                lines.append(str(turn))
        return "\n".join(lines)
    raise EvaluatorError("The transcript must be text or a list of turns.")


def run_evaluation(transcript, vision_analysis, question_and_context):
    """
    Evaluate one interview and return the validated report as a dictionary.

    transcript: text, or a list like [{"speaker": "Candidate", "text": "..."}]
    vision_analysis: the Vision Agent's output (text or a dictionary),
        or None if no diagram analysis is available
    question_and_context: a dictionary with the question and its context
    """
    base = Path(__file__).resolve().parent
    load_dotenv(base.parent / ".env")
    load_dotenv(base / ".env")
    configure_logging()
    with stage("configuration"):
        check_environment()
        config = load_json_file(CONFIG_PATH)

    interview_data = {
        "interview_transcript": transcript_to_text(transcript),
        "vision_agent_analysis": vision_analysis,
        "question_and_context": question_and_context,
    }
    with stage("input_validation", transcript_chars=len(interview_data["interview_transcript"]), diagram_present=vision_analysis is not None):
        validate_interview_input(interview_data)

    report = evaluate(interview_data, config)
    result = report.model_dump()
    with stage("evidence_check"):
        result["unsupported_evidence"] = [
            {"category": category, "evidence": quote}
            for category, quote in find_unsupported_evidence(result, interview_data)
        ]
        logger.info("stage=evidence_check unsupported_count=%d", len(result["unsupported_evidence"]))
    result["categories_meta"] = {
        category["name"]: {"weight": category["weight"], "label": category["name"].replace("_", " ").capitalize()}
        for category in config["categories"]
    }
    return result
