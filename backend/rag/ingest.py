"""Embed and upsert the synthetic clinic knowledge documents into Supabase."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv
from langchain_google_genai import GoogleGenerativeAIEmbeddings
from supabase import create_client

from rag.retriever import EMBEDDING_DIMENSIONS, EMBEDDING_MODEL


RAG_DIR = Path(__file__).parent
DOCS_DIR = RAG_DIR / "docs"
load_dotenv(Path(__file__).parents[1] / ".env")


def main() -> None:
    """Read curated markdown pages, embed in one batch, and upsert by stable ID."""
    url = os.getenv("SUPABASE_URL", "").strip()
    key = (
        os.getenv("SUPABASE_SECRET_KEY", "").strip()
        or os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    )
    api_key = os.getenv("GOOGLE_API_KEY", "").strip()
    if not url or not key or not api_key:
        raise RuntimeError("Set SUPABASE_URL, a backend-only Supabase key, and GOOGLE_API_KEY.")

    paths = sorted(DOCS_DIR.rglob("*.md"))
    if not paths:
        raise RuntimeError(f"No knowledge documents found under {DOCS_DIR}.")

    documents = []
    texts = []
    for path in paths:
        content = path.read_text(encoding="utf-8").strip()
        title = next(
            (line.removeprefix("# ").strip() for line in content.splitlines() if line.startswith("# ")),
            path.stem.replace("_", " ").title(),
        )
        relative = path.relative_to(DOCS_DIR).with_suffix("")
        document_id = "-".join(relative.parts)
        documents.append({
            "id": document_id,
            "title": title,
            "category": relative.parts[0],
            "content": content,
            "source": f"synthetic://clinic/{document_id}",
        })
        texts.append(f"{title}\n{content}")

    embeddings = GoogleGenerativeAIEmbeddings(
        model=EMBEDDING_MODEL,
        google_api_key=api_key,
        output_dimensionality=EMBEDDING_DIMENSIONS,
    ).embed_documents(
        texts,
        task_type="RETRIEVAL_DOCUMENT",
        output_dimensionality=EMBEDDING_DIMENSIONS,
    )
    rows = [
        {**document, "embedding": vector}
        for document, vector in zip(documents, embeddings, strict=True)
    ]
    create_client(url, key).table("clinic_knowledge").upsert(
        rows, on_conflict="id"
    ).execute()
    print(f"Upserted {len(rows)} synthetic clinic knowledge documents.")


if __name__ == "__main__":
    main()
