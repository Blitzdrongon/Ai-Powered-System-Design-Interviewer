"""
Minimal token server for LiveKit access tokens.

Exposes a GET /token endpoint that mints a JWT so you can connect via
the LiveKit Agents Playground or any LiveKit client without building
a custom frontend.

Usage:
    uv run token_server.py
"""

import os
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from livekit.api import AccessToken, RoomAgentDispatch, RoomConfiguration, VideoGrants
import uvicorn

# Use the same project credentials as the interview agent regardless of cwd.
PROJECT_ENV = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(PROJECT_ENV, override=True)

app = FastAPI(title="LiveKit Token Server", version="0.1.0")

# Allow CORS from any origin (fine for a local dev tool)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/capacity-check")
async def capacity_check():
    """Check if there's capacity for a new interview."""
    # For now, always allow - can add real concurrency limits later
    return {"has_capacity": True}


@app.get("/livekit-url")
async def livekit_url():
    """Get the LiveKit server URL."""
    url = os.getenv("LIVEKIT_URL")
    if not url:
        return JSONResponse(
            status_code=500,
            content={"error": "LIVEKIT_URL not configured"},
        )
    return {"url": url}


@app.get("/token")
@app.post("/token")
async def get_token(
    room: str = Query(default="test-room", description="LiveKit room name"),
    identity: str = Query(default="test-user", description="Participant identity"),
):
    """
    Mint a LiveKit access token for the given room and identity.

    Example:
        GET http://localhost:8081/token?room=my-room&identity=alice
    """
    api_key = os.getenv("LIVEKIT_API_KEY")
    api_secret = os.getenv("LIVEKIT_API_SECRET")

    if not api_key or not api_secret:
        return JSONResponse(
            status_code=500,
            content={
                "error": "LIVEKIT_API_KEY and LIVEKIT_API_SECRET must be set in .env"
            },
        )

    token = (
        AccessToken(api_key, api_secret)
        .with_identity(identity)
        .with_grants(
            VideoGrants(
                room=room,
                room_join=True,
                can_publish=True,
                can_subscribe=True,
            )
        )
        .with_room_config(
            RoomConfiguration(
                agents=[RoomAgentDispatch(agent_name="interview-agent")],
            )
        )
    )

    return {"token": token.to_jwt()}


@app.get("/health")
async def health():
    """Simple health check."""
    return {"status": "ok"}


if __name__ == "__main__":
    uvicorn.run(
        "token_server:app",
        host="0.0.0.0",
        port=8081,
        reload=True,
    )
