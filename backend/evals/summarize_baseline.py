"""Summarize the latest 20 completed voice calls into baseline.json."""

from __future__ import annotations

import argparse
import json
import math
from datetime import datetime, timezone
from pathlib import Path


RESULTS_DIR = Path(__file__).parent / "results"
TIMINGS_FILE = RESULTS_DIR / "call_timings.jsonl"
BASELINE_FILE = RESULTS_DIR / "baseline.json"
METRICS = (
    "input_to_final_transcript_ms",
    "llm_first_text_ms",
    "tts_first_audio_ms",
    "total_to_first_audio_ms",
)


def percentile(values: list[float], fraction: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return round(ordered[math.ceil(fraction * len(ordered)) - 1], 2)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--calls", type=int, default=20, help="number of latest complete calls; minimum 20")
    parser.add_argument("--input", type=Path, default=TIMINGS_FILE)
    parser.add_argument("--output", type=Path, default=BASELINE_FILE)
    args = parser.parse_args()
    if args.calls < 20:
        parser.error("--calls must be at least 20 to match the Phase 0 baseline requirement")

    records = [
        json.loads(line)
        for line in args.input.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    complete = [record for record in records if record.get("turns")]
    selected = complete[-args.calls:]
    if len(selected) < args.calls:
        parser.error(f"Need {args.calls} complete calls, found {len(selected)} in {args.input}")

    summary = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "calls": len(selected),
        "sample_counts": {},
        "metrics_ms": {},
        "definitions": {
            "input_to_final_transcript_ms": "Last received input-audio frame to final STT transcript frame.",
            "llm_first_text_ms": "Final transcript frame to first LLM text frame.",
            "tts_first_audio_ms": "First LLM text frame to first TTS audio frame.",
            "total_to_first_audio_ms": "Final transcript frame to first TTS audio frame.",
        },
    }
    for metric in METRICS:
        values = [
            turn[metric]
            for record in selected
            for turn in record["turns"]
            if turn.get(metric) is not None
        ]
        summary["sample_counts"][metric] = len(values)
        summary["metrics_ms"][metric] = {
            "p50": percentile(values, 0.50),
            "p95": percentile(values, 0.95),
        }

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote Phase 0 baseline for {len(selected)} calls to {args.output}")


if __name__ == "__main__":
    main()
