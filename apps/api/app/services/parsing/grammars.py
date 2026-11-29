from pathlib import PurePosixPath

import tree_sitter_javascript
import tree_sitter_python
import tree_sitter_typescript
from tree_sitter import Language, Parser

LANGUAGES = {
    "python": Language(tree_sitter_python.language()),
    "javascript": Language(tree_sitter_javascript.language()),
    "typescript": Language(tree_sitter_typescript.language_typescript()),
}
TSX_LANGUAGE = Language(tree_sitter_typescript.language_tsx())


def create_parser(path: str, language: str) -> Parser:
    if language == "typescript" and PurePosixPath(path).suffix.lower() == ".tsx":
        return Parser(TSX_LANGUAGE)

    grammar = LANGUAGES.get(language)
    if grammar is None:
        raise ValueError(f"Unsupported source language: {language}")
    return Parser(grammar)
