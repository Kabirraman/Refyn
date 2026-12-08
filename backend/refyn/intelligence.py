"""Tree-sitter analysis with source-byte ranges and UTF-16 editor coordinates."""

import ast
from dataclasses import dataclass
from functools import lru_cache
from importlib import import_module
from importlib.metadata import version
from pathlib import PurePosixPath

from pydantic import BaseModel, Field
from tree_sitter import Language, Parser

EXTENSIONS = {
    ".py": "python",
    ".js": "javascript",
    ".jsx": "javascript",
    ".ts": "typescript",
    ".tsx": "tsx",
    ".java": "java",
    **dict.fromkeys((".cc", ".cpp", ".cxx", ".hpp", ".hh", ".hxx", ".h"), "cpp"),
}
KINDS = {
    "python": {"class_definition": "class", "function_definition": "function"},
    "javascript": {
        "function_declaration": "function",
        "generator_function_declaration": "function",
        "class_declaration": "class",
        "method_definition": "method",
    },
    "java": {
        "class_declaration": "class",
        "enum_declaration": "enum",
        "interface_declaration": "interface",
        "record_declaration": "record",
        "method_declaration": "method",
        "constructor_declaration": "constructor",
    },
    "cpp": {
        "class_specifier": "class",
        "struct_specifier": "struct",
        "namespace_definition": "namespace",
        "function_definition": "function",
    },
}
KINDS["typescript"] = {
    **KINDS["javascript"],
    "interface_declaration": "interface",
    "abstract_class_declaration": "class",
    "method_signature": "method",
}
KINDS["tsx"] = KINDS["typescript"]


@dataclass(frozen=True)
class LanguageAdapter:
    language: str
    extensions: tuple[str, ...]
    symbols: dict[str, str]
    scanners: tuple[str, ...]
    security_scanners: tuple[str, ...]
    complexity_scanner: str
    transformation: bool = False
    runtime_verification: bool = False

    def parser(self, grammar_key):
        parser_language, version_number = grammar(grammar_key)
        return Parser(parser_language), version_number


ADAPTERS = {}
for key, scanners, security, complexity in (
    ("python", ("ruff", "bandit", "radon"), ("bandit",), "radon"),
    ("javascript", ("eslint", "lizard", "semgrep"), ("semgrep",), "lizard"),
    ("typescript", ("eslint", "lizard", "semgrep"), ("semgrep",), "lizard"),
    ("java", ("pmd", "lizard", "semgrep"), ("semgrep",), "lizard"),
    ("cpp", ("cppcheck", "lizard", "semgrep"), ("cppcheck", "semgrep"), "lizard"),
):
    ADAPTERS[key] = LanguageAdapter(
        key,
        tuple(
            ext
            for ext, grammar_key in EXTENSIONS.items()
            if grammar_key == key or (key == "typescript" and grammar_key == "tsx")
        ),
        KINDS[key],
        scanners,
        security,
        complexity,
        key == "python",
        key == "python",
    )


class Location(BaseModel):
    start_byte: int
    end_byte: int
    start_line: int
    end_line: int
    start_column: int
    end_column: int


class Entry(Location):
    path: str
    language: str
    kind: str
    name: str
    node_kind: str


class Dependency(Entry):
    resolved: bool = False


class Analysis(BaseModel):
    path: str
    language: str
    grammar_version: str
    binding_version: str
    tree: str
    symbols: list[Entry] = Field(default_factory=list)
    dependencies: list[Dependency] = Field(default_factory=list)
    diagnostics: list[Entry] = Field(default_factory=list)
    python_ast: dict | None = None


@lru_cache
def grammar(key):
    package = "tree_sitter_" + ("typescript" if key == "tsx" else key)
    module = import_module(package)
    factory = "language_" + key if key in {"tsx", "typescript"} else "language"
    return Language(getattr(module, factory)()), version(package)


def language_of(path):
    return EXTENSIONS.get(PurePosixPath(path).suffix.lower())


def analyze(path: str, source: bytes) -> Analysis:
    key = language_of(path)
    if key is None:
        raise ValueError("Unsupported language")
    adapter = ADAPTERS["typescript" if key == "tsx" else key]
    parser, grammar_version = adapter.parser(key)
    root = parser.parse(source).root_node
    if root.descendant_count > 100000:
        raise ValueError("Syntax tree exceeds analysis limit")
    text = source.decode("utf-8")
    result = Analysis(
        path=path,
        language="typescript" if key == "tsx" else key,
        grammar_version=grammar_version,
        binding_version=version("tree-sitter"),
        tree=str(root),
    )
    # Precompute UTF-16 columns only for requested byte boundaries.
    lines = source.split(b"\n")
    column_maps = {}

    def column(point):
        if point.row not in column_maps:
            offset, units = 0, 1
            positions = {0: 1}
            for ch in lines[point.row].decode("utf8"):
                offset += len(ch.encode("utf8"))
                units += 2 if ord(ch) > 65535 else 1
                positions[offset] = units
            column_maps[point.row] = positions
        return column_maps[point.row][point.column]

    def entry(node, kind, name, cls=Entry):
        return cls(
            path=path,
            language=result.language,
            kind=kind,
            name=name,
            node_kind=node.type,
            start_byte=node.start_byte,
            end_byte=node.end_byte,
            start_line=node.start_point.row + 1,
            end_line=node.end_point.row + 1,
            start_column=column(node.start_point),
            end_column=column(node.end_point),
        )

    stack = [(root, None)]
    while stack:
        node, scope = stack.pop()
        field = node.child_by_field_name
        kind = adapter.symbols.get(node.type)
        name = field("name")
        if (
            key in {"tsx", "typescript", "javascript"}
            and node.type == "variable_declarator"
        ):
            value = field("value")
            if value and value.type in {
                "arrow_function",
                "function_expression",
                "generator_function",
            }:
                kind = "function"
        if key == "cpp" and node.type == "function_definition":
            name = field("declarator")
            while name and name.child_by_field_name("declarator"):
                name = name.child_by_field_name("declarator")
        if kind and name:
            symbol = name.text.decode()
            if kind == "function" and (
                scope in {"class", "struct"} or (key == "cpp" and "::" in symbol)
            ):
                kind = "method"
            result.symbols.append(entry(node, kind, symbol))
            scope = kind
        if node.is_error or node.is_missing:
            result.diagnostics.append(
                entry(node, "missing" if node.is_missing else "ERROR", node.type)
            )
        targets = []
        if key == "python":
            if node.type == "import_statement":
                targets = [
                    (n.child_by_field_name("name") or n).text.decode()
                    for n in node.named_children
                ]
            elif node.type == "import_from_statement" and field("module_name"):
                targets = [field("module_name").text.decode()]
        elif key == "java" and node.type in {
            "import_declaration",
            "package_declaration",
        }:
            targets = (
                [node.text.decode().split(maxsplit=1)[1].rstrip(";").strip()]
                if len(node.text.decode().split(maxsplit=1)) > 1
                else []
            )
        elif key == "cpp" and node.type == "preproc_include" and field("path"):
            targets = [field("path").text.decode().strip('<>"')]
        elif key in {"javascript", "typescript", "tsx"}:
            if node.type in {"import_statement", "export_statement"} and field(
                "source"
            ):
                targets = [field("source").text.decode()[1:-1]]
            elif (
                node.type == "call_expression"
                and field("function")
                and field("function").text in {b"require", b"import"}
            ):
                args = field("arguments")
                if (
                    args
                    and args.named_children
                    and args.named_children[0].type == "string"
                ):
                    targets = [args.named_children[0].text.decode()[1:-1]]
        result.dependencies.extend(
            entry(node, node.type, t, Dependency) for t in targets
        )
        stack.extend((child, scope) for child in reversed(node.children))
    if key == "python":
        try:
            tree = ast.parse(text)
            result.python_ast = {
                "async_functions": [
                    n.name
                    for n in ast.walk(tree)
                    if isinstance(n, ast.AsyncFunctionDef)
                ],
                "docstring": ast.get_docstring(tree, clean=False),
            }
        except (SyntaxError, ValueError, RecursionError) as exc:
            result.python_ast = {"error": type(exc).__name__}
    return result
