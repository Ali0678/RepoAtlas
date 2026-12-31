"""Read project boundaries and import aliases as data from the pinned snapshot."""

from __future__ import annotations

import json
import posixpath
import re
from collections.abc import Iterator
from dataclasses import dataclass, field

# Skip quoted strings when removing JSONC comments and trailing commas.
_STRING = r'"(?:[^"\\]|\\.)*+"'
_COMMENTS = re.compile(_STRING + r"|//[^\r\n]*|/\*.*?\*/", re.DOTALL)
_COMMAS = re.compile(_STRING + r"|,(?=\s*[}\]])")
MAX_ALIASES = 256
MAX_TARGETS = 16


def _options(source: bytes) -> dict[str, object]:
    try:
        text = source.decode("utf-8-sig")
        text = _COMMENTS.sub(lambda m: m[0] if m[0].startswith('"') else " ", text)
        config = json.loads(_COMMAS.sub(lambda m: "" if m[0] == "," else m[0], text))
    except ValueError, RecursionError:
        return {}
    options = config.get("compilerOptions") if isinstance(config, dict) else None
    return options if isinstance(options, dict) else {}


@dataclass(frozen=True)
class Aliases:
    root: str
    paths: dict[str, tuple[str, ...]]
    has_base_url: bool

    @classmethod
    def parse(cls, path: str, source: bytes) -> Aliases:
        options = _options(source)
        base = options.get("baseUrl", ".")
        if not isinstance(base, str) or base.startswith("/") or "\\" in base:
            return cls("", {}, False)
        root = posixpath.normpath(posixpath.join(posixpath.dirname(path), base))
        paths: dict[str, tuple[str, ...]] = {}
        raw = options.get("paths")
        if isinstance(raw, dict) and len(raw) <= MAX_ALIASES:
            for key, values in raw.items():
                if key.count("*") > 1 or not isinstance(values, list):
                    continue
                if 0 < len(values) <= MAX_TARGETS and all(
                    isinstance(v, str) and v and v.count("*") <= key.count("*") for v in values
                ):
                    paths[key] = tuple(values)
        return cls(root, paths, "baseUrl" in options)

    def candidates(self, module: str) -> Iterator[str]:
        # Exact matches win, then the wildcard with the longest literal prefix.
        match = self.paths.get(module)
        capture = ""
        if match is None:
            best = -1
            for key, targets in self.paths.items():
                prefix, star, suffix = key.partition("*")
                if (
                    star
                    and len(prefix) > best
                    and len(module) >= len(prefix) + len(suffix)
                    and module.startswith(prefix)
                    and module.endswith(suffix)
                ):
                    match = targets
                    best = len(prefix)
                    capture = module[best : len(module) - len(suffix)]
        for target in match or ():
            yield posixpath.join(self.root, target.replace("*", capture))
        if self.has_base_url:
            yield posixpath.join(self.root, module)


@dataclass
class ProjectConfig:
    python_roots: set[str] = field(default_factory=set)
    aliases: dict[str, Aliases] = field(default_factory=dict)

    def nearest(self, path: str, *, python: bool) -> str:
        directory = posixpath.dirname(path)
        roots = self.python_roots if python else self.aliases.keys()
        while directory and directory not in roots:
            directory = posixpath.dirname(directory)
        return directory
