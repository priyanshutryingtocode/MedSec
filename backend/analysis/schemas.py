"""Structured fields stored for each completed demo call."""

from typing import Literal

from pydantic import BaseModel, Field


class CallSummary(BaseModel):
    intent: str = Field(
        max_length=80,
        description="The caller's main administrative intent, in a few words.",
    )
    outcome: Literal["booked", "cancelled", "rescheduled", "info_only", "none"]
    summary: str = Field(
        max_length=400,
        description="A brief, non-sensitive summary of the call.",
    )
    issues: list[str] = Field(
        default_factory=list,
        max_length=5,
        description="Operational problems, failed actions, or unresolved requests.",
    )
