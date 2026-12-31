from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

from app.services.graph.javascript_imports import resolve_javascript_import
from app.services.graph.project_config import ProjectConfig
from app.services.graph.python_imports import resolve_python_import
from app.services.parsing.types import ImportReference


@dataclass(frozen=True, slots=True)
class GraphFile:
    path: str
    language: str
    imports: Sequence[ImportReference]


@dataclass(frozen=True, slots=True)
class DependencyEdge:
    source_path: str
    target_path: str
    weight: int


@dataclass(frozen=True, slots=True)
class DependencyGraph:
    edges: tuple[DependencyEdge, ...]
    clusters: dict[str, str]
    unresolved_imports: int


def build_dependency_graph(
    files: Sequence[GraphFile], config: ProjectConfig | None = None
) -> DependencyGraph:
    config = config or ProjectConfig()
    paths = {file.path for file in files}
    weights: Counter[tuple[str, str]] = Counter()
    unresolved = 0

    for file in files:
        project = config.nearest(file.path, python=file.language == "python")
        for reference in file.imports:
            if file.language == "python":
                targets = resolve_python_import(file.path, reference, paths, project)
            elif file.language in {"javascript", "typescript"}:
                targets = resolve_javascript_import(
                    file.path, reference["module"], paths, config.aliases.get(project)
                )
            else:
                targets = ()

            if not targets:
                unresolved += 1
            for target in targets:
                if target != file.path:
                    weights[file.path, target] += 1

    clusters: dict[str, str] = {}
    for path in sorted(paths):
        folder, separator, _ = path.partition("/")
        clusters[path] = folder if separator else "/"

    edges = tuple(
        DependencyEdge(source, target, weight)
        for (source, target), weight in sorted(weights.items())
    )
    return DependencyGraph(edges=edges, clusters=clusters, unresolved_imports=unresolved)
