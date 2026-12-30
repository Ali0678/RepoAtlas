import asyncio
import math
from collections.abc import AsyncIterator, Iterable
from itertools import batched

import httpx
from pydantic import BaseModel, ConfigDict, ValidationError

from app.core.config import Settings
from app.services.chunking import MAX_CHUNK_CHARS, SourceChunk

DIMENSIONS = 1024
BATCH_SIZE = 8
MAX_RESPONSE_BYTES = 256_000


class EmbeddingError(Exception):
    """A batch could not be embedded safely."""


class _Response(BaseModel):
    model_config = ConfigDict(strict=True, allow_inf_nan=False)

    model: str
    embeddings: list[list[float]]


async def _embed_batch(
    client: httpx.AsyncClient, settings: Settings, texts: list[str]
) -> list[list[float]]:
    url = str(settings.ollama_url).rstrip("/") + "/api/embed"
    payload = {
        "model": settings.embedding_model,
        "input": texts,
        "truncate": False,
        "options": {"num_ctx": 16384},
    }
    body = bytearray()
    try:
        async with asyncio.timeout(60), client.stream("POST", url, json=payload) as response:
            response.raise_for_status()
            async for part in response.aiter_bytes():
                if len(body) + len(part) > MAX_RESPONSE_BYTES:
                    raise EmbeddingError("Embedding response too large")
                body.extend(part)
        result = _Response.model_validate_json(body)
    except httpx.HTTPError, TimeoutError, ValidationError:
        raise EmbeddingError("Embedding request failed or returned invalid data") from None

    if result.model != settings.embedding_model or len(result.embeddings) != len(texts):
        raise EmbeddingError("Unexpected embedding model or vector count")
    for vector in result.embeddings:
        if len(vector) != DIMENSIONS or not math.isclose(math.hypot(*vector), 1, abs_tol=0.001):
            raise EmbeddingError("Expected a normalized 1024-dimensional vector")
    return result.embeddings


async def embed_chunks(
    client: httpx.AsyncClient, settings: Settings, chunks: Iterable[SourceChunk]
) -> AsyncIterator[tuple[SourceChunk, list[float]]]:
    """Keep each vector paired with its original source and line range."""
    for batch in batched(chunks, BATCH_SIZE):
        texts = [chunk.content for chunk in batch]
        if any(not text.strip() or len(text) > MAX_CHUNK_CHARS for text in texts):
            raise EmbeddingError("Blank or oversized embedding input")
        vectors = await _embed_batch(client, settings, texts)
        for chunk, vector in zip(batch, vectors, strict=True):
            yield chunk, vector
