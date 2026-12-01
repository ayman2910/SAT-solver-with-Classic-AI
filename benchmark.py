"""Full 1,000-instance 3-SAT benchmark, CSV/JSON export, and matplotlib visualizations."""

from __future__ import annotations

import csv
from dataclasses import dataclass
import json
import math
from pathlib import Path
import random
import statistics
import time
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from mpl_toolkits.axes_grid1.inset_locator import inset_axes

from sat_solver import (
    SATInstance,
    SolverResult,
    _init_bit_state,
    load_instances,
    simulated_annealing,
    steepest_ascent_hill_climbing,
    verify_solution,
)

# Fixed, documented base seeds for the 5 independent runs per instance.
# Trial seed formula: RUN_BASE_SEEDS[run - 1] * 10000 + instance_index (1..1000)
RUN_BASE_SEEDS = [42, 137, 256, 512, 1024]

HC_MAX_ITER = 500
SA_INIT_TEMP = 1.0
SA_COOLING = 0.9997
SA_MIN_TEMP = 0.05
SA_MAX_ITER = 10000


@dataclass(frozen=True)
class TrialRecord:
    """Single trial outcome for raw_runs.csv and aggregation."""

    algorithm: str
    instance: str
    instance_index: int
    run: int
    seed: int
    solved: bool
    verified: bool
    satisfied_clauses: int
    total_clauses: int
    iterations: int
    runtime_ms: float


def trial_seed(instance_index: int, run: int) -> int:
    """Return deterministic integer seed for (instance_index, run)."""
    return RUN_BASE_SEEDS[run - 1] * 10000 + instance_index


def run_algorithm_suite(
    instances: list[SATInstance],
    algorithm_name: str,
    solver_fn: Any,
) -> tuple[list[TrialRecord], dict[str, Any]]:
    """Run 5 trials per instance across all instances and compute summary metrics."""
    records: list[TrialRecord] = []
    solved_runtimes_ms: list[float] = []
    solved_iters: list[int] = []
    all_iters: list[int] = []
    all_satisfied: list[int] = []
    failed_satisfied: list[int] = []
    unique_solved_instances: set[str] = set()
    verified_count = 0

    suite_start = time.perf_counter()

    for inst_idx, instance in enumerate(instances, start=1):
        for run_idx in range(1, len(RUN_BASE_SEEDS) + 1):
            seed = trial_seed(inst_idx, run_idx)
            rng = random.Random(seed)

            t0 = time.perf_counter()
            result: SolverResult = solver_fn(instance, rng)
            elapsed_ms = (time.perf_counter() - t0) * 1000.0

            verified = False
            if result.solved:
                if not verify_solution(instance.raw_clauses, result.assignment):
                    raise AssertionError(
                        f"{algorithm_name} reported invalid solution on {instance.name} "
                        f"(run={run_idx}, seed={seed})"
                    )
                verified = True
                verified_count += 1
                unique_solved_instances.add(instance.name)
                solved_runtimes_ms.append(elapsed_ms)
                solved_iters.append(result.iterations)
            else:
                failed_satisfied.append(result.satisfied)

            all_iters.append(result.iterations)
            all_satisfied.append(result.satisfied)
            records.append(
                TrialRecord(
                    algorithm=algorithm_name,
                    instance=instance.name,
                    instance_index=inst_idx,
                    run=run_idx,
                    seed=seed,
                    solved=result.solved,
                    verified=verified,
                    satisfied_clauses=result.satisfied,
                    total_clauses=result.total_clauses,
                    iterations=result.iterations,
                    runtime_ms=elapsed_ms,
                )
            )

    total_wall_clock_s = time.perf_counter() - suite_start
    total_runs = len(records)
    solved_runs = len(solved_runtimes_ms)
    unique_count = len(unique_solved_instances)

    if solved_runtimes_ms:
        q25, median, q75 = statistics.quantiles(solved_runtimes_ms, n=4)
        solved_runtime_stats = {
            "count": solved_runs,
            "mean": statistics.mean(solved_runtimes_ms),
            "std_dev": statistics.stdev(solved_runtimes_ms) if solved_runs >= 2 else 0.0,
            "median": median,
            "min": min(solved_runtimes_ms),
            "max": max(solved_runtimes_ms),
            "q25": q25,
            "q75": q75,
        }
    else:
        solved_runtime_stats = {
            "count": 0,
            "mean": None,
            "std_dev": None,
            "median": None,
            "min": None,
            "max": None,
            "q25": None,
            "q75": None,
        }

    summary = {
        "total_runs": total_runs,
        "solved_runs": solved_runs,
        "verified_solutions": verified_count,
        "success_rate_pct": round(100.0 * solved_runs / total_runs, 4),
        "unique_instances_solved": unique_count,
        "unique_instances_total": len(instances),
        "unique_instances_solved_pct": round(100.0 * unique_count / len(instances), 4),
        "solved_runtime_ms": solved_runtime_stats,
        "avg_satisfied_clauses_all_runs": statistics.mean(all_satisfied),
        "avg_satisfied_clauses_failed_runs": (
            statistics.mean(failed_satisfied) if failed_satisfied else None
        ),
        "avg_iterations_solved_runs": (
            statistics.mean(solved_iters) if solved_iters else None
        ),
        "avg_iterations_all_runs": statistics.mean(all_iters),
        "total_wall_clock_s": total_wall_clock_s,
    }
    return records, summary


def trace_hill_climbing(
    instance: SATInstance,
    rng: random.Random,
    max_iterations: int = HC_MAX_ITER,
) -> tuple[SolverResult, list[int]]:
    """Mirror bit-sliced Steepest-Ascent HC while recording satisfied clauses per step."""
    assign, b0, b1, unsat = _init_bit_state(instance, rng)
    pos_masks = instance.pos_masks
    neg_masks = instance.neg_masks
    all_mask = instance.all_clauses_mask
    total_clauses = instance.total_clauses
    num_vars = instance.num_vars
    rand = rng.random
    iterations = 0
    history = [total_clauses - unsat.bit_count()]

    for _ in range(max_iterations):
        if unsat == 0:
            break

        crit = b0 & ~b1
        best_delta = 0
        best_vars: list[int] = []

        for var in range(num_vars):
            if assign[var]:
                delta = (neg_masks[var] & unsat).bit_count() - (pos_masks[var] & crit).bit_count()
            else:
                delta = (pos_masks[var] & unsat).bit_count() - (neg_masks[var] & crit).bit_count()

            if delta > best_delta:
                best_delta = delta
                best_vars = [var]
            elif delta == best_delta and best_delta > 0:
                best_vars.append(var)

        if not best_vars:
            break

        chosen = best_vars[0] if len(best_vars) == 1 else best_vars[int(rand() * len(best_vars))]
        if assign[chosen]:
            losing = pos_masks[chosen]
            gaining = neg_masks[chosen]
        else:
            losing = neg_masks[chosen]
            gaining = pos_masks[chosen]

        b1 ^= (losing & ~b0) | (gaining & b0)
        b0 ^= losing | gaining
        assign[chosen] = not assign[chosen]
        unsat = all_mask & ~(b0 | b1)
        iterations += 1
        history.append(total_clauses - unsat.bit_count())

    result = SolverResult(
        solved=(unsat == 0),
        satisfied=total_clauses - unsat.bit_count(),
        total_clauses=total_clauses,
        iterations=iterations,
        assignment=[False] + assign,
    )
    return result, history


def trace_simulated_annealing(
    instance: SATInstance,
    rng: random.Random,
    initial_temp: float = SA_INIT_TEMP,
    cooling_rate: float = SA_COOLING,
    min_temp: float = SA_MIN_TEMP,
    max_iterations: int = SA_MAX_ITER,
) -> tuple[SolverResult, list[int]]:
    """Mirror bit-sliced Simulated Annealing while recording satisfied clauses per step."""
    assign, b0, b1, unsat = _init_bit_state(instance, rng)
    pos_masks = instance.pos_masks
    neg_masks = instance.neg_masks
    all_mask = instance.all_clauses_mask
    total_clauses = instance.total_clauses
    num_vars = instance.num_vars
    rand = rng.random
    exp = math.exp
    temp = initial_temp
    crit = b0 & ~b1
    iterations = 0
    history = [total_clauses - unsat.bit_count()]

    for _ in range(max_iterations):
        if unsat == 0 or temp < min_temp:
            break

        var = int(rand() * num_vars)
        if assign[var]:
            losing = pos_masks[var]
            gaining = neg_masks[var]
        else:
            losing = neg_masks[var]
            gaining = pos_masks[var]

        delta = (gaining & unsat).bit_count() - (losing & crit).bit_count()

        if delta >= 0 or rand() < exp(delta / temp):
            b1 ^= (losing & ~b0) | (gaining & b0)
            b0 ^= losing | gaining
            assign[var] = not assign[var]
            unsat = all_mask & ~(b0 | b1)
            crit = b0 & ~b1

        temp *= cooling_rate
        iterations += 1
        history.append(total_clauses - unsat.bit_count())

    result = SolverResult(
        solved=(unsat == 0),
        satisfied=total_clauses - unsat.bit_count(),
        total_clauses=total_clauses,
        iterations=iterations,
        assignment=[False] + assign,
    )
    return result, history


def select_convergence_sample(
    hc_records: list[TrialRecord],
    sa_records: list[TrialRecord],
) -> tuple[TrialRecord, TrialRecord]:
    """Select a paired trial where HC stalls in a local optimum and SA reaches 91/91."""
    preferred: list[tuple[TrialRecord, TrialRecord]] = []
    fallback: list[tuple[TrialRecord, TrialRecord]] = []

    for hc_rec, sa_rec in zip(hc_records, sa_records):
        if not hc_rec.solved and sa_rec.solved:
            if 400 <= sa_rec.iterations <= 2000 and hc_rec.satisfied_clauses <= 89:
                preferred.append((hc_rec, sa_rec))
            elif not fallback:
                fallback.append((hc_rec, sa_rec))

    if preferred:
        # Pick one near the middle of the preferred iteration window for a clear curve.
        preferred.sort(key=lambda pair: abs(pair[1].iterations - 1000))
        return preferred[0]
    if fallback:
        return fallback[0]
    raise RuntimeError("No trial pair found where Hill Climbing failed and Simulated Annealing solved.")


def write_raw_csv(csv_path: Path, records: list[TrialRecord]) -> None:
    """Write all raw trial records to CSV."""
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(
            [
                "algorithm",
                "instance",
                "instance_index",
                "run",
                "seed",
                "solved",
                "verified",
                "satisfied_clauses",
                "total_clauses",
                "iterations",
                "runtime_ms",
            ]
        )
        for rec in records:
            writer.writerow(
                [
                    rec.algorithm,
                    rec.instance,
                    rec.instance_index,
                    rec.run,
                    rec.seed,
                    rec.solved,
                    rec.verified,
                    rec.satisfied_clauses,
                    rec.total_clauses,
                    rec.iterations,
                    f"{rec.runtime_ms:.6f}",
                ]
            )


def plot_success_rates(
    hc_summary: dict[str, Any],
    sa_summary: dict[str, Any],
    out_path: Path,
) -> None:
    """Generate grouped bar chart comparing trial and unique-instance success rates."""
    plt.rcParams.update({"font.size": 10, "axes.edgecolor": "#444444"})
    fig, ax = plt.subplots(figsize=(8.5, 5.4), dpi=300)

    categories = ["Trial Success Rate\n(5,000 Runs)", "Unique Instances Solved\n(1,000 Instances, >=1 Run)"]
    hc_vals = [hc_summary["success_rate_pct"], hc_summary["unique_instances_solved_pct"]]
    sa_vals = [sa_summary["success_rate_pct"], sa_summary["unique_instances_solved_pct"]]
    hc_counts = [
        f"{hc_summary['solved_runs']:,}/{hc_summary['total_runs']:,}",
        f"{hc_summary['unique_instances_solved']:,}/{hc_summary['unique_instances_total']:,}",
    ]
    sa_counts = [
        f"{sa_summary['solved_runs']:,}/{sa_summary['total_runs']:,}",
        f"{sa_summary['unique_instances_solved']:,}/{sa_summary['unique_instances_total']:,}",
    ]

    x = [0.0, 1.0]
    width = 0.34
    hc_bars = ax.bar(
        [xi - width / 2 for xi in x],
        hc_vals,
        width=width,
        label="Steepest-Ascent Hill Climbing",
        color="#D95F02",
        edgecolor="#222222",
        linewidth=0.7,
    )
    sa_bars = ax.bar(
        [xi + width / 2 for xi in x],
        sa_vals,
        width=width,
        label="Simulated Annealing",
        color="#1B9E77",
        edgecolor="#222222",
        linewidth=0.7,
    )

    for bar, pct, cnt in zip(hc_bars, hc_vals, hc_counts):
        ax.text(
            bar.get_x() + bar.get_width() / 2,
            bar.get_height() + 2.0,
            f"{pct:.2f}%\n({cnt})",
            ha="center",
            va="bottom",
            fontsize=9.5,
            fontweight="bold",
            color="#9E4200",
        )
    for bar, pct, cnt in zip(sa_bars, sa_vals, sa_counts):
        ax.text(
            bar.get_x() + bar.get_width() / 2,
            bar.get_height() + 2.0,
            f"{pct:.2f}%\n({cnt})",
            ha="center",
            va="bottom",
            fontsize=9.5,
            fontweight="bold",
            color="#10664C",
        )

    ax.set_xticks(x)
    ax.set_xticklabels(categories, fontsize=10.5)
    ax.set_ylabel("Success Rate (%)", fontsize=11)
    ax.set_ylim(0, 118)
    ax.yaxis.grid(True, linestyle="--", alpha=0.45)
    ax.set_axisbelow(True)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.legend(
        loc="lower center",
        bbox_to_anchor=(0.5, 1.01),
        ncol=2,
        frameon=True,
        facecolor="white",
        edgecolor="#CCCCCC",
    )
    ax.set_title(
        "3-SAT (uf20-91) Success Rate Comparison Across 1,000 Instances (5 Runs Each)",
        fontsize=12.5,
        fontweight="bold",
        pad=32,
    )

    fig.tight_layout()
    fig.savefig(out_path, dpi=300, bbox_inches="tight")
    plt.close(fig)


def plot_solved_runtimes(
    hc_runtimes: list[float],
    sa_runtimes: list[float],
    hc_summary: dict[str, Any],
    sa_summary: dict[str, Any],
    out_path: Path,
) -> None:
    """Generate 2-panel solved runtime chart: mean +/- SD bars and log-scale boxplot."""
    plt.rcParams.update({"font.size": 10, "axes.edgecolor": "#444444"})
    fig, (ax_bar, ax_box) = plt.subplots(1, 2, figsize=(12.2, 5.4), dpi=300)

    names = ["Steepest-Ascent\nHill Climbing", "Simulated\nAnnealing"]
    colors = ["#D95F02", "#1B9E77"]

    hc_rt = hc_summary["solved_runtime_ms"]
    sa_rt = sa_summary["solved_runtime_ms"]
    means = [hc_rt["mean"], sa_rt["mean"]]
    stds = [hc_rt["std_dev"], sa_rt["std_dev"]]
    counts = [hc_rt["count"], sa_rt["count"]]
    lower_err = [min(m, s) for m, s in zip(means, stds)]

    bars = ax_bar.bar(
        [0, 1],
        means,
        yerr=[lower_err, stds],
        capsize=7,
        width=0.52,
        color=colors,
        edgecolor="#222222",
        linewidth=0.8,
        error_kw={"ecolor": "#222222", "elinewidth": 1.3},
    )
    max_top = max(m + s for m, s in zip(means, stds))
    ax_bar.set_ylim(0, max_top * 1.28)
    for bar, mean_v, std_v, cnt in zip(bars, means, stds, counts):
        ax_bar.text(
            bar.get_x() + bar.get_width() / 2,
            mean_v + std_v + max_top * 0.03,
            f"{mean_v:.3f} +/- {std_v:.3f} ms\n(n={cnt:,} solved)",
            ha="center",
            va="bottom",
            fontsize=9.2,
            fontweight="bold",
        )

    ax_bar.set_xticks([0, 1])
    ax_bar.set_xticklabels(names, fontsize=10)
    ax_bar.set_ylabel("Runtime per Solved Run (ms)", fontsize=10.5)
    ax_bar.set_title("Mean Solved Runtime (+/- 1 SD)", fontsize=11.5, fontweight="bold", pad=10)
    ax_bar.yaxis.grid(True, linestyle="--", alpha=0.45)
    ax_bar.set_axisbelow(True)
    ax_bar.spines["top"].set_visible(False)
    ax_bar.spines["right"].set_visible(False)

    bp = ax_box.boxplot(
        [hc_runtimes, sa_runtimes],
        positions=[0, 1],
        widths=0.45,
        patch_artist=True,
        showfliers=True,
        flierprops={"marker": ".", "markersize": 2.8, "alpha": 0.35, "markeredgecolor": "#555555"},
        medianprops={"color": "#111111", "linewidth": 1.8},
        whiskerprops={"color": "#333333", "linewidth": 1.1},
        capprops={"color": "#333333", "linewidth": 1.1},
    )
    for patch, color in zip(bp["boxes"], colors):
        patch.set_facecolor(color)
        patch.set_alpha(0.82)
        patch.set_edgecolor("#222222")

    ax_box.set_yscale("log")
    y_min = min(min(hc_runtimes), min(sa_runtimes)) * 0.75
    y_max = max(max(hc_runtimes), max(sa_runtimes)) * 2.2
    ax_box.set_ylim(y_min, y_max)
    ax_box.set_xticks([0, 1])
    ax_box.set_xticklabels(names, fontsize=10)
    ax_box.set_ylabel("Runtime per Solved Run (ms, log scale)", fontsize=10.5)
    ax_box.set_title("Solved Runtime Distribution (Log Scale)", fontsize=11.5, fontweight="bold", pad=10)
    ax_box.yaxis.grid(True, which="both", linestyle="--", alpha=0.35)
    ax_box.set_axisbelow(True)
    ax_box.spines["top"].set_visible(False)
    ax_box.spines["right"].set_visible(False)

    medians = [hc_rt["median"], sa_rt["median"]]
    for x_pos, med, q75 in zip([0, 1], medians, [hc_rt["q75"], sa_rt["q75"]]):
        ax_box.text(
            x_pos + 0.25,
            med,
            f"median:\n{med:.3f} ms",
            va="center",
            ha="left",
            fontsize=8.8,
            bbox={"boxstyle": "round,pad=0.22", "facecolor": "white", "edgecolor": "#BBBBBB", "alpha": 0.9},
        )
    ax_box.set_xlim(-0.5, 1.72)

    fig.suptitle(
        "Solved-Run Runtime Comparison (Failed Runs Excluded)",
        fontsize=13,
        fontweight="bold",
        y=0.98,
    )
    fig.tight_layout(rect=[0, 0, 1, 0.94])
    fig.savefig(out_path, dpi=300)
    plt.close(fig)


def plot_convergence_curve(
    instance_name: str,
    run_idx: int,
    seed: int,
    total_clauses: int,
    hc_history: list[int],
    sa_history: list[int],
    out_path: Path,
) -> None:
    """Plot satisfied clauses vs iterations showing HC local optimum vs SA reaching 91/91."""
    plt.rcParams.update({"font.size": 10, "axes.edgecolor": "#444444"})
    fig, ax = plt.subplots(figsize=(10.5, 5.8), dpi=300)

    sa_x = list(range(len(sa_history)))
    hc_x = list(range(len(hc_history)))
    hc_final_sat = hc_history[-1]
    hc_stop_iter = len(hc_history) - 1
    sa_solve_iter = len(sa_history) - 1

    ax.axhline(
        total_clauses,
        color="#222222",
        linestyle="--",
        linewidth=1.2,
        label=f"Global Optimum ({total_clauses}/{total_clauses} clauses)",
    )
    ax.plot(
        sa_x,
        sa_history,
        color="#1B9E77",
        linewidth=1.5,
        alpha=0.92,
        label=f"Simulated Annealing (reaches {total_clauses}/{total_clauses} at iter {sa_solve_iter})",
    )
    ax.plot(
        hc_x,
        hc_history,
        color="#D95F02",
        linewidth=2.3,
        label=f"Steepest-Ascent HC (trapped at {hc_final_sat}/{total_clauses}, iter {hc_stop_iter})",
    )
    if sa_solve_iter > hc_stop_iter:
        ax.plot(
            [hc_stop_iter, sa_solve_iter],
            [hc_final_sat, hc_final_sat],
            color="#D95F02",
            linestyle=":",
            linewidth=1.8,
            alpha=0.85,
            label="HC local-optimum plateau (no restarts)",
        )

    ax.scatter([hc_stop_iter], [hc_final_sat], color="#D95F02", edgecolor="#222222", s=65, zorder=5)
    ax.scatter([sa_solve_iter], [total_clauses], color="#1B9E77", edgecolor="#222222", marker="*", s=180, zorder=6)

    ax.annotate(
        f"HC trapped at local optimum\n({hc_final_sat}/{total_clauses} at iter {hc_stop_iter})",
        xy=(hc_stop_iter, hc_final_sat),
        xytext=(max(60, int(sa_solve_iter * 0.14)), hc_final_sat - 3.8),
        fontsize=9.2,
        fontweight="bold",
        color="#9E4200",
        arrowprops={"arrowstyle": "->", "color": "#9E4200", "lw": 1.1},
        bbox={"boxstyle": "round,pad=0.28", "facecolor": "#FFF8F2", "edgecolor": "#D95F02", "alpha": 0.95},
    )
    ax.annotate(
        f"SA solved: {total_clauses}/{total_clauses}\n(iter {sa_solve_iter})",
        xy=(sa_solve_iter, total_clauses),
        xytext=(max(20, int(sa_solve_iter * 0.72)), total_clauses - 4.5),
        fontsize=9.2,
        fontweight="bold",
        color="#10664C",
        arrowprops={"arrowstyle": "->", "color": "#10664C", "lw": 1.1},
        bbox={"boxstyle": "round,pad=0.28", "facecolor": "#F2FBF8", "edgecolor": "#1B9E77", "alpha": 0.95},
    )

    min_y = min(min(sa_history), min(hc_history))
    ax.set_ylim(max(65, min_y - 2.5), total_clauses + 2.2)
    ax.set_xlim(-max(10, sa_solve_iter * 0.02), sa_solve_iter * 1.04)
    ax.set_xlabel("Iteration", fontsize=11)
    ax.set_ylabel("Satisfied Clauses", fontsize=11)
    ax.grid(True, linestyle="--", alpha=0.4)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.legend(
        loc="lower center",
        bbox_to_anchor=(0.5, 1.01),
        ncol=2,
        frameon=True,
        facecolor="white",
        edgecolor="#CCCCCC",
        fontsize=9,
    )
    ax.set_title(
        f"Convergence Curve on {instance_name} (Run {run_idx}, Seed {seed}): "
        f"HC Local Optimum vs. SA Escape",
        fontsize=12,
        fontweight="bold",
        pad=38,
    )

    # Zoomed inset over the first ~20 iterations placed cleanly in the lower right.
    zoom_end = min(max(20, hc_stop_iter + 12), len(sa_history) - 1)
    ax_ins = inset_axes(
        ax,
        width="34%",
        height="34%",
        loc="lower right",
        borderpad=1.5,
    )
    ax_ins.plot(sa_x[: zoom_end + 1], sa_history[: zoom_end + 1], color="#1B9E77", linewidth=1.4)
    ax_ins.plot(hc_x, hc_history, color="#D95F02", linewidth=2.0, marker="o", markersize=3.2)
    if zoom_end > hc_stop_iter:
        ax_ins.plot(
            [hc_stop_iter, zoom_end],
            [hc_final_sat, hc_final_sat],
            color="#D95F02",
            linestyle=":",
            linewidth=1.5,
        )
    ax_ins.axhline(total_clauses, color="#222222", linestyle="--", linewidth=0.9)
    ax_ins.set_xlim(0, zoom_end)
    ins_min_y = min(min(sa_history[: zoom_end + 1]), min(hc_history))
    ax_ins.set_ylim(ins_min_y - 1.5, total_clauses + 1.5)
    ax_ins.set_title(f"Zoom: Iterations 0-{zoom_end}", fontsize=8.5, fontweight="bold", pad=3)
    ax_ins.tick_params(labelsize=8)
    ax_ins.grid(True, linestyle="--", alpha=0.35)

    fig.savefig(out_path, dpi=300, bbox_inches="tight")
    plt.close(fig)


def main() -> None:
    data_dir = Path("data")
    results_dir = Path("results")
    results_dir.mkdir(parents=True, exist_ok=True)

    instances = load_instances(data_dir, limit=None)
    assert len(instances) == 1000, f"Expected 1000 instances, found {len(instances)}"
    assert all(i.num_vars == 20 and i.total_clauses == 91 for i in instances), (
        "Unexpected variable or clause count in dataset"
    )
    print(f"Loaded {len(instances)} instances ({instances[0].name} .. {instances[-1].name}).")

    hc_records, hc_summary = run_algorithm_suite(
        instances=instances,
        algorithm_name="Steepest-Ascent HC",
        solver_fn=lambda inst, rng: steepest_ascent_hill_climbing(
            inst, rng, max_iterations=HC_MAX_ITER
        ),
    )
    sa_records, sa_summary = run_algorithm_suite(
        instances=instances,
        algorithm_name="Simulated Annealing",
        solver_fn=lambda inst, rng: simulated_annealing(
            inst,
            rng,
            initial_temp=SA_INIT_TEMP,
            cooling_rate=SA_COOLING,
            min_temp=SA_MIN_TEMP,
            max_iterations=SA_MAX_ITER,
        ),
    )

    csv_path = results_dir / "raw_runs.csv"
    write_raw_csv(csv_path, hc_records + sa_records)

    hc_sample_rec, sa_sample_rec = select_convergence_sample(hc_records, sa_records)
    sample_inst = instances[hc_sample_rec.instance_index - 1]
    hc_trace_res, hc_history = trace_hill_climbing(
        sample_inst, random.Random(hc_sample_rec.seed), max_iterations=HC_MAX_ITER
    )
    sa_trace_res, sa_history = trace_simulated_annealing(
        sample_inst,
        random.Random(sa_sample_rec.seed),
        initial_temp=SA_INIT_TEMP,
        cooling_rate=SA_COOLING,
        min_temp=SA_MIN_TEMP,
        max_iterations=SA_MAX_ITER,
    )
    assert hc_trace_res.solved == hc_sample_rec.solved
    assert hc_trace_res.satisfied == hc_sample_rec.satisfied_clauses
    assert hc_trace_res.iterations == hc_sample_rec.iterations
    assert sa_trace_res.solved == sa_sample_rec.solved
    assert sa_trace_res.satisfied == sa_sample_rec.satisfied_clauses
    assert sa_trace_res.iterations == sa_sample_rec.iterations
    assert verify_solution(sample_inst.raw_clauses, sa_trace_res.assignment)

    hc_solved_runtimes = [r.runtime_ms for r in hc_records if r.solved]
    sa_solved_runtimes = [r.runtime_ms for r in sa_records if r.solved]

    success_chart = results_dir / "success_rate_comparison.png"
    runtime_chart = results_dir / "solved_runtime_comparison.png"
    convergence_chart = results_dir / "convergence_curve.png"

    plot_success_rates(hc_summary, sa_summary, success_chart)
    plot_solved_runtimes(hc_solved_runtimes, sa_solved_runtimes, hc_summary, sa_summary, runtime_chart)
    plot_convergence_curve(
        instance_name=sample_inst.name,
        run_idx=hc_sample_rec.run,
        seed=hc_sample_rec.seed,
        total_clauses=sample_inst.total_clauses,
        hc_history=hc_history,
        sa_history=sa_history,
        out_path=convergence_chart,
    )

    summary_payload = {
        "dataset": {
            "name": "SATLIB uf20-91",
            "num_instances": len(instances),
            "num_variables": 20,
            "num_clauses": 91,
            "runs_per_instance": len(RUN_BASE_SEEDS),
            "total_runs_per_algorithm": len(instances) * len(RUN_BASE_SEEDS),
        },
        "reproducibility": {
            "base_seeds": RUN_BASE_SEEDS,
            "seed_formula": "base_seeds[run - 1] * 10000 + instance_index",
            "paired_initial_assignments": True,
        },
        "configurations": {
            "steepest_ascent_hill_climbing": {
                "max_iterations": HC_MAX_ITER,
                "random_restarts": False,
            },
            "simulated_annealing": {
                "schedule": "geometric",
                "initial_temp": SA_INIT_TEMP,
                "cooling_rate": SA_COOLING,
                "min_temp": SA_MIN_TEMP,
                "max_iterations": SA_MAX_ITER,
            },
        },
        "all_solutions_verified": (
            hc_summary["verified_solutions"] == hc_summary["solved_runs"]
            and sa_summary["verified_solutions"] == sa_summary["solved_runs"]
        ),
        "algorithms": {
            "steepest_ascent_hill_climbing": hc_summary,
            "simulated_annealing": sa_summary,
        },
        "convergence_sample": {
            "instance": sample_inst.name,
            "instance_index": hc_sample_rec.instance_index,
            "run": hc_sample_rec.run,
            "seed": hc_sample_rec.seed,
            "initial_satisfied": hc_history[0],
            "hc_final_satisfied": hc_trace_res.satisfied,
            "hc_iterations": hc_trace_res.iterations,
            "sa_final_satisfied": sa_trace_res.satisfied,
            "sa_iterations": sa_trace_res.iterations,
        },
        "artifacts": {
            "summary_json": str(results_dir / "summary.json"),
            "raw_runs_csv": str(csv_path),
            "charts": [
                str(success_chart),
                str(runtime_chart),
                str(convergence_chart),
            ],
        },
    }

    summary_path = results_dir / "summary.json"
    with summary_path.open("w", encoding="utf-8") as fh:
        json.dump(summary_payload, fh, indent=2)

    print("\n=== Full 1,000-Instance Benchmark Results ===")
    for label, s in [("Steepest-Ascent HC", hc_summary), ("Simulated Annealing", sa_summary)]:
        rt = s["solved_runtime_ms"]
        print(
            f"{label:<20} | Runs: {s['solved_runs']}/{s['total_runs']} ({s['success_rate_pct']:.2f}%) | "
            f"Instances >=1 solve: {s['unique_instances_solved']}/1000 ({s['unique_instances_solved_pct']:.2f}%) | "
            f"Solved runtime: {rt['mean']:.4f} +/- {rt['std_dev']:.4f} ms | "
            f"Verified: {s['verified_solutions']}/{s['solved_runs']}"
        )
    print(f"\nSaved: {summary_path}, {csv_path}, {success_chart}, {runtime_chart}, {convergence_chart}")


if __name__ == "__main__":
    main()
