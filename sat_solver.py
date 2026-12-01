"""3-SAT DIMACS parser and local search solvers (Steepest-Ascent HC & Simulated Annealing)."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import math
from pathlib import Path
import random
import re
import statistics
import time
from typing import Callable


_INSTANCE_NUM_RE = re.compile(r"(\d+)\.cnf$", re.IGNORECASE)


def natural_cnf_sort_key(path: Path) -> tuple[int, str]:
    """Sort CNF files numerically by trailing instance number."""
    match = _INSTANCE_NUM_RE.search(path.name)
    if match:
        return (int(match.group(1)), path.name)
    return (0, path.name)


def parse_dimacs(filepath: Path | str) -> tuple[int, list[tuple[int, ...]]]:
    """Parse a DIMACS .cnf file into (num_vars, clauses).

    Ignores empty lines and comment lines starting with 'c', reads variable and
    clause counts from the 'p cnf <vars> <clauses>' header line, and stops
    parsing upon encountering '%' or a standalone trailing '0' line.
    """
    num_vars = 0
    clauses: list[tuple[int, ...]] = []
    current_clause: list[int] = []

    with Path(filepath).open("r", encoding="utf-8") as fh:
        for raw_line in fh:
            line = raw_line.strip()
            if not line or line.startswith("c"):
                continue
            if line.startswith("%") or line == "0":
                break
            if line.startswith("p"):
                parts = line.split()
                if len(parts) >= 4 and parts[1].lower() == "cnf":
                    num_vars = int(parts[2])
                continue

            for token in line.split():
                lit = int(token)
                if lit == 0:
                    if current_clause:
                        clauses.append(tuple(current_clause))
                        current_clause = []
                else:
                    current_clause.append(lit)

    if current_clause:
        clauses.append(tuple(current_clause))

    if num_vars == 0 and clauses:
        num_vars = max(abs(lit) for clause in clauses for lit in clause)

    return num_vars, clauses


def verify_solution(clauses: list[tuple[int, ...]], assignment: list[bool]) -> bool:
    """Independently verify that every clause is satisfied by assignment (1-indexed)."""
    for clause in clauses:
        if not any((lit > 0 and assignment[lit]) or (lit < 0 and not assignment[-lit]) for lit in clause):
            return False
    return True


@dataclass(frozen=True)
class SATInstance:
    """Preprocessed 3-SAT instance with occurrence lists and bit-sliced masks."""

    name: str
    num_vars: int
    raw_clauses: list[tuple[int, ...]]
    total_clauses: int
    always_satisfied: int
    num_active_clauses: int
    max_clause_len: int
    pos_clauses: tuple[tuple[int, ...], ...]
    neg_clauses: tuple[tuple[int, ...], ...]
    all_clauses_mask: int
    pos_masks: tuple[int, ...]
    neg_masks: tuple[int, ...]

    @classmethod
    def from_file(cls, filepath: Path) -> SATInstance:
        num_vars, raw_clauses = parse_dimacs(filepath)
        pos_lists: list[list[int]] = [[] for _ in range(num_vars + 1)]
        neg_lists: list[list[int]] = [[] for _ in range(num_vars + 1)]
        pos_mask_list = [0] * num_vars
        neg_mask_list = [0] * num_vars
        always_satisfied = 0
        active_idx = 0
        max_clause_len = 0

        for clause in raw_clauses:
            unique_lits = set(clause)
            # A clause containing both v and -v is a tautology.
            if any(-lit in unique_lits for lit in unique_lits):
                always_satisfied += 1
                continue

            if len(unique_lits) > max_clause_len:
                max_clause_len = len(unique_lits)

            clause_bit = 1 << active_idx
            for lit in unique_lits:
                if lit > 0:
                    pos_lists[lit].append(active_idx)
                    pos_mask_list[lit - 1] |= clause_bit
                else:
                    neg_lists[-lit].append(active_idx)
                    neg_mask_list[-lit - 1] |= clause_bit
            active_idx += 1

        return cls(
            name=filepath.name,
            num_vars=num_vars,
            raw_clauses=raw_clauses,
            total_clauses=len(raw_clauses),
            always_satisfied=always_satisfied,
            num_active_clauses=active_idx,
            max_clause_len=max_clause_len,
            pos_clauses=tuple(tuple(lst) for lst in pos_lists),
            neg_clauses=tuple(tuple(lst) for lst in neg_lists),
            all_clauses_mask=(1 << active_idx) - 1,
            pos_masks=tuple(pos_mask_list),
            neg_masks=tuple(neg_mask_list),
        )


@dataclass(frozen=True)
class SolverResult:
    """Outcome of a single local-search run."""

    solved: bool
    satisfied: int
    total_clauses: int
    iterations: int
    assignment: list[bool]


def _init_bit_state(instance: SATInstance, rng: random.Random) -> tuple[list[bool], int, int, int]:
    """Generate a random 0-indexed assignment and 2-bit bit-sliced clause counts."""
    rand = rng.random
    pos_masks = instance.pos_masks
    neg_masks = instance.neg_masks
    assign = [rand() < 0.5 for _ in range(instance.num_vars)]
    b0 = 0
    b1 = 0

    for var in range(instance.num_vars):
        mask = pos_masks[var] if assign[var] else neg_masks[var]
        b1 ^= b0 & mask
        b0 ^= mask

    unsat = instance.all_clauses_mask & ~(b0 | b1)
    return assign, b0, b1, unsat


def _init_state(instance: SATInstance, rng: random.Random) -> tuple[list[bool], list[int], int]:
    """Generate a random 1-indexed assignment and compute per-clause satisfaction counts."""
    assignment = [False] + [rng.choice((False, True)) for _ in range(instance.num_vars)]
    sat_count = [0] * instance.num_active_clauses

    for var in range(1, instance.num_vars + 1):
        clauses = instance.pos_clauses[var] if assignment[var] else instance.neg_clauses[var]
        for clause_idx in clauses:
            sat_count[clause_idx] += 1

    satisfied = instance.always_satisfied + sum(1 for c in sat_count if c > 0)
    return assignment, sat_count, satisfied


def flip_delta(
    var: int,
    assignment: list[bool],
    sat_count: list[int],
    pos_clauses: tuple[tuple[int, ...], ...],
    neg_clauses: tuple[tuple[int, ...], ...],
) -> int:
    """Return the exact change in satisfied clauses if `var` is flipped."""
    if assignment[var]:
        losing = pos_clauses[var]
        gaining = neg_clauses[var]
    else:
        losing = neg_clauses[var]
        gaining = pos_clauses[var]

    delta = 0
    for clause_idx in losing:
        if sat_count[clause_idx] == 1:
            delta -= 1
    for clause_idx in gaining:
        if sat_count[clause_idx] == 0:
            delta += 1
    return delta


def apply_flip(
    var: int,
    assignment: list[bool],
    sat_count: list[int],
    satisfied: int,
    pos_clauses: tuple[tuple[int, ...], ...],
    neg_clauses: tuple[tuple[int, ...], ...],
) -> int:
    """Flip `var` in-place and return the updated satisfied clause count."""
    if assignment[var]:
        losing = pos_clauses[var]
        gaining = neg_clauses[var]
    else:
        losing = neg_clauses[var]
        gaining = pos_clauses[var]

    for clause_idx in losing:
        new_count = sat_count[clause_idx] - 1
        sat_count[clause_idx] = new_count
        if new_count == 0:
            satisfied -= 1

    for clause_idx in gaining:
        old_count = sat_count[clause_idx]
        sat_count[clause_idx] = old_count + 1
        if old_count == 0:
            satisfied += 1

    assignment[var] = not assignment[var]
    return satisfied


def _steepest_ascent_hc_general(
    instance: SATInstance,
    rng: random.Random,
    max_iterations: int,
) -> SolverResult:
    """General k-SAT Steepest-Ascent Hill Climbing fallback when max_clause_len > 3."""
    assignment, sat_count, satisfied = _init_state(instance, rng)
    pos_clauses = instance.pos_clauses
    neg_clauses = instance.neg_clauses
    total_clauses = instance.total_clauses
    num_vars = instance.num_vars
    iterations = 0

    for _ in range(max_iterations):
        if satisfied == total_clauses:
            break

        best_delta = 0
        best_vars: list[int] = []

        for var in range(1, num_vars + 1):
            delta = flip_delta(var, assignment, sat_count, pos_clauses, neg_clauses)
            if delta > best_delta:
                best_delta = delta
                best_vars = [var]
            elif delta == best_delta and best_delta > 0:
                best_vars.append(var)

        if not best_vars:
            break

        chosen_var = best_vars[0] if len(best_vars) == 1 else rng.choice(best_vars)
        satisfied = apply_flip(
            chosen_var, assignment, sat_count, satisfied, pos_clauses, neg_clauses
        )
        iterations += 1

    return SolverResult(
        solved=(satisfied == total_clauses),
        satisfied=satisfied,
        total_clauses=total_clauses,
        iterations=iterations,
        assignment=assignment,
    )


def steepest_ascent_hill_climbing(
    instance: SATInstance,
    rng: random.Random,
    max_iterations: int = 500,
) -> SolverResult:
    """Solve 3-SAT via Steepest-Ascent Hill Climbing without random restarts."""
    if instance.max_clause_len > 3:
        return _steepest_ascent_hc_general(instance, rng, max_iterations)

    assign, b0, b1, unsat = _init_bit_state(instance, rng)
    pos_masks = instance.pos_masks
    neg_masks = instance.neg_masks
    all_mask = instance.all_clauses_mask
    total_clauses = instance.total_clauses
    num_vars = instance.num_vars
    rand = rng.random
    iterations = 0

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

    return SolverResult(
        solved=(unsat == 0),
        satisfied=total_clauses - unsat.bit_count(),
        total_clauses=total_clauses,
        iterations=iterations,
        assignment=[False] + assign,
    )


def _simulated_annealing_general(
    instance: SATInstance,
    rng: random.Random,
    initial_temp: float,
    cooling_rate: float,
    min_temp: float,
    max_iterations: int,
) -> SolverResult:
    """General k-SAT Simulated Annealing fallback when max_clause_len > 3."""
    assignment, sat_count, satisfied = _init_state(instance, rng)
    pos_clauses = instance.pos_clauses
    neg_clauses = instance.neg_clauses
    total_clauses = instance.total_clauses
    num_vars = instance.num_vars
    temp = initial_temp
    iterations = 0

    for _ in range(max_iterations):
        if satisfied == total_clauses or temp < min_temp:
            break

        var = rng.randint(1, num_vars)
        delta = flip_delta(var, assignment, sat_count, pos_clauses, neg_clauses)

        if delta >= 0 or rng.random() < math.exp(delta / temp):
            satisfied = apply_flip(
                var, assignment, sat_count, satisfied, pos_clauses, neg_clauses
            )

        temp *= cooling_rate
        iterations += 1

    return SolverResult(
        solved=(satisfied == total_clauses),
        satisfied=satisfied,
        total_clauses=total_clauses,
        iterations=iterations,
        assignment=assignment,
    )


def simulated_annealing(
    instance: SATInstance,
    rng: random.Random,
    initial_temp: float = 1.0,
    cooling_rate: float = 0.9997,
    min_temp: float = 0.05,
    max_iterations: int = 10000,
) -> SolverResult:
    """Solve 3-SAT via Simulated Annealing with a geometric cooling schedule."""
    if instance.max_clause_len > 3:
        return _simulated_annealing_general(
            instance, rng, initial_temp, cooling_rate, min_temp, max_iterations
        )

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

    return SolverResult(
        solved=(unsat == 0),
        satisfied=total_clauses - unsat.bit_count(),
        total_clauses=total_clauses,
        iterations=iterations,
        assignment=[False] + assign,
    )


@dataclass
class AlgorithmSummary:
    """Aggregated benchmark metrics for a single solver."""

    name: str
    instances_tested: int
    runs_per_instance: int
    total_runs: int
    solved_runs: int
    verified_runs: int
    instances_solved_once: int
    total_elapsed_s: float
    solved_runtimes_ms: list[float]
    all_runtimes_ms: list[float]
    final_satisfied: list[int]
    failed_satisfied: list[int]
    iterations: list[int]


def run_benchmark(
    instances: list[SATInstance],
    runs: int,
    seed: int,
    algo_key: str,
    display_name: str,
    solver_fn: Callable[[SATInstance, random.Random], SolverResult],
) -> AlgorithmSummary:
    """Run `solver_fn` across all instances for `runs` trials each."""
    solved_runs = 0
    verified_runs = 0
    instances_solved_once = 0
    solved_runtimes_ms: list[float] = []
    all_runtimes_ms: list[float] = []
    final_satisfied: list[int] = []
    failed_satisfied: list[int] = []
    iterations: list[int] = []
    suite_start = time.perf_counter()

    for inst_idx, instance in enumerate(instances):
        inst_solved = False
        for run_idx in range(runs):
            trial_rng = random.Random(f"{seed}:{algo_key}:{inst_idx}:{run_idx}")
            start = time.perf_counter()
            result = solver_fn(instance, trial_rng)
            elapsed_ms = (time.perf_counter() - start) * 1000.0

            if result.solved:
                if not verify_solution(instance.raw_clauses, result.assignment):
                    raise AssertionError(
                        f"{display_name} reported invalid solution on {instance.name} (run {run_idx + 1})"
                    )
                solved_runs += 1
                verified_runs += 1
                inst_solved = True
                solved_runtimes_ms.append(elapsed_ms)
            else:
                failed_satisfied.append(result.satisfied)

            all_runtimes_ms.append(elapsed_ms)
            final_satisfied.append(result.satisfied)
            iterations.append(result.iterations)

        if inst_solved:
            instances_solved_once += 1

    total_elapsed_s = time.perf_counter() - suite_start

    return AlgorithmSummary(
        name=display_name,
        instances_tested=len(instances),
        runs_per_instance=runs,
        total_runs=len(instances) * runs,
        solved_runs=solved_runs,
        verified_runs=verified_runs,
        instances_solved_once=instances_solved_once,
        total_elapsed_s=total_elapsed_s,
        solved_runtimes_ms=solved_runtimes_ms,
        all_runtimes_ms=all_runtimes_ms,
        final_satisfied=final_satisfied,
        failed_satisfied=failed_satisfied,
        iterations=iterations,
    )


def _format_mean_std(values: list[float]) -> str:
    if not values:
        return "N/A"
    mean = statistics.mean(values)
    std = statistics.stdev(values) if len(values) >= 2 else 0.0
    return f"{mean:.3f} +/- {std:.3f}"


def print_comparison_table(summaries: list[AlgorithmSummary], total_clauses: int) -> None:
    """Print a clean comparison table for the benchmarked algorithms."""
    if not summaries:
        return

    first = summaries[0]
    print(
        f"\n3-SAT Benchmark Summary "
        f"({first.instances_tested} instances x {first.runs_per_instance} runs = {first.total_runs} trials)"
    )
    print("-" * 92)
    header = f"{'Metric':<38} | " + " | ".join(f"{s.name:<23}" for s in summaries)
    print(header)
    print("-" * 92)

    def row(label: str, values: list[str]) -> None:
        print(f"{label:<38} | " + " | ".join(f"{v:<23}" for v in values))

    row(
        "Trial success rate",
        [f"{s.solved_runs}/{s.total_runs} ({100.0 * s.solved_runs / s.total_runs:.2f}%)" for s in summaries],
    )
    row(
        "Verified solutions",
        [
            f"{s.verified_runs}/{s.solved_runs} ({100.0 * s.verified_runs / s.solved_runs:.2f}%)"
            if s.solved_runs
            else "0/0 (N/A)"
            for s in summaries
        ],
    )
    row(
        "Instances solved (>=1 run)",
        [
            f"{s.instances_solved_once}/{s.instances_tested} "
            f"({100.0 * s.instances_solved_once / s.instances_tested:.2f}%)"
            for s in summaries
        ],
    )
    row(
        "Solved runtime (ms, mean +/- std)",
        [_format_mean_std(s.solved_runtimes_ms) for s in summaries],
    )
    row(
        "All-runs runtime (ms, mean +/- std)",
        [_format_mean_std(s.all_runtimes_ms) for s in summaries],
    )
    row(
        f"Avg satisfied clauses (out of {total_clauses})",
        [f"{statistics.mean(s.final_satisfied):.2f}" for s in summaries],
    )
    row(
        "Avg satisfied on failed runs",
        [
            f"{statistics.mean(s.failed_satisfied):.2f}" if s.failed_satisfied else "N/A (0 failed)"
            for s in summaries
        ],
    )
    row(
        "Avg iterations per run",
        [f"{statistics.mean(s.iterations):.1f}" for s in summaries],
    )
    row(
        "Total wall-clock time (s)",
        [f"{s.total_elapsed_s:.3f} s" for s in summaries],
    )
    print("-" * 92)


def load_instances(data_dir: Path, limit: int | None) -> list[SATInstance]:
    """Load and naturally sort .cnf files from `data_dir`."""
    files = sorted(data_dir.glob("*.cnf"), key=natural_cnf_sort_key)
    if not files:
        raise FileNotFoundError(f"No .cnf files found in {data_dir}")
    if limit is not None:
        files = files[:limit]
    return [SATInstance.from_file(path) for path in files]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Compare Steepest-Ascent Hill Climbing and Simulated Annealing on DIMACS 3-SAT."
    )
    parser.add_argument("--data-dir", type=Path, default=Path("data"), help="Directory containing .cnf files.")
    parser.add_argument("--limit", type=int, default=None, help="Limit to first N sorted instances.")
    parser.add_argument("--runs", type=int, default=5, help="Independent runs per instance (default: 5).")
    parser.add_argument("--seed", type=int, default=42, help="Base RNG seed (default: 42).")
    parser.add_argument("--hc-max-iter", type=int, default=500, help="Hill Climbing max iterations.")
    parser.add_argument("--sa-init-temp", type=float, default=1.0, help="SA initial temperature.")
    parser.add_argument("--sa-cooling", type=float, default=0.9997, help="SA geometric cooling factor.")
    parser.add_argument("--sa-min-temp", type=float, default=0.05, help="SA minimum stopping temperature.")
    parser.add_argument("--sa-max-iter", type=int, default=10000, help="SA max iterations.")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    instances = load_instances(args.data_dir, args.limit)
    print(
        f"Loaded {len(instances)} instances from '{args.data_dir}' "
        f"({instances[0].name} .. {instances[-1].name}); "
        f"vars={instances[0].num_vars}, clauses={instances[0].total_clauses}."
    )
    print(
        f"Config: HC(max_iter={args.hc_max_iter}) | "
        f"SA(T0={args.sa_init_temp}, cooling={args.sa_cooling}, Tmin={args.sa_min_temp}, max_iter={args.sa_max_iter})"
    )

    hc_summary = run_benchmark(
        instances=instances,
        runs=args.runs,
        seed=args.seed,
        algo_key="hc",
        display_name="Steepest-Ascent HC",
        solver_fn=lambda inst, rng: steepest_ascent_hill_climbing(
            inst, rng, max_iterations=args.hc_max_iter
        ),
    )
    sa_summary = run_benchmark(
        instances=instances,
        runs=args.runs,
        seed=args.seed,
        algo_key="sa",
        display_name="Simulated Annealing",
        solver_fn=lambda inst, rng: simulated_annealing(
            inst,
            rng,
            initial_temp=args.sa_init_temp,
            cooling_rate=args.sa_cooling,
            min_temp=args.sa_min_temp,
            max_iterations=args.sa_max_iter,
        ),
    )

    print_comparison_table([hc_summary, sa_summary], total_clauses=instances[0].total_clauses)


if __name__ == "__main__":
    main()
