"""Typer + Rich CLI entrypoint for Project Varuna."""

from __future__ import annotations

import logging
from pathlib import Path

import typer

from varuna.app.console_render import (
    console,
    print_compiled_policy,
    print_console_summary,
    print_diff_console_summary,
)
from varuna.app.pipeline import run_analysis, run_diff
from varuna.diff.git_loader import GitDiffError
from varuna.diff.skill_installer import (
    SkillAgentTarget,
    SkillInstallScope,
    install_varuna_skill,
)
from varuna.emitters import OutputEngine
from varuna.emitters.likec4_emitter import emit_likec4_dsl
from varuna.emitters.report_emitter import emit_markdown_report
from varuna.emitters.structurizr_emitter import emit_structurizr_dsl
from varuna.enrichment.llm_agent import compile_diagram_to_policy
from varuna.models.diff_schema import FailOnThreshold, ViewLens

__all__ = ["app", "console", "run_analysis", "run_diff"]

app = typer.Typer(
    name="varuna",
    help="Project Varuna: Automated C4 Architecture & Modularity Discovery Engine + Visual Changeset Diff.",
    add_completion=False,
)
logger = logging.getLogger(__name__)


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

    print_console_summary(result, c4_file, report_file, structurizr_file)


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
    print_console_summary(result, None, None)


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
        help=(
            "Explicit baseline git ref (defaults to 'HEAD' for working-tree diff). "
            "Compared from its merge-base with the head, like a PR; pass 'A..B' for a two-dot diff."
        ),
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
        help=(
            "Exit with code 2 if the alignment verdict or fitness gate meets or worsens the threshold: "
            "'deviated' (DEVIATED or CRITICAL_VIOLATION) or 'drifting' (anything but ALIGNED + PASS)."
        ),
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

    print_diff_console_summary(diff_result, artifacts, view=view)

    if diff_result.alignment.breaches(fail_on):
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

    print_compiled_policy(image_path, output, policy)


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


if __name__ == "__main__":
    app()
