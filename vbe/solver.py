"""Pure-code policies for Vasebreaker Endless (strict blind vs. oracle split)."""

from __future__ import annotations

from typing import Any

from .sim import PLANTERN_COST, VBEGame


class BlindHeuristicPolicy:
    """Legal blind policy: uses ONLY get_blind_obs() (never reads hidden vase contents)."""

    name = "blind_heuristic"

    def play_flag(self, game: VBEGame) -> None:
        # 1. Open green leaf vases first (guaranteed plants)
        obs = game.get_blind_obs()
        for v in obs["vases"]:
            if not v["broken"] and v["is_leaf"]:
                game.break_vase(v["row"], v["col"])

        # 2. Deploy Plantern once centrally (col 5, row 2) if we have one or can afford it
        obs = game.get_blind_obs()
        if obs["hand_plants"].get("PLANTERN", 0) > 0 or obs["sun"] >= PLANTERN_COST:
            game.reveal_plantern(2, 5)

        # 3. Break vases in safe priority order based strictly on revealed/visible state
        while not game.all_vases_broken() and not game.overrun:
            obs = game.get_blind_obs()
            unbroken = [v for v in obs["vases"] if not v["broken"]]
            if not unbroken:
                break

            def priority(v: dict[str, Any]) -> tuple[int, int]:
                if v["is_leaf"]:
                    return (0, -v["col"])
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
                    return (7, -v["col"])  # Gargantuar last
                # Unknown vases: break right-to-left to maximize firing lane distance
                return (3, -v["col"])

            target = min(unbroken, key=priority)
            game.break_vase(target["row"], target["col"])


class OracleBaselinePolicy:
    """Offline diagnostic oracle: allowed to read full vase contents (never used as blind claim)."""

    name = "oracle_baseline"

    def play_flag(self, game: VBEGame) -> None:
        while not game.all_vases_broken() and not game.overrun:
            obs = game.get_oracle_obs()
            unbroken = [v for v in obs["vases"] if not v["broken"]]
            if not unbroken:
                break

            def priority(v: dict[str, Any]) -> tuple[int, int]:
                ctype = v["content_type"]
                if ctype == "SUN":
                    return (0, -v["col"])
                if ctype == "SEED":
                    return (1, -v["col"])
                ztype = v["zombie_type"]
                if ztype == "NORMAL":
                    return (2, -v["col"])
                if ztype == "PAIL":
                    return (3, -v["col"])
                if ztype == "JACK_IN_THE_BOX":
                    return (4, -v["col"])
                return (5, -v["col"])  # Gargantuar last

            target = min(unbroken, key=priority)
            game.break_vase(target["row"], target["col"])
