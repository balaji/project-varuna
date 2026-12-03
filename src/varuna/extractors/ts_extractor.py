"""Tree-sitter AST extractor for TypeScript/JavaScript, Express/Fastify routes, and NestJS decorators."""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path
from typing import ClassVar

import tree_sitter_typescript as tstypescript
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
from varuna.extractors.stubs import is_hollow_stub_ts_function
from varuna.models.graph_schema import (
    CodeNode,
    EntrypointInfo,
    EntrypointKind,
    Language,
)

# NestJS method decorators: `@Get()`, `@Post('checkout')`, `@Delete(':id')`
NEST_VERB_DECORATOR_RE = re.compile(
    r"^(Get|Post|Put|Delete|Patch)\(\s*['\"`]?([^'\"`)]*)['\"`]?\s*\)"
)
NEST_INJECT_DECORATOR_RE = re.compile(r"^Inject\(\s*['\"`]?([A-Za-z_$][A-Za-z0-9_$.]*)['\"`]?\s*\)")


def _typed_field(fname: str, owner: Node, source_bytes: bytes) -> str:
    """Format `name: Type` from the owner node's `type` annotation, or the bare name."""
    type_n = owner.child_by_field_name("type")
    if not type_n:
        return fname
    return f"{fname}: {node_text(type_n, source_bytes).lstrip(':').strip()}"


def _parameter_properties(ctor_method: Node) -> list[Node]:
    """Constructor params with an accessibility modifier (`private repo: Repo`)."""
    params = ctor_method.child_by_field_name("parameters")
    return [
        p
        for p in (params.children if params else [])
        if p.type in ("required_parameter", "optional_parameter")
        and any(c.type == "accessibility_modifier" for c in p.children)
    ]


# Per-node-type handler: (ts_node, source_bytes, node_model, decorator ids handled by class pass)
_NodeHandler = Callable[[Node, bytes, CodeNode, set[int]], None]


class TypeScriptASTExtractor(BaseASTExtractor):
    """Extracts ESM/CJS imports, type-only imports, DI, class/interface fields, stubs, routes, and decorators."""

    language: ClassVar[Language] = Language.TYPESCRIPT
    extensions: ClassVar[set[str]] = {".ts", ".tsx", ".js", ".jsx", ".mjs"}

    def __init__(self) -> None:
        self._ts_lang = TSLanguage(tstypescript.language_typescript())
        self._tsx_lang = TSLanguage(tstypescript.language_tsx())
        self._ts_parser = Parser(self._ts_lang)
        self._tsx_parser = Parser(self._tsx_lang)
        self._node_handlers: dict[str, _NodeHandler] = {
            "import_statement": self._handle_import_or_export,
            "export_statement": self._handle_import_or_export,
            "class_declaration": self._handle_type_declaration,
            "interface_declaration": self._handle_type_declaration,
            "type_alias_declaration": self._handle_type_declaration,
            "function_declaration": self._handle_function,
            "method_definition": self._handle_function,
            "decorator": self._handle_decorator,
            "call_expression": self._handle_call_expression,
            "new_expression": self._handle_new_expression,
        }

    def extract_file(self, repo_root: Path, file_path: Path) -> CodeNode:
        source_bytes = file_path.read_bytes()
        parser = (
            self._tsx_parser if file_path.suffix.lower() in (".tsx", ".jsx") else self._ts_parser
        )
        root = parser.parse(source_bytes).root_node

        node_model = CodeNode(
            id=compute_module_id(repo_root, file_path),
            name=file_path.stem if file_path.stem != "index" else file_path.parent.name,
            file_path=str(file_path.resolve()),
            relative_path=file_path.relative_to(repo_root).as_posix(),
            language=Language.TYPESCRIPT,
            directory_namespace=infer_directory_namespace(repo_root, file_path),
            lines_of_code=len(source_bytes.splitlines()),
        )

        handled_decorator_ids = self._inspect_all_classes(root, source_bytes, node_model)

        for ts_node in walk_tree(root):
            handler = self._node_handlers.get(ts_node.type)
            if handler:
                handler(ts_node, source_bytes, node_model, handled_decorator_ids)

        return node_model

    def _inspect_all_classes(
        self, root: Node, source_bytes: bytes, node_model: CodeNode
    ) -> set[int]:
        """Pre-pass: attach class/export decorators and class body method decorators accurately."""
        handled_decorator_ids: set[int] = set()
        for ts_node in walk_tree(root):
            cls_node: Node | None = None
            if ts_node.type == "export_statement":
                # Decorators on `export class` hang off the export statement
                cls_node = next(
                    (c for c in ts_node.children if c.type == "class_declaration"), None
                )
            elif ts_node.type == "class_declaration":
                parent = ts_node.parent
                if not (parent and parent.type == "export_statement"):
                    cls_node = ts_node
            if cls_node:
                decs = [c for c in ts_node.children if c.type == "decorator"]
                for d in decs:
                    handled_decorator_ids.add(d.id)
                self._inspect_ts_class(
                    cls_node, decs, source_bytes, node_model, handled_decorator_ids
                )
        return handled_decorator_ids

    def _handle_type_declaration(
        self, ts_node: Node, source_bytes: bytes, node_model: CodeNode, _handled: set[int]
    ) -> None:
        """Record a class, interface, or type alias name and its field signatures."""
        name_node = ts_node.child_by_field_name("name")
        if not name_node:
            return
        cls_name = node_text(name_node, source_bytes)
        node_model.classes.append(cls_name)
        node_model.exported_symbols.append(cls_name)
        if ts_node.type == "class_declaration":
            node_model.class_fields[cls_name] = self._extract_class_fields(ts_node, source_bytes)
        elif ts_node.type == "interface_declaration":
            body = ts_node.child_by_field_name("body")
            node_model.class_fields[cls_name] = (
                self._extract_object_type_fields(body, source_bytes) if body else []
            )
        else:
            val_node = ts_node.child_by_field_name("value")
            if val_node and val_node.type == "object_type":
                node_model.class_fields[cls_name] = self._extract_object_type_fields(
                    val_node, source_bytes
                )

    def _handle_function(
        self, ts_node: Node, source_bytes: bytes, node_model: CodeNode, _handled: set[int]
    ) -> None:
        name_node = ts_node.child_by_field_name("name")
        if name_node:
            fn_name = node_text(name_node, source_bytes)
            node_model.functions.append(fn_name)
            node_model.exported_symbols.append(fn_name)
            if is_hollow_stub_ts_function(ts_node, fn_name, source_bytes):
                append_unique(node_model.stub_symbols, fn_name)

    def _handle_decorator(
        self, ts_node: Node, source_bytes: bytes, node_model: CodeNode, handled: set[int]
    ) -> None:
        dec_text = node_text(ts_node, source_bytes).lstrip("@").strip()
        inject_match = NEST_INJECT_DECORATOR_RE.match(dec_text)
        if inject_match:
            append_unique(node_model.di_dependencies, inject_match.group(1))

        if ts_node.id in handled:
            return
        verb_match = NEST_VERB_DECORATOR_RE.match(dec_text)
        if verb_match:
            verb = verb_match.group(1).upper()
            sub_path = verb_match.group(2).strip("/")
            full_path = f"/{sub_path}".rstrip("/") or "/"
            detail = f"NestJS endpoint in {node_model.name}"
            add_http_route(node_model, verb, full_path, node_model.name, detail)

    def _handle_call_expression(
        self, ts_node: Node, source_bytes: bytes, node_model: CodeNode, _handled: set[int]
    ) -> None:
        fn_node = ts_node.child_by_field_name("function")
        args_node = ts_node.child_by_field_name("arguments")
        if not fn_node:
            return
        fn_str = node_text(fn_node, source_bytes).strip()
        node_model.called_symbols.append(fn_str)

        # CommonJS require('...')
        if fn_str == "require" and args_node:
            arg_text = node_text(args_node, source_bytes)
            req_match = re.search(r"['\"`]([^'\"`]+)['\"`]", arg_text)
            if req_match:
                node_model.raw_imports.append(req_match.group(1))

        # Express / Fastify router.get('/orders', handler)
        express_match = re.match(r"^([A-Za-z0-9_$]+)\.(get|post|put|delete|patch)\b", fn_str)
        if express_match and args_node:
            caller_obj = express_match.group(1).lower()
            if caller_obj in ("app", "router", "server", "fastify", "api"):
                verb = express_match.group(2).upper()
                self._record_express_route(verb, node_text(args_node, source_bytes), node_model)

    @staticmethod
    def _record_express_route(verb: str, arg_text: str, node_model: CodeNode) -> None:
        path_match = re.search(r"^\(\s*['\"`](/[^'\"`]*)['\"`]", arg_text)
        if not path_match:
            return
        r_path = path_match.group(1)
        # Extract middleware/guard identifiers between path and final handler if any
        arg_parts = [p.strip() for p in arg_text.strip("() \n\t").split(",") if p.strip()]
        handler_sym = node_model.name
        if len(arg_parts) >= 2:
            last_arg = arg_parts[-1].split("(")[0].strip()
            if re.match(r"^[A-Za-z_$][A-Za-z0-9_$]*$", last_arg):
                handler_sym = last_arg
            for mid_arg in arg_parts[1:-1]:
                clean_mid = mid_arg.split("(")[0].strip()
                if re.match(r"^[A-Za-z_$][A-Za-z0-9_$.]*$", clean_mid):
                    append_unique(
                        node_model.symbol_decorators.setdefault(handler_sym, []), clean_mid
                    )
        detail = f"Express/Fastify route in {node_model.name}"
        add_http_route(node_model, verb, r_path, handler_sym, detail)

    def _handle_new_expression(
        self, ts_node: Node, source_bytes: bytes, node_model: CodeNode, _handled: set[int]
    ) -> None:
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

    def _handle_import_or_export(
        self, ts_node: Node, source_bytes: bytes, node_model: CodeNode, _handled: set[int]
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
                append_unique(node_model.symbol_decorators.setdefault(cls_name, []), clean_dec)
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
                    self._apply_method_decorator(
                        dec,
                        m_name,
                        cls_name,
                        controller_prefix,
                        class_guards,
                        source_bytes,
                        node_model,
                    )
                pending_decs.clear()
            elif child.type not in ("comment", ";"):
                pending_decs.clear()

    @staticmethod
    def _apply_method_decorator(
        dec: Node,
        m_name: str,
        cls_name: str,
        controller_prefix: str,
        class_guards: list[str],
        source_bytes: bytes,
        node_model: CodeNode,
    ) -> None:
        """Record a NestJS verb route (inheriting class guards) or a plain method decorator."""
        dec_text = node_text(dec, source_bytes).lstrip("@").strip()
        verb_match = NEST_VERB_DECORATOR_RE.match(dec_text)
        if not verb_match:
            clean_dec = dec_text.split("(")[0].strip()
            if clean_dec:
                append_unique(node_model.symbol_decorators.setdefault(m_name, []), clean_dec)
            return
        verb = verb_match.group(1).upper()
        sub_path = verb_match.group(2).strip("/")
        full_path = f"{controller_prefix}/{sub_path}".rstrip("/") or "/"
        if not full_path.startswith("/"):
            full_path = "/" + full_path
        add_http_route(
            node_model, verb, full_path, m_name, f"NestJS endpoint `{m_name}` in {cls_name}"
        )
        for cg in class_guards:
            append_unique(node_model.symbol_decorators.setdefault(m_name, []), cg)

    def _extract_constructor_di(
        self, ctor_method: Node, source_bytes: bytes, node_model: CodeNode
    ) -> None:
        for p in _parameter_properties(ctor_method):
            type_ann = p.child_by_field_name("type")
            if type_ann:
                raw_t = node_text(type_ann, source_bytes).lstrip(":").strip()
                if re.match(r"^[A-Z][A-Za-z0-9_$]*$", raw_t):
                    append_unique(node_model.di_dependencies, raw_t)

    def _extract_class_fields(self, cls_node: Node, source_bytes: bytes) -> list[str]:
        fields: list[str] = []
        seen: set[str] = set()
        body = cls_node.child_by_field_name("body")
        if not body:
            return fields
        for child in body.children:
            if child.type in ("public_field_definition", "field_definition"):
                prop_n = child.child_by_field_name("name")
                if prop_n:
                    fname = node_text(prop_n, source_bytes).strip()
                    if fname and not fname.startswith("#") and fname not in seen:
                        seen.add(fname)
                        fields.append(_typed_field(fname, child, source_bytes))
                continue
            m_name = (
                child.child_by_field_name("name") if child.type == "method_definition" else None
            )
            if not m_name or node_text(m_name, source_bytes) != "constructor":
                continue
            # Constructor parameter properties (`constructor(private repo: Repo)`) are fields too
            for p in _parameter_properties(child):
                pat = p.child_by_field_name("pattern")
                fname = node_text(pat, source_bytes).strip() if pat else ""
                if fname and fname not in seen:
                    seen.add(fname)
                    fields.append(_typed_field(fname, p, source_bytes))
        return fields

    def _extract_object_type_fields(self, body_node: Node, source_bytes: bytes) -> list[str]:
        fields: list[str] = []
        for child in body_node.children:
            if child.type == "property_signature":
                name_n = child.child_by_field_name("name")
                is_opt = any(c.type == "?" for c in child.children)
                if name_n:
                    fname = node_text(name_n, source_bytes).strip() + ("?" if is_opt else "")
                    fields.append(_typed_field(fname, child, source_bytes))
        return fields
