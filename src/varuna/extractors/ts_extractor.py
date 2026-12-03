"""Tree-sitter AST extractor for TypeScript/JavaScript, Express/Fastify routes, and NestJS decorators."""

from __future__ import annotations

import re
from pathlib import Path
from typing import ClassVar

import tree_sitter_typescript as tstypescript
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


def _append_unique(items: list[str], value: str) -> None:
    if value and value not in items:
        items.append(value)


class TypeScriptASTExtractor(BaseASTExtractor):
    """Extracts ESM/CJS imports, type-only imports, DI, class/interface fields, stubs, routes, and decorators."""

    language: ClassVar[Language] = Language.TYPESCRIPT
    extensions: ClassVar[set[str]] = {".ts", ".tsx", ".js", ".jsx", ".mjs"}

    def __init__(self) -> None:
        self._ts_lang = TSLanguage(tstypescript.language_typescript())
        self._tsx_lang = TSLanguage(tstypescript.language_tsx())
        self._ts_parser = Parser(self._ts_lang)
        self._tsx_parser = Parser(self._tsx_lang)

    def extract_file(self, repo_root: Path, file_path: Path) -> CodeNode:
        source_bytes = file_path.read_bytes()
        parser = (
            self._tsx_parser if file_path.suffix.lower() in (".tsx", ".jsx") else self._ts_parser
        )
        tree = parser.parse(source_bytes)
        root = tree.root_node

        rel_posix = file_path.relative_to(repo_root).as_posix()
        mod_id = compute_module_id(repo_root, file_path)
        namespace = infer_directory_namespace(repo_root, file_path)
        loc = len(source_bytes.splitlines())

        node_model = CodeNode(
            id=mod_id,
            name=file_path.stem if file_path.stem != "index" else file_path.parent.name,
            file_path=str(file_path.resolve()),
            relative_path=rel_posix,
            language=Language.TYPESCRIPT,
            directory_namespace=namespace,
            lines_of_code=loc,
        )

        # Pre-pass: attach class/export decorators and class body method decorators accurately
        handled_decorator_ids: set[int] = set()
        for ts_node in walk_tree(root):
            if ts_node.type == "export_statement":
                cls_child = next(
                    (c for c in ts_node.children if c.type == "class_declaration"), None
                )
                if cls_child:
                    decs = [c for c in ts_node.children if c.type == "decorator"]
                    for d in decs:
                        handled_decorator_ids.add(d.id)
                    self._inspect_ts_class(
                        cls_child, decs, source_bytes, node_model, handled_decorator_ids
                    )
            elif ts_node.type == "class_declaration":
                parent = ts_node.parent
                if not (parent and parent.type == "export_statement"):
                    decs = [c for c in ts_node.children if c.type == "decorator"]
                    for d in decs:
                        handled_decorator_ids.add(d.id)
                    self._inspect_ts_class(
                        ts_node, decs, source_bytes, node_model, handled_decorator_ids
                    )

        for ts_node in walk_tree(root):
            ntype = ts_node.type

            if ntype in ("import_statement", "export_statement"):
                self._extract_ts_import_or_export(ts_node, source_bytes, node_model)

            elif ntype == "class_declaration":
                name_node = ts_node.child_by_field_name("name")
                if name_node:
                    cls_name = node_text(name_node, source_bytes)
                    node_model.classes.append(cls_name)
                    node_model.exported_symbols.append(cls_name)
                    node_model.class_fields[cls_name] = self._extract_class_fields(
                        ts_node, source_bytes
                    )

            elif ntype == "interface_declaration":
                name_node = ts_node.child_by_field_name("name")
                if name_node:
                    cls_name = node_text(name_node, source_bytes)
                    node_model.classes.append(cls_name)
                    node_model.exported_symbols.append(cls_name)
                    node_model.class_fields[cls_name] = self._extract_interface_fields(
                        ts_node, source_bytes
                    )

            elif ntype == "type_alias_declaration":
                name_node = ts_node.child_by_field_name("name")
                if name_node:
                    cls_name = node_text(name_node, source_bytes)
                    node_model.classes.append(cls_name)
                    node_model.exported_symbols.append(cls_name)
                    val_node = ts_node.child_by_field_name("value")
                    if val_node and val_node.type == "object_type":
                        node_model.class_fields[cls_name] = self._extract_object_type_fields(
                            val_node, source_bytes
                        )

            elif ntype in ("function_declaration", "method_definition"):
                name_node = ts_node.child_by_field_name("name")
                if name_node:
                    fn_name = node_text(name_node, source_bytes)
                    node_model.functions.append(fn_name)
                    node_model.exported_symbols.append(fn_name)
                    if self._is_hollow_stub_ts_function(ts_node, fn_name, source_bytes):
                        _append_unique(node_model.stub_symbols, fn_name)

            elif ntype == "decorator":
                dec_text = node_text(ts_node, source_bytes).lstrip("@").strip()
                inject_match = re.match(
                    r"^Inject\(\s*['\"`]?([A-Za-z_$][A-Za-z0-9_$.]*)['\"`]?\s*\)", dec_text
                )
                if inject_match:
                    _append_unique(node_model.di_dependencies, inject_match.group(1))

                if ts_node.id not in handled_decorator_ids:
                    verb_match = re.match(
                        r"^(Get|Post|Put|Delete|Patch)\(\s*['\"`]?([^'\"`)]*)['\"`]?\s*\)",
                        dec_text,
                    )
                    if verb_match:
                        verb = verb_match.group(1).upper()
                        sub_path = verb_match.group(2).strip("/")
                        full_path = f"/{sub_path}".rstrip("/") or "/"
                        node_model.routes.append(
                            RouteEndpoint(
                                method=verb,
                                path=full_path,
                                handler_symbol=node_model.name,
                                source_file=node_model.relative_path,
                            )
                        )
                        node_model.entrypoints.append(
                            EntrypointInfo(
                                kind=EntrypointKind.HTTP_ROUTE,
                                name=f"{verb} {full_path}",
                                detail=f"NestJS endpoint in {node_model.name}",
                            )
                        )

            elif ntype == "call_expression":
                fn_node = ts_node.child_by_field_name("function")
                args_node = ts_node.child_by_field_name("arguments")
                if not fn_node:
                    continue
                fn_str = node_text(fn_node, source_bytes).strip()
                node_model.called_symbols.append(fn_str)

                # CommonJS require('...')
                if fn_str == "require" and args_node:
                    arg_text = node_text(args_node, source_bytes)
                    req_match = re.search(r"['\"`]([^'\"`]+)['\"`]", arg_text)
                    if req_match:
                        node_model.raw_imports.append(req_match.group(1))

                # Express / Fastify router.get('/orders', handler)
                express_match = re.match(
                    r"^([A-Za-z0-9_$]+)\.(get|post|put|delete|patch)\b", fn_str
                )
                if express_match and args_node:
                    caller_obj = express_match.group(1).lower()
                    if caller_obj in ("app", "router", "server", "fastify", "api"):
                        verb = express_match.group(2).upper()
                        arg_text = node_text(args_node, source_bytes)
                        path_match = re.search(r"^\(\s*['\"`](/[^'\"`]*)['\"`]", arg_text)
                        if path_match:
                            r_path = path_match.group(1)
                            # Extract middleware/guard identifiers between path and final handler if any
                            arg_parts = [
                                p.strip() for p in arg_text.strip("() \n\t").split(",") if p.strip()
                            ]
                            handler_sym = node_model.name
                            if len(arg_parts) >= 2:
                                last_arg = arg_parts[-1].split("(")[0].strip()
                                if re.match(r"^[A-Za-z_$][A-Za-z0-9_$]*$", last_arg):
                                    handler_sym = last_arg
                                for mid_arg in arg_parts[1:-1]:
                                    clean_mid = mid_arg.split("(")[0].strip()
                                    if re.match(r"^[A-Za-z_$][A-Za-z0-9_$.]*$", clean_mid):
                                        _append_unique(
                                            node_model.symbol_decorators.setdefault(
                                                handler_sym, []
                                            ),
                                            clean_mid,
                                        )
                            node_model.routes.append(
                                RouteEndpoint(
                                    method=verb,
                                    path=r_path,
                                    handler_symbol=handler_sym,
                                    source_file=node_model.relative_path,
                                )
                            )
                            node_model.entrypoints.append(
                                EntrypointInfo(
                                    kind=EntrypointKind.HTTP_ROUTE,
                                    name=f"{verb} {r_path}",
                                    detail=f"Express/Fastify route in {node_model.name}",
                                )
                            )

            elif ntype == "new_expression":
                ctor_node = ts_node.child_by_field_name("constructor")
                if ctor_node:
                    ctor_name = node_text(ctor_node, source_bytes).strip()
                    node_model.referenced_constants.append(ctor_name)
                    if ctor_name in ("Worker", "QueueScheduler"):
                        node_model.entrypoints.append(
                            EntrypointInfo(
                                kind=EntrypointKind.BACKGROUND_WORKER,
                                name=f"worker:{node_model.name}",
                                detail="BullMQ/Node Worker processor",
                            )
                        )

        return node_model

    def _extract_ts_import_or_export(
        self, ts_node: Node, source_bytes: bytes, node_model: CodeNode
    ) -> None:
        source_node = ts_node.child_by_field_name("source")
        if not source_node:
            return
        imp_str = node_text(source_node, source_bytes).strip("\"'`")
        if not imp_str:
            return

        # Check top-level `import type ...` or `export type ...`
        has_top_level_type = any(c.type == "type" for c in ts_node.children)
        if has_top_level_type:
            node_model.type_only_imports.append(imp_str)
            return

        # Inspect import_clause for mixed/all inline `import { type Foo, Bar } from '...'`
        import_clause = next((c for c in ts_node.children if c.type == "import_clause"), None)
        if import_clause:
            has_default_or_ns = any(
                c.type in ("identifier", "namespace_import") for c in import_clause.children
            )
            named_imports = next(
                (c for c in import_clause.children if c.type == "named_imports"), None
            )
            if named_imports:
                specs = [c for c in named_imports.children if c.type == "import_specifier"]
                runtime_syms: list[str] = []
                type_syms: list[str] = []
                for spec in specs:
                    spec_is_type = any(c.type == "type" for c in spec.children)
                    name_n = spec.child_by_field_name("name")
                    sym = node_text(name_n, source_bytes).strip() if name_n else ""
                    if not sym:
                        continue
                    if spec_is_type:
                        type_syms.append(sym)
                    else:
                        runtime_syms.append(sym)

                if specs and not runtime_syms and not has_default_or_ns:
                    node_model.type_only_imports.append(imp_str)
                    for tsym in type_syms:
                        node_model.type_only_imports.append(f"{imp_str}:{tsym}")
                    return

                node_model.raw_imports.append(imp_str)
                for rsym in runtime_syms:
                    node_model.referenced_constants.append(rsym)
                for tsym in type_syms:
                    node_model.type_only_imports.append(f"{imp_str}:{tsym}")
                return

        node_model.raw_imports.append(imp_str)
        stmt_text = node_text(ts_node, source_bytes)
        for ident in re.findall(r"\{\s*([^}]+)\s*\}", stmt_text):
            for part in ident.split(","):
                raw_part = part.strip()
                if raw_part.startswith("type "):
                    continue
                clean_sym = raw_part.split(" as ")[0].strip()
                if clean_sym and clean_sym.isidentifier():
                    node_model.referenced_constants.append(clean_sym)

    def _inspect_ts_class(
        self,
        cls_node: Node,
        cls_decorators: list[Node],
        source_bytes: bytes,
        node_model: CodeNode,
        handled_decorator_ids: set[int],
    ) -> None:
        name_node = cls_node.child_by_field_name("name")
        cls_name = node_text(name_node, source_bytes) if name_node else node_model.name
        controller_prefix = ""
        class_guards: list[str] = []

        for dec in cls_decorators:
            handled_decorator_ids.add(dec.id)
            dec_text = node_text(dec, source_bytes).lstrip("@").strip()
            ctrl_match = re.match(r"^Controller\(\s*['\"`]?([^'\"`)]*)['\"`]?\s*\)", dec_text)
            if ctrl_match:
                controller_prefix = "/" + ctrl_match.group(1).strip("/")
                continue
            clean_dec = dec_text.split("(")[0].strip()
            if clean_dec:
                _append_unique(node_model.symbol_decorators.setdefault(cls_name, []), clean_dec)
                if clean_dec not in ("Injectable", "Module"):
                    class_guards.append(clean_dec)

        body = cls_node.child_by_field_name("body")
        if not body:
            return

        pending_decs: list[Node] = []
        for child in body.children:
            if child.type == "decorator":
                pending_decs.append(child)
                handled_decorator_ids.add(child.id)
                continue

            if child.type == "method_definition":
                m_name_node = child.child_by_field_name("name")
                m_name = node_text(m_name_node, source_bytes) if m_name_node else cls_name

                # Check NestJS constructor parameter DI
                if m_name == "constructor":
                    self._extract_constructor_di(child, source_bytes, node_model)

                for dec in pending_decs:
                    dec_text = node_text(dec, source_bytes).lstrip("@").strip()
                    verb_match = re.match(
                        r"^(Get|Post|Put|Delete|Patch)\(\s*['\"`]?([^'\"`)]*)['\"`]?\s*\)",
                        dec_text,
                    )
                    if verb_match:
                        verb = verb_match.group(1).upper()
                        sub_path = verb_match.group(2).strip("/")
                        full_path = f"{controller_prefix}/{sub_path}".rstrip("/") or "/"
                        if not full_path.startswith("/"):
                            full_path = "/" + full_path
                        node_model.routes.append(
                            RouteEndpoint(
                                method=verb,
                                path=full_path,
                                handler_symbol=m_name,
                                source_file=node_model.relative_path,
                            )
                        )
                        node_model.entrypoints.append(
                            EntrypointInfo(
                                kind=EntrypointKind.HTTP_ROUTE,
                                name=f"{verb} {full_path}",
                                detail=f"NestJS endpoint `{m_name}` in {cls_name}",
                            )
                        )
                        for cg in class_guards:
                            _append_unique(node_model.symbol_decorators.setdefault(m_name, []), cg)
                    else:
                        clean_dec = dec_text.split("(")[0].strip()
                        if clean_dec:
                            _append_unique(
                                node_model.symbol_decorators.setdefault(m_name, []), clean_dec
                            )
                pending_decs.clear()
            elif child.type not in ("comment", ";"):
                pending_decs.clear()

    def _extract_constructor_di(
        self, ctor_method: Node, source_bytes: bytes, node_model: CodeNode
    ) -> None:
        params = ctor_method.child_by_field_name("parameters")
        if not params:
            return
        for p in params.children:
            if p.type in ("required_parameter", "optional_parameter"):
                has_acc = any(c.type == "accessibility_modifier" for c in p.children)
                type_ann = p.child_by_field_name("type")
                if has_acc and type_ann:
                    raw_t = node_text(type_ann, source_bytes).lstrip(":").strip()
                    if re.match(r"^[A-Z][A-Za-z0-9_$]*$", raw_t):
                        _append_unique(node_model.di_dependencies, raw_t)

    def _extract_class_fields(self, cls_node: Node, source_bytes: bytes) -> list[str]:
        fields: list[str] = []
        seen: set[str] = set()
        body = cls_node.child_by_field_name("body")
        if not body:
            return fields
        for child in body.children:
            if child.type in ("public_field_definition", "field_definition"):
                prop_n = child.child_by_field_name("name")
                type_n = child.child_by_field_name("type")
                if prop_n:
                    fname = node_text(prop_n, source_bytes).strip()
                    if fname and not fname.startswith("#") and fname not in seen:
                        seen.add(fname)
                        if type_n:
                            t_str = node_text(type_n, source_bytes).lstrip(":").strip()
                            fields.append(f"{fname}: {t_str}")
                        else:
                            fields.append(fname)
            elif child.type == "method_definition":
                m_name = child.child_by_field_name("name")
                if m_name and node_text(m_name, source_bytes) == "constructor":
                    params = child.child_by_field_name("parameters")
                    if params:
                        for p in params.children:
                            if p.type in ("required_parameter", "optional_parameter") and any(
                                c.type == "accessibility_modifier" for c in p.children
                            ):
                                pat = p.child_by_field_name("pattern")
                                type_n = p.child_by_field_name("type")
                                if pat:
                                    fname = node_text(pat, source_bytes).strip()
                                    if fname and fname not in seen:
                                        seen.add(fname)
                                        if type_n:
                                            t_str = (
                                                node_text(type_n, source_bytes).lstrip(":").strip()
                                            )
                                            fields.append(f"{fname}: {t_str}")
                                        else:
                                            fields.append(fname)
        return fields

    def _extract_interface_fields(self, iface_node: Node, source_bytes: bytes) -> list[str]:
        body = iface_node.child_by_field_name("body")
        if not body:
            return []
        return self._extract_object_type_fields(body, source_bytes)

    def _extract_object_type_fields(self, body_node: Node, source_bytes: bytes) -> list[str]:
        fields: list[str] = []
        for child in body_node.children:
            if child.type == "property_signature":
                name_n = child.child_by_field_name("name")
                type_n = child.child_by_field_name("type")
                is_opt = any(c.type == "?" for c in child.children)
                if name_n:
                    fname = node_text(name_n, source_bytes).strip()
                    opt_mark = "?" if is_opt else ""
                    if type_n:
                        t_str = node_text(type_n, source_bytes).lstrip(":").strip()
                        fields.append(f"{fname}{opt_mark}: {t_str}")
                    else:
                        fields.append(f"{fname}{opt_mark}")
        return fields

    def _is_hollow_stub_ts_function(self, fn_node: Node, fn_name: str, source_bytes: bytes) -> bool:
        if fn_name == "constructor":
            return False
        body = fn_node.child_by_field_name("body")
        if not body:
            return False
        stmts = [c for c in body.children if c.type not in ("{", "}", "comment", ";")]
        if not stmts:
            return True
        if len(stmts) == 1 and stmts[0].type == "throw_statement":
            txt = node_text(stmts[0], source_bytes).lower()
            if "not implemented" in txt or "notimplemented" in txt or "todo" in txt:
                return True
        return False
