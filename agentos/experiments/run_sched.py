"""Run deterministic scripted scheduling experiments and print their metrics."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Sequence

from agentos.experiments.metrics import metrics_for_run
from agentos.kernel.config import EXPERIMENT_N, EXPERIMENT_SEED, Config
from agentos.kernel.loop import Kernel
from agentos.workloads.demo_overlap import build_overlap
from agentos.workloads.mix import build_mix


def _run_id(seed: int, policy: str, enable_fail_penalty: bool, enable_io_boost: bool) -> str:
    suffix = ""
    if not enable_fail_penalty:
        suffix += "-no-fail-penalty"
    if not enable_io_boost:
        suffix += "-no-io-boost"
    return f"{seed}-{policy}{suffix}"


def _run_kernel(
    *,
    seed: int,
    n: int,
    policy: str,
    enable_fail_penalty: bool,
    enable_io_boost: bool,
    output_root: Path,
    run_id: str,
) -> tuple[Kernel, Any]:
    config = Config(
        EXPERIMENT_SEED=seed,
        enable_fail_penalty=enable_fail_penalty,
        enable_io_boost=enable_io_boost,
        tool_root=output_root / "tool_root" / run_id,
        persistent_path=output_root / "memory" / f"{run_id}.jsonl",
        trace_dir=output_root / "trace" / run_id,
    )
    kernel = Kernel(config=config, policy=policy)
    for task in build_mix(seed=seed, n=n):
        kernel.submit(task)
    stats = kernel.run()
    return kernel, stats


def run_experiment(
    seed: int = EXPERIMENT_SEED,
    n: int = EXPERIMENT_N,
    policy: str = "fifo",
    enable_fail_penalty: bool = True,
    enable_io_boost: bool = True,
    output_root: Path = Path("var/results"),
) -> dict[str, Any]:
    """Run one mixed scripted workload and persist its metrics."""
    if n <= 0:
        raise ValueError("n must be positive")
    if policy not in {"fifo", "rr", "fail"}:
        raise ValueError(f"unknown policy {policy}")
    if policy != "fail" and (not enable_fail_penalty or not enable_io_boost):
        raise ValueError("ablation flags require the fail policy")

    output_root = Path(output_root)
    output_root.mkdir(parents=True, exist_ok=True)
    config_id = _run_id(seed, policy, enable_fail_penalty, enable_io_boost)
    kernel, stats = _run_kernel(
        seed=seed,
        n=n,
        policy=policy,
        enable_fail_penalty=enable_fail_penalty,
        enable_io_boost=enable_io_boost,
        output_root=output_root,
        run_id=config_id,
    )
    metrics = metrics_for_run(kernel, stats)
    if metrics.get("context_mismatch", 0) != 0:
        raise RuntimeError("invalid experiment: context_mismatch != 0")
    if stats.blocked_dep_pids:
        raise RuntimeError("invalid experiment: blocked dependency pids present")

    run_id = kernel.trace.run_id
    suffix = config_id.removeprefix(f"{seed}-{policy}")
    result_path = output_root / f"{seed}-{policy}{suffix}.json"
    result: dict[str, Any] = {
        "run_id": run_id,
        "seed": seed,
        "n": n,
        "policy": policy,
        "enable_fail_penalty": enable_fail_penalty,
        "enable_io_boost": enable_io_boost,
        "metrics": metrics,
        "trace_path": str(kernel.trace.path),
        "result_path": str(result_path),
    }
    result_path.write_text(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return result


def _positive_int(value: str) -> int:
    parsed = int(value)
    if parsed <= 0:
        raise argparse.ArgumentTypeError("must be positive")
    return parsed


def _print_metrics(result: dict[str, Any]) -> None:
    metrics = result["metrics"]
    print(f"run={result['run_id']} clock={metrics['clock']} (nearest-rank p95)")
    print("task_class n mean_response_ms p95_ms done_n done_mean_ms")
    for task_class, values in metrics["by_class"].items():
        print(
            f"{task_class} {values['n']} {values['mean_response_ms']} "
            f"{values['p95_ms']} {values['done_n']} {values['done_mean_ms']}"
        )
    print(f"wasted_llm_tokens={metrics['wasted_llm_tokens']}")
    print(f"retry_llm_tokens={metrics['retry_llm_tokens']}")
    print(f"retry_llm_ms={metrics['retry_llm_ms']}")
    print(f"short_held_selections={metrics['short_held_selections']}")
    print(f"context_mismatch={metrics['context_mismatch']}")
    print(f"result_path={result['result_path']}")


def _run_overlap(output_root: Path) -> None:
    kernel, task_a, task_b = build_overlap(output_root / "overlap")
    kernel.run()
    done = next(row for row in kernel.trace.events if row["event"] == "tool_done" and row["pid"] == task_a.pid)
    print(f"A={task_a.state.value} B={task_b.state.value} tool_done.ts_ms={done['ts_ms']}")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=EXPERIMENT_SEED)
    parser.add_argument("--n", type=_positive_int, default=EXPERIMENT_N)
    parser.add_argument("--policy", choices=("fifo", "rr", "fail"), default="fifo")
    parser.add_argument("--no-fail-penalty", action="store_true")
    parser.add_argument("--no-io-boost", action="store_true")
    parser.add_argument("--output-root", type=Path, default=Path("var/results"))
    parser.add_argument("--demo", choices=("overlap",))
    args = parser.parse_args(argv)

    if args.demo == "overlap":
        if args.no_fail_penalty or args.no_io_boost:
            parser.error("ablation flags require the fail policy and cannot be used with --demo")
        _run_overlap(args.output_root)
        return 0
    if args.policy != "fail" and (args.no_fail_penalty or args.no_io_boost):
        parser.error("ablation flags require --policy fail")

    result = run_experiment(
        seed=args.seed,
        n=args.n,
        policy=args.policy,
        enable_fail_penalty=not args.no_fail_penalty,
        enable_io_boost=not args.no_io_boost,
        output_root=args.output_root,
    )
    _print_metrics(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
