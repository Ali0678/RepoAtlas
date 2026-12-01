import posixpath
from collections.abc import Set

JS_TS_SUFFIXES = (".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts")
DECLARATION_SUFFIXES = (".d.ts", ".d.mts", ".d.cts")
TYPESCRIPT_ALTERNATIVES = {
    ".js": (".ts", ".tsx", ".d.ts"),
    ".jsx": (".tsx",),
    ".mjs": (".mts", ".d.mts"),
    ".cjs": (".cts", ".d.cts"),
}


def _matches(stem: str, suffixes: tuple[str, ...], files: Set[str]) -> tuple[str, ...]:
    matches = tuple(path for suffix in suffixes if (path := f"{stem}{suffix}") in files)
    sources = tuple(path for path in matches if not path.endswith(DECLARATION_SUFFIXES))
    return sources or matches


def resolve_javascript_import(importer: str, module: str, files: Set[str]) -> tuple[str, ...]:
    """Resolve a relative JS/TS reference against paths in the snapshot."""
    if module not in {".", ".."} and not module.startswith(("./", "../")):
        return ()
    if "\0" in module or "\\" in module:
        return ()

    path = posixpath.normpath(posixpath.join(posixpath.dirname(importer), module))
    if path == ".." or path.startswith(("../", "/")):
        return ()

    directory_only = module.rsplit("/", 1)[-1] in {"", ".", ".."}
    suffixes = JS_TS_SUFFIXES + DECLARATION_SUFFIXES
    if not directory_only:
        stem, extension = posixpath.splitext(path)
        extension = extension.lower()
        if extension in JS_TS_SUFFIXES:
            if path in files:
                return (path,)
            alternatives = _matches(stem, TYPESCRIPT_ALTERNATIVES.get(extension, ()), files)
            return alternatives if len(alternatives) == 1 else ()

        direct = _matches(path, suffixes, files)
        if direct:
            return direct if len(direct) == 1 else ()

    index = posixpath.normpath(posixpath.join(path, "index"))
    matches = _matches(index, suffixes, files)
    return matches if len(matches) == 1 else ()
