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

## 2. Unit & Parity Tests

Verify Vasebreaker Endless pot distributions, Gargantuar scaling (`clamp(stage // 10, 0, 8)`), leaf vases, sun drops (`Rand(3)+1`), Plantern cost (`25`), determinism, and blind observation isolation:

```bash
python3 -m unittest discover -s tests -v
```

## 3. Vasebreaker Endless Harness (Sanity vs. Full-Streak Benchmark)

Quick sanity check (1 seed, 3 rounds, ASCII board dump):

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
