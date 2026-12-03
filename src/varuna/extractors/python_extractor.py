"""Tree-sitter AST extractor for Python source code, FastAPI/Flask/Django routes, and Typer/Click CLIs."""

from __future__ import annotations

import re
from pathlib import Path
from typing import ClassVar

import tree_sitter_python as tspython
from tree_sitter import Language as TSLanguage
from tree_sitter import Node, Parser

from varuna.extractors.base import (
    BaseASTExtractor,
    compute_module_id,
    infer_directory_namespace,
    node_text,
    walk_tree,
)
from varuna.models.graph_schema import (
    CodeNode,
    EntrypointInfo,
    EntrypointKind,
    Language,
    RouteEndpoint,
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
DI_CALL_NAMES: set[str] = {
    "Depends",
    "fastapi.Depends",
    "Security",
    "fastapi.Security",
    "Inject",
}
NON_STUB_DECORATORS: set[str] = {
    "abstractmethod",
    "abc.abstractmethod",
    "overload",
    "typing.overload",
}


def _append_unique(items: list[str], value: str) -> None:
    if value and value not in items:
        items.append(value)


class PythonASTExtractor(BaseASTExtractor):
    """Extracts imports, classes, fields, stubs, DI, decorators, call sites, routes, and CLIs from Python files."""

    language: ClassVar[Language] = Language.PYTHON
    extensions: ClassVar[set[str]] = {".py"}

    def __init__(self) -> None:
        self._ts_lang = TSLanguage(tspython.language())
        self._parser = Parser(self._ts_lang)

    def extract_file(self, repo_root: Path, file_path: Path) -> CodeNode:
        source_bytes = file_path.read_bytes()
        tree = self._parser.parse(source_bytes)
        root = tree.root_node

        rel_posix = file_path.relative_to(repo_root).as_posix()
        mod_id = compute_module_id(repo_root, file_path)
        namespace = infer_directory_namespace(repo_root, file_path)
        loc = len(source_bytes.splitlines())

        node_model = CodeNode(
            id=mod_id,
            name=file_path.stem if file_path.stem != "__init__" else file_path.parent.name,
            file_path=str(file_path.resolve()),
            relative_path=rel_posix,
            language=Language.PYTHON,
            directory_namespace=namespace,
            lines_of_code=loc,
        )

        # Extract module docstring if first statement is an expression_statement with a string
        if root.children:
            first_stmt = root.children[0]
            if first_stmt.type == "expression_statement" and first_stmt.children:
                expr = first_stmt.children[0]
                if expr.type == "string":
                    raw_doc = node_text(expr, source_bytes).strip("\"' \n\t")
                    node_model.docstring = raw_doc.splitlines()[0] if raw_doc else ""

        # Identify `if TYPE_CHECKING:` consequence byte spans so type-only imports are isolated
        type_checking_spans: list[tuple[int, int]] = []
        for ts_node in walk_tree(root):
            if ts_node.type == "if_statement":
                cond = ts_node.child_by_field_name("condition")
                consequence = ts_node.child_by_field_name("consequence")
                if cond and consequence:
                    cond_str = node_text(cond, source_bytes).strip()
                    if re.match(r"^(typing\.)?TYPE_CHECKING$", cond_str):
                        type_checking_spans.append((consequence.start_byte, consequence.end_byte))

        def in_type_checking(n: Node) -> bool:
            return any(
                start <= n.start_byte and n.end_byte <= end for start, end in type_checking_spans
            )

        # First pass for decorated definitions so symbol_decorators are populated before stub checks
        for ts_node in walk_tree(root):
            if ts_node.type == "decorated_definition" and not in_type_checking(ts_node):
                self._inspect_decorated_definition(ts_node, source_bytes, node_model)

        for ts_node in walk_tree(root):
            ntype = ts_node.type
            is_tc = in_type_checking(ts_node)

            if ntype == "import_statement":
                target_list = node_model.type_only_imports if is_tc else node_model.raw_imports
                for child in ts_node.children:
                    if child.type == "dotted_name":
                        imp = node_text(child, source_bytes).strip()
                        target_list.append(imp)
                    elif child.type == "aliased_import":
                        name_node = child.child_by_field_name("name")
                        if name_node:
                            target_list.append(node_text(name_node, source_bytes).strip())

            elif ntype == "import_from_statement":
                module_name_node = ts_node.child_by_field_name("module_name")
                base_mod = (
                    node_text(module_name_node, source_bytes).strip() if module_name_node else ""
                )
                imported_syms: list[str] = []
                for child in ts_node.children:
                    if child.type == "dotted_name" and child != module_name_node:
                        imported_syms.append(node_text(child, source_bytes).strip())
                    elif child.type == "aliased_import":
                        orig = child.child_by_field_name("name")
                        if orig:
                            imported_syms.append(node_text(orig, source_bytes).strip())

                # Treat `from typing import TYPE_CHECKING` (solely importing TYPE_CHECKING) as type-only
                is_pure_tc_guard_import = base_mod == "typing" and imported_syms == [
                    "TYPE_CHECKING"
                ]
                if is_tc or is_pure_tc_guard_import:
                    if base_mod:
                        node_model.type_only_imports.append(base_mod)
                    for sym in imported_syms:
                        if base_mod:
                            node_model.type_only_imports.append(f"{base_mod}.{sym}")
                        else:
                            node_model.type_only_imports.append(sym)
                else:
                    if base_mod:
                        node_model.raw_imports.append(base_mod)
                    for sym in imported_syms:
                        if base_mod:
                            node_model.raw_imports.append(f"{base_mod}.{sym}")
                        node_model.referenced_constants.append(sym)

            elif ntype == "class_definition" and not is_tc:
                name_node = ts_node.child_by_field_name("name")
                cls_name = node_text(name_node, source_bytes) if name_node else ""
                if cls_name:
                    node_model.classes.append(cls_name)
                    if not cls_name.startswith("_"):
                        node_model.exported_symbols.append(cls_name)
                    node_model.class_fields[cls_name] = self._extract_class_fields(
                        ts_node, source_bytes
                    )
                superclasses = ts_node.child_by_field_name("superclasses")
                if superclasses:
                    for arg in superclasses.children:
                        if arg.type in ("identifier", "attribute"):
                            parent_name = node_text(arg, source_bytes)
                            node_model.mixins_and_parents.append(parent_name)

            elif ntype == "function_definition" and not is_tc:
                name_node = ts_node.child_by_field_name("name")
                if name_node:
                    fn_name = node_text(name_node, source_bytes)
                    node_model.functions.append(fn_name)
                    if not fn_name.startswith("_"):
                        node_model.exported_symbols.append(fn_name)
                    self._extract_function_di_params(ts_node, fn_name, source_bytes, node_model)
                    if self._is_hollow_stub_function(ts_node, fn_name, source_bytes, node_model):
                        _append_unique(node_model.stub_symbols, fn_name)

            elif ntype == "call" and not is_tc:
                fn_node = ts_node.child_by_field_name("function")
                args_node = ts_node.child_by_field_name("arguments")
                if fn_node:
                    called = node_text(fn_node, source_bytes).strip()
                    if called in DI_CALL_NAMES and args_node:
                        di_target = self._extract_first_di_arg(args_node, source_bytes)
                        if di_target:
                            _append_unique(node_model.di_dependencies, di_target)
                    elif called and len(called) < 80:
                        node_model.called_symbols.append(called)

            elif ntype == "if_statement" and not is_tc:
                cond = ts_node.child_by_field_name("condition")
                if cond and re.match(
                    r"^__name__\s*==\s*['\"]__main__['\"]$",
                    node_text(cond, source_bytes).strip(),
                ):
                    node_model.entrypoints.append(
                        EntrypointInfo(
                            kind=EntrypointKind.CLI_COMMAND,
                            name=f"python -m {mod_id}",
                            detail="Main module execution block",
                        )
                    )

        return node_model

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
            for di_match in re.finditer(
                r"\b(?:fastapi\.)?(?:Depends|Security|Inject)\(\s*([A-Za-z_][A-Za-z0-9_.]*)",
                dec_text,
            ):
                di_sym = di_match.group(1)
                _append_unique(node_model.di_dependencies, di_sym)
                if sym_name:
                    _append_unique(
                        node_model.symbol_decorators.setdefault(sym_name, []),
                        f"Depends({di_sym})",
                    )

            # Match @app.get("/path") / @router.post("/items") / @bp.route("/x")
            route_match = re.match(
                r"^([A-Za-z0-9_]+)\.(get|post|put|delete|patch|options|head|route|api_route)\s*\((.*)\)",
                dec_text,
                re.DOTALL,
            )
            if route_match:
                verb = route_match.group(2).upper()
                if verb in ("ROUTE", "API_ROUTE"):
                    verb = "HTTP"
                args_str = route_match.group(3)
                path_match = re.search(r"['\"]([^'\"]+)['\"]", args_str)
                route_path = path_match.group(1) if path_match else f"/{sym_name}"
                node_model.routes.append(
                    RouteEndpoint(
                        method=verb,
                        path=route_path,
                        handler_symbol=sym_name,
                        source_file=node_model.relative_path,
                    )
                )
                node_model.entrypoints.append(
                    EntrypointInfo(
                        kind=EntrypointKind.HTTP_ROUTE,
                        name=f"{verb} {route_path}",
                        detail=f"Handler: {sym_name}",
                    )
                )
                continue

            # Match Typer/Click @app.command() or @cli.command("name")
            cli_match = re.match(r"^([A-Za-z0-9_]+)\.(command|group)\b", dec_text)
            if cli_match or dec_text.startswith("command("):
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
                continue

            # Match Celery / RQ background worker decorators (@app.task, @shared_task)
            worker_match = re.search(r"\b(task|shared_task|job)\b", dec_text)
            if worker_match:
                node_model.entrypoints.append(
                    EntrypointInfo(
                        kind=EntrypointKind.BACKGROUND_WORKER,
                        name=f"worker:{sym_name}",
                        detail=f"Async task `{sym_name}`",
                    )
                )
                continue

            # Record guard, auth, validation, or class/function decorator name
            if sym_name:
                clean_dec = dec_text.split("(")[0].strip()
                if clean_dec:
                    _append_unique(
                        node_model.symbol_decorators.setdefault(sym_name, []),
                        clean_dec,
                    )

    def _extract_function_di_params(
        self, fn_node: Node, fn_name: str, source_bytes: bytes, node_model: CodeNode
    ) -> None:
        params_node = fn_node.child_by_field_name("parameters")
        if not params_node:
            return
        params_text = node_text(params_node, source_bytes)
        for di_match in re.finditer(
            r"\b(?:fastapi\.)?(?:Depends|Security|Inject)\(\s*([A-Za-z_][A-Za-z0-9_.]*)",
            params_text,
        ):
            di_sym = di_match.group(1)
            _append_unique(node_model.di_dependencies, di_sym)
            if fn_name:
                _append_unique(
                    node_model.symbol_decorators.setdefault(fn_name, []),
                    f"Depends({di_sym})",
                )

    def _extract_first_di_arg(self, args_node: Node, source_bytes: bytes) -> str:
        for child in args_node.children:
            if child.type in ("(", ")", ","):
                continue
            if child.type == "keyword_argument":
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
            if stmt.type == "expression_statement" and stmt.children:
                expr = stmt.children[0]
                if expr.type == "assignment":
                    left = expr.child_by_field_name("left")
                    type_node = expr.child_by_field_name("type")
                    if left and left.type == "identifier":
                        fname = node_text(left, source_bytes).strip()
                        if (
                            fname
                            and not fname.startswith("_")
                            and fname not in ("model_config", "Config")
                            and fname not in seen_names
                        ):
                            seen_names.add(fname)
                            if type_node:
                                t_str = " ".join(node_text(type_node, source_bytes).split())
                                fields.append(f"{fname}: {t_str}")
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
                continue
            for sub in walk_tree(init_body):
                if sub.type == "assignment":
                    left = sub.child_by_field_name("left")
                    type_node = sub.child_by_field_name("type")
                    if left and left.type == "attribute":
                        lhs_text = node_text(left, source_bytes).strip()
                        if lhs_text.startswith("self."):
                            attr = lhs_text[5:]
                            if (
                                attr
                                and "." not in attr
                                and not attr.startswith("_")
                                and attr not in seen_names
                            ):
                                seen_names.add(attr)
                                if type_node:
                                    t_str = " ".join(node_text(type_node, source_bytes).split())
                                    fields.append(f"{attr}: {t_str}")
                                elif attr in param_types:
                                    fields.append(f"{attr}: {param_types[attr]}")
                                else:
                                    fields.append(attr)

        return fields

    def _is_hollow_stub_function(
        self, fn_node: Node, fn_name: str, source_bytes: bytes, node_model: CodeNode
    ) -> bool:
        """Return True if function/method body contains only docstring, pass, `...`, or `raise NotImplementedError`."""
        if fn_name.startswith("__") and fn_name.endswith("__"):
            return False
        decs = node_model.symbol_decorators.get(fn_name, [])
        if any(d in NON_STUB_DECORATORS or d.endswith(".abstractmethod") for d in decs):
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
