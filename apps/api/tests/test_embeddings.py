import json
import os

import httpx
import pytest

from app.core.config import Settings
from app.services.chunking import SourceChunk
from app.services.embeddings import BATCH_SIZE, DIMENSIONS, EmbeddingError, embed_chunks

SETTINGS = Settings(_env_file=None, ollama_url="http://localhost:11434")
CHUNK = SourceChunk(1, 1, "return True")


async def test_batches_preserve_order() -> None:
    chunks = [SourceChunk(i, i, str(i)) for i in range(1, BATCH_SIZE + 2)]
    sizes = []

    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/embed"
        body = json.loads(request.content)
        assert body["truncate"] is False
        sizes.append(len(body["input"]))
        vectors = []
        for text in body["input"]:
            vector = [0.0] * DIMENSIONS
            vector[int(text)] = 1.0
            vectors.append(vector)
        return httpx.Response(200, json={"model": body["model"], "embeddings": vectors})

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        pairs = [pair async for pair in embed_chunks(client, SETTINGS, iter(chunks))]
    assert sizes == [BATCH_SIZE, 1]
    assert [chunk for chunk, _ in pairs] == chunks
    assert all(vector[chunk.start_line] == 1 for chunk, vector in pairs)


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(503),
        httpx.Response(200, content=b"x" * 256_001),
        httpx.Response(200, content=b"invalid"),
        httpx.Response(200, json={"model": SETTINGS.embedding_model, "embeddings": []}),
        httpx.Response(200, json={"model": SETTINGS.embedding_model, "embeddings": [[1.0]]}),
        httpx.Response(200, json={"model": SETTINGS.embedding_model, "embeddings": [[0.0] * 1024]}),
    ],
)
async def test_reject_bad_response(response: httpx.Response) -> None:
    transport = httpx.MockTransport(lambda request: response)
    async with httpx.AsyncClient(transport=transport) as client:
        with pytest.raises(EmbeddingError):
            await anext(embed_chunks(client, SETTINGS, [CHUNK]))


async def test_timeout_hides_source() -> None:
    def timeout(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout(CHUNK.content)

    async with httpx.AsyncClient(transport=httpx.MockTransport(timeout)) as client:
        with pytest.raises(EmbeddingError) as error:
            await anext(embed_chunks(client, SETTINGS, [CHUNK]))
        assert CHUNK.content not in str(error.value)


@pytest.mark.skipif(os.getenv("RUN_OLLAMA_TEST") != "1", reason="requires local Ollama")
async def test_local_model() -> None:
    chunks = [CHUNK, SourceChunk(2, 2, "db.commit()")]
    async with httpx.AsyncClient(timeout=60, trust_env=False) as client:
        vectors = [v async for _, v in embed_chunks(client, Settings(), chunks)]
    assert len(vectors) == 2
    assert vectors[0] != vectors[1]


@pytest.mark.parametrize("text", [" ", "x" * 3001])
async def test_reject_bad_input_before_request(text: str) -> None:
    def unexpected(request: httpx.Request) -> httpx.Response:
        pytest.fail("Unexpected embedding request")

    async with httpx.AsyncClient(transport=httpx.MockTransport(unexpected)) as client:
        assert [pair async for pair in embed_chunks(client, SETTINGS, [])] == []
        with pytest.raises(EmbeddingError):
            await anext(embed_chunks(client, SETTINGS, [SourceChunk(1, 1, text)]))
