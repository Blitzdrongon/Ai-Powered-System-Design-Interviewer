"""ASGI entry point: run with ``uvicorn main:app`` from the repository root."""

from ai_service.main import app


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="0.0.0.0", port=8000)
