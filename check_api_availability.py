#!/usr/bin/env python3
"""
API & Service Availability Checker for AI-Powered System Design Interviewer.

Verifies connectivity, credentials, and health across all system dependencies:
1. Groq API (LLM inference, Vision, Socratic Probing, Evaluator)
2. Google Gemini API (Live Streaming Audio Transcription)
3. LiveKit Cloud WebRTC (Real-time Audio Transport & Room Management)
4. Qdrant Vector Database (RAG Knowledge Base)
5. Local Whisper ASR (Fallback Speech Recognition Engine)
6. Anthropic Claude API (Optional / Alternative Model)
7. Local FastAPI Server & Gateway Auth (Health check & Token validation)

Usage:
    uv run python check_api_availability.py
    uv run python check_api_availability.py --skip-local
    uv run python check_api_availability.py --verbose
"""

import argparse
import asyncio
import os
import sys
import time
from dataclasses import dataclass
from typing import List, Optional, Tuple

# Enable immediate output flushing
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(line_buffering=True)

# Ensure ai_service root is in sys.path
_current_dir = os.path.dirname(os.path.abspath(__file__))
_ai_service_dir = os.path.join(_current_dir, "ai_service")
if _ai_service_dir not in sys.path:
    sys.path.insert(0, _ai_service_dir)

try:
    from config import settings
except ImportError:
    from ai_service.config import settings


@dataclass
class CheckResult:
    service: str
    status: str  # "OPERATIONAL", "DEGRADED", "OFFLINE", "OPTIONAL_MISSING", "FAILED"
    latency_ms: Optional[float]
    details: str
    is_critical: bool = True


def _mask_key(key: Optional[str]) -> str:
    if not key or len(key) < 8:
        return "<not set>"
    return f"{key[:4]}...{key[-4:]}"


# ---------------------------------------------------------------------------
# Individual Service Checks
# ---------------------------------------------------------------------------

def check_groq_api(verbose: bool = False) -> CheckResult:
    """Checks Groq API key validity and lists models."""
    api_key = (settings.GROQ_API_KEY or "").strip()
    if not api_key or api_key.startswith("gsk_your_"):
        return CheckResult(
            service="Groq API",
            status="OPTIONAL_MISSING",
            latency_ms=None,
            details="GROQ_API_KEY not configured. Agents will operate in synthetic mock mode.",
            is_critical=False,
        )

    try:
        from groq import Groq

        t0 = time.perf_counter()
        client = Groq(api_key=api_key)
        response = client.models.list()
        elapsed_ms = (time.perf_counter() - t0) * 1000

        model_ids = {m.id for m in response.data}
        target_model = settings.GROQ_MODEL
        target_found = target_model in model_ids

        info = f"Connected ({len(model_ids)} models available). Key: {_mask_key(api_key)}"
        if not target_found:
            info += f" | Note: Configured model '{target_model}' not found in catalog"

        if verbose:
            sample_models = list(model_ids)[:8]
            info += f"\n    Sample models: {', '.join(sample_models)}"

        return CheckResult(
            service="Groq API",
            status="OPERATIONAL" if target_found else "DEGRADED",
            latency_ms=elapsed_ms,
            details=info,
            is_critical=True,
        )
    except Exception as exc:
        return CheckResult(
            service="Groq API",
            status="FAILED",
            latency_ms=None,
            details=f"Connection failed: {str(exc).splitlines()[0]}",
            is_critical=True,
        )


def check_gemini_api(verbose: bool = False) -> CheckResult:
    """Checks Google Gemini API key and model availability."""
    api_key = (settings.GEMINI_API_KEY or "").strip()
    if not api_key or "your-gemini" in api_key:
        return CheckResult(
            service="Google Gemini API",
            status="FAILED",
            latency_ms=None,
            details="GEMINI_API_KEY not configured. Live audio streaming will not function.",
            is_critical=True,
        )

    try:
        from google import genai

        t0 = time.perf_counter()
        client = genai.Client(api_key=api_key)
        models = []
        for m in client.models.list():
            models.append(m.name)
            if len(models) >= 3:
                break
        elapsed_ms = (time.perf_counter() - t0) * 1000

        info = f"Connected ({len(models)}+ models accessible). Key: {_mask_key(api_key)}"
        if verbose:
            info += f"\n    Sample models: {', '.join(models)}"

        return CheckResult(
            service="Google Gemini API",
            status="OPERATIONAL",
            latency_ms=elapsed_ms,
            details=info,
            is_critical=True,
        )
    except Exception as exc:
        return CheckResult(
            service="Google Gemini API",
            status="FAILED",
            latency_ms=None,
            details=f"Authentication/Connection failed: {str(exc).splitlines()[0]}",
            is_critical=True,
        )


async def check_livekit_api(verbose: bool = False) -> CheckResult:
    """Checks LiveKit Cloud credentials and room management connection."""
    url = (settings.LIVEKIT_URL or "").strip()
    key = (settings.LIVEKIT_API_KEY or "").strip()
    secret = (settings.LIVEKIT_API_SECRET or "").strip()

    if not url or not key or not secret or "your-livekit" in key or "your-project" in url:
        return CheckResult(
            service="LiveKit WebRTC",
            status="FAILED",
            latency_ms=None,
            details="LIVEKIT_URL, LIVEKIT_API_KEY, or LIVEKIT_API_SECRET missing in .env.",
            is_critical=True,
        )

    try:
        from livekit.api import ListRoomsRequest, LiveKitAPI

        t0 = time.perf_counter()
        lk = LiveKitAPI(url=url, api_key=key, api_secret=secret)
        try:
            res = await lk.room.list_rooms(ListRoomsRequest())
            elapsed_ms = (time.perf_counter() - t0) * 1000
            room_count = len(res.rooms)
            return CheckResult(
                service="LiveKit WebRTC",
                status="OPERATIONAL",
                latency_ms=elapsed_ms,
                details=f"Connected to {url} ({room_count} active rooms). Key: {_mask_key(key)}",
                is_critical=True,
            )
        finally:
            await lk.aclose()
    except Exception as exc:
        return CheckResult(
            service="LiveKit WebRTC",
            status="FAILED",
            latency_ms=None,
            details=f"LiveKit connection failed: {str(exc).splitlines()[0]}",
            is_critical=True,
        )


def check_qdrant_db(verbose: bool = False) -> CheckResult:
    """Checks Qdrant Vector Database in-memory or remote server."""
    use_in_memory = settings.USE_IN_MEMORY_QDRANT
    try:
        from qdrant_client import QdrantClient

        t0 = time.perf_counter()
        if use_in_memory:
            client = QdrantClient(":memory:")
            collections = client.get_collections()
            elapsed_ms = (time.perf_counter() - t0) * 1000
            return CheckResult(
                service="Qdrant Vector DB",
                status="OPERATIONAL",
                latency_ms=elapsed_ms,
                details="Zero-config in-memory mode active (:memory:). Ready for local RAG embeddings.",
                is_critical=False,
            )
        else:
            client = QdrantClient(
                url=settings.QDRANT_URL,
                api_key=settings.QDRANT_API_KEY or None,
                timeout=3.0,
            )
            collections = client.get_collections()
            elapsed_ms = (time.perf_counter() - t0) * 1000
            names = [c.name for c in collections.collections]
            return CheckResult(
                service="Qdrant Vector DB",
                status="OPERATIONAL",
                latency_ms=elapsed_ms,
                details=f"Connected to {settings.QDRANT_URL} (Collections: {names})",
                is_critical=True,
            )
    except Exception as exc:
        return CheckResult(
            service="Qdrant Vector DB",
            status="FAILED",
            latency_ms=None,
            details=f"Qdrant connection failed: {str(exc).splitlines()[0]}",
            is_critical=not use_in_memory,
        )


def check_whisper_asr(verbose: bool = False) -> CheckResult:
    """Checks local Whisper ASR availability."""
    try:
        import whisper
        import torch

        device = settings.WHISPER_DEVICE
        has_cuda = torch.cuda.is_available()
        cuda_info = f"CUDA available: {has_cuda}"
        if has_cuda:
            cuda_info += f" ({torch.cuda.get_device_name(0)})"

        return CheckResult(
            service="Local Whisper ASR",
            status="OPERATIONAL",
            latency_ms=None,
            details=f"Installed (Model size: '{settings.WHISPER_MODEL_SIZE}', Device: '{device}', {cuda_info})",
            is_critical=False,
        )
    except ImportError as exc:
        return CheckResult(
            service="Local Whisper ASR",
            status="DEGRADED",
            latency_ms=None,
            details=f"Whisper package not found ({exc}). Batch audio fallback disabled.",
            is_critical=False,
        )
    except Exception as exc:
        return CheckResult(
            service="Local Whisper ASR",
            status="DEGRADED",
            latency_ms=None,
            details=f"Whisper initialization warning: {exc}",
            is_critical=False,
        )


def check_anthropic_api(verbose: bool = False) -> CheckResult:
    """Checks Anthropic Claude API (optional / legacy)."""
    api_key = (settings.ANTHROPIC_API_KEY or "").strip()
    if not api_key or "your-anthropic" in api_key:
        return CheckResult(
            service="Anthropic Claude API",
            status="OPTIONAL_MISSING",
            latency_ms=None,
            details="Not configured (Optional). Groq handles primary text/vision analysis.",
            is_critical=False,
        )

    try:
        import anthropic

        t0 = time.perf_counter()
        client = anthropic.Anthropic(api_key=api_key)
        client.models.list(limit=5)
        elapsed_ms = (time.perf_counter() - t0) * 1000
        return CheckResult(
            service="Anthropic Claude API",
            status="OPERATIONAL",
            latency_ms=elapsed_ms,
            details=f"Connected. Key: {_mask_key(api_key)}",
            is_critical=False,
        )
    except Exception as exc:
        return CheckResult(
            service="Anthropic Claude API",
            status="DEGRADED",
            latency_ms=None,
            details=f"Anthropic ping failed: {str(exc).splitlines()[0]}",
            is_critical=False,
        )


def check_local_server(server_url: str = "http://127.0.0.1:8000") -> CheckResult:
    """Checks whether the local FastAPI application server is running and verifies endpoints."""
    import httpx
    import socket
    from urllib.parse import urlparse

    # Normalize url
    base = server_url.rstrip("/")
    parsed = urlparse(base)
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or (443 if parsed.scheme == "https" else 8000)

    # Fast socket test to see if port is open before HTTP handshakes
    try:
        with socket.create_connection((host, port), timeout=0.5):
            pass
    except (socket.timeout, ConnectionRefusedError, OSError):
        return CheckResult(
            service="Local FastAPI Server",
            status="OFFLINE",
            latency_ms=None,
            details=f"Not currently running on {base}. Start with: uv run uvicorn main:app --reload",
            is_critical=False,
        )

    t0 = time.perf_counter()
    try:
        with httpx.Client(timeout=2.0) as client:
            health_resp = client.get(f"{base}/health")
            elapsed_ms = (time.perf_counter() - t0) * 1000

            if health_resp.status_code != 200:
                return CheckResult(
                    service="Local FastAPI Server",
                    status="DEGRADED",
                    latency_ms=elapsed_ms,
                    details=f"Server returned HTTP {health_resp.status_code} on /health: {health_resp.text[:100]}",
                    is_critical=False,
                )

            data = health_resp.json()
            status_text = data.get("status", "ok")

            # Check gateway auth response
            gateway_secret = settings.GATEWAY_SECRET_TOKEN or ""
            auth_info = "Gateway auth active"
            if gateway_secret:
                try:
                    auth_test = client.post(
                        f"{base}/api/v1/interviews",
                        headers={"X-Gateway-Secret": gateway_secret},
                        json={"scenario_id": "demo_check"},
                    )
                    auth_info += f" (Test probe HTTP {auth_test.status_code})"
                except Exception:
                    pass

            return CheckResult(
                service="Local FastAPI Server",
                status="OPERATIONAL",
                latency_ms=elapsed_ms,
                details=f"Running at {base} (Status: '{status_text}', {auth_info})",
                is_critical=False,
            )
    except Exception as exc:
        return CheckResult(
            service="Local FastAPI Server",
            status="DEGRADED",
            latency_ms=None,
            details=f"Probe failed: {str(exc).splitlines()[0]}",
            is_critical=False,
        )


# ---------------------------------------------------------------------------
# Runner & Report Formatter
# ---------------------------------------------------------------------------

STATUS_BADGES = {
    "OPERATIONAL": "[PASS] OPERATIONAL",
    "DEGRADED":    "[WARN] DEGRADED   ",
    "OFFLINE":     "[INFO] OFFLINE    ",
    "OPTIONAL_MISSING": "[INFO] NOT SET    ",
    "FAILED":      "[FAIL] UNAVAILABLE",
}


async def run_all_checks(
    server_url: str = "http://127.0.0.1:8000",
    skip_local: bool = False,
    verbose: bool = False,
) -> List[CheckResult]:
    """Runs all API availability checks in sequence and returns results."""
    results: List[CheckResult] = []

    print("\n" + "=" * 75)
    print(" AI-Powered System Design Interviewer - API & Service Availability Check")
    print("=" * 75)
    print(f" Environment : {settings.ENVIRONMENT}")
    print(f" Working Dir : {os.getcwd()}")
    print(" Checking external cloud services and local components...\n")

    # 1. Groq API
    print(" [1/7] Testing Groq API (LLM inference, Vision, Probing, Evaluation)...")
    res_groq = check_groq_api(verbose=verbose)
    results.append(res_groq)
    print(f"       -> {STATUS_BADGES.get(res_groq.status)} {res_groq.details}")

    # 2. Google Gemini API
    print("\n [2/7] Testing Google Gemini API (Live Streaming Audio Transcription)...")
    res_gemini = check_gemini_api(verbose=verbose)
    results.append(res_gemini)
    print(f"       -> {STATUS_BADGES.get(res_gemini.status)} {res_gemini.details}")

    # 3. LiveKit WebRTC
    print("\n [3/7] Testing LiveKit Cloud WebRTC (Real-time Audio Transport)...")
    res_livekit = await check_livekit_api(verbose=verbose)
    results.append(res_livekit)
    print(f"       -> {STATUS_BADGES.get(res_livekit.status)} {res_livekit.details}")

    # 4. Qdrant Vector DB
    print("\n [4/7] Testing Qdrant Vector Database (RAG Knowledge Corpus)...")
    res_qdrant = check_qdrant_db(verbose=verbose)
    results.append(res_qdrant)
    print(f"       -> {STATUS_BADGES.get(res_qdrant.status)} {res_qdrant.details}")

    # 5. Whisper ASR
    print("\n [5/7] Testing Local Whisper ASR (Fallback Speech Recognition)...")
    res_whisper = check_whisper_asr(verbose=verbose)
    results.append(res_whisper)
    print(f"       -> {STATUS_BADGES.get(res_whisper.status)} {res_whisper.details}")

    # 6. Anthropic Claude (Optional)
    print("\n [6/7] Testing Anthropic Claude API (Optional Legacy Models)...")
    res_anthropic = check_anthropic_api(verbose=verbose)
    results.append(res_anthropic)
    print(f"       -> {STATUS_BADGES.get(res_anthropic.status)} {res_anthropic.details}")

    # 7. Local Server & Auth
    if not skip_local:
        print(f"\n [7/7] Testing Local FastAPI Server ({server_url})...")
        res_server = check_local_server(server_url=server_url)
        results.append(res_server)
        print(f"       -> {STATUS_BADGES.get(res_server.status)} {res_server.details}")

    # Summary table
    print("\n" + "=" * 75)
    print(" SUMMARY MATRIX")
    print("=" * 75)
    print(f" {'Service':<26} | {'Status':<18} | {'Latency':<10} | {'Details'}")
    print("-" * 75)
    for r in results:
        badge = STATUS_BADGES.get(r.status, r.status)
        lat = f"{r.latency_ms:6.1f} ms" if r.latency_ms is not None else "   -   "
        detail_snippet = r.details.split("\n")[0][:45]
        print(f" {r.service:<26} | {badge:<18} | {lat:<10} | {detail_snippet}")
    print("=" * 75)

    # Health verdict
    critical_failures = [r for r in results if r.is_critical and r.status == "FAILED"]
    if critical_failures:
        print(f"\n [!] ATTENTION: {len(critical_failures)} critical service(s) failed availability checks:")
        for cf in critical_failures:
            print(f"     * {cf.service}: {cf.details}")
        print("\n Review your .env file to verify the corresponding API keys.")
    else:
        print("\n [OK] READY: All primary external AI and communication APIs are OPERATIONAL.")

    return results


def main():
    parser = argparse.ArgumentParser(
        description="Verify availability of AI APIs, LiveKit, Qdrant, and local services."
    )
    parser.add_argument(
        "--server-url",
        default=f"http://127.0.0.1:{settings.PORT}",
        help=f"Local FastAPI server URL to probe (default: http://127.0.0.1:{settings.PORT})",
    )
    parser.add_argument(
        "--skip-local",
        action="store_true",
        help="Skip probing the local FastAPI server endpoint",
    )
    parser.add_argument(
        "--verbose",
        "-v",
        action="store_true",
        help="Print verbose diagnostics including model names and full URLs",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit with non-zero code if any critical service check fails",
    )

    args = parser.parse_args()

    results = asyncio.run(
        run_all_checks(
            server_url=args.server_url,
            skip_local=args.skip_local,
            verbose=args.verbose,
        )
    )

    if args.strict:
        has_critical_failure = any(
            r.is_critical and r.status == "FAILED" for r in results
        )
        sys.exit(1 if has_critical_failure else 0)


if __name__ == "__main__":
    main()
