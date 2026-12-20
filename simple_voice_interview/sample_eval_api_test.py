"""Call the running evaluator API for an existing interview session.

From the repository root:
    python -m simple_voice_interview.sample_eval_api_test SESSION_ID
"""

import argparse
import json
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen


def request_json(url: str, payload: dict | None = None) -> dict:
    body = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = Request(
        url,
        data=body,
        headers={"Content-Type": "application/json"} if body else {},
        method="POST" if body else "GET",
    )
    try:
        with urlopen(request, timeout=10) as response:
            return json.load(response)
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {exc.code} from {url}: {detail}") from exc
    except URLError as exc:
        raise RuntimeError(f"Cannot reach {url}: {exc.reason}") from exc


def main() -> int:
    parser = argparse.ArgumentParser(description="Start and poll a saved interview evaluation")
    parser.add_argument("session_id", help="Session ID from transcription.db (not just the room name)")
    parser.add_argument("--api-url", default="http://127.0.0.1:8082")
    parser.add_argument("--timeout", type=float, default=120, help="Maximum seconds to poll")
    parser.add_argument("--interval", type=float, default=2, help="Seconds between polls")
    args = parser.parse_args()
    if args.timeout <= 0 or args.interval <= 0:
        parser.error("--timeout and --interval must be positive")

    base_url = args.api_url.rstrip("/")
    try:
        print("Health:", request_json(f"{base_url}/health"))
        started = request_json(f"{base_url}/evaluate", {"session_id": args.session_id})
        room_name = started["room_name"]
        print(f"Evaluation for room {room_name}: {started['status']}")

        deadline = time.monotonic() + args.timeout
        while True:
            result = request_json(f"{base_url}/evaluation/{quote(room_name, safe='')}")
            status = result["status"]
            print(f"Status: {status}")
            if status in {"done", "failed", "insufficient_data"}:
                print(json.dumps(result, indent=2, ensure_ascii=False))
                return 0 if status == "done" else 1
            if time.monotonic() >= deadline:
                print(f"Timed out after {args.timeout:g}s; evaluation may still be running.", file=sys.stderr)
                return 1
            time.sleep(min(args.interval, max(0, deadline - time.monotonic())))
    except (RuntimeError, KeyError, ValueError) as exc:
        print(f"Evaluation API test failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
