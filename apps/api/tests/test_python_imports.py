import pytest

from app.services.graph.python_imports import resolve_python_import
from app.services.parsing.types import ImportKind, ImportReference

FILES = frozenset(
    {
        "app.py",
        "pkg/__init__.py",
        "pkg/main.py",
        "pkg/helpers.py",
        "pkg/helpers.pyi",
        "pkg/sub/task.py",
        "pkg/sub/helpers.py",
        "pkg/tools.pyi",
        "pkg.py",
        "plugins/format.py",
        "flat_plugins.py",
        "flat_plugins/format.py",
        "src/kit/main.py",
        "src/kit/util.py",
        "src/other.py",
        "shared.py",
        "src/shared.py",
        "__future__.py",
    }
)


@pytest.mark.parametrize(
    ("importer", "kind", "module", "names", "expected"),
    [
        ("app.py", "import", "pkg.helpers", [], ("pkg/helpers.py",)),
        ("app.py", "import", "pkg", [], ("pkg/__init__.py",)),
        ("app.py", "import", "pkg.tools", [], ("pkg/tools.pyi",)),
        ("app.py", "import", "kit.util", [], ("src/kit/util.py",)),
        ("app.py", "from", "pkg.helpers", ["load"], ("pkg/helpers.py",)),
        ("app.py", "from", "pkg", ["helpers", "helpers"], ("pkg/helpers.py",)),
        ("app.py", "from", "pkg", ["helpers", "version"], ("pkg/__init__.py", "pkg/helpers.py")),
        ("app.py", "from", "pkg", ["*"], ("pkg/__init__.py",)),
        ("pkg/main.py", "from", ".", ["helpers"], ("pkg/helpers.py",)),
        ("pkg/sub/task.py", "from", ".", ["helpers"], ("pkg/sub/helpers.py",)),
        ("pkg/sub/task.py", "from", "..helpers", ["load"], ("pkg/helpers.py",)),
        ("pkg/sub/task.py", "from", "..", ["helpers"], ("pkg/helpers.py",)),
        ("src/kit/main.py", "from", ".", ["util"], ("src/kit/util.py",)),
        ("src/kit/main.py", "from", "..", ["other"], ()),
        ("pkg/sub/task.py", "from", "...", ["helpers"], ()),
        ("app.py", "from", ".", ["pkg"], ()),
        ("app.py", "from", "plugins", ["format"], ("plugins/format.py",)),
        ("app.py", "import", "plugins", [], ()),
        ("app.py", "import", "flat_plugins.format", [], ()),
        ("app.py", "from", "flat_plugins", ["format"], ("flat_plugins.py",)),
        ("app.py", "import", "shared", [], ()),
        ("app.py", "import", "requests", [], ()),
        ("app.py", "import", "helpers", [], ()),
        ("app.py", "import", "pkg..helpers", [], ()),
        ("app.py", "from", "__future__", ["annotations"], ()),
    ],
)
def test_resolves_python_imports(
    importer: str, kind: ImportKind, module: str, names: list[str], expected: tuple[str, ...]
) -> None:
    reference: ImportReference = {"module": module, "kind": kind, "line": 1, "names": names}
    assert resolve_python_import(importer, reference, FILES) == expected
