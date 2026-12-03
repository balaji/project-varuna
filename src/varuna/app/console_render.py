"""Rich console, logging setup and rendering of analysis, diff and diagram-compilation summaries."""

from __future__ import annotations

import logging
from pathlib import Path

from rich.console import Console
from rich.logging import RichHandler
from rich.panel import Panel
from rich.table import Table

from varuna.models.diff_schema import (
    AlignmentVerdict,
    ChangesetDiffResult,
    FitnessGateStatus,
    VarunaPolicy,
    ViewLens,
)
from varuna.models.graph_schema import AnalysisResult

console = Console()


def configure_logging(verbose: bool) -> None:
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


_VERDICT_COLORS: dict[AlignmentVerdict, str] = {
    AlignmentVerdict.ALIGNED: "green",
    AlignmentVerdict.DRIFTING: "yellow",
}
_GATE_COLORS: dict[FitnessGateStatus, str] = {
    FitnessGateStatus.PASS: "green",
    FitnessGateStatus.NEW_DEVIATION: "yellow",
}
_DEFAULT_ALERT_COLOR = "red"

# (artifact key, console label) in display order; labels carry their own alignment padding.
_DIFF_ARTIFACT_LABELS: tuple[tuple[str, str], ...] = (
    ("html", "Interactive Explorer:  "),
    ("matrix_png", "Surface/Layer Matrix:  "),
    ("flow_png", "Temporal Sequence Flow:"),
    ("c3_png", "C3 Impact Map (PNG):   "),
    ("c4_png", "C4 Blast Radius (PNG): "),
    ("markdown", "Markdown PR Report:    "),
    ("likec4", "Annotated LikeC4:      "),
    ("json", "Machine Diff JSON:     "),
)


# --------------------------------------------------------------------------- analyze / inspect


def _print_analysis_header(result: AnalysisResult) -> None:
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


def _print_utility_sinks(result: AnalysisResult) -> None:
    if not result.utility_sinks:
        return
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


def _print_components(result: AnalysisResult) -> None:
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


def _print_analysis_artifacts(
    c4_file: Path | None,
    report_file: Path | None,
    structurizr_file: Path | None,
) -> None:
    if not (report_file and (c4_file or structurizr_file)):
        return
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


def print_console_summary(
    result: AnalysisResult,
    c4_file: Path | None,
    report_file: Path | None,
    structurizr_file: Path | None = None,
) -> None:
    """Print the analysis header, utility sinks, C3 components and generated artifacts."""
    _print_analysis_header(result)
    _print_utility_sinks(result)
    _print_components(result)
    _print_analysis_artifacts(c4_file, report_file, structurizr_file)


# --------------------------------------------------------------------------- diff


def _print_diff_header(diff_result: ChangesetDiffResult) -> None:
    al = diff_result.alignment
    ge = diff_result.goal_evaluation
    cs = diff_result.changeset

    v_color = _VERDICT_COLORS.get(al.verdict, _DEFAULT_ALERT_COLOR)
    fg_color = _GATE_COLORS.get(al.fitness_gate, _DEFAULT_ALERT_COLOR)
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


def _print_precedent_violations(diff_result: ChangesetDiffResult) -> None:
    al = diff_result.alignment
    if not al.precedent_violations:
        return
    pv_tbl = Table(title="Zero-Config Statistical Precedent & Guard Violations", show_lines=True)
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


def _print_alignment_ledger(diff_result: ChangesetDiffResult) -> None:
    al = diff_result.alignment
    if not al.ledger:
        return
    ledger_tbl = Table(title="Deterministic Alignment Scorecard Ledger", show_lines=True)
    ledger_tbl.add_column("Severity", style="bold")
    ledger_tbl.add_column("Rule ID", style="cyan")
    ledger_tbl.add_column("Delta", justify="right")
    ledger_tbl.add_column("Description")
    for item in al.ledger:
        pts = f"{item.points_delta:+.0f}" if item.points_delta < 0 else "BONUS"
        ledger_tbl.add_row(item.severity, item.rule_id, pts, item.description)
    console.print(ledger_tbl)


def _print_surface_matrix(diff_result: ChangesetDiffResult) -> None:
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


def _print_temporal_flow(diff_result: ChangesetDiffResult) -> None:
    if not diff_result.temporal_flow.traces:
        return
    tr_tbl = Table(title="Temporal Sequence Flow Traces", show_lines=False)
    tr_tbl.add_column("Trigger / Entrypoint", style="green")
    tr_tbl.add_column("Runtime Lifeline Sequence")
    for tr in diff_result.temporal_flow.traces[:4]:
        chain = " -> ".join(f"{st.lifeline_label}:{st.action_label}" for st in tr.steps)
        tr_tbl.add_row(tr.trigger_label, chain or tr.title)
    console.print(tr_tbl)


def _print_diff_artifacts(artifacts: dict[str, Path]) -> None:
    if not artifacts:
        return
    lines = ["\n[bold green]Generated Visual & Structured Diff Artifacts:[/bold green]"]
    lines.extend(
        f"  • {label}[underline]{artifacts[key]}[/underline]"
        for key, label in _DIFF_ARTIFACT_LABELS
        if key in artifacts
    )
    console.print("\n".join(lines))


def print_diff_console_summary(
    diff_result: ChangesetDiffResult,
    artifacts: dict[str, Path],
    view: ViewLens = ViewLens.ALL,
) -> None:
    """Print the changeset diff header, violation/ledger tables, view sections and artifacts."""
    _print_diff_header(diff_result)
    _print_precedent_violations(diff_result)
    _print_alignment_ledger(diff_result)
    if view in (ViewLens.ALL, ViewLens.SURFACE_MATRIX):
        _print_surface_matrix(diff_result)
    if view in (ViewLens.ALL, ViewLens.TEMPORAL_FLOW):
        _print_temporal_flow(diff_result)
    _print_diff_artifacts(artifacts)


# --------------------------------------------------------------------------- compile-diagram


def print_compiled_policy(image_path: Path, output: Path, policy: VarunaPolicy) -> None:
    """Print the compiled reference-diagram policy summary, layer table and rule table."""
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
