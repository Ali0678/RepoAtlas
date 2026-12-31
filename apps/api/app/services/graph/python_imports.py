from collections.abc import Set
from pathlib import PurePosixPath

from app.services.parsing.types import ImportReference


def _entry_at(prefix: str, files: Set[str]) -> tuple[str | None, bool]:
    for suffix in (".py", ".pyi"):
        initializer = f"{prefix}/__init__{suffix}"
        if initializer in files:
            return initializer, True
        module = f"{prefix}{suffix}"
        if module in files:
            return module, False
    # A directory without an initializer can still contain namespace package modules.
    return None, True


def _locate(root: str, parts: tuple[str, ...], files: Set[str]) -> tuple[str | None, bool]:
    parent = root
    for part in parts[:-1]:
        prefix = f"{parent}{part}"
        _, can_have_children = _entry_at(prefix, files)
        if not can_have_children:
            return None, False
        parent = f"{prefix}/"
    return _entry_at(f"{parent}{parts[-1]}", files)


def _targets(
    root: str, parts: tuple[str, ...], reference: ImportReference, files: Set[str]
) -> tuple[str, ...]:
    base, can_have_children = _locate(root, parts, files)
    if reference["kind"] == "import":
        return (base,) if base is not None else ()

    targets: set[str] = set()
    for name in reference["names"]:
        child = None
        if can_have_children and name.isidentifier():
            child, _ = _locate(root, (*parts, name), files)
        target = child or base
        if target is not None:
            targets.add(target)
    return tuple(sorted(targets))


def _relative_package(
    importer: str, levels: int, files: Set[str], root: str
) -> tuple[str, tuple[str, ...]] | None:
    package = PurePosixPath(importer.removeprefix(root)).parent.parts
    if (
        package[:1] == ("src",)
        and not {f"{root}src/__init__.py", f"{root}src/__init__.pyi"} & files
    ):
        root += "src/"
        package = package[1:]
    if levels > len(package) or not all(part.isidentifier() for part in package):
        return None
    return root, package[: len(package) - levels + 1]


def resolve_python_import(
    importer: str, reference: ImportReference, files: Set[str], project: str = ""
) -> tuple[str, ...]:
    """Return the matching snapshot paths for one Python import reference."""
    kind = reference["kind"]
    module = reference["module"]
    if kind not in {"import", "from"} or (kind == "from" and module == "__future__"):
        return ()

    module_name = module.lstrip(".")
    levels = len(module) - len(module_name)
    parts = tuple(module_name.split(".")) if module_name else ()
    if not all(part.isidentifier() for part in parts):
        return ()
    root = f"{project}/" if project else ""
    if levels:
        if kind != "from":
            return ()
        package = _relative_package(importer, levels, files, root)
        if package is None:
            return ()
        root, parent = package
        return _targets(root, (*parent, *parts), reference, files)
    if not parts:
        return ()

    # Examples may import the repository's own library as well as their local package.
    for prefix in (root, "") if root else ("",):
        flat = _targets(prefix, parts, reference, files)
        src = _targets(f"{prefix}src/", parts, reference, files)
        if flat and src:
            return ()
        if flat or src:
            return flat or src
    return ()
