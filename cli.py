"""
CLI entrypoint for the Vision Agent.

Usage:
    python cli.py path/to/diagram.png
    python cli.py path/to/diagram.png --out result.json
    python cli.py path/to/diagram.png --pretty
"""

import argparse
import json
import sys
from pathlib import Path

from vision_agent.agent import analyze
from vision_agent.errors import InvalidImageError, MaxRetriesExceededError, VisionAgentAPIError


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Vision Agent — analyze a system design diagram"
    )
    parser.add_argument("image", help="Path to the image file")
    parser.add_argument(
        "--out",
        metavar="FILE",
        help="Write JSON output to this file (default: stdout)",
    )
    parser.add_argument(
        "--pretty",
        action="store_true",
        default=True,
        help="Pretty-print JSON output (default: true)",
    )
    parser.add_argument(
        "--compact",
        action="store_true",
        help="Compact JSON output (overrides --pretty)",
    )
    args = parser.parse_args()

    indent = None if args.compact else 2

    try:
        result = analyze(Path(args.image))
        output = result.model_dump_json(indent=indent)

        if args.out:
            Path(args.out).write_text(output, encoding="utf-8")
            print(f"Saved to {args.out}", file=sys.stderr)
        else:
            print(output)

        return 0

    except InvalidImageError as exc:
        print(f"[InvalidImage] {exc}", file=sys.stderr)
        return 2
    except VisionAgentAPIError as exc:
        print(f"[APIError] {exc}", file=sys.stderr)
        return 3
    except MaxRetriesExceededError as exc:
        print(f"[MaxRetries] {exc}", file=sys.stderr)
        if exc.last_error:
            print(f"  Last error: {exc.last_error}", file=sys.stderr)
        return 4
    except KeyboardInterrupt:
        print("\nInterrupted.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
