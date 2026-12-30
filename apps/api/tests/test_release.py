from pathlib import Path

import httpx
import pytest

from app.release import database_url, release_app


def test_direct_neon_url_enforces_verified_tls() -> None:
    raw = (
        "postgresql://user:pass%40word@db.eu.aws.neon.tech/db"
        "?sslmode=require&channel_binding=require"
    )
    assert database_url(raw) == (
        "postgresql+asyncpg://user:pass%40word@db.eu.aws.neon.tech/db?ssl=verify-full"
    )
    with pytest.raises(ValueError, match="direct"):
        database_url(raw.replace("db.eu", "db-pooler.eu"))


async def test_export_preserves_api_routes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    web = tmp_path / "public"
    web.mkdir()
    (web / "index.html").write_text("landing")
    (web / "explore.html").write_text("graph")
    transport = httpx.ASGITransport(app=release_app())
    async with httpx.AsyncClient(transport=transport, base_url="https://test") as client:
        assert (await client.get("/")).text == "landing"
        assert (await client.get("/explore?repo=owner/name")).text == "graph"
        assert (await client.get("/health")).json() == {"status": "ok"}
        assert (await client.get("/api/v1/me")).status_code == 401
        assert (await client.get("/.env")).status_code == 404
