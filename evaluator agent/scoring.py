import json
from pathlib import Path

CONFIG_PATH = Path(__file__).parent / "evaluator_config.json"


def load_config(path=CONFIG_PATH):
    """Read the rubric (categories and weights) from evaluator_config.json."""
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def calculate_overall_score(category_scores, config):
    """
    category_scores: a dictionary like {"technical_accuracy": 8, "communication": None, ...}
    config: the rubric loaded from evaluator_config.json

    Returns the weighted overall score (0 to 10, rounded to 2 decimals),
    or None if no category could be assessed.
    Categories with a score of None are left out, and the remaining
    weights are rescaled so they still add up to 100%.
    """
    weights = {c["name"]: c["weight"] for c in config["categories"]}

    for name in category_scores:
        if name not in weights:
            raise ValueError(f"Unknown category: {name}")

    weighted_sum = 0.0
    total_weight = 0.0
    for name, weight in weights.items():
        score = category_scores.get(name)
        if score is None:
            continue  # cannot be assessed, so it is skipped, not counted as zero
        weighted_sum += score * weight
        total_weight += weight

    if total_weight == 0:
        return None

    return round(weighted_sum / total_weight, 2)