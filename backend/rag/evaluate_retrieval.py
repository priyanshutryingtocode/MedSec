"""Run a retrieval-only scorecard against the configured clinic knowledge base."""

from __future__ import annotations

import json
from pathlib import Path

from dotenv import load_dotenv

from rag.retriever import get_clinic_retriever


RAG_DIR = Path(__file__).parent
CASES_FILE = RAG_DIR / "evaluation_cases.json"
load_dotenv(Path(__file__).parents[1] / ".env")


def main() -> None:
    cases = json.loads(CASES_FILE.read_text(encoding="utf-8"))
    retriever = get_clinic_retriever()
    passed = 0

    for case in cases:
        results = retriever.invoke(case["question"])
        expected = case["expected_source"]
        retrieved_ids = [document.metadata["id"] for document in results]
        expected_rank = (
            retrieved_ids.index(expected) + 1
            if expected in retrieved_ids
            else None
        )
        if expected is None:
            ok = not retrieved_ids
        else:
            # The intended source should lead the result set, not merely appear
            # somewhere among three passages the voice model must reconcile.
            ok = expected_rank == 1
        passed += int(ok)
        top = results[0].metadata if results else None
        score = f"{top['similarity']:.3f}" if top else "—"
        top_id = top["id"] if top else "none"
        status = "PASS" if ok else "FAIL"
        rank = str(expected_rank) if expected_rank is not None else "not retrieved"
        print(
            f"{status} {case['id']}: expected={expected or 'no match'}; "
            f"top={top_id} ({score}); expected_rank={rank}"
        )

    print(f"\nRetrieval source hit rate: {passed}/{len(cases)} ({passed / len(cases):.0%})")
    if passed != len(cases):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
