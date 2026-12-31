"""Start the graph-only release on one Render web instance."""

import asyncio
import os
import signal
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.core.config import Settings
from app.main import create_app


def release_app(web: Path = Path("public"), settings: Settings | None = None) -> FastAPI:
    app = create_app(settings)

    @app.get("/explore", include_in_schema=False)
    async def explore() -> FileResponse:
        return FileResponse(web / "explore.html")

    app.mount("/", StaticFiles(directory=web, html=True))
    return app


def database_url(raw: str) -> str:
    # Accept Neon's direct connection string, using asyncpg's TLS option.
    url = urlsplit(raw)
    if url.scheme not in {"postgres", "postgresql", "postgresql+asyncpg"} or not url.hostname:
        raise ValueError("Expected a PostgreSQL connection string")
    if url.hostname.endswith(".neon.tech"):
        if url.hostname.split(".")[0].endswith("-pooler"):
            raise ValueError("Use the direct Neon endpoint for migrations")
        url = url._replace(query="ssl=verify-full")
    return urlunsplit(url._replace(scheme="postgresql+asyncpg"))


async def supervise() -> None:
    loop = asyncio.get_running_loop()
    stopping = asyncio.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stopping.set)
    commands = [
        ["app.workers.main"],
        [
            "uvicorn",
            "app.release:release_app",
            "--factory",
            "--host",
            "0.0.0.0",
            "--port",
            os.environ.get("PORT", "10000"),
            "--no-access-log",
        ],
    ]
    children: list[asyncio.subprocess.Process] = []
    stop = asyncio.create_task(stopping.wait())
    try:
        for command in commands:
            child = await asyncio.create_subprocess_exec(sys.executable, "-m", *command)
            children.append(child)
        waits = [asyncio.create_task(child.wait()) for child in children]
        await asyncio.wait([stop, *waits], return_when=asyncio.FIRST_COMPLETED)
        if not stopping.is_set():
            raise RuntimeError("Release process exited unexpectedly")
    finally:
        stop.cancel()
        for child in children:
            if child.returncode is None:
                child.terminate()
        try:
            async with asyncio.timeout(20):
                await asyncio.gather(*(child.wait() for child in children))
        except TimeoutError:
            for child in children:
                if child.returncode is None:
                    child.kill()
                    await child.wait()


if __name__ == "__main__":
    origin = os.environ["RENDER_EXTERNAL_URL"]
    os.environ.setdefault("GALLERY_SEED", "true")
    os.environ.update(
        DATABASE_URL=database_url(os.environ["DATABASE_URL"]),
        API_ORIGIN=origin,
        WEB_ORIGIN=origin,
    )
    subprocess.run(["alembic", "upgrade", "head"], check=True, timeout=90)
    asyncio.run(supervise())
