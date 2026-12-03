"""Pure hollow-stub detection helpers for the Python and TypeScript Tree-sitter extractors."""

from __future__ import annotations

import re

from tree_sitter import Node

from varuna.extractors.base import node_text

NON_STUB_DECORATORS: set[str] = {
    "abstractmethod",
    "abc.abstractmethod",
    "overload",
    "typing.overload",
}
INTERFACE_BASE_CLASSES: set[str] = {
    "Protocol",
    "typing.Protocol",
    "typing_extensions.Protocol",
    "ABC",
    "abc.ABC",
}

# Angular (`ngOnInit`), React class (`componentDidMount`), DOM/event (`onClose`) hooks and
# explicit no-ops are routinely left empty on purpose.
INTENTIONALLY_EMPTY_METHOD_RE = re.compile(
    r"^(ng[A-Z]|component(Did|Will)[A-Z]|on[A-Z]|noop$|noOp$)"
)
# `throw new Error("Not implemented")` / `NotImplementedException` / `throw new Error("TODO: ...")`,
# but not messages that merely mention todos ("Failed to load todos").
NOT_IMPLEMENTED_THROW_RE = re.compile(r"not\s*implemented|['\"`]\s*todo\b", re.IGNORECASE)


def own_decorator_names(fn_node: Node, source_bytes: bytes) -> list[str]:
    """Return the bare decorator names attached directly to a Python function definition."""
    parent = fn_node.parent
    if parent is None or parent.type != "decorated_definition":
        return []
    return [
        node_text(c, source_bytes).lstrip("@").split("(")[0].strip()
        for c in parent.children
        if c.type == "decorator"
    ]


def enclosing_class_is_interface(fn_node: Node, source_bytes: bytes) -> bool:
    """Return True if a Python method's enclosing class subclasses `Protocol` or `ABC`."""
    cur = fn_node.parent
    while cur is not None and cur.type != "class_definition":
        if cur.type == "function_definition":
            return False  # nested function, not a method
        cur = cur.parent
    if cur is None:
        return False
    superclasses = cur.child_by_field_name("superclasses")
    if not superclasses:
        return False
    for arg in superclasses.children:
        base = node_text(arg, source_bytes).split("[")[0].strip()
        if base in INTERFACE_BASE_CLASSES:
            return True
    return False


def is_hollow_stub_python_function(fn_node: Node, fn_name: str, source_bytes: bytes) -> bool:
    """Return True if function/method body contains only docstring, pass, `...`, or `raise NotImplementedError`."""
    if fn_name.startswith("__") and fn_name.endswith("__"):
        return False
    # Read this definition's own decorators from the AST: `symbol_decorators` is keyed by
    # bare name, so two classes' `run` methods would share (and mix up) one entry.
    decs = own_decorator_names(fn_node, source_bytes)
    if any(d in NON_STUB_DECORATORS or d.endswith(".abstractmethod") for d in decs):
        return False
    # Interface declarations (`Protocol`, `ABC` subclasses) have intentionally empty bodies.
    if enclosing_class_is_interface(fn_node, source_bytes):
        return False

    body = fn_node.child_by_field_name("body")
    if not body:
        return False

    stmts = [c for c in body.children if c.type not in ("comment", ":", "indent", "dedent")]
    if not stmts:
        return True

    # Strip optional leading docstring
    if (
        stmts[0].type == "expression_statement"
        and len(stmts[0].children) == 1
        and stmts[0].children[0].type == "string"
    ):
        stmts = stmts[1:]
        if not stmts:
            return True

    for stmt in stmts:
        if stmt.type == "pass_statement":
            continue
        if (
            stmt.type == "expression_statement"
            and len(stmt.children) == 1
            and stmt.children[0].type == "ellipsis"
        ):
            continue
        if stmt.type == "raise_statement":
            raise_txt = node_text(stmt, source_bytes)
            if "NotImplementedError" in raise_txt:
                continue
        return False

    return True


def is_hollow_stub_ts_function(fn_node: Node, fn_name: str, source_bytes: bytes) -> bool:
    """Return True if a TS/JS function is empty (and not a lifecycle hook) or only throws not-implemented."""
    if fn_name == "constructor":
        return False
    body = fn_node.child_by_field_name("body")
    if not body:
        return False
    stmts = [c for c in body.children if c.type not in ("{", "}", "comment", ";")]
    if not stmts:
        # Empty lifecycle hooks (`ngOnDestroy() {}`) and explicit no-ops are intentional.
        return not INTENTIONALLY_EMPTY_METHOD_RE.match(fn_name)
    if len(stmts) == 1 and stmts[0].type == "throw_statement":
        return bool(NOT_IMPLEMENTED_THROW_RE.search(node_text(stmts[0], source_bytes)))
    return False
