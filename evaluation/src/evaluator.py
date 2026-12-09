"""
Main evaluation orchestrator.

Coordinates:
  1. RAG response collection + inline Claude evaluation (per-question)
  2. Batch metric computations (retrieval, reference, RAGAS, semantic)
  3. Aggregation by question_type and overall
  4. Saving results to JSON (meta audit fields: src/result_audit.py)
"""

from __future__ import annotations

import asyncio
import csv
import json
from collections import defaultdict
from pathlib import Path
from typing import Sequence

from rich.console import Console
from rich.table import Table

from .config import settings
from .models import EvalSample, MetricResult, EvalReport, AggregatedReport, Rationale
from .data_loader import GroundTruthSet, load_gt
from .graph_usage import csv_columns
from .collector import collect_responses
from .id_selection import select_questions
from .provenance import RunContext
from .run_record import CollectionInputs, now_iso
from .result_audit import audit_meta, with_coverage_audit
from .llm.served_models import served_models
from .validity import invalidate_infra_failures

from .metrics.retrieval import compute_retrieval_metrics
from .metrics.ragas_eval import compute_ragas_metrics, expected_metric_names
from .metrics.semantic_similarity import compute_semantic_similarity
from .metrics.coverage_eval import compute_coverage

console = Console()


def _merge_metrics(
    question_ids: list[str],
    *metric_dicts: dict[str, list[MetricResult]],
) -> dict[str, list[MetricResult]]:
    """Merge multiple metric dicts into one per question_id."""
    merged: dict[str, list[MetricResult]] = defaultdict(list)
    for qid in question_ids:
        for md in metric_dicts:
            if qid in md:
                merged[qid].extend(md[qid])
    return dict(merged)


def _family_of(sample: EvalSample) -> str:
    """Diagnostic family; the legacy 100 questions carry no family field in GT."""
    return sample.ground_truth.family or "legacy_head"


def _aggregate(
    samples: list[EvalSample],
    all_metrics: dict[str, list[MetricResult]],
    rationales: dict[str, Rationale] | None = None,
) -> AggregatedReport:
    """Build aggregated report: overall averages, by question_type, by family."""
    # Infrastructure failures (no sources because a retriever raised) are not
    # misses; flag them invalid so the averages below skip them.
    all_metrics = invalidate_infra_failures(samples, all_metrics)

    # Per-sample reports
    reports: list[EvalReport] = []
    for sample in samples:
        report = EvalReport(
            question_id=sample.question_id,
            question_type=sample.question_type,
            family=_family_of(sample),
            metrics=all_metrics.get(sample.question_id, []),
            route_used=sample.route_used,
            strategies_used=sample.strategies_used,
            strategy_errors=sample.strategy_errors,
            intent=sample.intent,
            mode=sample.mode,
            graph_trace=sample.graph_trace,
        )
        if rationales and sample.question_id in rationales:
            report.rationale = rationales[sample.question_id]
        reports.append(report)

    # Collect all metric names
    all_names: set[str] = set()
    for ms in all_metrics.values():
        for m in ms:
            all_names.add(m.name)

    # Overall averages. Skip metrics flagged invalid (e.g. RAGAS timeout) so
    # failed samples do not coerce into 0.0 and drag the mean down.
    overall: dict[str, float] = {}
    for name in sorted(all_names):
        vals = [
            m.value
            for ms in all_metrics.values()
            for m in ms
            if m.name == name and m.valid
        ]
        overall[name] = round(sum(vals) / len(vals), 4) if vals else 0.0

    def _group_averages(groups: dict[str, list[str]]) -> dict[str, dict[str, float]]:
        out: dict[str, dict[str, float]] = {}
        for key, qids in groups.items():
            avgs: dict[str, float] = {}
            for name in sorted(all_names):
                vals = [
                    m.value
                    for qid in qids
                    for m in all_metrics.get(qid, [])
                    if m.name == name and m.valid
                ]
                avgs[name] = round(sum(vals) / len(vals), 4) if vals else 0.0
            out[key] = avgs
        return out

    # By question_type
    type_groups: dict[str, list[str]] = defaultdict(list)
    for sample in samples:
        type_groups[sample.question_type].append(sample.question_id)

    # By diagnostic family (500-question GT; legacy questions grouped as legacy_head)
    family_groups: dict[str, list[str]] = defaultdict(list)
    for sample in samples:
        family_groups[_family_of(sample)].append(sample.question_id)

    return AggregatedReport(
        overall=overall,
        by_type=_group_averages(type_groups),
        by_family=_group_averages(family_groups),
        samples=reports,
    )


def _judge_model_name() -> str:
    """Resolve the configured eval judge model name from the active provider."""
    provider = settings.eval_llm_provider.lower()
    return {
        "claude": settings.eval_claude_model,
        "openai": settings.eval_openai_model,
        "gemini": settings.eval_gemini_model,
        "ollama": settings.eval_ollama_model,
    }.get(provider, provider)


def context_format_summary(samples: list[EvalSample]) -> dict:
    """
    What the LLM judges saw as context. ``generator_blocks`` = header-bearing
    blocks identical to the generator input (backend or rebuilt);
    ``headerless`` = legacy passages; ``mixed`` otherwise. Faithfulness and
    context_recall numbers are only comparable within one format.
    """
    from .context_blocks import CONTEXT_SOURCE_LEGACY, GENERATOR_CONTEXT_SOURCES

    counts: dict[str, int] = defaultdict(int)
    unjudged = 0
    for s in samples:
        if not s.contexts:  # never reaches an LLM judge (RAGAS skips it)
            unjudged += 1
            continue
        counts[s.context_source or CONTEXT_SOURCE_LEGACY] += 1
    kinds = set(counts)
    if not kinds:
        fmt = "none"
    elif kinds <= set(GENERATOR_CONTEXT_SOURCES):
        fmt = "generator_blocks"
    elif kinds == {CONTEXT_SOURCE_LEGACY}:
        fmt = "headerless"
    else:
        fmt = "mixed"
    return {"context_format": fmt, "context_sources": dict(counts), "unjudged_samples": unjudged}


def _build_meta(n_samples: int, samples: list[EvalSample] | None = None) -> dict:
    """Run provenance recorded into evaluation_results.json."""
    from datetime import datetime
    import importlib.metadata

    try:
        ragas_version = importlib.metadata.version("ragas")
    except importlib.metadata.PackageNotFoundError:
        ragas_version = "unknown"

    return {
        "timestamp": datetime.now().astimezone().isoformat(timespec="seconds"),
        "n_samples": n_samples,
        "top_k": settings.top_k,
        "judge_provider": settings.eval_llm_provider,
        "judge_model": _judge_model_name(),
        "ragas_version": ragas_version,
        "results_dir": settings.results_dir.name,
        "faithfulness_strict": settings.eval_faithfulness_strict,
        **context_format_summary(samples or []),
    }


def _save_results(report: AggregatedReport) -> Path:
    """Save evaluation results to JSON."""
    results_dir = settings.results_dir
    results_dir.mkdir(parents=True, exist_ok=True)
    out_path = results_dir / "evaluation_results.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(report.model_dump(), f, ensure_ascii=False, indent=2)
    return out_path


def _print_summary(report: AggregatedReport) -> None:
    """Print a summary table to the console."""
    table = Table(title="Evaluation Summary (Overall Averages)")
    table.add_column("Metric", style="cyan")
    table.add_column("Value", justify="right", style="green")

    for name, value in sorted(report.overall.items()):
        table.add_row(name, f"{value:.4f}")

    console.print(table)

    # By type summary
    if report.by_type:
        type_table = Table(title="Averages by Question Type")
        type_table.add_column("Metric", style="cyan")
        for qtype in sorted(report.by_type.keys()):
            type_table.add_column(qtype, justify="right")

        all_names = set()
        for avgs in report.by_type.values():
            all_names.update(avgs.keys())

        for name in sorted(all_names):
            row = [name]
            for qtype in sorted(report.by_type.keys()):
                val = report.by_type[qtype].get(name, 0.0)
                row.append(f"{val:.4f}")
            type_table.add_row(*row)

        console.print(type_table)

    # By family (key metrics only — 20 families make a full table unreadable)
    if report.by_family:
        key_metrics = [
            n for n in ["verse_recall_at_k", "anchor_coverage_at_k",
                        "answer_coverage", "ragas_answer_correctness"]
            if any(n in avgs for avgs in report.by_family.values())
        ]
        if key_metrics:
            fam_table = Table(title="Key Metrics by Family")
            fam_table.add_column("Family", style="cyan")
            for n in key_metrics:
                fam_table.add_column(n, justify="right")
            for fam in sorted(report.by_family.keys()):
                fam_table.add_row(
                    fam, *(f"{report.by_family[fam].get(n, 0.0):.4f}" for n in key_metrics)
                )
            console.print(fam_table)


async def run_collection(
    ctx: RunContext,
    use_graph: bool | None = None,
    semantic_only: bool = False,
    graph_strategies: list[str] | None = None,
    question_ids: Sequence[str] | None = None,
    ids_file: Path | None = None,
    argv: Sequence[str] | None = None,
) -> tuple[list[EvalSample], dict[str, list[MetricResult]]]:
    """
    Step 1: Collect RAG responses. No LLM judge runs here: the inline
    answer_point_coverage step was removed for cost (inline metrics stay empty).

    Args:
        ctx: The run's GT (its questions are asked) and backend provenance
            (recorded beside the checkpoint).
        use_graph: Per-request override for backend graph retrieval.
            None = use backend RAG_USE_GRAPH env default.
        semantic_only: When True, bypass backend routing / SQL / the
            event_registry lane and run pure semantic retrieval only.
        graph_strategies: Which graph strategies run: any of event_registry, graph_walk, kin_card, kin_read,
            or [].
            None = backend RAG_GRAPH_STRATEGIES default.
        question_ids: Ask only these questions, in GT order (--ids-file).
            None = every GT question; an id the GT lacks raises IdsFileError
            before anything is asked or written.
        ids_file, argv: the --ids-file path and the CLI argv, for run_meta.json v2
            (with ctx.health, the /health body the run was bound to).

    Returns: (samples, inline_metrics)
    """
    questions = select_questions(ctx.gt.items, question_ids)
    console.print(f"[bold]Loaded {len(questions)} of {len(ctx.gt.items)} ground truth "
                  f"questions (GT {ctx.gt.version}).[/bold]")
    inputs = CollectionInputs(argv=tuple(argv or ()), ids_file=ids_file, health=ctx.health)
    return await collect_responses(
        questions, use_graph=use_graph, semantic_only=semantic_only,
        graph_strategies=graph_strategies, provenance=ctx.provenance, inputs=inputs,
    )


def run_evaluation(
    samples: list[EvalSample],
    ctx: RunContext,
    inline_metrics: dict[str, list[MetricResult]] | None = None,
) -> AggregatedReport:
    """
    Step 2: Run batch metrics on collected samples.

    ctx: the GT, build and slot ruler the samples are scored with; its meta
    (data_build_id, gt_version, gt_sha, encoder_fingerprint) goes into the report.
    inline_metrics: kept for signature compatibility; currently unused after
    answer_point_coverage was removed for cost reduction.
    """
    console.print("[bold]Starting batch evaluation pipeline...[/bold]")
    started_at = now_iso()
    served_models.reset()
    question_ids = [s.question_id for s in samples]

    # 1. Retrieval metrics (fast, no LLM)
    console.print("\n[bold cyan]1/4 Retrieval Metrics[/bold cyan]")
    retrieval = compute_retrieval_metrics(samples, k=settings.top_k, ruler=ctx.ruler)

    # 2. Semantic similarity
    console.print("\n[bold cyan]2/4 Semantic Similarity[/bold cyan]")
    semantic = compute_semantic_similarity(samples)

    # 3. RAGAS (LLM judge) - extracts rationales from traces
    console.print("\n[bold cyan]3/4 RAGAS Evaluation[/bold cyan]")
    ragas, rationales = compute_ragas_metrics(samples)

    # 4. Answer coverage (LLM judge) - recall over expected_answer_points
    console.print("\n[bold cyan]4/4 Answer Coverage[/bold cyan]")
    coverage, coverage_outcomes = compute_coverage(samples)

    # Merge all metrics
    all_metrics = _merge_metrics(
        question_ids, retrieval, semantic, ragas, coverage
    )

    # Log rationale statistics
    has_rationales = any(
        r.faithfulness or r.relevance or r.context or r.overall
        for r in rationales.values()
    ) if rationales else False

    if has_rationales:
        console.print("[green]Rationales extracted from RAGAS traces.[/green]")
    else:
        console.print("[yellow]No rationales found in RAGAS traces.[/yellow]")

    # Aggregate (each rationale also carries its question's coverage audit)
    report = _aggregate(samples, all_metrics, with_coverage_audit(rationales, coverage_outcomes))
    report.meta = {**_build_meta(len(samples), samples), **ctx.meta(),
                   **audit_meta(report.samples, started_at, settings.results_dir,
                                expected=[*expected_metric_names(), "answer_coverage"])}
    _print_summary(report)

    # Save
    out_path = _save_results(report)
    console.print(f"\n[bold green]Results saved to {out_path}[/bold green]")

    return report


def load_results() -> AggregatedReport:
    """Load previously saved evaluation results."""
    path = settings.results_dir / "evaluation_results.json"
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    return AggregatedReport(**data)


async def _rebuild_context_blocks(legacy: dict[int, tuple[list, list[str]]]) -> dict[int, list[str]]:
    """Rebuild generator-format context blocks from PostgreSQL for legacy checkpoints (keyed by item position)."""
    from .content_fetcher import fetch_context_blocks, get_pool

    pool = await get_pool()
    try:
        return {
            pos: await fetch_context_blocks(pool, sources, stored_texts=stored)
            for pos, (sources, stored) in legacy.items()
        }
    finally:
        await pool.close()


def dedupe_by_question_id(items: list[dict]) -> tuple[list[dict], list[str]]:
    """Keep the first raw item per question_id (downstream dicts are keyed by it); report the dropped ids."""
    seen: set[str] = set()
    kept: list[dict] = []
    dropped: list[str] = []
    for item in items:
        qid = item["question_id"]
        if qid in seen:
            dropped.append(qid)
            continue
        seen.add(qid)
        kept.append(item)
    return kept, dropped


def _resolve_checkpoint_contexts(
    item: dict, blocks: list[str] | None, rebuilt: list[str] | None,
) -> tuple[list[str], str]:
    """(contexts, context_source) for one raw item; a failed rebuild keeps the stored text."""
    from .context_blocks import (
        CONTEXT_SOURCE_BACKEND, CONTEXT_SOURCE_LEGACY, CONTEXT_SOURCE_REBUILT,
    )

    stored = item.get("contexts", [])
    if blocks is not None:
        return blocks, item.get("context_source") or CONTEXT_SOURCE_BACKEND
    if rebuilt and len(rebuilt) >= len(stored):
        return rebuilt, CONTEXT_SOURCE_REBUILT
    if rebuilt is not None:
        console.print(f"[yellow]{item['question_id']}: rebuild found {len(rebuilt)}/{len(stored)} "
                      "passages; keeping stored headerless contexts[/yellow]")
    return stored, CONTEXT_SOURCE_LEGACY


def load_samples_from_checkpoint(
    rebuild_contexts: bool = False,
    raw_path: Path | None = None,
    only_ids: set[str] | None = None,
    limit: int | None = None,
    gt: GroundTruthSet | None = None,
) -> list[EvalSample]:
    """
    Reconstruct EvalSample list from raw_responses.json + the ground truth
    (``gt``; default: the EVAL_GT_VERSION setting).

    Judge contexts are the generator-format blocks when the checkpoint has
    them. Legacy checkpoints store headerless passages; with
    ``rebuild_contexts`` those are rebuilt (header + text) from PostgreSQL,
    otherwise they are used as stored (and a warning is printed).
    ``only_ids`` / ``limit`` restrict loading (and rebuilding) to those items.
    """
    from .context_blocks import contexts_from_raw_item
    from .models import SourceInfo

    raw_path = raw_path or settings.results_dir / "raw_responses.json"
    if not raw_path.exists():
        raise FileNotFoundError(f"No checkpoint found at {raw_path}")

    with open(raw_path, encoding="utf-8") as f:
        raw_data = json.load(f)

    gt_items = (gt or load_gt()).by_id()

    if limit is not None and limit <= 0:
        raise ValueError(f"limit must be a positive integer, got {limit}")

    items, duplicates = dedupe_by_question_id(raw_data)
    if duplicates:
        console.print(f"[yellow]{len(duplicates)} duplicate question_ids in {raw_path.name} "
                      f"(first occurrence kept): {duplicates[:5]}[/yellow]")

    parsed: list[tuple[dict, list[SourceInfo], list[str] | None]] = []
    for item in items:
        qid = item["question_id"]
        if qid not in gt_items or (only_ids is not None and qid not in only_ids):
            continue
        sources = [SourceInfo(**s) for s in item.get("sources", [])]
        parsed.append((item, sources, contexts_from_raw_item(item)))
    if only_ids:
        missing = only_ids - {item["question_id"] for item, _, _ in parsed}
        if missing:
            console.print(f"[yellow]{len(missing)} requested ids not in checkpoint/ground truth: "
                          f"{sorted(missing)}[/yellow]")
    if limit:
        parsed = parsed[:limit]

    legacy = {
        pos: (sources, item.get("contexts", []))
        for pos, (item, sources, blocks) in enumerate(parsed) if blocks is None and sources
    }
    rebuilt: dict[int, list[str]] = {}
    if legacy and rebuild_contexts:
        console.print(f"[cyan]Rebuilding generator-format contexts for {len(legacy)} legacy samples...[/cyan]")
        rebuilt = asyncio.run(_rebuild_context_blocks(legacy))
    elif legacy:
        console.print(
            f"[yellow]{len(legacy)} samples carry headerless legacy contexts; LLM judges will not "
            "see the generator headers (rebuild_contexts=False).[/yellow]"
        )

    samples = []
    for pos, (item, sources, blocks) in enumerate(parsed):
        qid = item["question_id"]
        gt = gt_items[qid]
        contexts, context_source = _resolve_checkpoint_contexts(item, blocks, rebuilt.get(pos))
        intent = item.get("intent")
        samples.append(EvalSample(
            question_id=qid,
            question=gt.question,
            question_type=gt.question_type,
            rag_answer=item.get("rag_answer", ""),
            contexts=contexts,
            sources=sources,
            context_source=context_source,
            ground_truth=gt,
            reference_answer=gt.reference_answer,
            route_used=item.get("route_used", ""),
            strategies_used=item.get("strategies_used", []),
            strategy_errors=item.get("strategy_errors", {}),
            # null for checkpoints collected before 2026-10-28
            intent=intent if isinstance(intent, dict) else None,
            mode=item.get("mode"),
            graph_trace=item.get("graph_trace"),
        ))

    return samples


def export_csv(report: AggregatedReport) -> Path:
    """Export per-question evaluation results to CSV."""
    results_dir = settings.results_dir
    results_dir.mkdir(parents=True, exist_ok=True)
    out_path = results_dir / "evaluation_results.csv"

    # Collect all metric names across samples
    all_metric_names: list[str] = []
    seen: set[str] = set()
    for sample in report.samples:
        for m in sample.metrics:
            if m.name not in seen:
                all_metric_names.append(m.name)
                seen.add(m.name)

    # intent_type / mode (2026-10-28), then the graph columns (2026-11-02), go last so every
    # earlier column keeps its position.
    fieldnames = [
        "question_id", "question_type", "family", "route_used", "strategies_used",
    ] + all_metric_names + ["intent_type", "mode", "graph_ops", "graph_max_hops"]

    with open(out_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for sample in report.samples:
            # Invalid metrics (infra failure, judge timeout) are left blank,
            # matching the averages that skip them.
            metric_map = {m.name: m.value if m.valid else "" for m in sample.metrics}
            row = {
                "question_id": sample.question_id,
                "question_type": sample.question_type,
                "family": sample.family,
                "route_used": sample.route_used,
                "strategies_used": "|".join(sample.strategies_used),
            }
            for name in all_metric_names:
                row[name] = metric_map.get(name, "")
            row["intent_type"] = (sample.intent or {}).get("type") or ""
            row["mode"] = sample.mode or ""
            row["graph_ops"], row["graph_max_hops"] = csv_columns(sample.graph_trace)
            writer.writerow(row)

    return out_path
