"""Create a concise, privacy-conscious summary after the voice session ends."""

from __future__ import annotations

import os
import re

from langchain_google_genai import ChatGoogleGenerativeAI

from analysis.schemas import CallSummary


def summarize_call(messages: list[dict[str, str]]) -> dict:
    """Summarize transient role/text messages; callers' transcripts are not stored."""
    api_key = os.getenv("GOOGLE_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("GOOGLE_API_KEY is required for call summaries.")

    transcript_lines = []
    for message in messages:
        text = " ".join(message.get("text", "").split())
        text = re.sub(r"(?<!\w)(?:\+?\d[\d\s().-]{6,}\d)(?!\w)", "[redacted number]", text)
        if text:
            transcript_lines.append(f"{message['role']}: {text}")
    if not transcript_lines:
        raise ValueError("No conversational text was available to summarize.")

    model = ChatGoogleGenerativeAI(
        model=os.getenv("GOOGLE_MODEL", "gemini-3.5-flash-lite"),
        google_api_key=api_key,
        temperature=0,
        timeout=20,
        max_retries=1,
    ).with_structured_output(
        CallSummary.model_json_schema(), method="json_schema"
    )
    result = model.invoke(
        "Summarize this synthetic clinic scheduling demo call. Use only the dialogue. "
        "Do not diagnose, infer medical facts, include names or contact details, or "
        "repeat sensitive health information. Keep summary to one or two sentences. "
        "Classify outcome as booked, cancelled, rescheduled, info_only, or none. "
        "List only unresolved requests or operational problems as issues.\n\n"
        + "\n".join(transcript_lines)
    )
    return CallSummary.model_validate(result).model_dump()
