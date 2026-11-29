import asyncio
from collections.abc import AsyncGenerator, Iterable
from pathlib import Path

from app.core.limits import MAX_SOURCE_FILE_BYTES
from app.services.github_repos import SHA_PATTERN
from app.services.repository_clone import open_git
from app.services.repository_scan import ScannedFile


class RepositoryBlobError(Exception):
    pass


async def read_repository_blobs(
    directory: Path, files: Iterable[ScannedFile]
) -> AsyncGenerator[tuple[ScannedFile, bytes]]:
    async with open_git(directory, "cat-file", "--batch", pipe_input=True) as (process, stdout):
        stdin = process.stdin
        assert stdin is not None
        try:
            for file in files:
                if (
                    not 0 <= file.size_bytes <= MAX_SOURCE_FILE_BYTES
                    or SHA_PATTERN.fullmatch(file.object_id) is None
                ):
                    raise RepositoryBlobError("Invalid source blob metadata")

                # Object IDs address the pinned blobs without interpreting repository paths.
                stdin.write(f"{file.object_id}\n".encode("ascii"))
                await stdin.drain()
                header = await stdout.readuntil(b"\n")
                if header != f"{file.object_id} blob {file.size_bytes}\n".encode("ascii"):
                    raise RepositoryBlobError("Git returned unexpected source blob metadata")
                payload = await stdout.readexactly(file.size_bytes + 1)
                if payload[-1:] != b"\n":
                    raise RepositoryBlobError("Git returned an invalid source blob separator")
                yield file, payload[:-1]

            stdin.close()
            if await stdout.read(1) or await process.wait() != 0:
                raise RepositoryBlobError("Git failed to finish reading source blobs")
        except (
            asyncio.IncompleteReadError,
            asyncio.LimitOverrunError,
            BrokenPipeError,
            ConnectionResetError,
        ) as error:
            raise RepositoryBlobError("Git interrupted the source blob stream") from error
