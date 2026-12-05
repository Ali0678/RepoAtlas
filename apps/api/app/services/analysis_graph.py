from collections import Counter, defaultdict
from math import log2
from uuid import UUID

from sqlalchemy import Select, Text, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.limits import (
    MAX_GRAPH_EDGES,
    MAX_GRAPH_SYMBOLS,
    MAX_GRAPH_TEXT_BYTES,
    MAX_SOURCE_FILES,
)
from app.db.models import Analysis, Edge, File, Repo, Symbol
from app.schemas.graph import (
    ClusterInfo,
    FileDetail,
    FileSymbol,
    GraphEdge,
    GraphNode,
    RepoGraph,
    RepoMetadata,
    RepoStats,
    SymbolInfo,
)

CLUSTER_COLORS = ("#e7b96e", "#79b9a2", "#b6bbd2", "#ed886c", "#a8bf75", "#71b7ca")


class GraphTooLargeError(Exception):
    pass


def _check_count(count: int, limit: int, item: str) -> None:
    if count > limit:
        raise GraphTooLargeError(f"The response exceeds the limit of {limit:,} {item}.")


async def _measure_text(session: AsyncSession, lengths: Select[int], limit: int, item: str) -> int:
    bounded = lengths.limit(limit + 1).subquery()
    result = await session.execute(
        select(func.count(), func.coalesce(func.sum(bounded.c.text_bytes), 0))
    )
    count, text_bytes = result.one()
    _check_count(count, limit, item)
    return int(text_bytes)


async def _check_graph_text(session: AsyncSession, analysis_id: UUID) -> None:
    # Check text sizes in PostgreSQL before transferring paths or symbol names.
    paths = select(
        (func.octet_length(File.path) + func.coalesce(func.octet_length(File.cluster), 0)).label(
            "text_bytes"
        )
    ).where(File.analysis_id == analysis_id)
    names = (
        select(func.octet_length(Symbol.name).label("text_bytes"))
        .join(File, File.id == Symbol.file_id)
        .where(File.analysis_id == analysis_id)
    )
    path_bytes = await _measure_text(session, paths, MAX_SOURCE_FILES, "files")
    name_bytes = await _measure_text(session, names, MAX_GRAPH_SYMBOLS, "symbols")
    if path_bytes + name_bytes > MAX_GRAPH_TEXT_BYTES:
        raise GraphTooLargeError("The file paths and symbol names exceed the graph text limit.")


def _node_size(loc: int) -> float:
    return max(3.5, min(16, round(log2(max(1, loc)) * 1.4)))


async def check_analysis_graph_limits(session: AsyncSession, analysis_id: UUID) -> None:
    await _check_graph_text(session, analysis_id)
    bounded_edges = (
        select(Edge.id).where(Edge.analysis_id == analysis_id).limit(MAX_GRAPH_EDGES + 1).subquery()
    )
    edge_count = await session.scalar(select(func.count()).select_from(bounded_edges))
    _check_count(edge_count or 0, MAX_GRAPH_EDGES, "edges")


async def read_analysis_graph(session: AsyncSession, analysis: Analysis) -> RepoGraph:
    """Read the dependency graph for an analysis whose status is complete."""
    await check_analysis_graph_limits(session, analysis.id)

    edge_rows = await session.execute(
        select(
            Edge.id,
            Edge.source_file_id.label("source"),
            Edge.target_file_id.label("target"),
            Edge.weight,
            Edge.kind,
        )
        .where(Edge.analysis_id == analysis.id)
        .order_by(Edge.source_file_id, Edge.target_file_id, Edge.kind)
        .limit(MAX_GRAPH_EDGES + 1)
    )
    edges = edge_rows.mappings().all()
    _check_count(len(edges), MAX_GRAPH_EDGES, "edges")

    symbol_rows = await session.execute(
        select(
            Symbol.file_id, Symbol.id, Symbol.name, Symbol.kind, Symbol.start_line, Symbol.end_line
        )
        .join(File, File.id == Symbol.file_id)
        .where(File.analysis_id == analysis.id)
        .order_by(Symbol.file_id, Symbol.start_line, Symbol.end_line, Symbol.name, Symbol.id)
        .limit(MAX_GRAPH_SYMBOLS + 1)
    )
    symbols = symbol_rows.mappings().all()
    _check_count(len(symbols), MAX_GRAPH_SYMBOLS, "symbols")
    symbols_by_file: dict[UUID, list[SymbolInfo]] = defaultdict(list)
    for symbol in symbols:
        symbols_by_file[symbol["file_id"]].append(SymbolInfo.model_validate(symbol))

    file_rows = await session.execute(
        select(File.id, File.path, File.cluster, File.language, File.loc, File.complexity)
        .where(File.analysis_id == analysis.id)
        .order_by(File.path, File.id)
        .limit(MAX_SOURCE_FILES + 1)
    )
    files = file_rows.all()
    _check_count(len(files), MAX_SOURCE_FILES, "files")
    nodes: list[GraphNode] = []
    for file_id, path, cluster, language, loc, complexity in files:
        line_count = loc or 0
        nodes.append(
            GraphNode(
                id=file_id,
                label=path.rsplit("/", 1)[-1],
                path=path,
                cluster=cluster or "/",
                language=language,
                loc=line_count,
                complexity=complexity or 0,
                size=_node_size(line_count),
                symbols=symbols_by_file[file_id],
            )
        )

    cluster_counts = Counter(node.cluster for node in nodes)
    clusters = [
        ClusterInfo(
            id=cluster,
            name=cluster,
            color=CLUSTER_COLORS[index % len(CLUSTER_COLORS)],
            node_count=cluster_counts[cluster],
        )
        for index, cluster in enumerate(sorted(cluster_counts))
    ]
    repo = await session.get_one(Repo, analysis.repo_id)
    return RepoGraph(
        repo=RepoMetadata(
            owner=repo.owner,
            name=repo.name,
            url=repo.url,
            commit_sha=analysis.commit_sha,
            default_branch=analysis.default_branch or "",
        ),
        nodes=nodes,
        edges=[GraphEdge.model_validate(edge) for edge in edges],
        clusters=clusters,
        stats=RepoStats(
            total_files=len(nodes),
            total_loc=sum(node.loc for node in nodes),
            total_symbols=len(symbols),
            languages=dict(Counter(node.language for node in nodes)),
        ),
    )


async def read_file_detail(
    session: AsyncSession, analysis_id: UUID, file_id: UUID
) -> FileDetail | None:
    file_filter = (File.analysis_id == analysis_id, File.id == file_id)
    file_text = await session.scalar(
        select(
            func.octet_length(File.path)
            + func.coalesce(func.octet_length(File.cluster), 0)
            + func.octet_length(cast(File.imports, Text))
        ).where(*file_filter)
    )
    if file_text is None:
        return None
    symbol_lengths = select(
        (
            func.octet_length(Symbol.name) + func.coalesce(func.octet_length(Symbol.signature), 0)
        ).label("text_bytes")
    ).where(Symbol.file_id == file_id)
    symbol_text = await _measure_text(session, symbol_lengths, MAX_GRAPH_SYMBOLS, "symbols")
    if file_text + symbol_text > MAX_GRAPH_TEXT_BYTES:
        raise GraphTooLargeError("The file details exceed the text limit.")

    file = await session.scalar(select(File).where(*file_filter))
    if file is None:
        return None
    rows = await session.execute(
        select(
            Symbol.id,
            Symbol.name,
            Symbol.kind,
            Symbol.start_line,
            Symbol.end_line,
            Symbol.signature,
        )
        .where(Symbol.file_id == file_id)
        .order_by(Symbol.start_line, Symbol.end_line, Symbol.name, Symbol.id)
        .limit(MAX_GRAPH_SYMBOLS + 1)
    )
    symbols = rows.mappings().all()
    _check_count(len(symbols), MAX_GRAPH_SYMBOLS, "symbols")
    loc = file.loc or 0
    return FileDetail.model_validate(
        {
            "id": file.id,
            "label": file.path.rsplit("/", 1)[-1],
            "path": file.path,
            "cluster": file.cluster or "/",
            "language": file.language,
            "loc": loc,
            "complexity": file.complexity or 0,
            "size": _node_size(loc),
            "size_bytes": file.size_bytes,
            "imports": file.imports,
            "symbols": [FileSymbol.model_validate(symbol) for symbol in symbols],
        }
    )
