"""Dart functions, methods, and cyclomatic complexity.

Decision points follow the same structural rule as the other languages:
`if` (each `else if` is another `if`), `if` in a collection literal, `for`
and `for`-in (including `await for` and a collection `for`), `while`, `do`,
each `catch` or `on` clause, each `case` and `default` of a `switch`
statement, each arm of a `switch` expression, `?:`, `&&`, `||`, `??`,
`??=`, and null-aware access (`a?.b`, `a?[i]`, `a?..b`).

A `||` inside a pattern (`case 1 || 2`) belongs to its case and is not a
second decision. A `when` guard is an expression, so its `&&` and `||`
count. `assert`, `!`, `as`, and `is` are not branches.

Top-level functions, getters, and setters, and methods, getters, setters,
operators, and constructors of classes, mixins, enums, extensions, and
extension types are entries. A member without a body (abstract or
`external`) is not an entry; a constructor without a body is one only
when it has an initializer list or redirects to another constructor.
Closures and local functions stay inside the enclosing function.

The namespace is the library: the package name from the nearest
`pubspec.yaml`, then the path inside the package with `lib/` and `.dart`
removed (`core.src.models.box` for `package:core/src/models/box.dart`).
A member adds its type (`core.src.models.box.Box`); a member of an unnamed
extension adds the extended type.
"""

from __future__ import annotations

from pathlib import Path

from crapper.languages.treesitter import (
    absolute_path,
    child_of_type,
    complexity,
    end_line,
    node_text,
    parse,
    start_line,
    strip_root,
)
from crapper.model import Function
from crapper.runners import nearest_marker

_DECISIONS = {
    "if_statement",
    "if_element",
    "for_statement",
    "for_element",
    "while_statement",
    "do_statement",
    "switch_statement_case",
    "switch_statement_default",
    "switch_expression_case",
    "conditional_expression",
    "logical_and_expression",
    "logical_or_expression",
    "if_null_expression",
    "conditional_assignable_selector",
    "??=",
    "?..",
}
_TYPES = {
    "class_definition",
    "mixin_declaration",
    "enum_declaration",
    "extension_declaration",
    "extension_type_declaration",
}
_BODIES = {"class_body", "extension_body", "enum_body"}
_TOP_LEVEL = {"function_signature", "getter_signature", "setter_signature"}
_CONSTRUCTORS = {"constructor_signature", "constant_constructor_signature"}


def _is_handler(node) -> bool:
    """A `catch` or `on` clause's block. The grammar has no node for a bare `on T`."""

    if node.type != "block" or node.parent is None or node.parent.type != "try_statement":
        return False
    previous = node.prev_sibling
    return previous is not None and previous.type != "try"


def _is_decision(node) -> bool:
    return node.type in _DECISIONS or _is_handler(node)


def _never(_node) -> bool:
    return False


def _complexity(parts: list) -> int:
    return 1 + sum(complexity(part, _is_decision, _never) - 1 for part in parts)


def _next_named(node):
    current = node.next_named_sibling
    while current is not None and current.type == "comment":
        current = current.next_named_sibling
    return current


def _body_after(node):
    following = _next_named(node)
    if following is not None and following.type == "function_body":
        return following
    return None


def _identifiers(data: bytes, node) -> list[str]:
    return [node_text(data, child) for child in node.children if child.type == "identifier"]


def _operator_name(data: bytes, signature) -> str | None:
    children = signature.children
    for index, child in enumerate(children[:-1]):
        if child.type == "operator":
            return f"operator {node_text(data, children[index + 1])}"
    return None


def _signature_name(data: bytes, signature) -> str | None:
    if signature.type == "operator_signature":
        return _operator_name(data, signature)
    names = _identifiers(data, signature)
    if not names:
        return None
    if signature.type == "setter_signature":
        return f"{names[0]}="
    if signature.type in _TOP_LEVEL:
        return names[0]
    return ".".join(names)


def _inner_signature(node):
    for child in node.children:
        if child.type.endswith("_signature"):
            return child
    return None


def _type_name(data: bytes, declaration) -> str | None:
    ident = child_of_type(declaration, "identifier")
    if ident is not None:
        return node_text(data, ident)
    if declaration.type != "extension_declaration":
        return None
    on = child_of_type(declaration, "on")
    extended = _next_named(on) if on is not None else None
    return node_text(data, extended) if extended is not None else None


def _constructor_without_body(declaration):
    signature = child_of_type(declaration, *_CONSTRUCTORS)
    if signature is None or child_of_type(declaration, "initializers", "redirection") is None:
        return None
    return signature


def _member(data: bytes, node) -> tuple[str, list] | None:
    """Name and the nodes whose decisions belong to a member of a type."""

    if node.type == "method_signature":
        body = _body_after(node)
        signature = _inner_signature(node)
        if body is None or signature is None:
            return None
        name = _signature_name(data, signature)
        return (name, [node, body]) if name else None
    if node.type == "declaration":
        signature = _constructor_without_body(node)
        if signature is None:
            return None
        return ".".join(_identifiers(data, signature)), [node]
    return None


def _top_level(data: bytes, node) -> tuple[str, list] | None:
    if node.type not in _TOP_LEVEL:
        return None
    body = _body_after(node)
    name = _signature_name(data, node)
    if body is None or not name:
        return None
    return name, [node, body]


def _pubspec_name(package: Path) -> str | None:
    text = (package / "pubspec.yaml").read_text(encoding="utf-8", errors="replace")
    for line in text.splitlines():
        if line.startswith("name:"):
            return line[len("name:") :].split("#", 1)[0].strip().strip("'\"") or None
    return None


def _without_lib(relative: str) -> str:
    if relative.startswith("lib/"):
        relative = relative[4:]
    if relative.endswith(".dart"):
        relative = relative[: -len(".dart")]
    return relative.replace("/", ".")


def _library(path: str, project_root: str | None) -> str:
    file = Path(absolute_path(path, project_root))
    stop = Path(project_root) if project_root else file.parent
    package = nearest_marker(file, "pubspec.yaml", stop)
    if package is None:
        return _without_lib(strip_root(path.replace("\\", "/"), project_root))
    library = _without_lib(file.relative_to(package).as_posix())
    name = _pubspec_name(package)
    return f"{name}.{library}" if name else library


def _entries(data: bytes, root):
    for node in root.children:
        found = _top_level(data, node)
        if found is not None:
            yield None, found
        if node.type not in _TYPES:
            continue
        owner = _type_name(data, node)
        body = next((child for child in node.children if child.type in _BODIES), None)
        if owner is None or body is None:
            continue
        for member in body.children:
            found = _member(data, member)
            if found is not None:
                yield owner, found


def functions_in_source(
    source: str, path: str, source_root: str | None = None
) -> list[Function]:
    data, tree = parse(source, "dart")
    library = _library(path, source_root)
    found: list[Function] = []
    for owner, (name, parts) in _entries(data, tree.root_node):
        found.append(
            Function(
                name=name,
                namespace=f"{library}.{owner}" if owner else library,
                complexity=_complexity(parts),
                start_line=start_line(parts[0]),
                end_line=end_line(parts[-1]),
                path=path,
                language="dart",
            )
        )
    return found
