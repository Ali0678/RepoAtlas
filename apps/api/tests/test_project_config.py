import pytest

from app.services.graph.builder import DependencyEdge, GraphFile, build_dependency_graph
from app.services.graph.javascript_imports import resolve_javascript_import
from app.services.graph.project_config import Aliases, ProjectConfig
from app.services.graph.python_imports import resolve_python_import
from app.services.parsing.types import ImportReference


def ref(module: str) -> ImportReference:
    return {"kind": "import", "names": [], "line": 1, "module": module}


def test_monorepo_links_local_projects_and_a_shared_library() -> None:
    config = ProjectConfig(
        python_roots={"backend", "other"},
        aliases={
            "frontend": Aliases.parse(
                "frontend/tsconfig.json",
                b'{ /* comment */ "compilerOptions": {"paths": {"@/*": ["./src/*",],},},}',
            )
        },
    )
    files = [
        GraphFile("backend/app/main.py", "python", [ref("app.core.config"), ref("shared")]),
        GraphFile("backend/app/core/config.py", "python", []),
        GraphFile("other/app/core/config.py", "python", []),
        GraphFile("src/shared.py", "python", []),
        GraphFile("frontend/src/Add.tsx", "typescript", [ref("@/ui/button"), ref("react")]),
        GraphFile("frontend/src/ui/button.tsx", "typescript", []),
        GraphFile("other/src/main.js", "javascript", [ref("@/ui/button")]),
    ]
    graph = build_dependency_graph(files, config)
    assert graph.edges == (
        DependencyEdge("backend/app/main.py", "backend/app/core/config.py", 1),
        DependencyEdge("backend/app/main.py", "src/shared.py", 1),
        DependencyEdge("frontend/src/Add.tsx", "frontend/src/ui/button.tsx", 1),
    )
    assert graph.unresolved_imports == 2


def test_nested_python_src_respects_package_boundaries_and_ambiguity() -> None:
    files = {"my-api/src/pkg/util.py", "my-api/src/shared.py", "my-api/shared.py", "shared.py"}
    path = "my-api/src/pkg/view.py"
    relative: ImportReference = {"kind": "from", "names": ["util"], "module": ".", "line": 2}
    assert resolve_python_import(path, relative, files, "my-api") == ("my-api/src/pkg/util.py",)
    assert resolve_python_import(path, ref("pkg.util"), files, "my-api") == (
        "my-api/src/pkg/util.py",
    )
    relative["module"] = ".."
    assert not resolve_python_import(path, relative, files, "my-api")
    assert not resolve_python_import(path, ref("shared"), files, "my-api")


@pytest.mark.parametrize(
    ("module", "expected"),
    [
        ("@/widget", "web/src/widget.tsx"),
        ("@/lib/util", "web/src/util/index.js"),
        ("@/lib/main", "web/src/entry.ts"),
        ("widget", "web/src/widget.tsx"),
        ("./widget", "web/widget.ts"),
        ("@/link", "web/src/url.ts"),
        ("@/escape", None),
        ("@/absolute", None),
        ("node:fs", None),
        ("external", None),
    ],
)
def test_jsconfig_precedence_and_paths(module: str, expected: str | None) -> None:
    aliases = Aliases.parse(
        "web/jsconfig.json",
        b"""{
            // Only configured names resolve
            "compilerOptions": {
                "baseUrl": "src",
                "paths": {
                    "@/*": ["./*"],
                    "@/lib/*": ["missing/*", "./*"],
                    "@/lib/main": ["./entry.js"],
                    "@/escape": ["../../../widget"],
                    "@/absolute": ["/widget"],
                    "@/link": ["./nested//../url"],
                }
            }
        }""",
    )
    files = {
        "web/src/widget.tsx",
        "web/widget.ts",
        "web/src/entry.ts",
        "web/src/util/index.js",
        "web/src/lib/util.ts",
        "web/src/url.ts",
        "widget.ts",
    }
    target = resolve_javascript_import("web/main.js", module, files, aliases)
    assert target == ((expected,) if expected is not None else ())


@pytest.mark.parametrize("source", [b"\xff", b"{", b"[]", b'{"compilerOptions":{"paths":null}}'])
def test_invalid_config_does_not_block_relative_imports(source: bytes) -> None:
    config = Aliases.parse("tsconfig.json", source)
    assert not resolve_javascript_import("main.ts", "@/x", {"src/x.ts"}, config)
    assert resolve_javascript_import("main.ts", "./x", {"x.ts"}, config) == ("x.ts",)
