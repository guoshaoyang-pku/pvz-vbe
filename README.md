# pvz-vbe

A reproducible research project for **Vasebreaker Endless (VBE)** in the original Plants vs. Zombies (2009).

> **Status (2026-12-31 source-alignment pass):** `vbe/sim.py` now runs on native-source-derived layout, resource, zombie, Jack-in-the-Box and Gargantuar state machines (`vbe/native_layout.py`, `vbe/native_resources.py`, `vbe/native_zombie.py`). It starts at 0 sun, requires dropped seed packets (no Plantern purchase), enforces Cherry Bomb recharge, clickable/expiring coins, zombie walking/eating, and 3×3 Jack / Gargantuar smash+Imp mechanics.
>
> **Remaining gate:** native `main.pak`/`properties` are still absent, so runtime golden-trace parity has **not** been executed. All outputs are labelled `source-aligned-diagnostic` and are **not leaderboard-eligible** until tick-by-tick native traces pass. See [`docs/ENGINE_PARITY_AND_METRICS_AUDIT.md`](docs/ENGINE_PARITY_AND_METRICS_AUDIT.md).

## Goal

Build and evaluate an agent that survives as many rounds as possible using legal in-game actions. Study whether a robust long-run policy exists after the enemy mix reaches its late-game limit. No guaranteed-infinite solver or benchmark result is claimed yet.

## Research plan

1. Build a minimal event-driven simulator; validate timings, vase distributions, damage, and lane interactions against the original game.
2. Implement a readable heuristic baseline and a search agent (belief-state Monte Carlo tree search / beam search).
3. Evaluate partial observations separately from full-information offline oracle experiments; never let an oracle leak hidden vase contents into the blind policy.
4. Measure round survival, conditional failure rates, sun and Cherry Bomb use, runtime, and worst-case layouts on frozen held-out seeds. Archive reproducible seeds, versions, action traces, and receipts.

The highest publicly documented community conventional run located so far is [50→168](https://www.bilibili.com/video/BV1Rz421m7DY/) (2024-05-10). This is a community reference, not a verified benchmark from round zero.

This project contains original research code and documentation only. It does not distribute copyrighted game assets, executables, or modified scores. Any eventual record claim must be based on actual legal gameplay and independently checkable evidence.
