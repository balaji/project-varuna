"""Tree-sitter AST extractor for Python source code, FastAPI/Flask/Django routes, and Typer/Click CLIs."""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path
from typing import ClassVar

import tree_sitter_python as tspython
from tree_sitter import Language as TSLanguage
from tree_sitter import Node, Parser

from varuna.extractors.base import (
    BaseASTExtractor,
    add_http_route,
    append_unique,
    compute_module_id,
    infer_directory_namespace,
    node_text,
    walk_tree,
)
from varuna.extractors.stubs import is_hollow_stub_python_function
from varuna.models.graph_schema import (
    CodeNode,
    EntrypointInfo,
    EntrypointKind,
    Language,
)

HTTP_VERBS: set[str] = {
    "get",
    "post",
    "put",
    "delete",
    "patch",
    "options",
    "head",
    "route",
    "api_route",
}
CLI_DECORATORS: set[str] = {"command", "group"}
WORKER_DECORATORS: set[str] = {"task", "shared_task", "job"}
DI_CALL_NAMES: set[str] = {"Depends", "fastapi.Depends", "Security", "fastapi.Security", "Inject"}
# `Depends(get_db)` / `fastapi.Security(current_user)` / `Inject(make_service)` inside source text
DI_CALL_RE = re.compile(
    r"\b(?:fastapi\.)?(?:Depends|Security|Inject)\(\s*([A-Za-z_][A-Za-z0-9_.]*)"
)

TYPE_CHECKING_AWARE_NODES: set[str] = {"import_statement", "import_from_statement"}

# Per-node-type handler: (ts_node, source_bytes, node_model, inside `if TYPE_CHECKING:`)
_NodeHandler = Callable[[Node, bytes, CodeNode, bool], None]


class PythonASTExtractor(BaseASTExtractor):
    """Extracts imports, classes, fields, stubs, DI, decorators, call sites, routes, and CLIs from Python files."""

    language: ClassVar[Language] = Language.PYTHON
    extensions: ClassVar[set[str]] = {".py"}

    def __init__(self) -> None:
        self._ts_lang = TSLanguage(tspython.language())
        self._parser = Parser(self._ts_lang)
        self._node_handlers: dict[str, _NodeHandler] = {
            "import_statement": self._handle_import_statement,
            "import_from_statement": self._handle_import_from_statement,
            "class_definition": self._handle_class_definition,
            "function_definition": self._handle_function_definition,
            "call": self._handle_call,
            "if_statement": self._handle_if_statement,
        }

    def extract_file(self, repo_root: Path, file_path: Path) -> CodeNode:
        source_bytes = file_path.read_bytes()
        tree = self._parser.parse(source_bytes)
        root = tree.root_node

        node_model = CodeNode(
            id=compute_module_id(repo_root, file_path),
            name=file_path.stem if file_path.stem != "__init__" else file_path.parent.name,
            file_path=str(file_path.resolve()),
            relative_path=file_path.relative_to(repo_root).as_posix(),
            language=Language.PYTHON,
            directory_namespace=infer_directory_namespace(repo_root, file_path),
            lines_of_code=len(source_bytes.splitlines()),
        )
        self._extract_module_docstring(root, source_bytes, node_model)

        # Identify `if TYPE_CHECKING:` consequence byte spans so type-only imports are isolated
        type_checking_spans = self._type_checking_spans(root, source_bytes)

        def in_type_checking(n: Node) -> bool:
            return any(
                start <= n.start_byte and n.end_byte <= end for start, end in type_checking_spans
            )

        # First pass for decorated definitions so symbol_decorators are populated before stub checks
        for ts_node in walk_tree(root):
            if ts_node.type == "decorated_definition" and not in_type_checking(ts_node):
                self._inspect_decorated_definition(ts_node, source_bytes, node_model)

        for ts_node in walk_tree(root):
            handler = self._node_handlers.get(ts_node.type)
            is_tc = handler is not None and in_type_checking(ts_node)
            # Inside `if TYPE_CHECKING:` only imports are recorded (as type-only)
            if handler and (not is_tc or ts_node.type in TYPE_CHECKING_AWARE_NODES):
                handler(ts_node, source_bytes, node_model, is_tc)

        return node_model

    @staticmethod
    def _extract_module_docstring(root: Node, source_bytes: bytes, node_model: CodeNode) -> None:
        """Extract module docstring if first statement is an expression_statement with a string."""
        if root.children:
            first_stmt = root.children[0]
            if first_stmt.type == "expression_statement" and first_stmt.children:
                expr = first_stmt.children[0]
                if expr.type == "string":
                    raw_doc = node_text(expr, source_bytes).strip("\"' \n\t")
                    node_model.docstring = raw_doc.splitlines()[0] if raw_doc else ""

    @staticmethod
    def _type_checking_spans(root: Node, source_bytes: bytes) -> list[tuple[int, int]]:
        spans: list[tuple[int, int]] = []
        for ts_node in walk_tree(root):
            if ts_node.type == "if_statement":
                cond = ts_node.child_by_field_name("condition")
                consequence = ts_node.child_by_field_name("consequence")
                if cond and consequence:
                    cond_str = node_text(cond, source_bytes).strip()
                    if re.match(r"^(typing\.)?TYPE_CHECKING$", cond_str):
                        spans.append((consequence.start_byte, consequence.end_byte))
        return spans

    def _handle_import_statement(
        self, ts_node: Node, source_bytes: bytes, node_model: CodeNode, is_tc: bool
    ) -> None:
        target_list = node_model.type_only_imports if is_tc else node_model.raw_imports
        for child in ts_node.children:
            if child.type == "dotted_name":
                imp = node_text(child, source_bytes).strip()
                target_list.append(imp)
            elif child.type == "aliased_import":
                name_node = child.child_by_field_name("name")
                if name_node:
                    target_list.append(node_text(name_node, source_bytes).strip())

    def _handle_import_from_statement(
        self, ts_node: Node, source_bytes: bytes, node_model: CodeNode, is_tc: bool
    ) -> None:
        module_name_node = ts_node.child_by_field_name("module_name")
        base_mod = node_text(module_name_node, source_bytes).strip() if module_name_node else ""
        imported_syms: list[str] = []
        for child in ts_node.children:
            if child.type == "dotted_name" and child != module_name_node:
                imported_syms.append(node_text(child, source_bytes).strip())
            elif child.type == "aliased_import":
                orig = child.child_by_field_name("name")
                if orig:
                    imported_syms.append(node_text(orig, source_bytes).strip())

        # Treat `from typing import TYPE_CHECKING` (solely importing TYPE_CHECKING) as type-only
        is_pure_tc_guard_import = base_mod == "typing" and imported_syms == ["TYPE_CHECKING"]
        type_only = is_tc or is_pure_tc_guard_import
        target_list = node_model.type_only_imports if type_only else node_model.raw_imports
        if base_mod:
            target_list.append(base_mod)
        for sym in imported_syms:
            if base_mod:
                target_list.append(f"{base_mod}.{sym}")
            elif type_only:
                target_list.append(sym)
            if not type_only:
                node_model.referenced_constants.append(sym)

    def _handle_class_definition(
        self, ts_node: Node, source_bytes: bytes, node_model: CodeNode, is_tc: bool
    ) -> None:
        name_node = ts_node.child_by_field_name("name")
        cls_name = node_text(name_node, source_bytes) if name_node else ""
        if cls_name:
            node_model.classes.append(cls_name)
            if not cls_name.startswith("_"):
                node_model.exported_symbols.append(cls_name)
            node_model.class_fields[cls_name] = self._extract_class_fields(ts_node, source_bytes)
        superclasses = ts_node.child_by_field_name("superclasses")
        if superclasses:
            for arg in superclasses.children:
                if arg.type in ("identifier", "attribute"):
                    parent_name = node_text(arg, source_bytes)
                    node_model.mixins_and_parents.append(parent_name)

    def _handle_function_definition(
        self, ts_node: Node, source_bytes: bytes, node_model: CodeNode, is_tc: bool
    ) -> None:
        name_node = ts_node.child_by_field_name("name")
        if name_node:
            fn_name = node_text(name_node, source_bytes)
            node_model.functions.append(fn_name)
            if not fn_name.startswith("_"):
                node_model.exported_symbols.append(fn_name)
            self._extract_function_di_params(ts_node, fn_name, source_bytes, node_model)
            if is_hollow_stub_python_function(ts_node, fn_name, source_bytes):
                append_unique(node_model.stub_symbols, fn_name)

    def _handle_call(
        self, ts_node: Node, source_bytes: bytes, node_model: CodeNode, is_tc: bool
    ) -> None:
        fn_node = ts_node.child_by_field_name("function")
        args_node = ts_node.child_by_field_name("arguments")
        if fn_node:
            called = node_text(fn_node, source_bytes).strip()
            if called in DI_CALL_NAMES and args_node:
                di_target = self._extract_first_di_arg(args_node, source_bytes)
                if di_target:
                    append_unique(node_model.di_dependencies, di_target)
            elif called and len(called) < 80:
                node_model.called_symbols.append(called)

    def _handle_if_statement(
        self, ts_node: Node, source_bytes: bytes, node_model: CodeNode, is_tc: bool
    ) -> None:
        cond = ts_node.child_by_field_name("condition")
        if cond and re.match(
            r"^__name__\s*==\s*['\"]__main__['\"]$",
            node_text(cond, source_bytes).strip(),
        ):
            node_model.entrypoints.append(
                EntrypointInfo(
                    kind=EntrypointKind.CLI_COMMAND,
                    name=f"python -m {node_model.id}",
                    detail="Main module execution block",
                )
            )

    def _inspect_decorated_definition(
        self, decorated_node: Node, source_bytes: bytes, node_model: CodeNode
    ) -> None:
        """Detect routes, CLIs, workers, DI annotations, and guard decorators on functions/classes."""
        definition = decorated_node.child_by_field_name("definition")
        while definition and definition.type == "decorated_definition":
            definition = definition.child_by_field_name("definition")

        sym_name = ""
        if definition:
            name_node = definition.child_by_field_name("name")
            if name_node:
                sym_name = node_text(name_node, source_bytes)

        for child in decorated_node.children:
            if child.type != "decorator":
                continue
            dec_text = node_text(child, source_bytes).lstrip("@").strip()

            # Capture any Depends(...) / Security(...) / Inject(...) inside decorator arguments
            self._record_di_matches(dec_text, sym_name, node_model)

            if (
                self._record_route_decorator(dec_text, sym_name, node_model)
                or self._record_cli_decorator(dec_text, sym_name, node_model)
                or self._record_worker_decorator(dec_text, sym_name, node_model)
            ):
                continue

            # Record guard, auth, validation, or class/function decorator name
            if sym_name:
                clean_dec = dec_text.split("(")[0].strip()
                if clean_dec:
                    append_unique(
                        node_model.symbol_decorators.setdefault(sym_name, []),
                        clean_dec,
                    )

    @staticmethod
    def _record_di_matches(text: str, sym_name: str, node_model: CodeNode) -> None:
        for di_match in DI_CALL_RE.finditer(text):
            di_sym = di_match.group(1)
            append_unique(node_model.di_dependencies, di_sym)
            if sym_name:
                append_unique(
                    node_model.symbol_decorators.setdefault(sym_name, []),
                    f"Depends({di_sym})",
                )

    @staticmethod
    def _record_route_decorator(dec_text: str, sym_name: str, node_model: CodeNode) -> bool:
        """Match @app.get("/path") / @router.post("/items") / @bp.route("/x")."""
        route_match = re.match(
            r"^([A-Za-z0-9_]+)\.(get|post|put|delete|patch|options|head|route|api_route)\s*\((.*)\)",
            dec_text,
            re.DOTALL,
        )
        if not route_match:
            return False
        verb = route_match.group(2).upper()
        if verb in ("ROUTE", "API_ROUTE"):
            verb = "HTTP"
        args_str = route_match.group(3)
        path_match = re.search(r"['\"]([^'\"]+)['\"]", args_str)
        route_path = path_match.group(1) if path_match else f"/{sym_name}"
        add_http_route(node_model, verb, route_path, sym_name, f"Handler: {sym_name}")
        return True

    @staticmethod
    def _record_cli_decorator(dec_text: str, sym_name: str, node_model: CodeNode) -> bool:
        """Match Typer/Click @app.command() or @cli.command("name")."""
        cli_match = re.match(r"^([A-Za-z0-9_]+)\.(command|group)\b", dec_text)
        if not (cli_match or dec_text.startswith("command(")):
            return False
        cmd_name = sym_name.replace("_", "-")
        str_arg = re.search(r"^\w+\.\w+\(\s*['\"]([^'\"]+)['\"]", dec_text)
        if str_arg:
            cmd_name = str_arg.group(1)
        node_model.entrypoints.append(
            EntrypointInfo(
                kind=EntrypointKind.CLI_COMMAND,
                name=f"cli:{cmd_name}",
                detail=f"CLI command handler `{sym_name}`",
            )
        )
        return True

    @staticmethod
    def _record_worker_decorator(dec_text: str, sym_name: str, node_model: CodeNode) -> bool:
        """Match Celery / RQ background worker decorators (@app.task, @shared_task)."""
        if not re.search(r"\b(task|shared_task|job)\b", dec_text):
            return False
        node_model.entrypoints.append(
            EntrypointInfo(
                kind=EntrypointKind.BACKGROUND_WORKER,
                name=f"worker:{sym_name}",
                detail=f"Async task `{sym_name}`",
            )
        )
        return True

    def _extract_function_di_params(
        self, fn_node: Node, fn_name: str, source_bytes: bytes, node_model: CodeNode
    ) -> None:
        params_node = fn_node.child_by_field_name("parameters")
        if not params_node:
            return
        self._record_di_matches(node_text(params_node, source_bytes), fn_name, node_model)

    def _extract_first_di_arg(self, args_node: Node, source_bytes: bytes) -> str:
        for child in args_node.children:
            if child.type in ("(", ")", ",", "keyword_argument"):
                continue
            raw = node_text(child, source_bytes).strip()
            target = raw.split("(")[0].strip()
            if re.match(r"^[A-Za-z_][A-Za-z0-9_.]*$", target):
                return target
        return ""

    def _extract_class_fields(self, cls_node: Node, source_bytes: bytes) -> list[str]:
        """Extract deterministic field/attribute signatures from class body and `__init__`."""
        fields: list[str] = []
        seen_names: set[str] = set()
        body = cls_node.child_by_field_name("body")
        if not body:
            return fields

        for stmt in body.children:
            if stmt.type != "expression_statement" or not stmt.children:
                continue
            expr = stmt.children[0]
            left = expr.child_by_field_name("left") if expr.type == "assignment" else None
            if not left or left.type != "identifier":
                continue
            fname = node_text(left, source_bytes).strip()
            if (
                fname
                and not fname.startswith("_")
                and fname not in ("model_config", "Config")
                and fname not in seen_names
            ):
                seen_names.add(fname)
                type_node = expr.child_by_field_name("type")
                if type_node:
                    fields.append(
                        f"{fname}: {' '.join(node_text(type_node, source_bytes).split())}"
                    )
                else:
                    fields.append(fname)

        # Also inspect `def __init__` for `self.<field> = ...` assignments
        for stmt in body.children:
            fn_target = stmt
            if stmt.type == "decorated_definition":
                inner = stmt.child_by_field_name("definition")
                if inner:
                    fn_target = inner
            if fn_target.type != "function_definition":
                continue
            name_node = fn_target.child_by_field_name("name")
            if not name_node or node_text(name_node, source_bytes) != "__init__":
                continue
            self._extract_init_self_fields(fn_target, source_bytes, fields, seen_names)

        return fields

    @staticmethod
    def _extract_init_self_fields(
        fn_target: Node, source_bytes: bytes, fields: list[str], seen_names: set[str]
    ) -> None:
        """Append `self.<field>` assignments from an `__init__` body, typed via annotation or param."""
        param_types: dict[str, str] = {}
        params = fn_target.child_by_field_name("parameters")
        if params:
            for p in params.children:
                if p.type in ("typed_parameter", "typed_default_parameter"):
                    p_type = p.child_by_field_name("type")
                    p_ident = next((c for c in p.children if c.type == "identifier"), None)
                    if p_ident and p_type:
                        param_types[node_text(p_ident, source_bytes).strip()] = " ".join(
                            node_text(p_type, source_bytes).split()
                        )

        init_body = fn_target.child_by_field_name("body")
        if not init_body:
            return
        for sub in walk_tree(init_body):
            left = sub.child_by_field_name("left") if sub.type == "assignment" else None
            if not left or left.type != "attribute":
                continue
            lhs_text = node_text(left, source_bytes).strip()
            if not lhs_text.startswith("self."):
                continue
            attr = lhs_text[5:]
            if attr and "." not in attr and not attr.startswith("_") and attr not in seen_names:
                seen_names.add(attr)
                type_node = sub.child_by_field_name("type")
                if type_node:
                    fields.append(f"{attr}: {' '.join(node_text(type_node, source_bytes).split())}")
                elif attr in param_types:
                    fields.append(f"{attr}: {param_types[attr]}")
                else:
                    fields.append(attr)
