from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

from .agent import ProbeGenerator
from .schemas import DiagramContext
from .session import ProbeSession
from .publisher import ConsoleQuestionPublisher


async def main() -> int:
    parser = argparse.ArgumentParser(description="Probe Agent CLI")
    parser.add_argument("transcript", type=Path, help="Path to transcript.txt")
    parser.add_argument("diagram", type=Path, nargs="?", help="Path to diagram.json (optional)")
    parser.add_argument("--debug", action="store_true", help="Print target, rationale, evidence under each question")
    args = parser.parse_args()

    if not args.transcript.exists():
        print(f"Transcript file not found: {args.transcript}", file=sys.stderr)
        return 1

    transcript = args.transcript.read_text(encoding="utf-8")

    diagram: DiagramContext | None = None
    if args.diagram:
        if not args.diagram.exists():
            print(f"Diagram file not found: {args.diagram}", file=sys.stderr)
            return 1
        diagram_data = json.loads(args.diagram.read_text(encoding="utf-8"))
        diagram = DiagramContext.model_validate(diagram_data)

    generator = ProbeGenerator()
    publisher = ConsoleQuestionPublisher()
    session = ProbeSession(generator, publisher)

    print("Generating questions...")
    await session.start(transcript, diagram)
    print(f"Generated {session.remaining} questions.\n")

    while session.remaining > 0:
        question = await session.ask_next()
        if question is None:
            break
        if args.debug:
            print(f"  target: {question.target}")
            print(f"  rationale: {question.rationale}")
            print(f"  evidence: {question.evidence}")
        print()  # blank line between questions
        # Wait for Enter before next question
        await asyncio.to_thread(input, "Press Enter for next question...")

    print("All questions asked.")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))