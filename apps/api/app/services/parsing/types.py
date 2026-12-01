from dataclasses import dataclass
from typing import Literal, TypedDict

type SymbolKind = Literal["function", "class", "method", "interface", "type"]
type ImportKind = Literal["import", "from", "reexport", "require", "dynamic_import"]


class ImportReference(TypedDict):
    module: str
    kind: ImportKind
    line: int
    names: list[str]


@dataclass(frozen=True, slots=True)
class ParsedSymbol:
    name: str
    kind: SymbolKind
    start_line: int
    end_line: int
    signature: str | None = None


@dataclass(frozen=True, slots=True)
class FileMetrics:
    loc: int = 0
    complexity: int = 0


@dataclass(frozen=True, slots=True)
class ParsedFile:
    symbols: list[ParsedSymbol]
    imports: list[ImportReference]
    has_syntax_errors: bool
    metrics: FileMetrics = FileMetrics()
