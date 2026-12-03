"""LangChain retriever backed by Supabase pgvector and Gemini embeddings."""

from __future__ import annotations

import os
from functools import lru_cache
from typing import Any

from langchain_core.documents import Document
from langchain_core.retrievers import BaseRetriever
from pydantic import ConfigDict, Field
from supabase import create_client

from langchain_google_genai import GoogleGenerativeAIEmbeddings


EMBEDDING_MODEL = "gemini-embedding-001"
EMBEDDING_DIMENSIONS = 768
MATCH_THRESHOLD = 0.42
MATCH_COUNT = 3


class SupabaseClinicRetriever(BaseRetriever):
    """Embed a question and search the approved clinic document collection."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    client: Any = Field(exclude=True)
    embeddings: Any = Field(exclude=True)

    def _get_relevant_documents(self, query: str, *, run_manager) -> list[Document]:
        vector = self.embeddings.embed_query(
            query,
            task_type="RETRIEVAL_QUERY",
            output_dimensionality=EMBEDDING_DIMENSIONS,
        )
        rows = self.client.rpc(
            "match_clinic_knowledge",
            {
                "query_embedding": vector,
                "match_threshold": MATCH_THRESHOLD,
                "match_count": MATCH_COUNT,
            },
        ).execute().data or []

        return [
            Document(
                page_content=row["content"],
                metadata={
                    "id": row["id"],
                    "title": row["title"],
                    "category": row["category"],
                    "similarity": row["similarity"],
                },
            )
            for row in rows
        ]


@lru_cache(maxsize=1)
def get_clinic_retriever() -> SupabaseClinicRetriever:
    """Build one retriever per process; credentials remain server-side."""
    supabase_url = os.getenv("SUPABASE_URL", "").strip()
    supabase_key = (
        os.getenv("SUPABASE_SECRET_KEY", "").strip()
        or os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    )
    google_api_key = os.getenv("GOOGLE_API_KEY", "").strip()
    if not supabase_url or not supabase_key or not google_api_key:
        raise RuntimeError("Clinic knowledge search is missing backend configuration.")

    embeddings = GoogleGenerativeAIEmbeddings(
        model=EMBEDDING_MODEL,
        google_api_key=google_api_key,
        output_dimensionality=EMBEDDING_DIMENSIONS,
    )
    return SupabaseClinicRetriever(
        client=create_client(supabase_url, supabase_key),
        embeddings=embeddings,
    )
