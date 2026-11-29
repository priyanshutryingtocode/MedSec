"""Low-overhead, content-free timing for voice pipeline turns."""

from __future__ import annotations

import json
import threading
import time
import uuid
from pathlib import Path

from loguru import logger
from pipecat.frames.frames import (
    Frame,
    InputAudioRawFrame,
    LLMTextFrame,
    TTSAudioRawFrame,
    TranscriptionFrame,
)
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor


RESULTS_FILE = Path(__file__).parent / "evals" / "results" / "call_timings.jsonl"
_write_lock = threading.Lock()


class CallLatency:
    """Collect stage durations for one call without retaining transcript text."""

    def __init__(self) -> None:
        self.call_id = uuid.uuid4().hex
        self.last_audio_input_at: float | None = None
        self.turns: list[dict] = []
        self.current_turn: dict | None = None

    def observe(self, stage: str, frame: Frame) -> None:
        now = time.perf_counter()
        if stage == "input" and isinstance(frame, InputAudioRawFrame):
            self.last_audio_input_at = now
        elif stage == "stt" and isinstance(frame, TranscriptionFrame):
            # Measure from the last received input-audio frame to the final
            # transcript. This includes transport and STT finalization time.
            self.current_turn = {
                "input_to_final_transcript_ms": self._elapsed(self.last_audio_input_at, now),
                "llm_first_text_ms": None,
                "tts_first_audio_ms": None,
                "total_to_first_audio_ms": None,
                "_transcript_at": now,
                "_llm_text_at": None,
            }
            self.turns.append(self.current_turn)
        elif stage == "llm" and isinstance(frame, LLMTextFrame) and self.current_turn:
            turn = self.current_turn
            if turn["_llm_text_at"] is None:
                turn["_llm_text_at"] = now
                turn["llm_first_text_ms"] = self._elapsed(turn["_transcript_at"], now)
        elif stage == "tts" and isinstance(frame, TTSAudioRawFrame) and self.current_turn:
            turn = self.current_turn
            if turn["tts_first_audio_ms"] is None:
                turn["tts_first_audio_ms"] = self._elapsed(turn["_llm_text_at"], now)
                turn["total_to_first_audio_ms"] = self._elapsed(turn["_transcript_at"], now)

    @staticmethod
    def _elapsed(start: float | None, end: float) -> float | None:
        return round((end - start) * 1000, 2) if start is not None else None

    def save(self) -> None:
        """Append one content-free record for later baseline aggregation."""
        record = {
            "call_id": self.call_id,
            "recorded_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "turns": [
                {key: value for key, value in turn.items() if not key.startswith("_")}
                for turn in self.turns
            ],
        }
        RESULTS_FILE.parent.mkdir(parents=True, exist_ok=True)
        with _write_lock, RESULTS_FILE.open("a", encoding="utf-8") as output:
            output.write(json.dumps(record, separators=(",", ":")) + "\n")
        logger.info("Call timing saved: call_id={} measured_turns={}", self.call_id, len(self.turns))


class LatencyProbe(FrameProcessor):
    """Observe one point in the pipeline and forward frames unchanged."""

    def __init__(self, stage: str, timing: CallLatency) -> None:
        super().__init__(name=f"{stage.title()}LatencyProbe")
        self._stage = stage
        self._timing = timing

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        if direction == FrameDirection.DOWNSTREAM:
            self._timing.observe(self._stage, frame)
        await self.push_frame(frame, direction)
