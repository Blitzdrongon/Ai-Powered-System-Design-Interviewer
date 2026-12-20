"""
Simple smoke test for the Vision Agent.

Run:
    .venv\\Scripts\\python test_vision_agent.py
    .venv\\Scripts\\python test_vision_agent.py --image path/to/your/image.png
    .venv\\Scripts\\python test_vision_agent.py --save-json

What it tests (no mocks - real Gemini API call):
    1. Loads and validates the image via image_utils
    2. Calls the Gemini API and gets back a DiagramAnalysis
    3. Validates the schema (referential integrity)
    4. Prints a human-readable summary to the terminal
"""

import argparse
import sys
import textwrap
from pathlib import Path

# resolve project root so this script works from any cwd
ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT))

from vision_agent.agent import analyze
from vision_agent.errors import InvalidImageError, MaxRetriesExceededError, VisionAgentAPIError
from vision_agent.schemas import DiagramAnalysis

DEFAULT_IMAGE = ROOT / "vision_agent" / "test.jpeg"

# -- colour helpers ----------------------------------------------------------
GREEN  = "\033[92m"
RED    = "\033[91m"
YELLOW = "\033[93m"
CYAN   = "\033[96m"
BOLD   = "\033[1m"
RESET  = "\033[0m"

def ok(msg):        print(f"  {GREEN}v{RESET}  {msg}")
def fail(msg):      print(f"  {RED}x{RESET}  {msg}")
def info(msg):      print(f"  {CYAN}.{RESET}  {msg}")
def section(title): print(f"\n{BOLD}{CYAN}{'-'*55}{RESET}\n{BOLD}  {title}{RESET}")


def print_result(result: DiagramAnalysis) -> None:
    section("Result")
    status = f"{GREEN}VALID DIAGRAM{RESET}" if result.is_valid_diagram else f"{YELLOW}NOT A DIAGRAM{RESET}"
    info(f"is_valid_diagram : {status}")
    if not result.is_valid_diagram and result.invalid_reason:
        info(f"invalid_reason   : {result.invalid_reason}")
    info(f"is_hand_drawn    : {result.is_hand_drawn}")
    info(f"architecture     : {result.detected_architecture_pattern or '-'}")

    section("Summary")
    for line in textwrap.wrap(result.summary, width=70):
        info(line)

    if result.component_map.components:
        section(f"Components  ({len(result.component_map.components)} found)")
        for c in result.component_map.components:
            info(f"[{c.id}]  {c.name}  ({c.type.value})")
            if c.description:
                for dl in textwrap.wrap(c.description, width=60):
                    print(f"              {dl}")

    if result.component_map.connections:
        section(f"Connections  ({len(result.component_map.connections)} found)")
        for conn in result.component_map.connections:
            arrow = "<->" if conn.bidirectional else "->"
            proto = f"[{conn.protocol}]" if conn.protocol else ""
            info(f"{conn.source_id} {arrow} {conn.target_id}  {proto}")
            if conn.description:
                print(f"              {conn.description}")

    section("Unclear Elements")
    if result.unclear_elements:
        for u in result.unclear_elements:
            info(f"{YELLOW}{u}{RESET}")
    else:
        info("None")


def run_test(image_path: Path, save_json: bool = False) -> bool:
    print(f"\n{BOLD}Vision Agent -- Smoke Test{RESET}")
    print(f"Image : {image_path}")
    print("-" * 55)

    # Step 1: file exists
    if not image_path.exists():
        fail(f"Image not found: {image_path}")
        return False
    ok(f"File found  ({image_path.stat().st_size / 1024:.1f} KB)")

    # Step 2: call the agent
    print(f"\n  Calling Gemini  (this may take a few seconds...)")
    try:
        result = analyze(image_path)
    except InvalidImageError as exc:
        fail(f"InvalidImageError: {exc}")
        return False
    except VisionAgentAPIError as exc:
        fail(f"VisionAgentAPIError: {exc}")
        return False
    except MaxRetriesExceededError as exc:
        fail(f"MaxRetriesExceededError: {exc}")
        if exc.last_error:
            fail(f"  Last error: {exc.last_error}")
        return False

    ok("Gemini API call succeeded")

    # Step 3: assertions
    section("Assertions")
    passed = True

    if result.summary and len(result.summary.strip()) > 10:
        ok("summary is non-empty")
    else:
        fail("summary is empty or too short")
        passed = False

    if result.is_valid_diagram:
        if result.component_map.components:
            ok(f"component_map has {len(result.component_map.components)} component(s)")
        else:
            fail("is_valid_diagram=true but component_map is empty")
            passed = False
    else:
        if result.invalid_reason:
            ok(f"invalid_reason provided: '{result.invalid_reason[:60]}...'")
        else:
            fail("is_valid_diagram=false but invalid_reason is missing")
            passed = False

    ids = {c.id for c in result.component_map.components}
    bad_conns = [
        conn for conn in result.component_map.connections
        if conn.source_id not in ids or conn.target_id not in ids
    ]
    if bad_conns:
        fail(f"{len(bad_conns)} connection(s) have dangling references!")
        passed = False
    else:
        ok("All connection references are consistent")

    # Step 4: print result
    print_result(result)

    # Step 5: optionally save JSON
    if save_json:
        out_path = image_path.with_suffix(".result.json")
        out_path.write_text(result.model_dump_json(indent=2), encoding="utf-8")
        ok(f"JSON saved -> {out_path}")

    section("Verdict")
    if passed:
        print(f"  {BOLD}{GREEN}ALL CHECKS PASSED{RESET}\n")
    else:
        print(f"  {BOLD}{RED}SOME CHECKS FAILED{RESET}\n")

    return passed


def main() -> None:
    parser = argparse.ArgumentParser(description="Vision Agent smoke test")
    parser.add_argument(
        "--image",
        default=str(DEFAULT_IMAGE),
        help=f"Path to the image (default: {DEFAULT_IMAGE})",
    )
    parser.add_argument(
        "--save-json",
        action="store_true",
        help="Save the JSON result next to the image",
    )
    args = parser.parse_args()
    success = run_test(Path(args.image), save_json=args.save_json)
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()
