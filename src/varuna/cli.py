"""Typer + Rich CLI and pipeline orchestrator for Project Varuna."""

from __future__ import annotations

import logging
from pathlib import Path

import typer
from rich.console import Console
from rich.logging import RichHandler
from rich.panel import Panel
from rich.table import Table

from varuna.diff.engine import compute_changeset_diff
from varuna.diff.git_loader import GitDiffError
from varuna.diff.goal_evaluator import evaluate_goal_deterministically
from varuna.diff.skill_installer import (
    SkillAgentTarget,
    SkillInstallScope,
    install_varuna_skill,
)
from varuna.diff.views import populate_architectural_views
from varuna.emitters import OutputEngine
from varuna.emitters.diff_html_emitter import emit_interactive_diff_html
from varuna.emitters.diff_report_emitter import (
    emit_likec4_diff_dsl,
    emit_markdown_diff_report,
)
from varuna.emitters.diff_visual_emitter import (
    emit_scene_svg_and_png,
    render_surface_matrix_svg_and_png,
    render_temporal_flow_svg_and_png,
)
from varuna.emitters.likec4_emitter import emit_likec4_dsl
from varuna.emitters.report_emitter import emit_markdown_report
from varuna.emitters.structurizr_emitter import emit_structurizr_dsl
from varuna.emitters.visual_layout import build_c3_diff_scene, build_c4_blast_radius_scene
from varuna.enrichment.heuristic_namer import enrich_components_heuristically
from varuna.enrichment.llm_agent import (
    compile_diagram_to_policy,
    enrich_components_with_llm,
    enrich_diff_with_vlm,
)
from varuna.graph.builder import GraphBuilder
from varuna.models.diff_schema import (
    AlignmentVerdict,
    ChangesetDiffResult,
    FailOnThreshold,
    FitnessGateStatus,
    ViewLens,
)
from varuna.models.graph_schema import AnalysisResult

app = typer.Typer(
    name="varuna",
    help="Project Varuna: Automated C4 Architecture & Modularity Discovery Engine + Visual Changeset Diff.",
    add_completion=False,
)
console = Console()
logger = logging.getLogger(__name__)


def _configure_logging(verbose: bool) -> None:
    """Configure terminal logging for the `varuna` namespace based on the verbose flag."""
    varuna_logger = logging.getLogger("varuna")
    varuna_logger.handlers.clear()
    varuna_logger.propagate = False

    if verbose:
        handler = RichHandler(
            console=console,
            show_time=False,
            show_path=False,
            markup=True,
            rich_tracebacks=True,
        )
        handler.setFormatter(logging.Formatter("%(message)s"))
        varuna_logger.addHandler(handler)
        varuna_logger.setLevel(logging.DEBUG)
    else:
        varuna_logger.addHandler(logging.NullHandler())
        varuna_logger.setLevel(logging.WARNING)


def run_analysis(
    repo_path: Path,
    openapi_path: Path | None = None,
    resolution: float = 1.0,
    use_llm: bool = False,
    include_tests: bool = False,
    verbose: bool = False,
) -> AnalysisResult:
    """Execute the full Project Varuna 5-stage analysis pipeline on a repository."""
    _configure_logging(verbose=verbose)

    repo_root = repo_path.resolve()
    project_name = repo_root.name

    logger.info(
        "Starting Project Varuna analysis for '%s' at %s (resolution=%.2f, llm=%s, include_tests=%s)",
        project_name,
        repo_root,
        resolution,
        use_llm,
        include_tests,
    )

    builder = GraphBuilder(
        repo_root=repo_root,
        openapi_path=openapi_path,
        include_tests=include_tests,
    )
    (
        _graph,
        nodes,
        edges,
        external_boundaries,
        unmatched_routes,
        utility_sinks,
        topological_entrypoints,
        components,
        modularity_score,
        alignment_score,
        drift_issues,
    ) = builder.analyze_graph(resolution=resolution)

    enrich_components_with_llm(components, nodes, use_llm=use_llm)

    languages_detected = sorted(
        {n.language for n in nodes.values()},
        key=lambda lang: lang.value,
    )

    logger.info(
        "Analysis pipeline finished for '%s': %d modules, %d edges, %d C3 components (Q=%.4f, alignment=%.1f%%).",
        project_name,
        len(nodes),
        len(edges),
        len(components),
        modularity_score,
        alignment_score * 100,
    )

    return AnalysisResult(
        project_name=project_name,
        root_path=str(repo_root),
        languages_detected=languages_detected,
        nodes=nodes,
        edges=edges,
        external_boundaries=external_boundaries,
        utility_sinks=utility_sinks,
        topological_entrypoints=topological_entrypoints,
        components=components,
        unmatched_openapi_routes=unmatched_routes,
        modularity_score=modularity_score,
        namespace_alignment_score=alignment_score,
        drift_issues=drift_issues,
    )


def run_diff(
    repo_path: Path,
    output_dir: Path | None = None,
    ref_spec: str | None = None,
    base_ref: str | None = None,
    head_ref: str | None = None,
    commit: str | None = None,
    pr: str | None = None,
    goal: str | None = None,
    goal_file: Path | None = None,
    policy_path: Path | None = None,
    openapi_path: Path | None = None,
    view: ViewLens = ViewLens.ALL,
    resolution: float = 1.0,
    use_llm: bool = False,
    include_tests: bool = False,
    verbose: bool = False,
) -> tuple[ChangesetDiffResult, dict[str, Path]]:
    """
    Execute the end-to-end deterministic Changeset Architecture Diff v2 pipeline and emit
    Surface/Layer Matrix, Temporal Sequence Flow, C3/C4 SVG/PNG diagrams, interactive HTML,
    LikeC4 diff DSL, Markdown report, and JSON.
    """
    _configure_logging(verbose=verbose)

    diff_result, base_result, head_result, base_graph, head_graph = compute_changeset_diff(
        repo_root=repo_path,
        ref_spec=ref_spec,
        base_ref=base_ref,
        head_ref=head_ref,
        commit=commit,
        pr=pr,
        openapi_path=openapi_path,
        policy_path=policy_path,
        resolution=resolution,
        include_tests=include_tests,
        enrich_fn=enrich_components_heuristically,
    )

    logger.info("[Diff 4/4] Computing architectural views and behavioral goal evaluation...")
    populate_architectural_views(diff_result, base_result, head_result, base_graph, head_graph)
    diff_result.goal_evaluation = evaluate_goal_deterministically(
        diff_result=diff_result,
        base_result=base_result,
        head_result=head_result,
        explicit_goal=goal,
        goal_file=goal_file,
    )

    artifacts: dict[str, Path] = {}
    if output_dir is not None:
        output_dir.mkdir(parents=True, exist_ok=True)

        matrix_svg, matrix_png = render_surface_matrix_svg_and_png(
            diff_result,
            output_dir / "surface-layer-matrix.svg",
            output_dir / "surface-layer-matrix.png",
        )
        flow_svg, flow_png = render_temporal_flow_svg_and_png(
            diff_result,
            output_dir / "temporal-sequence-flow.svg",
            output_dir / "temporal-sequence-flow.png",
        )

        c3_scene = build_c3_diff_scene(diff_result)
        c4_scene = build_c4_blast_radius_scene(diff_result, hop_level=1)

        c3_svg, c3_png = emit_scene_svg_and_png(
            c3_scene,
            output_dir / "c3-diff-map.svg",
            output_dir / "c3-diff-map.png",
        )
        c4_svg, c4_png = emit_scene_svg_and_png(
            c4_scene,
            output_dir / "c4-blast-radius.svg",
            output_dir / "c4-blast-radius.png",
        )

        artifacts["matrix_svg"] = matrix_svg
        artifacts["matrix_png"] = matrix_png
        artifacts["flow_svg"] = flow_svg
        artifacts["flow_png"] = flow_png
        artifacts["c3_svg"] = c3_svg
        artifacts["c3_png"] = c3_png
        artifacts["c4_svg"] = c4_svg
        artifacts["c4_png"] = c4_png

        if use_llm:
            enrich_diff_with_vlm(diff_result, [], use_llm=True)

        html_file = emit_interactive_diff_html(
            diff_result,
            output_dir / "varuna-diff.html",
            default_view=view,
        )
        c4_dsl_file = emit_likec4_diff_dsl(diff_result, output_dir / "architecture-diff.c4")
        md_file = emit_markdown_diff_report(diff_result, output_dir / "varuna-diff.md", view=view)
        json_file = output_dir / "varuna-diff.json"
        json_file.write_text(diff_result.model_dump_json(indent=2), encoding="utf-8")

        artifacts["html"] = html_file
        artifacts["likec4"] = c4_dsl_file
        artifacts["markdown"] = md_file
        artifacts["json"] = json_file

    return diff_result, artifacts


@app.command("analyze")
def analyze_command(
    repo_path: Path = typer.Argument(
        Path("."),
        exists=True,
        file_okay=False,
        dir_okay=True,
        help="Path to the target repository root to analyze.",
    ),
    output_dir: Path = typer.Option(
        Path("./docs/architecture"),
        "--output",
        "-o",
        help="Directory where C4 DSL (.c4 / .dsl) and Markdown modularity reports will be written.",
    ),
    engine: OutputEngine = typer.Option(
        OutputEngine.LIKEC4,
        "--engine",
        "-e",
        case_sensitive=False,
        help="C4 DSL output engine to generate ('likec4', 'structurizr', or 'both').",
    ),
    openapi_path: Path | None = typer.Option(
        None,
        "--openapi",
        help="Optional path to an OpenAPI/Swagger (.yaml/.json) specification.",
    ),
    resolution: float = typer.Option(
        1.0,
        "--resolution",
        "-r",
        help="Louvain community resolution parameter (higher = more granular C3 components).",
    ),
    llm: bool = typer.Option(
        False,
        "--llm/--no-llm",
        help="Enable LLM agent synthesis (uses GEMINI_API_KEY, OPENAI_API_KEY, or ANTHROPIC_API_KEY).",
    ),
    include_tests: bool = typer.Option(
        False,
        "--include-tests",
        help="Include test/spec files in the architecture graph.",
    ),
    emit_json: bool = typer.Option(
        True,
        "--json/--no-json",
        help="Also emit the raw graph & metrics as `varuna-graph.json`.",
    ),
    verbose: bool = typer.Option(
        False,
        "--verbose",
        "-v",
        help="Enable verbose terminal logging of all analysis pipeline steps.",
    ),
) -> None:
    """Analyze a repository and generate LikeC4 (.c4) or Structurizr (.dsl) diagrams and an Architecture Drift report."""
    result = run_analysis(
        repo_path=repo_path,
        openapi_path=openapi_path,
        resolution=resolution,
        use_llm=llm,
        include_tests=include_tests,
        verbose=verbose,
    )

    c4_file: Path | None = None
    structurizr_file: Path | None = None

    if engine in (OutputEngine.LIKEC4, OutputEngine.BOTH):
        logger.info("[Stage 5/5] Emitting LikeC4 DSL to %s...", output_dir / "architecture.c4")
        c4_file = emit_likec4_dsl(result, output_dir / "architecture.c4")

    if engine in (OutputEngine.STRUCTURIZR, OutputEngine.BOTH):
        logger.info("[Stage 5/5] Emitting Structurizr DSL to %s...", output_dir / "workspace.dsl")
        structurizr_file = emit_structurizr_dsl(result, output_dir / "workspace.dsl")

    logger.info(
        "[Stage 5/5] Emitting Markdown drift report to %s...", output_dir / "varuna-report.md"
    )
    report_file = emit_markdown_report(result, output_dir / "varuna-report.md")

    if emit_json:
        json_file = output_dir / "varuna-graph.json"
        logger.info("[Stage 5/5] Writing raw graph JSON to %s...", json_file)
        json_file.write_text(result.model_dump_json(indent=2), encoding="utf-8")

    _print_console_summary(result, c4_file, report_file, structurizr_file)


@app.command("inspect")
def inspect_command(
    repo_path: Path = typer.Argument(
        Path("."),
        exists=True,
        file_okay=False,
        dir_okay=True,
        help="Path to the repository root to inspect in the terminal.",
    ),
    resolution: float = typer.Option(
        1.0,
        "--resolution",
        "-r",
        help="Louvain community resolution parameter.",
    ),
    verbose: bool = typer.Option(
        False,
        "--verbose",
        "-v",
        help="Enable verbose terminal logging of all analysis pipeline steps.",
    ),
) -> None:
    """Inspect a repository's centrality sinks, entrypoints, and Louvain C3 clusters in the terminal."""
    result = run_analysis(repo_path=repo_path, resolution=resolution, verbose=verbose)
    _print_console_summary(result, None, None)


@app.command("diff")
def diff_command(
    repo_path: Path = typer.Argument(
        Path("."),
        exists=True,
        file_okay=False,
        dir_okay=True,
        help="Path to the target Git repository root.",
    ),
    ref_spec: str | None = typer.Argument(
        None,
        help="Optional git ref or range (e.g. 'main...HEAD', 'HEAD~2..HEAD'). Omit to diff HEAD vs working tree.",
    ),
    output_dir: Path = typer.Option(
        Path("./docs/architecture/diff"),
        "--output",
        "-o",
        help="Directory where PNG/SVG visual diffs, interactive HTML, LikeC4, Markdown, and JSON will be written.",
    ),
    base_ref: str | None = typer.Option(
        None,
        "--base",
        "-b",
        help="Explicit baseline git ref (defaults to 'HEAD' for working-tree diff).",
    ),
    head_ref: str | None = typer.Option(
        None,
        "--head",
        help="Explicit head git ref (defaults to live working tree including untracked source files).",
    ),
    commit: str | None = typer.Option(
        None,
        "--commit",
        "-c",
        help="Analyze a single git commit (<sha>~1..<sha>).",
    ),
    pr: str | None = typer.Option(
        None,
        "--pr",
        help="Optional GitHub PR number or URL to pull title/body/refs via `gh pr view`.",
    ),
    goal: str | None = typer.Option(
        None,
        "--goal",
        "-g",
        help="Explicit architectural/feature goal to verify against the changeset.",
    ),
    goal_file: Path | None = typer.Option(
        None,
        "--goal-file",
        help="Path to a Markdown or text file describing the intended goal/plan.",
    ),
    policy_path: Path | None = typer.Option(
        None,
        "--policy",
        help="Optional path to a `.varuna.yaml` architectural policy file.",
    ),
    view: ViewLens = typer.Option(
        ViewLens.ALL,
        "--view",
        "-V",
        case_sensitive=False,
        help="Architectural view focus: 'matrix' (Surface/Layer Matrix), 'flow' (Temporal Sequence Flow), or 'all'.",
    ),
    fail_on: FailOnThreshold = typer.Option(
        FailOnThreshold.NONE,
        "--fail-on",
        case_sensitive=False,
        help="Exit with code 2 if alignment verdict meets or worsens threshold ('deviated' or 'drifting').",
    ),
    openapi_path: Path | None = typer.Option(
        None,
        "--openapi",
        help="Optional path to an OpenAPI/Swagger specification.",
    ),
    resolution: float = typer.Option(
        1.0,
        "--resolution",
        "-r",
        help="Louvain community resolution parameter.",
    ),
    llm: bool = typer.Option(
        False,
        "--llm/--no-llm",
        help="Invoke multimodal VLM/LLM with deterministic behavioral slices for goal & architectural critique.",
    ),
    include_tests: bool = typer.Option(
        False,
        "--include-tests",
        help="Include test/spec files in the architecture graph.",
    ),
    verbose: bool = typer.Option(
        False,
        "--verbose",
        "-v",
        help="Enable verbose terminal logging.",
    ),
) -> None:
    """Deterministically analyze and visually render a changeset's architectural impact, fitness gate, and goal completion."""
    try:
        diff_result, artifacts = run_diff(
            repo_path=repo_path,
            output_dir=output_dir,
            ref_spec=ref_spec,
            base_ref=base_ref,
            head_ref=head_ref,
            commit=commit,
            pr=pr,
            goal=goal,
            goal_file=goal_file,
            policy_path=policy_path,
            openapi_path=openapi_path,
            view=view,
            resolution=resolution,
            use_llm=llm,
            include_tests=include_tests,
            verbose=verbose,
        )
    except GitDiffError as exc:
        console.print(f"[bold red]Git Diff Error:[/bold red] {exc}")
        raise typer.Exit(code=1) from exc

    _print_diff_console_summary(diff_result, artifacts, view=view)

    verdict = diff_result.alignment.verdict
    if fail_on == FailOnThreshold.DEVIATED and verdict == AlignmentVerdict.DEVIATED:
        raise typer.Exit(code=2)
    if fail_on == FailOnThreshold.DRIFTING and verdict in (
        AlignmentVerdict.DRIFTING,
        AlignmentVerdict.DEVIATED,
    ):
        raise typer.Exit(code=2)


@app.command("compile-diagram")
def compile_diagram_command(
    image_path: Path = typer.Argument(
        ...,
        exists=True,
        file_okay=True,
        dir_okay=False,
        help="Path to a human-authored reference architecture diagram image (.png, .jpg, .webp).",
    ),
    output: Path = typer.Option(
        Path(".varuna.yaml"),
        "--output",
        "-o",
        help="Output path for the compiled `.varuna.yaml` architectural policy file.",
    ),
) -> None:
    """Compile a human reference architecture diagram (.png/.jpg/.webp) into a deterministic `.varuna.yaml` policy via VLM."""
    try:
        policy = compile_diagram_to_policy(image_path=image_path, output_policy_path=output)
    except (RuntimeError, ValueError, OSError) as exc:
        console.print(f"[bold red]Diagram Compilation Error:[/bold red] {exc}")
        raise typer.Exit(code=1) from exc

    console.print(
        Panel.fit(
            f"[bold cyan]Project Varuna — Reference Diagram Policy Compiler[/bold cyan]\n"
            f"Source Image: [bold]{image_path}[/bold] -> Policy Output: [underline bold green]{output}[/underline bold green]\n"
            f"Layers Extracted: [bold]{len(policy.layers)}[/bold] | "
            f"Forbidden Dependency Rules: [bold]{len(policy.forbid_dependencies)}[/bold] | "
            f"External Caller Rules: [bold]{len(policy.allowed_external_callers)}[/bold]",
            border_style="green",
        )
    )

    if policy.layers:
        layer_tbl = Table(title="Extracted Architectural Layers (Top -> Bottom)", show_lines=False)
        layer_tbl.add_column("#", justify="right", style="bold")
        layer_tbl.add_column("Layer Name", style="cyan")
        layer_tbl.add_column("Mapped Namespaces", style="green")
        for idx, layer in enumerate(policy.layers, start=1):
            layer_tbl.add_row(str(idx), layer.name, ", ".join(layer.namespaces) or "—")
        console.print(layer_tbl)

    if policy.forbid_dependencies:
        rule_tbl = Table(title="Extracted Forbidden Dependency Rules", show_lines=True)
        rule_tbl.add_column("Severity", style="bold red")
        rule_tbl.add_column("From", style="cyan")
        rule_tbl.add_column("To", style="yellow")
        rule_tbl.add_column("Reason")
        for rule in policy.forbid_dependencies:
            rule_tbl.add_row(
                rule.severity,
                rule.from_namespace,
                rule.to_namespace,
                rule.reason or "—",
            )
        console.print(rule_tbl)


@app.command("install-skill")
def install_skill_command(
    target: SkillAgentTarget = typer.Option(
        SkillAgentTarget.ALL,
        "--target",
        "-t",
        case_sensitive=False,
        help="Coding agent target ('antigravity', 'claude', 'codex', or 'all').",
    ),
    scope: SkillInstallScope = typer.Option(
        SkillInstallScope.WORKSPACE,
        "--scope",
        "-s",
        case_sensitive=False,
        help="Install into 'workspace' (.agents/skills, .claude/skills) or user 'global' config.",
    ),
    workspace_root: Path = typer.Option(
        Path("."),
        "--workspace",
        "-w",
        help="Workspace root directory when `--scope workspace` is used.",
    ),
    dest: Path | None = typer.Option(
        None,
        "--dest",
        help="Optional explicit parent directory override for `varuna-diff/SKILL.md`.",
    ),
) -> None:
    """Install the portable `varuna-diff` VLM Agent Skill (`SKILL.md`) for Antigravity, Claude Code, and Codex."""
    written = install_varuna_skill(
        target=target,
        scope=scope,
        workspace_root=workspace_root,
        dest_override=dest,
    )
    lines = [
        f"[bold green]Installed `{len(written)}` portable `varuna-diff` skill bundle(s):[/bold green]"
    ]
    for p in written:
        lines.append(f"  • [underline]{p}[/underline]")
    console.print("\n".join(lines))


def _print_console_summary(
    result: AnalysisResult,
    c4_file: Path | None,
    report_file: Path | None,
    structurizr_file: Path | None = None,
) -> None:
    langs = ", ".join(lang.value.title() for lang in result.languages_detected) or "None"
    console.print(
        Panel.fit(
            f"[bold cyan]Project Varuna[/bold cyan] — C4 Architecture & Network Science Summary for [bold]{result.project_name}[/bold]\n"
            f"Languages: [green]{langs}[/green] | Modules: [bold]{len(result.nodes)}[/bold] | "
            f"Edges: [bold]{len(result.edges)}[/bold] | "
            f"Modularity Q: [bold yellow]{result.modularity_score:.4f}[/bold yellow] | "
            f"Folder Alignment: [bold magenta]{result.namespace_alignment_score:.1%}[/bold magenta]",
            border_style="cyan",
        )
    )

    if result.utility_sinks:
        sink_table = Table(title="Centrality-Pruned Cross-Cutting Utility Sinks", show_lines=False)
        sink_table.add_column("Module ID", style="cyan")
        sink_table.add_column("In-Deg", justify="right")
        sink_table.add_column("Out-Deg", justify="right")
        sink_table.add_column("PageRank", justify="right", style="yellow")
        sink_table.add_column("Reason", style="dim")
        for sid in result.utility_sinks:
            n = result.nodes[sid]
            sink_table.add_row(
                sid,
                str(n.in_degree),
                str(n.out_degree),
                f"{n.pagerank:.4f}",
                n.utility_reason,
            )
        console.print(sink_table)

    comp_table = Table(title="Louvain-Discovered C3 Architectural Components", show_lines=True)
    comp_table.add_column("Component ID", style="bold green")
    comp_table.add_column("Name", style="bold")
    comp_table.add_column("Technology", style="cyan")
    comp_table.add_column("Modules", justify="right")
    comp_table.add_column("Cohesion", justify="right", style="magenta")
    comp_table.add_column("Depends On (C3)", style="yellow")

    for comp in result.components:
        deps_str = (
            ", ".join(
                f"{dst} (w={w:.1f})" for dst, w in sorted(comp.outbound_component_deps.items())
            )
            or "—"
        )
        comp_table.add_row(
            comp.id,
            comp.name,
            comp.technology,
            str(len(comp.node_ids)),
            f"{comp.internal_cohesion:.0%}",
            deps_str,
        )
    console.print(comp_table)

    if report_file and (c4_file or structurizr_file):
        artifact_lines = ["\n[bold green]Generated Artifacts:[/bold green]"]
        if c4_file:
            artifact_lines.append(f"  • LikeC4 DSL:      [underline]{c4_file}[/underline]")
        if structurizr_file:
            artifact_lines.append(f"  • Structurizr DSL: [underline]{structurizr_file}[/underline]")
        artifact_lines.append(f"  • Drift Report:    [underline]{report_file}[/underline]")
        if c4_file:
            artifact_lines.append(
                f"  • LikeC4 UI:       [dim]npx likec4 start {c4_file.parent.as_posix()}[/dim]"
            )
        if structurizr_file:
            artifact_lines.append(
                f'  • Structurizr UI:  [dim]docker run -it --rm -p 8080:8080 -v "{structurizr_file.parent.resolve().as_posix()}:/usr/local/structurizr" structurizr/stucturizr local[/dim]'
            )
        console.print("\n".join(artifact_lines))


def _print_diff_console_summary(
    diff_result: ChangesetDiffResult,
    artifacts: dict[str, Path],
    view: ViewLens = ViewLens.ALL,
) -> None:
    al = diff_result.alignment
    ge = diff_result.goal_evaluation
    cs = diff_result.changeset

    v_color = (
        "green"
        if al.verdict == AlignmentVerdict.ALIGNED
        else "yellow"
        if al.verdict == AlignmentVerdict.DRIFTING
        else "red"
    )
    fg_color = (
        "green"
        if al.fitness_gate == FitnessGateStatus.PASS
        else "yellow"
        if al.fitness_gate == FitnessGateStatus.NEW_DEVIATION
        else "red"
    )
    ref_txt = f"{cs.base_ref[:12]} -> {'WORKING TREE' if cs.is_working_tree else cs.head_ref[:12]}"
    mech_count = len(diff_result.collapsed_mechanical_modules)

    console.print(
        Panel.fit(
            f"[bold cyan]Project Varuna — Visual Changeset Architecture Diff v2[/bold cyan]: [bold]{diff_result.project_name}[/bold]\n"
            f"Range: [bold]{ref_txt}[/bold] | Changed Modules: [bold]{len(diff_result.changed_module_ids)}[/bold] "
            f"(+{cs.total_lines_added}/-{cs.total_lines_removed} LOC | Collapsed Mechanical: [bold]{mech_count}[/bold])\n"
            f"Fitness Gate: [bold {fg_color}]{al.fitness_gate.value}[/bold {fg_color}] | "
            f"Alignment Verdict: [bold {v_color}]{al.verdict.value} ({al.score:.0f}/100)[/bold {v_color}] | "
            f"Goal Verdict: [bold]{ge.verdict.value}[/bold]\n"
            f"Modularity ΔQ: [yellow]{al.modularity_delta:+.4f}[/yellow] | "
            f"Folder Align Δ: [magenta]{al.folder_alignment_delta:+.1%}[/magenta] | "
            f"Precedent Outliers: [bold]{len(al.precedent_violations)}[/bold]",
            border_style=v_color,
        )
    )

    if al.precedent_violations:
        pv_tbl = Table(
            title="Zero-Config Statistical Precedent & Guard Violations", show_lines=True
        )
        pv_tbl.add_column("Outlier Kind", style="bold red")
        pv_tbl.add_column("Namespace / Subject", style="cyan")
        pv_tbl.add_column("Description")
        for pv in al.precedent_violations:
            ns_subj = (
                f"{pv.source_namespace} -> {pv.target_namespace}"
                if pv.target_namespace
                else f"{pv.source_namespace} ({pv.subject})"
            )
            pv_tbl.add_row(pv.outlier_kind, ns_subj, pv.description)
        console.print(pv_tbl)

    if al.ledger:
        ledger_tbl = Table(title="Deterministic Alignment Scorecard Ledger", show_lines=True)
        ledger_tbl.add_column("Severity", style="bold")
        ledger_tbl.add_column("Rule ID", style="cyan")
        ledger_tbl.add_column("Delta", justify="right")
        ledger_tbl.add_column("Description")
        for item in al.ledger:
            pts = f"{item.points_delta:+.0f}" if item.points_delta < 0 else "BONUS"
            ledger_tbl.add_row(item.severity, item.rule_id, pts, item.description)
        console.print(ledger_tbl)

    if view in (ViewLens.ALL, ViewLens.SURFACE_MATRIX):
        sm = diff_result.surface_matrix
        if sm.executive_summary or sm.layer_order:
            layers_txt = " -> ".join(sm.layer_order) if sm.layer_order else "None"
            console.print(
                Panel(
                    f"[bold]Layer Order:[/bold] {layers_txt}\n"
                    f"[bold]Surface Changes:[/bold] {len(sm.surface_changes)} | "
                    f"[bold]Summary:[/bold] {sm.executive_summary or sm.cycle_and_layer_summary}",
                    title="Surface / Layer Matrix Summary",
                    border_style="cyan",
                )
            )
        if sm.hotspots:
            hs_tbl = Table(title="Architectural Risk Hotspots", show_lines=False)
            hs_tbl.add_column("#", justify="right", style="bold")
            hs_tbl.add_column("Module Path", style="cyan")
            hs_tbl.add_column("Status")
            hs_tbl.add_column("Risk", justify="right", style="bold yellow")
            hs_tbl.add_column("Primary Signals")
            for hs in sm.hotspots[:5]:
                hs_tbl.add_row(
                    str(hs.rank),
                    hs.relative_path,
                    hs.status.value.upper(),
                    f"{hs.risk_score:.0f}/100",
                    "; ".join(hs.reasons[:2]),
                )
            console.print(hs_tbl)

    if view in (ViewLens.ALL, ViewLens.TEMPORAL_FLOW) and diff_result.temporal_flow.traces:
        tr_tbl = Table(title="Temporal Sequence Flow Traces", show_lines=False)
        tr_tbl.add_column("Trigger / Entrypoint", style="green")
        tr_tbl.add_column("Runtime Lifeline Sequence")
        for tr in diff_result.temporal_flow.traces[:4]:
            chain = " -> ".join(f"{st.lifeline_label}:{st.action_label}" for st in tr.steps)
            tr_tbl.add_row(tr.trigger_label, chain or tr.title)
        console.print(tr_tbl)

    if artifacts:
        lines = ["\n[bold green]Generated Visual & Structured Diff Artifacts:[/bold green]"]
        if "html" in artifacts:
            lines.append(f"  • Interactive Explorer:  [underline]{artifacts['html']}[/underline]")
        if "matrix_png" in artifacts:
            lines.append(
                f"  • Surface/Layer Matrix:  [underline]{artifacts['matrix_png']}[/underline]"
            )
        if "flow_png" in artifacts:
            lines.append(
                f"  • Temporal Sequence Flow:[underline]{artifacts['flow_png']}[/underline]"
            )
        if "c3_png" in artifacts:
            lines.append(f"  • C3 Impact Map (PNG):   [underline]{artifacts['c3_png']}[/underline]")
        if "c4_png" in artifacts:
            lines.append(f"  • C4 Blast Radius (PNG): [underline]{artifacts['c4_png']}[/underline]")
        if "markdown" in artifacts:
            lines.append(
                f"  • Markdown PR Report:    [underline]{artifacts['markdown']}[/underline]"
            )
        if "likec4" in artifacts:
            lines.append(f"  • Annotated LikeC4:      [underline]{artifacts['likec4']}[/underline]")
        if "json" in artifacts:
            lines.append(f"  • Machine Diff JSON:     [underline]{artifacts['json']}[/underline]")
        console.print("\n".join(lines))


if __name__ == "__main__":
    app()
