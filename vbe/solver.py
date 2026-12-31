"""Source-aligned policies for Vasebreaker Endless (strict blind vs. oracle split)."""

from __future__ import annotations

from typing import Any

from .sim import MAX_COLS, MAX_ROWS, PLANTERN_COST, VBEGame

EMPTY_COLS = (0, 1)


def _empty_cell(game: VBEGame, row: int, prefer: tuple[int, ...] = EMPTY_COLS) -> tuple[int, int] | None:
    occupied = {(p.row, p.col) for p in game.alive_plants()}
    occupied |= {(v.row, v.col) for v in game.vases if not v.broken}
    for col in prefer:
        if 0 <= row < MAX_ROWS and 0 <= col < MAX_COLS and (row, col) not in occupied:
            return row, col
    for r in range(MAX_ROWS):
        for c in range(MAX_COLS):
            if (r, c) not in occupied:
                return r, c
    return None


class BlindHeuristicPolicy:
    """Legal blind policy: uses ONLY get_blind_obs() (never reads hidden vase contents)."""

    name = "blind_heuristic"

    def play_flag(self, game: VBEGame, max_ticks: int = 30000) -> None:
        obs = game.get_blind_obs()
        for v in obs["vases"]:
            if not v["broken"] and v["is_leaf"]:
                game.break_vase(v["row"], v["col"])
        self._run(game, max_ticks, oracle=False)

    def _run(self, game: VBEGame, max_ticks: int, *, oracle: bool) -> None:
        ticks = 0
        while ticks < max_ticks and not game.cleared and not game.overrun:
            game.collect_all_sun()
            game.collect_all_seed_packets()
            obs = game.get_oracle_obs() if oracle else game.get_blind_obs()

            if obs["hand_plants"].get("PLANTERN", 0) > 0:
                spot = _empty_cell(game, 2, (4, 3, 5, 2, 0, 1))
                if spot is not None:
                    game.plant_from_coin("PLANTERN", spot[0], spot[1])
                    obs = game.get_oracle_obs() if oracle else game.get_blind_obs()

            zombies = obs["zombies"]
            for seed_name, count in list(obs["hand_plants"].items()):
                if count <= 0 or seed_name == "PLANTERN":
                    continue
                if seed_name == "CHERRYBOMB":
                    if zombies and obs["cherry_ready"]:
                        z = max(zombies, key=lambda item: item["x"])
                        game.plant_cherry(z["row"], min(8, int((z["x"] - 40) // 80)))
                    continue
                if seed_name in ("WALLNUT", "SQUASH", "POTATOMINE"):
                    row = zombies[0]["row"] if zombies else 2
                    col = 4 if seed_name == "WALLNUT" else 3
                    spot = _empty_cell(game, row, (col, col + 1, col - 1, 0, 1))
                    if spot is not None:
                        game.plant_from_coin(seed_name, spot[0], spot[1])
                    continue
                # Shooter: prefer rows with zombies lacking a shooter, then any empty row.
                planted = False
                shooter_rows = {
                    p.row for p in game.alive_plants() if p.seed_type in ("LEFTPEATER", "SNOWPEA", "PEASHOOTER", "THREEPEATER")
                }
                for z in sorted(zombies, key=lambda item: item["x"]):
                    if z["row"] not in shooter_rows:
                        spot = _empty_cell(game, z["row"], EMPTY_COLS)
                        if spot is not None and game.plant_from_coin(seed_name, spot[0], spot[1]):
                            planted = True
                            break
                if not planted:
                    for row in range(MAX_ROWS):
                        if row not in shooter_rows:
                            spot = _empty_cell(game, row, EMPTY_COLS)
                            if spot is not None and game.plant_from_coin(seed_name, spot[0], spot[1]):
                                planted = True
                                break
                if not planted:
                    spot = _empty_cell(game, 2, EMPTY_COLS)
                    if spot is not None:
                        game.plant_from_coin(seed_name, spot[0], spot[1])

            obs = game.get_oracle_obs() if oracle else game.get_blind_obs()
            unbroken = [v for v in obs["vases"] if not v["broken"]]
            if unbroken and (not obs["zombies"] or len(obs["zombies"]) <= 1):
                def priority(v: dict[str, Any]) -> tuple[int, int]:
                    if v["is_leaf"]:
                        return (0, -v["col"])
                    if oracle:
                        ctype = v["content_type"]
                        if ctype == "SUN":
                            return (1, -v["col"])
                        if ctype == "SEED":
                            return (2, -v["col"])
                        ztype = v.get("zombie_type")
                        if ztype == "NORMAL":
                            return (4, -v["col"])
                        if ztype == "PAIL":
                            return (5, -v["col"])
                        if ztype == "JACK_IN_THE_BOX":
                            return (6, -v["col"])
                        return (7, -v["col"])
                    if v["revealed"]:
                        ctype = v.get("content_type")
                        if ctype == "SUN":
                            return (1, -v["col"])
                        if ctype == "SEED":
                            return (2, -v["col"])
                        ztype = v.get("zombie_type")
                        if ztype == "NORMAL":
                            return (4, -v["col"])
                        if ztype == "PAIL":
                            return (5, -v["col"])
                        if ztype == "JACK_IN_THE_BOX":
                            return (6, -v["col"])
                        return (7, -v["col"])
                    return (3, -v["col"])

                target = min(unbroken, key=priority)
                game.break_vase(target["row"], target["col"])

            game.tick(1)
            ticks += 1


class OracleBaselinePolicy(BlindHeuristicPolicy):
    """Offline diagnostic oracle: allowed to read full vase contents (never used as blind claim)."""

    name = "oracle_baseline"

    def play_flag(self, game: VBEGame, max_ticks: int = 30000) -> None:
        self._run(game, max_ticks, oracle=True)
