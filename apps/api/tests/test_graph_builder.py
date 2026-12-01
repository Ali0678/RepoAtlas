import pytest

from app.services.graph.builder import (
    DependencyEdge,
    DependencyGraph,
    GraphFile,
    build_dependency_graph,
)
from app.services.graph.javascript_imports import resolve_javascript_import
from app.services.parsing.types import ImportKind, ImportReference

JS_FILES = frozenset(
    {
        "index.ts",
        "src/main.ts",
        "src/plain.js",
        "src/plain.ts",
        "src/widget.tsx",
        "src/compat.cts",
        "src/schema.d.mts",
        "src/typed.d.ts",
        "src/folder/index.ts",
        "src/conflict.ts",
        "src/conflict.js",
        "src/conflict/index.ts",
        "src/priority.ts",
        "src/priority/index.ts",
        "src/ambiguous-index/index.ts",
        "src/ambiguous-index/index.js",
        "src/config.json",
    }
)


@pytest.mark.parametrize(
    ("module", "expected"),
    [
        ("./plain.js", ("src/plain.js",)),
        ("./plain.ts", ("src/plain.ts",)),
        ("./plain", ()),
        ("./widget.js", ("src/widget.tsx",)),
        ("./widget", ("src/widget.tsx",)),
        ("./compat.cjs", ("src/compat.cts",)),
        ("./schema.mjs", ("src/schema.d.mts",)),
        ("./typed", ("src/typed.d.ts",)),
        ("./folder", ("src/folder/index.ts",)),
        ("./folder/", ("src/folder/index.ts",)),
        ("./folder/../widget", ("src/widget.tsx",)),
        ("./conflict", ()),
        ("./priority", ("src/priority.ts",)),
        ("./priority/", ("src/priority/index.ts",)),
        ("./ambiguous-index", ()),
        ("../index.ts", ("index.ts",)),
        ("..", ("index.ts",)),
        ("../../index.ts", ()),
        ("/index.ts", ()),
        ("@/widget", ()),
        ("react", ()),
        ("https://example.com/widget.ts", ()),
        ("./config.json", ()),
        ("./missing", ()),
    ],
)
def test_resolves_javascript_imports(module: str, expected: tuple[str, ...]) -> None:
    assert resolve_javascript_import("src/main.ts", module, JS_FILES) == expected


def reference(module: str, kind: ImportKind = "import", *names: str) -> ImportReference:
    return {"module": module, "kind": kind, "line": 1, "names": list(names)}


def test_builds_one_directed_edge_per_pair_and_counts_unmatched_references() -> None:
    files = [
        GraphFile("pkg/main.py", "python", [reference(".", "from", "helper"), reference("sys")]),
        GraphFile("pkg/helper.py", "python", []),
        GraphFile(
            "web/main.ts",
            "typescript",
            [
                reference("./lib"),
                reference("./lib/index.js", "reexport"),
                reference("./main.ts"),
                reference("external"),
            ],
        ),
        GraphFile("web/lib/index.ts", "typescript", [reference("../../app.js")]),
        GraphFile("app.js", "javascript", []),
    ]
    expected = DependencyGraph(
        edges=(
            DependencyEdge("pkg/main.py", "pkg/helper.py", 1),
            DependencyEdge("web/lib/index.ts", "app.js", 1),
            DependencyEdge("web/main.ts", "web/lib/index.ts", 2),
        ),
        clusters={
            "app.js": "/",
            "pkg/helper.py": "pkg",
            "pkg/main.py": "pkg",
            "web/lib/index.ts": "web",
            "web/main.ts": "web",
        },
        unresolved_imports=2,
    )

    assert build_dependency_graph(files) == expected
    assert build_dependency_graph(list(reversed(files))) == expected
