"""Per-language symbol and import extraction for the knowledge index.

Codey owns this module: it only needs tree-sitter and one grammar package per
language.  A language whose grammar is not installed is skipped quietly (the
file is recorded with status ``skipped``) so the index never fails a refresh.

Supported: Python, Kotlin, C/C++.  Adding a language means adding one
``LanguageSpec`` below.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable, Optional

MAX_NODES = 200_000      # visit cap per file (fail quiet beyond it)
MAX_DEPTH = 256
MAX_SIGNATURE = 200


@dataclass(frozen=True)
class ExtractedSymbol:
    name: str
    kind: str
    scope: str
    start_line: int
    end_line: int
    signature: str


@dataclass(frozen=True)
class ExtractedImport:
    target: str      # dotted module / header path as written
    line: int
    quoted: bool = False   # C++ "x.h" (project-local) vs <x.h> (system)


@dataclass
class Extraction:
    symbols: list[ExtractedSymbol]
    imports: list[ExtractedImport]
    package: str = ""
    truncated: bool = False
    had_errors: bool = False


def _text(node) -> str:
    return node.text.decode("utf-8", "replace")


def _signature(node) -> str:
    first = _text(node).split("\n", 1)[0].strip()
    return first[:MAX_SIGNATURE]


def _first_child(node, types: tuple[str, ...]):
    for child in node.children:
        if child.type in types:
            return child
    return None


@dataclass(frozen=True)
class LanguageSpec:
    name: str
    extensions: tuple[str, ...]
    load: Callable[[], object]          # returns a tree_sitter.Language
    walk: Callable[..., Extraction]


_LANG_CACHE: dict[str, Optional[object]] = {}


def _language(spec: LanguageSpec):
    if spec.name not in _LANG_CACHE:
        try:
            from tree_sitter import Language
            _LANG_CACHE[spec.name] = Language(spec.load())
        except Exception:  # grammar missing or incompatible: fail quiet
            _LANG_CACHE[spec.name] = None
    return _LANG_CACHE[spec.name]


# ---------------------------------------------------------------- walking

_SKIP = "\0skip"   # returned by a visitor that handled a node's children itself

def _walk(root, visit) -> tuple[bool, bool]:
    """Iterative walk calling visit(node, scope_stack, depth).

    visit returns a scope name to push for the node's children (or None).
    Returns (truncated, had_errors).
    """
    truncated = False
    count = 0
    stack: list[tuple[object, tuple[str, ...], int]] = [(root, (), 0)]
    while stack:
        node, scope, depth = stack.pop()
        count += 1
        if count > MAX_NODES or depth > MAX_DEPTH:
            truncated = True
            continue
        pushed = visit(node, scope)
        if pushed is _SKIP:
            continue
        child_scope = scope + (pushed,) if pushed else scope
        for child in reversed(node.children):
            if child.is_named or child.type in ("interface",):
                stack.append((child, child_scope, depth + 1))
    return truncated, bool(root.has_error)


# ----------------------------------------------------------------- python

def _walk_python(tree) -> Extraction:
    symbols: list[ExtractedSymbol] = []
    imports: list[ExtractedImport] = []

    def visit(node, scope):
        t = node.type
        if t in ("function_definition", "class_definition"):
            name_node = node.child_by_field_name("name")
            if name_node is None:
                return None
            name = _text(name_node)
            if t == "class_definition":
                kind = "class"
            else:
                kind = "method" if scope and scope[-1].startswith("class:") else "function"
            symbols.append(ExtractedSymbol(
                name, kind, ".".join(s.removeprefix("class:") for s in scope),
                node.start_point[0] + 1, node.end_point[0] + 1, _signature(node)))
            return ("class:" + name) if t == "class_definition" else name
        if t == "import_statement":
            for child in node.children:
                if child.type == "dotted_name":
                    imports.append(ExtractedImport(_text(child), node.start_point[0] + 1))
                elif child.type == "aliased_import":
                    inner = child.child_by_field_name("name")
                    if inner is not None:
                        imports.append(ExtractedImport(_text(inner), node.start_point[0] + 1))
        elif t == "import_from_statement":
            module = node.child_by_field_name("module_name")
            if module is not None:
                imports.append(ExtractedImport(_text(module), node.start_point[0] + 1))
        return None

    truncated, errors = _walk(tree.root_node, visit)
    return Extraction(symbols, imports, "", truncated, errors)


# ----------------------------------------------------------------- kotlin

_KT_NAME_TYPES = ("identifier", "type_identifier", "simple_identifier")


def _walk_kotlin(tree) -> Extraction:
    symbols: list[ExtractedSymbol] = []
    imports: list[ExtractedImport] = []
    package = ""

    def visit(node, scope):
        nonlocal package
        t = node.type
        if t == "package_header":
            q = _first_child(node, ("qualified_identifier", "identifier"))
            if q is not None:
                package = _text(q)
        elif t == "import":
            q = _first_child(node, ("qualified_identifier", "identifier"))
            if q is not None:
                imports.append(ExtractedImport(_text(q), node.start_point[0] + 1))
        elif t in ("class_declaration", "object_declaration", "function_declaration"):
            name_node = _first_child(node, _KT_NAME_TYPES)
            if name_node is None:
                return None
            name = _text(name_node)
            if t == "function_declaration":
                kind = "method" if scope else "function"
            elif t == "object_declaration":
                kind = "object"
            else:
                kind = "interface" if any(c.type == "interface" for c in node.children) else "class"
            symbols.append(ExtractedSymbol(
                name, kind, ".".join(scope),
                node.start_point[0] + 1, node.end_point[0] + 1, _signature(node)))
            return name
        elif t == "companion_object":
            return "Companion"
        elif t == "ERROR":
            _recover_kotlin_error(node, scope, symbols)
            return _SKIP
        return None

    truncated, errors = _walk(tree.root_node, visit)
    if errors:
        _kotlin_regex_fallback(tree.root_node.text.decode("utf-8", "replace"), symbols)
    return Extraction(symbols, imports, package, truncated, errors)


_KT_DECL = re.compile(
    r"^[ \t]*(?:(?:public|private|internal|protected|open|abstract|sealed|data|enum|inline|suspend|override|"
    r"annotation|value|final|operator|infix|tailrec|external|const|lateinit)\s+)*"
    r"(class|interface|object|fun)\s+(?:<[^>]*>\s*)?(?:[A-Za-z_][\w.]*\.)?([A-Za-z_]\w*)", re.M)


def _kotlin_regex_fallback(source: str, symbols: list[ExtractedSymbol]) -> None:
    """The grammar can lose the rest of a file after one construct it cannot parse.

    When a file had syntax errors, add declarations found by a line scan that the tree walk did not
    already report (matched by name and start line).  These have no scope and a one-line extent.
    """
    seen = {(s.name, s.start_line) for s in symbols}
    for match in _KT_DECL.finditer(source):
        keyword, name = match.group(1), match.group(2)
        line = source.count("\n", 0, match.start(1)) + 1
        if (name, line) in seen:
            continue
        seen.add((name, line))
        kind = "function" if keyword == "fun" else keyword
        text = source[match.start():source.find("\n", match.start()) if "\n" in source[match.start():] else len(source)]
        symbols.append(ExtractedSymbol(name, kind, "", line, line, text.strip()[:MAX_SIGNATURE]))


def _recover_kotlin_error(node, scope, symbols) -> None:
    """The Kotlin grammar sometimes wraps whole declarations in an ERROR node.

    Real-world code hits this (e.g. expression-bodied functions inside a
    companion object).  Recover what we can by walking the ERROR node's direct
    children in order: a class/object/interface keyword followed by an
    identifier is a declaration, braces track which declaration we are inside,
    and function declarations are emitted in that scope.  Extents for recovered
    classes are approximate (up to the end of the ERROR node).
    """
    children = node.children
    stack: list[tuple[str, int]] = []   # (name, brace depth when opened)
    pending: Optional[str] = None
    depth = 0

    def current_scope() -> str:
        return ".".join(list(scope) + [n for n, _ in stack])

    for i, child in enumerate(children):
        t = child.type
        if t in ("class", "object", "interface") and i + 1 < len(children) and children[i + 1].type in _KT_NAME_TYPES:
            name = _text(children[i + 1])
            symbols.append(ExtractedSymbol(name, t, current_scope(), child.start_point[0] + 1,
                                           node.end_point[0] + 1, _signature(node)))
            pending = name
        elif t == "{":
            depth += 1
            if pending:
                stack.append((pending, depth))
                pending = None
        elif t == "}":
            if stack and stack[-1][1] == depth:
                stack.pop()
            depth -= 1
        elif t == "function_declaration":
            name_node = _first_child(child, _KT_NAME_TYPES)
            if name_node is not None:
                symbols.append(ExtractedSymbol(
                    _text(name_node), "method" if (stack or scope) else "function", current_scope(),
                    child.start_point[0] + 1, child.end_point[0] + 1, _signature(child)))


# -------------------------------------------------------------------- c++

def _cpp_declarator_name(node) -> str:
    """Descend a function declarator to its name."""
    seen = 0
    while node is not None and seen < 16:
        seen += 1
        if node.type in ("identifier", "field_identifier", "qualified_identifier",
                         "destructor_name", "operator_name", "type_identifier"):
            return _text(node)
        nxt = node.child_by_field_name("declarator")
        if nxt is None:
            nxt = _first_child(node, ("identifier", "field_identifier", "qualified_identifier",
                                      "destructor_name", "operator_name"))
        node = nxt
    return ""


def _walk_cpp(tree) -> Extraction:
    symbols: list[ExtractedSymbol] = []
    imports: list[ExtractedImport] = []

    def visit(node, scope):
        t = node.type
        if t == "preproc_include":
            path = node.child_by_field_name("path")
            if path is not None:
                raw = _text(path)
                imports.append(ExtractedImport(raw.strip('"<>'), node.start_point[0] + 1,
                                               quoted=raw.startswith('"')))
        elif t in ("class_specifier", "struct_specifier", "namespace_definition"):
            name_node = node.child_by_field_name("name")
            if name_node is None:
                return None
            name = _text(name_node)
            kind = {"class_specifier": "class", "struct_specifier": "struct",
                    "namespace_definition": "namespace"}[t]
            # forward declarations (no body) are not definitions
            if t != "namespace_definition" and node.child_by_field_name("body") is None:
                return None
            symbols.append(ExtractedSymbol(
                name, kind, "::".join(scope),
                node.start_point[0] + 1, node.end_point[0] + 1, _signature(node)))
            return name
        elif t == "function_definition":
            name = _cpp_declarator_name(node.child_by_field_name("declarator"))
            if name:
                kind = "method" if scope or "::" in name else "function"
                symbols.append(ExtractedSymbol(
                    name, kind, "::".join(scope),
                    node.start_point[0] + 1, node.end_point[0] + 1, _signature(node)))
        return None

    truncated, errors = _walk(tree.root_node, visit)
    return Extraction(symbols, imports, "", truncated, errors)


# ----------------------------------------------------------------- registry

def _load_python():
    import tree_sitter_python
    return tree_sitter_python.language()


def _load_kotlin():
    import tree_sitter_kotlin
    return tree_sitter_kotlin.language()


def _load_cpp():
    import tree_sitter_cpp
    return tree_sitter_cpp.language()


SPECS: tuple[LanguageSpec, ...] = (
    LanguageSpec("python", (".py",), _load_python, _walk_python),
    LanguageSpec("kotlin", (".kt", ".kts"), _load_kotlin, _walk_kotlin),
    LanguageSpec("cpp", (".c", ".h", ".cc", ".cpp", ".cxx", ".hpp", ".hh", ".hxx"), _load_cpp, _walk_cpp),
)

_BY_EXT = {ext: spec for spec in SPECS for ext in spec.extensions}


def spec_for(path: str) -> Optional[LanguageSpec]:
    dot = path.rfind(".")
    return _BY_EXT.get(path[dot:].lower()) if dot >= 0 else None


def extract(spec: LanguageSpec, source: bytes) -> Optional[Extraction]:
    """Parse source. Returns None when the grammar is unavailable."""
    language = _language(spec)
    if language is None:
        return None
    from tree_sitter import Parser
    tree = Parser(language).parse(source)
    return spec.walk(tree)


# ---------------------------------------------------------------- supertypes (what a class extends / implements)

_TYPE_KINDS = {"class", "interface", "object", "struct", "enum"}
_IDENT = re.compile(r"[A-Za-z_][\w.]*")


def _split_top(text: str, sep: str = ",") -> list[str]:
    parts, depth, current = [], 0, []
    for ch in text:
        if ch in "(<[{":
            depth += 1
        elif ch in ")>]}":
            depth -= 1
        if ch == sep and depth == 0:
            parts.append("".join(current))
            current = []
        else:
            current.append(ch)
    parts.append("".join(current))
    return [p.strip() for p in parts if p.strip()]


def _clean_names(parts: list[str]) -> list[str]:
    names = []
    for part in parts:
        part = re.sub(r"@\w+(\([^)]*\))?", "", part)                      # annotations
        part = re.sub(r"\b(public|private|protected|virtual|open|final|abstract)\b", "", part).strip()
        match = _IDENT.match(part)
        if match:
            names.append(match.group(0).rsplit(".", 1)[-1])
    return names


def _header(lines: list[str], start: int, name: str) -> str:
    """Declaration text from the line that names the type to its opening brace or colon-body."""
    text = " ".join(lines[start - 1:start + 7])
    at = re.search(rf"\b(?:class|interface|object|struct|enum)\s+{re.escape(name)}\b", text)
    if not at:
        return ""
    text = text[at.end():]
    depth = 0
    for i, ch in enumerate(text):
        if ch in "(<[":
            depth += 1
        elif ch in ")>]":
            depth -= 1
        elif depth == 0 and ch in "{;=":
            return text[:i]
    return text


def supertypes(language: str, source: str, symbols) -> list[tuple[str, str]]:
    """[(type, supertype)] read from the declaration headers of the indexed types."""
    lines = source.splitlines()
    out: list[tuple[str, str]] = []
    for sym in symbols:
        if sym.kind not in _TYPE_KINDS:
            continue
        header = _header(lines, sym.start_line, sym.name)
        if not header:
            continue
        if language == "python":
            inside = _balanced_parens(header)
            names = _clean_names([p for p in _split_top(inside) if "=" not in p]) if inside else []
        elif language == "cpp":
            names = _clean_names(_split_top(header.split(":", 1)[1])) if ":" in header and "::" not in header.split(":", 1)[0] else []
        else:  # kotlin, java
            names = []
            top = header
            colon = _find_top(top, ":")
            if colon >= 0:
                names += _clean_names(_split_top(top[colon + 1:]))
            for keyword in ("extends", "implements"):
                m = re.search(rf"\b{keyword}\b(.*?)(?=\bimplements\b|\bpermits\b|$)", top, re.DOTALL)
                if m:
                    names += _clean_names(_split_top(m.group(1)))
        for parent in names:
            if parent and parent != sym.name:
                out.append((sym.name, parent))
    return out


def _find_top(text: str, ch: str) -> int:
    depth = 0
    for i, c in enumerate(text):
        if c in "(<[":
            depth += 1
        elif c in ")>]":
            depth -= 1
        elif c == ch and depth == 0:
            return i
    return -1


def _balanced_parens(text: str) -> str:
    text = text.lstrip()
    if not text.startswith("("):
        return ""
    depth = 0
    for i, c in enumerate(text):
        depth += (c == "(") - (c == ")")
        if depth == 0:
            return text[1:i]
    return ""
