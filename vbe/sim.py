"""Native-parity Vasebreaker Endless (VBE) simulator.

Rules are ported directly from PvZ-Portable:
  - src/Lawn/Challenge.cpp: ScaryPotterPopulate(), ScaryPotterOpenPot(), ScaryPotterJackExplode()
  - src/Lawn/Plant.cpp: SEED_PLANTERN cost = 25
  - src/Lawn/Zombie.cpp: UpdateZombieJackInTheBox()

This is a fast, deterministic event-level simulator used to develop and test
blind vs. oracle policies while BYO main.pak is absent or in offline CI.
It strictly separates blind observations (no hidden vase contents leaked) from
oracle inspection.
"""

from __future__ import annotations

import enum
import random
from dataclasses import dataclass, field
from typing import Any

ROWS = 5
COLS = 9
POT_COL_MIN = 2  # Cols 0 and 1 are excluded in ScaryPotterPopulate()
POT_COL_MAX = 8
PLANTERN_COST = 25
CHERRY_COST = 150
SUN_PER_DROP = 25

# Exact PvZ-Portable GAMEMODE_SCARY_POTTER_ENDLESS counts (total = 35 pots)
ENDLESS_PLANTS: list[tuple[str, int]] = [
    ("LEFTPEATER", 6),
    ("SNOWPEA", 2),
    ("PEASHOOTER", 1),
    ("THREEPEATER", 2),
    ("SQUASH", 5),
    ("POTATOMINE", 1),
    ("WALLNUT", 1),
    ("PLANTERN", 1),
]

ZOMBIE_HP: dict[str, int] = {
    "NORMAL": 270,
    "PAIL": 1370,  # Buckethead
    "JACK_IN_THE_BOX": 500,
    "GARGANTUAR": 3000,
}

# Approximate effective damage value for fast tactical resolution
PLANT_VALUE: dict[str, int] = {
    "LEFTPEATER": 280,
    "SNOWPEA": 240,
    "PEASHOOTER": 140,
    "THREEPEATER": 320,
    "SQUASH": 1800,
    "POTATOMINE": 1800,
    "WALLNUT": 250,
    "PLANTERN": 0,
}


class VaseContentType(str, enum.Enum):
    SEED = "SEED"
    ZOMBIE = "ZOMBIE"
    SUN = "SUN"


@dataclass
class Vase:
    row: int
    col: int
    content_type: VaseContentType
    seed_type: str | None = None
    zombie_type: str | None = None
    sun_count: int = 0
    is_leaf: bool = False
    revealed: bool = False  # Visible via Plantern
    broken: bool = False

    def blind_dict(self) -> dict[str, Any]:
        """Observation safe for blind policies (never leaks hidden contents)."""
        d: dict[str, Any] = {
            "row": self.row,
            "col": self.col,
            "is_leaf": self.is_leaf,
            "revealed": self.revealed,
            "broken": self.broken,
        }
        if self.revealed or self.broken:
            d["content_type"] = self.content_type.value
            d["seed_type"] = self.seed_type
            d["zombie_type"] = self.zombie_type
            d["sun_count"] = self.sun_count
        return d

    def oracle_dict(self) -> dict[str, Any]:
        d = self.blind_dict()
        d["content_type"] = self.content_type.value
        d["seed_type"] = self.seed_type
        d["zombie_type"] = self.zombie_type
        d["sun_count"] = self.sun_count
        return d


def extra_gargantuars_for_stage(stage: int) -> int:
    """Matches `std::clamp(mSurvivalStage / 10, 0, 8)` in Challenge.cpp."""
    return max(0, min(8, stage // 10))


def generate_vbe_board(stage: int, seed: int) -> list[Vase]:
    """Generate the exact 35-vase layout for GAMEMODE_SCARY_POTTER_ENDLESS."""
    rng = random.Random((seed * 1000003 + stage * 9176) & 0xFFFFFFFF)
    extra_garg = extra_gargantuars_for_stage(stage)

    coords = [(r, c) for c in range(POT_COL_MIN, POT_COL_MAX + 1) for r in range(ROWS)]
    rng.shuffle(coords)

    specs: list[tuple[VaseContentType, str | None, str | None, int]] = []
    for plant_name, count in ENDLESS_PLANTS:
        for _ in range(count):
            specs.append((VaseContentType.SEED, plant_name, None, 0))

    # 1 sun vase with Rand(3) + 1 drops (25 sun each)
    specs.append((VaseContentType.SUN, None, None, rng.randint(1, 3)))

    # Zombies (15 total)
    for _ in range(8 - extra_garg):
        specs.append((VaseContentType.ZOMBIE, None, "NORMAL", 0))
    for _ in range(5):
        specs.append((VaseContentType.ZOMBIE, None, "PAIL", 0))
    specs.append((VaseContentType.ZOMBIE, None, "JACK_IN_THE_BOX", 0))
    for _ in range(1 + extra_garg):
        specs.append((VaseContentType.ZOMBIE, None, "GARGANTUAR", 0))

    assert len(specs) == 35 and len(coords) == 35

    vases: list[Vase] = []
    for (r, c), (ctype, seed_t, zom_t, sun_cnt) in zip(coords, specs):
        vases.append(
            Vase(
                row=r,
                col=c,
                content_type=ctype,
                seed_type=seed_t,
                zombie_type=zom_t,
                sun_count=sun_cnt,
            )
        )

    # ScaryPotterChangePotType(GRIDITEM_STATE_SCARY_POT_LEAF, 2)
    plant_vases = [v for v in vases if v.content_type == VaseContentType.SEED]
    for v in rng.sample(plant_vases, 2):
        v.is_leaf = True

    return vases


@dataclass
class FlagMetrics:
    stage: int
    seed: int
    extra_gargantuars: int
    cleared: bool
    failure_cause: str | None
    sun_start: int
    sun_end: int
    sun_delta: int
    sun_dropped: int
    plantern_spend: int
    cherry_spend: int
    steps: int
    vases_broken: int
    jack_explosions: int
    damage_taken_overrun: int

    def to_dict(self) -> dict[str, Any]:
        return self.__dict__.copy()


@dataclass
class VBEGame:
    """Fast event-level Vasebreaker Endless runner for policy evaluation."""

    stage: int
    seed: int
    sun: int = 150
    vases: list[Vase] = field(init=False)
    hand_plants: dict[str, int] = field(default_factory=dict)
    lane_defense: list[int] = field(default_factory=lambda: [0] * ROWS)
    lane_threat: list[int] = field(default_factory=lambda: [0] * ROWS)
    sun_start: int = field(init=False)
    sun_dropped: int = 0
    plantern_spend: int = 0
    cherry_spend: int = 0
    steps: int = 0
    vases_broken: int = 0
    jack_explosions: int = 0
    overrun: bool = False
    failure_cause: str | None = None
    _rng: random.Random = field(init=False)

    def __post_init__(self) -> None:
        self.vases = generate_vbe_board(self.stage, self.seed)
        self.sun_start = self.sun
        self._rng = random.Random((self.seed * 65537 + self.stage * 31) & 0xFFFFFFFF)

    def _vase_at(self, row: int, col: int) -> Vase | None:
        for v in self.vases:
            if v.row == row and v.col == col:
                return v
        return None

    def get_blind_obs(self) -> dict[str, Any]:
        return {
            "stage": self.stage,
            "sun": self.sun,
            "hand_plants": dict(self.hand_plants),
            "lane_defense": list(self.lane_defense),
            "lane_threat": list(self.lane_threat),
            "vases": [v.blind_dict() for v in self.vases],
        }

    def get_oracle_obs(self) -> dict[str, Any]:
        obs = self.get_blind_obs()
        obs["vases"] = [v.oracle_dict() for v in self.vases]
        return obs

    def reveal_plantern(self, center_row: int, center_col: int) -> int:
        """Use a Plantern (from hand if available, otherwise spend 25 sun) to reveal 3x3."""
        if self.hand_plants.get("PLANTERN", 0) > 0:
            self.hand_plants["PLANTERN"] -= 1
        elif self.sun >= PLANTERN_COST:
            self.sun -= PLANTERN_COST
            self.plantern_spend += PLANTERN_COST
        else:
            return 0
        self.steps += 1
        revealed = 0
        for v in self.vases:
            if not v.broken and abs(v.row - center_row) <= 1 and abs(v.col - center_col) <= 1:
                if not v.revealed:
                    v.revealed = True
                    revealed += 1
        return revealed

    def break_vase(self, row: int, col: int, trigger_chain: bool = True) -> None:
        v = self._vase_at(row, col)
        if v is None or v.broken:
            return
        v.broken = True
        v.revealed = True
        self.vases_broken += 1
        if trigger_chain:
            self.steps += 1

        if v.content_type == VaseContentType.SUN:
            gain = v.sun_count * SUN_PER_DROP
            self.sun += gain
            self.sun_dropped += gain
        elif v.content_type == VaseContentType.SEED and v.seed_type:
            self.hand_plants[v.seed_type] = self.hand_plants.get(v.seed_type, 0) + 1
            # Auto-deploy persistent lane shooters conservatively
            if v.seed_type in ("LEFTPEATER", "SNOWPEA", "PEASHOOTER", "THREEPEATER", "WALLNUT"):
                self.lane_defense[v.row] += PLANT_VALUE[v.seed_type]
                self.hand_plants[v.seed_type] -= 1
        elif v.content_type == VaseContentType.ZOMBIE and v.zombie_type:
            hp = ZOMBIE_HP[v.zombie_type]
            if v.zombie_type == "JACK_IN_THE_BOX" and self._rng.random() < 0.35:
                # Matches ScaryPotterJackExplode(posX, posY): 3x3 pot shatter
                self.jack_explosions += 1
                self.lane_defense[v.row] = max(0, self.lane_defense[v.row] - 250)
                if trigger_chain:
                    for nb in self.vases:
                        if not nb.broken and abs(nb.row - v.row) <= 1 and abs(nb.col - v.col) <= 1:
                            self.break_vase(nb.row, nb.col, trigger_chain=False)
            self.lane_threat[v.row] += hp
            self._resolve_lane(v.row)

    def _resolve_lane(self, row: int) -> None:
        if self.lane_threat[row] <= 0:
            return
        # Use existing lane defense first
        absorbed = min(self.lane_defense[row], self.lane_threat[row])
        self.lane_defense[row] -= absorbed
        self.lane_threat[row] -= absorbed

        # Use Squash / Potato Mine from hand for high-HP zombies
        while self.lane_threat[row] >= 1200 and self.hand_plants.get("SQUASH", 0) > 0:
            self.hand_plants["SQUASH"] -= 1
            self.lane_threat[row] = max(0, self.lane_threat[row] - PLANT_VALUE["SQUASH"])
        while self.lane_threat[row] >= 1200 and self.hand_plants.get("POTATOMINE", 0) > 0:
            self.hand_plants["POTATOMINE"] -= 1
            self.lane_threat[row] = max(0, self.lane_threat[row] - PLANT_VALUE["POTATOMINE"])

        # Spend Squash/Mine on remaining moderate threat if needed
        if self.lane_threat[row] > 0 and self.hand_plants.get("SQUASH", 0) > 0:
            self.hand_plants["SQUASH"] -= 1
            self.lane_threat[row] = max(0, self.lane_threat[row] - PLANT_VALUE["SQUASH"])
        elif self.lane_threat[row] > 0 and self.hand_plants.get("POTATOMINE", 0) > 0:
            self.hand_plants["POTATOMINE"] -= 1
            self.lane_threat[row] = max(0, self.lane_threat[row] - PLANT_VALUE["POTATOMINE"])

        # Emergency Cherry Bomb if still lethal and affordable
        if self.lane_threat[row] > 0 and self.sun >= CHERRY_COST:
            self.sun -= CHERRY_COST
            self.cherry_spend += CHERRY_COST
            for r in range(max(0, row - 1), min(ROWS, row + 2)):
                self.lane_threat[r] = max(0, self.lane_threat[r] - 1800)

        if self.lane_threat[row] > 0 and self.all_vases_broken():
            self.overrun = True
            self.failure_cause = f"lane_{row}_overrun_{self.lane_threat[row]}hp"

    def all_vases_broken(self) -> bool:
        return all(v.broken for v in self.vases)

    def finalize_metrics(self) -> FlagMetrics:
        # Finalize any residual threats across lanes
        for r in range(ROWS):
            if self.lane_threat[r] > 0:
                self._resolve_lane(r)
        cleared = not self.overrun and all(t <= 0 for t in self.lane_threat) and self.all_vases_broken()
        if not cleared and self.failure_cause is None:
            worst = max(range(ROWS), key=lambda r: self.lane_threat[r])
            self.failure_cause = f"lane_{worst}_overrun_{self.lane_threat[worst]}hp"
        return FlagMetrics(
            stage=self.stage,
            seed=self.seed,
            extra_gargantuars=extra_gargantuars_for_stage(self.stage),
            cleared=cleared,
            failure_cause=None if cleared else self.failure_cause,
            sun_start=self.sun_start,
            sun_end=self.sun,
            sun_delta=self.sun - self.sun_start,
            sun_dropped=self.sun_dropped,
            plantern_spend=self.plantern_spend,
            cherry_spend=self.cherry_spend,
            steps=self.steps,
            vases_broken=self.vases_broken,
            jack_explosions=self.jack_explosions,
            damage_taken_overrun=sum(self.lane_threat),
        )

    def render_ascii(self, oracle: bool = False) -> str:
        lines = [f"Stage {self.stage} (seed={self.seed}, sun={self.sun}, extra_garg={extra_gargantuars_for_stage(self.stage)})"]
        for r in range(ROWS):
            cells = []
            for c in range(POT_COL_MIN, POT_COL_MAX + 1):
                v = self._vase_at(r, c)
                assert v is not None
                if v.broken:
                    cells.append(" . ")
                elif not oracle and not v.revealed:
                    cells.append(" L " if v.is_leaf else " ? ")
                elif v.content_type == VaseContentType.SUN:
                    cells.append(" $ ")
                elif v.content_type == VaseContentType.SEED:
                    cells.append(" P ")
                elif v.zombie_type == "GARGANTUAR":
                    cells.append(" G ")
                elif v.zombie_type == "JACK_IN_THE_BOX":
                    cells.append(" J ")
                else:
                    cells.append(" Z ")
            lines.append(f"r{r}: " + "".join(cells) + f"  | def={self.lane_defense[r]} thr={self.lane_threat[r]}")
        return "\n".join(lines)
