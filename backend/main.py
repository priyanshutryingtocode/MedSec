"""FastAPI entry point for the voice clinic application."""

from fastapi import FastAPI

app = FastAPI(title="Voice Clinic API")


@app.get("/health")
async def health() -> dict[str, str]:
    """Return a simple status response for local development checks."""
    return {"status": "ok"}
