# Native PvZ-Portable Setup & End-to-End Testing Pipeline

## 1. Smoke Check (Build, Binary Integrity & BYO Asset Check)

Check build + linked libraries (passes even without `main.pak`):

```bash
python3 scripts/smoke_check.py
```

Require BYO `main.pak` (exits `2` loudly if missing):

```bash
python3 scripts/smoke_check.py --require-pak
```

Rebuild native `PvZ-Portable` (out-of-source):

```bash
cmake -S external/PvZ-Portable -B build/pvz-portable -G Ninja -DCMAKE_BUILD_TYPE=Release
cmake --build build/pvz-portable -j$(sysctl -n hw.ncpu)
```

## 2. Unit & Sanity Tests (source-aligned, not runtime parity)

Verify source-aligned VBE invariants: native weighted layout, pot distributions, Gargantuar scaling (`clamp(stage // 10, 0, 8)`), leaf vases, sun drops (`Rand(3)+1`), 0 initial sun, clickable/expiring sun and seed-packet coins, no Plantern purchase, Cherry Bomb recharge, Jack countdown, Gargantuar Imp throw, determinism, and blind observation isolation. These tests lock source semantics but do **not** establish runtime golden-trace equivalence; see `docs/ENGINE_PARITY_AND_METRICS_AUDIT.md`.

```bash
python3 -m unittest discover -s tests -v
```

## 3. Vasebreaker Endless Harness (Source-Aligned Sanity vs. Full-Streak Benchmark)

All outputs from this section are **source-aligned-diagnostic only** and must not be reported as original-game or leaderboard-eligible results until native golden traces pass. Quick sanity check (1 seed, 3 rounds, ASCII board dump):

```bash
python3 scripts/run_vbe_bench.py --mode sanity --policy blind --dump-board
```

Full-streak benchmark (frozen held-out seeds, up to 100 rounds):

```bash
python3 scripts/run_vbe_bench.py --mode bench --policy blind --seeds 42 101 202 303 404 --max-rounds 100
python3 scripts/run_vbe_bench.py --mode bench --policy oracle --seeds 42 101 202 303 404 --max-rounds 100
```

Outputs standardized JSON and CSV reports under `runs/` (gitignored).

## 4. Native Game Runtime (Requires BYO `main.pak`)

Place your legally purchased Plants vs. Zombies PC GOTY `main.pak` and `properties/` directory in:

```text
build/pvz-portable/
```

(or `local_assets/pvz/`). `PvZ-Portable` does not ship copyrighted PopCap/EA assets.

## 5. Key Native Source Paths (`external/PvZ-Portable`)

- `src/Lawn/Challenge.cpp`: `ScaryPotterPopulate()` (lines 3535–3765), `ScaryPotterOpenPot()` (lines 3873–3926), `ScaryPotterJackExplode()` (lines 3928–3942)
- `src/Lawn/Plant.cpp`: `SEED_PLANTERN` definition & cost `25` (line 75)
- `src/Lawn/Zombie.cpp`: `UpdateZombieJackInTheBox()` (lines 2036–2082)
- `src/Lawn/Board.cpp`: `mSunMoney` initialization for Scary Potter (lines 1366–1369)
- `src/LawnApp.cpp`: `HandleCmdLineParam()` (lines 1285–1298)
