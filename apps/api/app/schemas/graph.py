from typing import Literal
from uuid import UUID

from pydantic import AliasGenerator, BaseModel, ConfigDict
from pydantic.alias_generators import to_camel

from app.services.parsing.types import ImportReference

type GraphSymbolKind = Literal["function", "class", "interface", "method", "variable", "type"]


class GraphResponseModel(BaseModel):
    model_config = ConfigDict(
        alias_generator=AliasGenerator(serialization_alias=to_camel),
        serialize_by_alias=True,
    )


class SymbolInfo(GraphResponseModel):
    id: UUID
    name: str
    kind: GraphSymbolKind
    start_line: int
    end_line: int


class FileSymbol(SymbolInfo):
    signature: str | None


class FileNode(GraphResponseModel):
    id: UUID
    label: str
    path: str
    cluster: str
    language: str
    loc: int
    complexity: int
    size: float


class GraphNode(FileNode):
    symbols: list[SymbolInfo]


class FileDetail(FileNode):
    size_bytes: int
    imports: list[ImportReference]
    symbols: list[FileSymbol]


class GraphEdge(GraphResponseModel):
    id: UUID
    source: UUID
    target: UUID
    weight: int
    kind: Literal["import", "call"]


class ClusterInfo(GraphResponseModel):
    id: str
    name: str
    color: str
    node_count: int


class RepoMetadata(GraphResponseModel):
    owner: str
    name: str
    url: str
    commit_sha: str
    default_branch: str


class RepoStats(GraphResponseModel):
    total_files: int
    total_loc: int
    total_symbols: int
    languages: dict[str, int]


class RepoGraph(GraphResponseModel):
    repo: RepoMetadata
    nodes: list[GraphNode]
    edges: list[GraphEdge]
    clusters: list[ClusterInfo]
    stats: RepoStats


class GalleryEntry(GraphResponseModel):
    analysis_id: UUID
    owner: str
    name: str
    commit_sha: str
    description: str
    language: str
