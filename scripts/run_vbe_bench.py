#!/usr/bin/env python3
"""Run Vasebreaker Endless sanity checks or full-streak benchmarks."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from vbe import BlindHeuristicPolicy, OracleBaselinePolicy, VBEGame


def make_policy(name: str):
    if name == "blind":
        return BlindHeuristicPolicy()
    if name == "oracle":
        return OracleBaselinePolicy()
    raise ValueError(f"Unknown policy: {name}")


def run_streak(seed: int, policy_name: str, max_rounds: int, init_sun: int) -> dict[str, object]:
    policy = make_policy(policy_name)
    sun = init_sun
    flags: list[dict[str, object]] = []
    streak = 0
    failure_cause = None

    for stage in range(max_rounds):
        game = VBEGame(stage=stage, seed=seed, sun=sun)
        policy.play_flag(game)
        metrics = game.finalize_metrics()
        flags.append(metrics.to_dict())
        sun = metrics.sun_end
        if metrics.cleared:
            streak += 1
        else:
            failure_cause = metrics.failure_cause
            break

    return {
        "seed": seed,
        "policy": policy.name,
        "streak": streak,
        "max_rounds": max_rounds,
        "failure_cause": failure_cause,
        "final_sun": sun,
        "total_plantern_spend": sum(f["plantern_spend"] for f in flags),  # type: ignore[misc]
        "total_cherry_spend": sum(f["cherry_spend"] for f in flags),  # type: ignore[misc]
        "total_steps": sum(f["steps"] for f in flags),  # type: ignore[misc]
        "flags": flags,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Vasebreaker Endless test runner.")
    parser.add_argument("--mode", choices=["sanity", "bench"], default="sanity")
    parser.add_argument("--policy", choices=["blind", "oracle"], default="blind")
    parser.add_argument("--seeds", type=int, nargs="+", default=None)
    parser.add_argument("--max-rounds", type=int, default=None)
    parser.add_argument("--init-sun", type=int, default=150)
    parser.add_argument("--dump-board", action="store_true", help="Print ASCII board for first seed/stage 0.")
    args = parser.parse_args()

    seeds = args.seeds if args.seeds is not None else ([42] if args.mode == "sanity" else [42, 101, 202, 303, 404])
    max_rounds = args.max_rounds if args.max_rounds is not None else (3 if args.mode == "sanity" else 100)

    if args.dump_board:
        g0 = VBEGame(stage=0, seed=seeds[0], sun=args.init_sun)
        print(g0.render_ascii(oracle=(args.policy == "oracle")))
        print()

    runs = [run_streak(s, args.policy, max_rounds, args.init_sun) for s in seeds]

    out_dir = ROOT / "runs"
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = f"vbe_{args.mode}_{args.policy}"
    json_path = out_dir / f"{stem}.json"
    csv_path = out_dir / f"{stem}.csv"

    summary = {
        "mode": args.mode,
        "policy": args.policy,
        "seeds": seeds,
        "max_rounds": max_rounds,
        "mean_streak": round(sum(r["streak"] for r in runs) / len(runs), 2),  # type: ignore[misc]
        "min_streak": min(r["streak"] for r in runs),  # type: ignore[misc]
        "max_streak": max(r["streak"] for r in runs),  # type: ignore[misc]
        "runs": runs,
    }
    json_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    with csv_path.open("w", newline="", encoding="utf-8") as fp:
        fieldnames = [
            "seed", "stage", "extra_gargantuars", "cleared", "failure_cause",
            "sun_start", "sun_end", "sun_delta", "sun_dropped",
            "plantern_spend", "cherry_spend", "steps", "vases_broken",
            "jack_explosions", "damage_taken_overrun",
        ]
        writer = csv.DictWriter(fp, fieldnames=fieldnames)
        writer.writeheader()
        for r in runs:
            for f in r["flags"]:  # type: ignore[union-attr]
                writer.writerow({k: f[k] for k in fieldnames})

    print(f"VBE {args.mode} | policy={args.policy} | seeds={seeds} | max_rounds={max_rounds}")
    print(f"{'seed':>6} {'streak':>7} {'sun_end':>8} {'plantern':>9} {'cherry':>8} {'steps':>7}  failure")
    for r in runs:
        print(
            f"{r['seed']:>6} {r['streak']:>7} {r['final_sun']:>8} "
            f"{r['total_plantern_spend']:>9} {r['total_cherry_spend']:>8} {r['total_steps']:>7}  "
            f"{r['failure_cause'] or 'CLEARED_MAX'}"
        )
    print(f"\nmean_streak={summary['mean_streak']} min={summary['min_streak']} max={summary['max_streak']}")
    print(f"Saved JSON: {json_path}")
    print(f"Saved CSV:  {csv_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
