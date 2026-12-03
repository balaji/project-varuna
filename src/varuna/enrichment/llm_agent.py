"""Optional LLM & Multimodal VLM Gateway for C3 synthesis, behavioral goal verification, and reference-diagram policy compilation."""

from __future__ import annotations

import base64
import json
import logging
import os
from collections.abc import Sequence
from pathlib import Path

import httpx
import yaml

from varuna.enrichment.heuristic_namer import enrich_components_heuristically
from varuna.models.diff_schema import (
    ChangesetDiffResult,
    GoalRequirementItem,
    GoalSource,
    GoalVerdict,
    VarunaPolicy,
)
from varuna.models.graph_schema import C3Component, CodeNode

logger = logging.getLogger(__name__)

SUPPORTED_DIAGRAM_MIME_TYPES: dict[str, str] = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
}


def enrich_components_with_llm(
    components: list[C3Component],
    nodes: dict[str, CodeNode],
    use_llm: bool = False,
) -> bool:
    """
    First applies deterministic heuristic naming, then (if `use_llm=True` and an API key is present)
    invokes an LLM agent with a compact structural digest of discovered components to refine
    component names and architectural descriptions.

    Returns True if LLM synthesis succeeded, False if heuristic fallback was used.
    """
    logger.info(
        "[Stage 4/5] Running deterministic heuristic naming for %d C3 components...",
        len(components),
    )
    enrich_components_heuristically(components, nodes)

    if not use_llm:
        logger.info(
            "[Stage 4/5] LLM enrichment disabled (--no-llm); using heuristic component names."
        )
        return False

    gemini_key, openai_key, anthropic_key = _resolve_api_keys()
    if not (gemini_key or openai_key or anthropic_key):
        logger.info(
            "[Stage 4/5] No LLM API key found in environment; falling back to heuristic component names."
        )
        return False

    digest = []
    for comp in components:
        member_nodes = [nodes[nid] for nid in comp.node_ids if nid in nodes]
        digest.append(
            {
                "id": comp.id,
                "current_name": comp.name,
                "modules": [n.relative_path for n in member_nodes],
                "classes": [c for n in member_nodes for c in n.classes][:8],
                "functions": [
                    f for n in member_nodes for f in n.functions if not f.startswith("_")
                ][:8],
                "routes": [f"{r.method} {r.path}" for r in comp.exposed_routes][:5],
                "entrypoints": [ep.name for ep in comp.entrypoints][:5],
                "docstrings": [n.docstring for n in member_nodes if n.docstring][:3],
            }
        )

    prompt = (
        "You are a Software Architecture Agent analyzing C3 components discovered via graph analysis. "
        "Given the following JSON array of clusters, return ONLY a JSON object mapping each component `id` "
        "to an object with:\n"
        '  `{"name": "<concise 2-4 word C3 component name>", "description": "<1-sentence responsibility>"}`\n\n'
        f"Clusters:\n{json.dumps(digest, indent=2)}"
    )

    try:
        response_mapping = _dispatch_json_llm(prompt, [], gemini_key, openai_key, anthropic_key)
        for comp in components:
            if comp.id in response_mapping:
                item = response_mapping[comp.id]
                if isinstance(item, dict):
                    if item.get("name"):
                        comp.name = str(item["name"]).strip()
                    if item.get("description"):
                        comp.description = str(item["description"]).strip()
        logger.info("[Stage 4/5] LLM component synthesis completed successfully.")
        return True
    except Exception as exc:
        logger.debug(
            "[Stage 4/5] LLM synthesis failed (%s); retaining heuristic component names.", exc
        )
        return False


def compile_diagram_to_policy(
    image_path: Path,
    output_policy_path: Path | None = None,
) -> VarunaPolicy:
    """
    Compile a human-authored target architecture diagram (`.png`, `.jpg`, `.webp`) into a validated
    `VarunaPolicy` (`.varuna.yaml`) via multimodal VLM (Gemini, OpenAI, or Anthropic).

    Extracts top-to-bottom ordered `layers`, explicit `forbid_dependencies`, and `allowed_external_callers`.
    Raises `FileNotFoundError` if `image_path` is missing, `ValueError` for unsupported formats, and
    `RuntimeError` if no multimodal API key is configured.
    """
    resolved_image = image_path.resolve()
    if not resolved_image.is_file():
        raise FileNotFoundError(f"Reference architecture diagram not found: {resolved_image}")

    suffix = resolved_image.suffix.lower()
    mime_type = SUPPORTED_DIAGRAM_MIME_TYPES.get(suffix)
    if mime_type is None:
        supported = ", ".join(sorted(SUPPORTED_DIAGRAM_MIME_TYPES.keys()))
        raise ValueError(
            f"Unsupported diagram format '{suffix}' for '{resolved_image.name}'. Expected one of: {supported}."
        )

    gemini_key, openai_key, anthropic_key = _resolve_api_keys()
    if not (gemini_key or openai_key or anthropic_key):
        raise RuntimeError(
            "No multimodal VLM API key configured. Set GEMINI_API_KEY, OPENAI_API_KEY, or ANTHROPIC_API_KEY "
            "to compile a human-authored architecture diagram into a `.varuna.yaml` policy."
        )

    prompt = (
        "You are a Principal Software Architect compiling a human-authored reference architecture diagram "
        "into an executable `.varuna.yaml` architectural fitness policy.\n"
        "Inspect all layers/tiers (top-to-bottom), container/package boxes, directional call arrows, "
        "forbidden/crossed-out arrows, and external datastores/queues/APIs.\n"
        "Return ONLY a valid JSON object matching this exact schema:\n"
        "{\n"
        '  "version": 1,\n'
        '  "layers": [\n'
        '    {"name": "<layer_tier_name_top_to_bottom>", "namespaces": ["<lowercase_package_or_folder_slug>"]}\n'
        "  ],\n"
        '  "forbid_dependencies": [\n'
        '    {"from": "<source_namespace_or_glob>", "to": "<target_namespace_or_glob>", "severity": "CRITICAL", "reason": "<rule derived from diagram>"}\n'
        "  ],\n"
        '  "allowed_external_callers": {\n'
        '    "<external_system_or_datastore_id>": ["<owning_repository_or_adapter_namespace>"]\n'
        "  },\n"
        '  "thresholds": {\n'
        '    "aligned_min_score": 85.0,\n'
        '    "drifting_min_score": 65.0,\n'
        '    "max_module_fan_out": 8\n'
        "  }\n"
        "}\n"
        "Rules:\n"
        "1. Order `layers` strictly from highest entrypoint tier (index 0, e.g. api/cli/web) down to lowest foundational sink tier (index N-1, e.g. models/schemas).\n"
        "2. Normalize `namespaces` to concise lowercase directory slugs matching box labels in the diagram.\n"
        "3. Include explicit `forbid_dependencies` for leaf foundation layers (`from` lowest sink `to` `*` or higher layers) and any layer-skipping shortcuts disallowed by the diagram."
    )

    b64_img = base64.b64encode(resolved_image.read_bytes()).decode("ascii")
    raw_payload = _dispatch_json_llm(
        prompt,
        [(mime_type, b64_img)],
        gemini_key,
        openai_key,
        anthropic_key,
    )
    policy = VarunaPolicy.model_validate(raw_payload)

    if output_policy_path is not None:
        output_policy_path.parent.mkdir(parents=True, exist_ok=True)
        serialized = yaml.safe_dump(
            policy.model_dump(by_alias=True),
            sort_keys=False,
            allow_unicode=True,
        )
        output_policy_path.write_text(serialized, encoding="utf-8")
        logger.info("Compiled reference diagram %s -> %s", resolved_image.name, output_policy_path)

    return policy


def enrich_diff_with_vlm(
    diff_result: ChangesetDiffResult,
    png_paths: list[Path] | None = None,
    use_llm: bool = False,
) -> bool:
    """
    Optional LLM / VLM semantic goal & summary enrichment (`--llm`):
    Evaluates `goal_evaluation.behavioral_slices` + `goal_text` (and attaches external reference PNGs
    only when explicitly provided in `png_paths`; never asks VLMs to re-OCR Varuna's own generated PNGs
    when `png_paths` is empty).
    Updates `surface_matrix.executive_summary` and `temporal_flow.flow_summary`.
    NEVER modifies `diff_result.alignment.score`, `verdict`, or `fitness_gate`.
    """
    if not use_llm:
        return False

    gemini_key, openai_key, anthropic_key = _resolve_api_keys()
    if not (gemini_key or openai_key or anthropic_key):
        logger.info(
            "No LLM/VLM API key found in environment; retaining deterministic goal & view summaries."
        )
        return False

    encoded_images: list[tuple[str, str]] = []
    for p in png_paths or []:
        if p.is_file():
            mime = SUPPORTED_DIAGRAM_MIME_TYPES.get(p.suffix.lower(), "image/png")
            encoded_images.append((mime, base64.b64encode(p.read_bytes()).decode("ascii")))

    digest = {
        "project": diff_result.project_name,
        "deterministic_alignment": {
            "verdict": diff_result.alignment.verdict.value,
            "fitness_gate": diff_result.alignment.fitness_gate.value,
            "score": diff_result.alignment.score,
            "modularity_delta": diff_result.alignment.modularity_delta,
            "precedent_violations": [
                pv.model_dump() for pv in diff_result.alignment.precedent_violations[:10]
            ],
            "ledger": [
                {
                    "rule_id": i.rule_id,
                    "severity": i.severity,
                    "points": i.points_delta,
                    "description": i.description,
                }
                for i in diff_result.alignment.ledger
            ],
        },
        "goal": {
            "source": diff_result.goal_evaluation.goal_source.value,
            "text": diff_result.goal_evaluation.goal_text,
            "unwired_modules": diff_result.goal_evaluation.unwired_modules,
            "hollow_stubs_detected": diff_result.goal_evaluation.hollow_stubs_detected,
            "behavioral_slices": [
                s.model_dump() for s in diff_result.goal_evaluation.behavioral_slices[:20]
            ],
        },
        "collapsed_mechanical_count": len(diff_result.collapsed_mechanical_modules),
        "surface_changes": [
            sc.model_dump() for sc in diff_result.surface_matrix.surface_changes[:20]
        ],
    }

    visual_instruction = (
        '  "visual_observations": ["<2-4 concrete observations comparing the attached diagram(s) against the behavioral diff>"],\n'
        if encoded_images
        else '  "visual_observations": [],\n'
    )

    prompt = (
        "You are an expert Software Architecture Agent reviewing a deterministic V2 architectural diff digest "
        "and its extracted behavioral evidence slices.\n"
        "IMPORTANT: `alignment.score`, `alignment.verdict`, and `alignment.fitness_gate` are 100% deterministic — "
        "do NOT attempt to alter them. If `hollow_stubs_detected` is non-empty, `goal_verdict` MUST NOT be `ACHIEVED`.\n"
        "Return ONLY a JSON object with this exact schema:\n"
        "{\n"
        '  "goal_verdict": "ACHIEVED" | "PARTIALLY_ACHIEVED" | "NOT_ACHIEVED" | "NO_GOAL_SPECIFIED",\n'
        '  "goal_summary": "<1-2 sentence grounded behavioral verification summary>",\n'
        '  "requirements": [{"requirement": "<sub-goal>", "status": "MET"|"PARTIAL"|"MISSING", "evidence": ["<module_or_symbol>"], "notes": "<brief explanation>"}],\n'
        f"{visual_instruction}"
        '  "executive_summary": "<concise Surface & Layer Matrix executive summary>",\n'
        '  "flow_summary": "<concise Temporal Sequence Flow summary explaining runtime behavior and tainted callers>"\n'
        "}\n\n"
        f"Deterministic V2 Diff Digest:\n{json.dumps(digest, indent=2)}"
    )

    try:
        payload = _dispatch_json_llm(prompt, encoded_images, gemini_key, openai_key, anthropic_key)
        _apply_vlm_enrichment(diff_result, payload)
        return True
    except Exception as exc:
        logger.warning(
            "LLM/VLM synthesis failed (%s); retaining deterministic goal & view summaries.", exc
        )
        return False


def _resolve_api_keys() -> tuple[str | None, str | None, str | None]:
    gemini_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    openai_key = os.environ.get("OPENAI_API_KEY")
    anthropic_key = os.environ.get("ANTHROPIC_API_KEY")
    return gemini_key, openai_key, anthropic_key


def _normalize_images(images: Sequence[str | tuple[str, str]] | None) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for item in images or []:
        if isinstance(item, tuple):
            out.append(item)
        else:
            out.append(("image/png", item))
    return out


def _dispatch_json_llm(
    prompt: str,
    images: Sequence[str | tuple[str, str]],
    gemini_key: str | None,
    openai_key: str | None,
    anthropic_key: str | None,
) -> dict[str, object]:
    norm_imgs = _normalize_images(images)
    if gemini_key:
        logger.info("Invoking Gemini LLM/VLM gateway (%d image(s))...", len(norm_imgs))
        return _call_gemini(gemini_key, prompt, norm_imgs)
    if openai_key:
        logger.info("Invoking OpenAI LLM/VLM gateway (%d image(s))...", len(norm_imgs))
        return _call_openai(openai_key, prompt, norm_imgs)
    logger.info("Invoking Anthropic LLM/VLM gateway (%d image(s))...", len(norm_imgs))
    return _call_anthropic(anthropic_key or "", prompt, norm_imgs)


def _apply_vlm_enrichment(diff_result: ChangesetDiffResult, data: dict[str, object]) -> None:
    ge = diff_result.goal_evaluation
    ge.evaluated_by_llm = True

    if ge.goal_source != GoalSource.NONE:
        raw_v = str(data.get("goal_verdict") or "").upper()
        if raw_v in GoalVerdict.__members__:
            verdict = GoalVerdict[raw_v]
            if ge.hollow_stubs_detected and verdict == GoalVerdict.ACHIEVED:
                verdict = GoalVerdict.PARTIALLY_ACHIEVED
            ge.verdict = verdict
        if data.get("goal_summary"):
            ge.summary = str(data["goal_summary"]).strip()
        raw_reqs = data.get("requirements")
        if isinstance(raw_reqs, list) and raw_reqs:
            parsed_reqs: list[GoalRequirementItem] = []
            for r in raw_reqs:
                if isinstance(r, dict) and r.get("requirement"):
                    st = str(r.get("status", "PARTIAL")).upper()
                    if st not in ("MET", "PARTIAL", "MISSING"):
                        st = "PARTIAL"
                    ev_list = r.get("evidence")
                    parsed_reqs.append(
                        GoalRequirementItem(
                            requirement=str(r["requirement"]),
                            status=st,
                            evidence=[str(x) for x in ev_list] if isinstance(ev_list, list) else [],
                            notes=str(r.get("notes") or ""),
                        )
                    )
            if parsed_reqs:
                ge.requirements = parsed_reqs

    vis_obs = data.get("visual_observations")
    if isinstance(vis_obs, list):
        ge.visual_observations = [str(x).strip() for x in vis_obs if str(x).strip()][:5]

    if data.get("executive_summary"):
        diff_result.surface_matrix.executive_summary = str(data["executive_summary"]).strip()
    if data.get("flow_summary"):
        diff_result.temporal_flow.flow_summary = str(data["flow_summary"]).strip()


def _call_gemini(
    api_key: str,
    prompt: str,
    images: list[tuple[str, str]] | None = None,
) -> dict[str, object]:
    preferred_model = os.environ.get("GEMINI_MODEL", "gemini-flash-latest")
    candidate_models = [preferred_model]
    for fallback in ("gemini-flash-latest", "gemini-3.8-flash", "gemini-2.5-flash"):
        if fallback not in candidate_models:
            candidate_models.append(fallback)

    parts: list[dict[str, object]] = [{"text": prompt}]
    for mime_type, img_b64 in images or []:
        parts.append({"inlineData": {"mimeType": mime_type, "data": img_b64}})

    headers = {"x-goog-api-key": api_key}
    payload = {
        "contents": [{"parts": parts}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.1},
    }
    last_exc: Exception | None = None
    with httpx.Client(timeout=40.0) as client:
        for model in candidate_models:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
            resp = client.post(url, headers=headers, json=payload)
            if resp.status_code == 404:
                last_exc = httpx.HTTPStatusError(
                    f"404 Not Found for model '{model}': {resp.text}",
                    request=resp.request,
                    response=resp,
                )
                continue
            resp.raise_for_status()
            data = resp.json()
            text = data["candidates"][0]["content"]["parts"][0]["text"]
            return json.loads(text)

    if last_exc is not None:
        raise last_exc
    raise RuntimeError("No Gemini model candidates available.")


def _call_openai(
    api_key: str,
    prompt: str,
    images: list[tuple[str, str]] | None = None,
) -> dict[str, object]:
    url = "https://api.openai.com/v1/chat/completions"
    headers = {"Authorization": f"Bearer {api_key}"}
    content: str | list[dict[str, object]]
    if images:
        blocks: list[dict[str, object]] = [{"type": "text", "text": prompt}]
        for mime_type, img_b64 in images:
            blocks.append(
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:{mime_type};base64,{img_b64}"},
                }
            )
        content = blocks
    else:
        content = prompt

    payload = {
        "model": os.environ.get("OPENAI_MODEL", "gpt-4o-mini"),
        "messages": [{"role": "user", "content": content}],
        "response_format": {"type": "json_object"},
        "temperature": 0.1,
    }
    with httpx.Client(timeout=35.0) as client:
        resp = client.post(url, headers=headers, json=payload)
        resp.raise_for_status()
        text = resp.json()["choices"][0]["message"]["content"]
        return json.loads(text)


def _call_anthropic(
    api_key: str,
    prompt: str,
    images: list[tuple[str, str]] | None = None,
) -> dict[str, object]:
    url = "https://api.anthropic.com/v1/messages"
    headers = {
        "x-api-key": api_key,
        "anthropic-version": "2023-06-01",
    }
    content: str | list[dict[str, object]]
    if images:
        blocks: list[dict[str, object]] = []
        for mime_type, img_b64 in images:
            blocks.append(
                {
                    "type": "image",
                    "source": {
                        "type": "base64",
                        "media_type": mime_type,
                        "data": img_b64,
                    },
                }
            )
        blocks.append({"type": "text", "text": prompt})
        content = blocks
    else:
        content = prompt

    payload = {
        "model": os.environ.get("ANTHROPIC_MODEL", "claude-3-5-haiku-latest"),
        "max_tokens": 1500,
        "messages": [{"role": "user", "content": content}],
    }
    with httpx.Client(timeout=35.0) as client:
        resp = client.post(url, headers=headers, json=payload)
        resp.raise_for_status()
        text = resp.json()["content"][0]["text"]
        start = text.find("{")
        end = text.rfind("}")
        return json.loads(text[start : end + 1])
