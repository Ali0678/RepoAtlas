from tree_sitter import Node

from app.services.parsing.grammars import create_parser
from app.services.parsing.metrics import MetricsCounter
from app.services.parsing.types import (
    ImportKind,
    ImportReference,
    ParsedFile,
    ParsedSymbol,
    SymbolKind,
)

SYMBOL_KINDS: dict[str, SymbolKind] = {
    "function_declaration": "function",
    "generator_function_declaration": "function",
    "function_signature": "function",
    "function_expression": "function",
    "generator_function": "function",
    "arrow_function": "function",
    "class_declaration": "class",
    "abstract_class_declaration": "class",
    "class": "class",
    "method_definition": "method",
    "method_signature": "method",
    "abstract_method_signature": "method",
    "interface_declaration": "interface",
    "type_alias_declaration": "type",
}
NAMED_BY_BINDING = {"function_expression", "generator_function", "arrow_function", "class"}
STATIC_IMPORT_KINDS: dict[str, ImportKind] = {
    "import_statement": "import",
    "export_statement": "reexport",
    "import_require_clause": "require",
}
ESCAPED_CHARACTERS = {
    "b": "\b",
    "f": "\f",
    "n": "\n",
    "r": "\r",
    "t": "\t",
    "v": "\v",
    "\n": "",
    "\u2028": "",
    "\u2029": "",
}


def _text(source: bytes, node: Node) -> str:
    return source[node.start_byte : node.end_byte].decode("utf-8")


def _decode_escape(escape: str) -> str:
    if escape.startswith("x"):
        return chr(int(escape[1:], 16))
    if escape.startswith("u"):
        return chr(int(escape[1:].removeprefix("{").removesuffix("}"), 16))
    if escape and all(char in "01234567" for char in escape):
        return chr(int(escape, 8))
    return ESCAPED_CHARACTERS.get(escape, escape)


def _literal_value(source: bytes, node: Node | None) -> str | None:
    if node is None or node.type not in {"string", "template_string"} or node.has_error:
        return None

    parts: list[str] = []
    try:
        for child in node.named_children:
            if child.type == "string_fragment":
                parts.append(_text(source, child))
            elif child.type == "escape_sequence":
                parts.append(_decode_escape(_text(source, child)[1:]))
            else:
                # A template with substitutions needs a runtime value.
                return None

        value = "".join(parts)
        if "\0" in value:
            return None
        # Join escaped UTF-16 surrogate pairs and reject unpaired surrogates.
        return value.encode("utf-16-le", "surrogatepass").decode("utf-16-le")
    except ValueError, OverflowError:
        return None


def _name_text(source: bytes, name: Node) -> str | None:
    return _literal_value(source, name) if name.type == "string" else _text(source, name)


def _binding_names(source: bytes, node: Node) -> list[str]:
    names: list[str] = []
    for child in node.children:
        if child.type in {"namespace_import", "namespace_export", "*"}:
            names.append("*")
        elif child.type in {"import_specifier", "export_specifier"}:
            name = child.child_by_field_name("name")
            if name is not None:
                text = _name_text(source, name)
                if text is not None:
                    names.append(text)
        elif child.type == "identifier" and node.type == "import_clause":
            names.append("default")
        elif child.type in {"import_clause", "named_imports", "export_clause"}:
            names.extend(_binding_names(source, child))
    return names


def _read_import(source: bytes, node: Node) -> ImportReference | None:
    if node.has_error:
        return None

    line = node.start_point.row + 1
    kind = STATIC_IMPORT_KINDS.get(node.type)
    if kind is not None:
        module = _literal_value(source, node.child_by_field_name("source"))
        if module is None:
            return None
        return {"module": module, "kind": kind, "line": line, "names": _binding_names(source, node)}

    callee = node.child_by_field_name("function")
    arguments = node.child_by_field_name("arguments")
    if callee is None or arguments is None or arguments.type != "arguments":
        return None
    if callee.type == "import":
        kind = "dynamic_import"
    elif callee.type == "identifier" and _text(source, callee) == "require":
        kind = "require"
    else:
        return None

    argument = next((child for child in arguments.named_children if not child.is_extra), None)
    module = _literal_value(source, argument)
    if module is None:
        return None
    return {"module": module, "kind": kind, "line": line, "names": []}


def _read_symbol(source: bytes, node: Node, kind: SymbolKind) -> ParsedSymbol | None:
    span = node
    name = node.child_by_field_name("name")
    parent = node.parent
    if (
        node.type in NAMED_BY_BINDING
        and parent is not None
        and parent.type == "variable_declarator"
    ):
        binding = parent.child_by_field_name("name")
        if binding is not None and binding.type == "identifier":
            name = binding
            span = parent
    if name is None or name.is_missing or name.has_error:
        return None

    body = node.child_by_field_name("body")
    for child in node.children:
        if child == body:
            break
        if child.is_missing or child.has_error:
            return None

    end = span.end_point
    start_line = span.start_point.row + 1
    end_line = max(start_line, end.row + (1 if end.column else 0))
    signature_end = body.start_byte if body is not None else node.end_byte
    signature = source[span.start_byte : signature_end].decode("utf-8").strip()
    name_text = _name_text(source, name)
    if name_text is None:
        return None
    return ParsedSymbol(name_text, kind, start_line, end_line, signature)


def parse_javascript(path: str, language: str, source: bytes) -> ParsedFile:
    if language not in {"javascript", "typescript"}:
        raise ValueError(f"Unsupported JavaScript-family language: {language}")
    try:
        source = source.decode("utf-8-sig").encode("utf-8")
    except UnicodeDecodeError:
        return ParsedFile(symbols=[], imports=[], has_syntax_errors=True)
    if b"\0" in source:
        return ParsedFile(symbols=[], imports=[], has_syntax_errors=True)
    source = source.replace(b"\r\n", b"\n").replace(b"\r", b"\n")

    root = create_parser(path, language).parse(source).root_node
    symbols: list[ParsedSymbol] = []
    imports: list[ImportReference] = []
    metrics = MetricsCounter(source, language)
    pending = [root]
    while pending:
        node = pending.pop()
        metrics.visit(node)
        kind = SYMBOL_KINDS.get(node.type)
        if kind is not None:
            symbol = _read_symbol(source, node, kind)
            if symbol is not None:
                symbols.append(symbol)
        elif node.type in STATIC_IMPORT_KINDS or node.type == "call_expression":
            reference = _read_import(source, node)
            if reference is not None:
                imports.append(reference)
        pending.extend(reversed(node.named_children))

    return ParsedFile(
        symbols=symbols,
        imports=imports,
        has_syntax_errors=root.has_error,
        metrics=metrics.finish(),
    )
