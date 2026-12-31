"""Source-aligned VBE simulation layer (no native runtime assets required).

This module wires the native-source-derived layout, resource and zombie
state machines into a single board so policies and benchmarks no longer run
on the old toy combat model.

Important boundary: this is *source-aligned*, not yet *runtime-verified*.
Until a legal main.pak is present and golden traces match tick-by-tick, results
must still be labelled `source-aligned-diagnostic` and are not leaderboard
eligible. See docs/ENGINE_PARITY_AND_METRICS_AUDIT.md.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional

from . import native_layout as nl
from . import native_resources as nr
from . import native_zombie as nz

MAX_ROWS = 5
MAX_COLS = 9
LAWN_XMIN = 40
LAWN_YMIN = 80
CELL_W = 80
CELL_H = 100

PLANTERN_COST = 25
CHERRY_COST = 150
SUN_VALUE = 25
SUN_COLLECT_RADIUS = 30.0
CHERRY_RADIUS = 115.0
POTATO_RADIUS = 60.0
GARG_SMASH_DAMAGE = 1800
# [DERIVED: main.pak .reanim absent] Fallback frame counts only allow the
# source-aligned state machine to advance; replace with asset-verified counts
# before claiming tick-exact parity.
SMASH_FRAME_COUNT = 16
THROW_FRAME_COUNT = 18
IMP_LAND_FRAME_COUNT = 12

ZOMBIE_BODY_HP = {
    "NORMAL": 270,
    "PAIL": 270,
    "JACK_IN_THE_BOX": 500,
    "GARGANTUAR": 3000,
    "IMP": 270,
}
ZOMBIE_HELM_HP = {"PAIL": 1100}
PLANT_HP = {
    "LEFTPEATER": 300,
    "REPEATER": 300,
    "SNOWPEA": 300,
    "PEASHOOTER": 300,
    "THREEPEATER": 300,
    "WALLNUT": 4000,
    "SQUASH": 4000,
    "POTATOMINE": 300,
    "PLANTERN": 300,
    "CHERRYBOMB": 300,
}
PLANT_ATTACK_DAMAGE = {
    "LEFTPEATER": 20,
    "REPEATER": 20,
    "SNOWPEA": 20,
    "PEASHOOTER": 20,
    "THREEPEATER": 20,
}

_SEED_MAP = {
    "SEED_LEFTPEATER": nr.SeedType.SEED_LEFTPEATER,
    "SEED_SNOWPEA": nr.SeedType.SEED_SNOWPEA,
    "SEED_PEASHOOTER": nr.SeedType.SEED_PEASHOOTER,
    "SEED_THREEPEATER": nr.SeedType.SEED_THREEPEATER,
    "SEED_WALLNUT": nr.SeedType.SEED_WALLNUT,
    "SEED_SQUASH": nr.SeedType.SEED_SQUASH,
    "SEED_POTATOMINE": nr.SeedType.SEED_POTATOMINE,
    "SEED_PLANTERN": nr.SeedType.SEED_PLANTERN,
    "SEED_CHERRYBOMB": nr.SeedType.SEED_CHERRYBOMB,
}
_ZOMBIE_MAP = {
    "ZOMBIE_NORMAL": nz.VbeZombieType.NORMAL,
    "ZOMBIE_PAIL": nz.VbeZombieType.PAIL,
    "ZOMBIE_JACK_IN_THE_BOX": nz.VbeZombieType.JACK_IN_THE_BOX,
    "ZOMBIE_GARGANTUAR": nz.VbeZombieType.GARGANTUAR,
    "ZOMBIE_IMP": nz.VbeZombieType.IMP,
}
_CONTENT_MAP = {
    nl.ScaryPotType.SCARYPOT_SEED: "SEED",
    nl.ScaryPotType.SCARYPOT_ZOMBIE: "ZOMBIE",
    nl.ScaryPotType.SCARYPOT_SUN: "SUN",
}


class VaseContentType(str, Enum):
    SEED = "SEED"
    ZOMBIE = "ZOMBIE"
    SUN = "SUN"


class _RandomAdapter:
    """Adapt SexyMTRand to the random.Random methods used by native_resources."""

    def __init__(self, rng: nz.SexyMTRand) -> None:
        self._rng = rng

    def randrange(self, n: int) -> int:
        return self._rng.rand_int(n)

    def randint(self, a: int, b: int) -> int:
        return self._rng.rand_range_int(a, b)

    def uniform(self, a: float, b: float) -> float:
        return self._rng.rand_range_float(a, b)


@dataclass
class Vase:
    row: int
    col: int
    content_type: VaseContentType
    seed_type: Optional[str] = None
    zombie_type: Optional[str] = None
    sun_count: int = 0
    is_leaf: bool = False
    revealed: bool = False
    broken: bool = False
    _pot: Optional[nl.ScaryPot] = field(default=None, repr=False)

    def blind_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "row": self.row,
            "col": self.col,
            "is_leaf": self.is_leaf,
            "revealed": self.revealed,
            "broken": self.broken,
        }
        if self.broken or self.revealed:
            data["content_type"] = self.content_type.value
            if self.content_type == VaseContentType.SEED:
                data["seed_type"] = self.seed_type
            elif self.content_type == VaseContentType.ZOMBIE:
                data["zombie_type"] = self.zombie_type
            elif self.content_type == VaseContentType.SUN:
                data["sun_count"] = self.sun_count
        return data

    def oracle_dict(self) -> dict[str, Any]:
        data = self.blind_dict()
        data["content_type"] = self.content_type.value
        if self.content_type == VaseContentType.SEED:
            data["seed_type"] = self.seed_type
        elif self.content_type == VaseContentType.ZOMBIE:
            data["zombie_type"] = self.zombie_type
        elif self.content_type == VaseContentType.SUN:
            data["sun_count"] = self.sun_count
        return data


@dataclass
class Plant:
    row: int
    col: int
    seed_type: str
    hp: int
    state: str = "idle"
    state_counter: int = 0
    attack_counter: int = 0
    age: int = 0
    dead: bool = False
    target_row: int = -1
    target_col: int = -1
    target_x: float = 0.0

    @property
    def center_x(self) -> float:
        return LAWN_XMIN + self.col * CELL_W + CELL_W / 2

    @property
    def center_y(self) -> float:
        return LAWN_YMIN + self.row * CELL_H + 40


@dataclass
class Projectile:
    row: int
    x: float
    y: float
    damage: int = 20
    snow: bool = False
    dead: bool = False


@dataclass
class TickResult:
    tick: int
    stage: int
    cleared: bool
    overrun: bool
    sun: int
    alive_zombies: int
    alive_plants: int
    vases_left: int


class VBEGame:
    """One Vasebreaker Endless stage driven by native-source state machines."""

    def __init__(self, stage: int, seed: int, sun: int = 0, *, timing_config: Optional[dict[str, Any]] = None) -> None:
        if stage < 0:
            raise ValueError("stage must be >= 0")
        self.stage = stage
        self.seed = seed
        self.rng = nz.SexyMTRand(seed)
        self.timing_config = (
            timing_config
            if timing_config is not None
            else nz.ReanimTimingConfig(
                smash_frame_count=SMASH_FRAME_COUNT,
                throw_frame_count=THROW_FRAME_COUNT,
                imp_land_frame_count=IMP_LAND_FRAME_COUNT,
            )
        )
        self._debug_init_sun = sun

        init = nl.init_vbe_level_state(self.rng, stage)
        self.layout = init.layout
        self.pots: list[nl.ScaryPot] = list(init.layout.pots)
        self.vases: list[Vase] = [self._make_vase(p) for p in self.pots]
        self._vase_by_cell: dict[tuple[int, int], Vase] = {
            (v.row, v.col): v for v in self.vases
        }
        self.unopened: set[tuple[int, int]] = {
            (v.col, v.row) for v in self.vases if not v.broken
        }

        self.res = nr.VasebreakerResourceMachine(
            rng=_RandomAdapter(self.rng),
            unopened_vases=set(self.unopened),
            occupied_plants=set(),
        )
        if sun:
            self.res.add_sun_money(sun)

        self.plants: list[Plant] = []
        self.zombies: list[nz.VbeZombie] = []
        self.projectiles: list[Projectile] = []

        self.tick_count = 0
        self.overrun = False
        self.failure_cause: Optional[str] = None
        self.cleared = False
        self.steps = 0
        self.vases_broken = 0
        self.jack_explosions = 0
        self.cherry_uses = 0
        self.sun_spawned_total = 0
        self.sun_collected_total = 0
        self._last_sun = self.res.sun_money
        self._cleared_tick: Optional[int] = None
        self._sync_revealed()

    @staticmethod
    def _make_vase(pot: nl.ScaryPot) -> Vase:
        content = _CONTENT_MAP[pot.pot_type]
        seed_name = None
        zombie_name = None
        if pot.pot_type == nl.ScaryPotType.SCARYPOT_SEED:
            seed_name = pot.seed_type.name.removeprefix("SEED_")
        elif pot.pot_type == nl.ScaryPotType.SCARYPOT_ZOMBIE:
            zombie_name = pot.zombie_type.name.removeprefix("ZOMBIE_")
        return Vase(
            row=pot.grid_y,
            col=pot.grid_x,
            content_type=VaseContentType(content),
            seed_type=seed_name,
            zombie_type=zombie_name,
            sun_count=pot.sun_count,
            is_leaf=pot.state == nl.GridItemState.GRIDITEM_STATE_SCARY_POT_LEAF,
            _pot=pot,
        )

    @property
    def sun(self) -> int:
        return self.res.sun_money

    @sun.setter
    def sun(self, value: int) -> None:
        self.res.sun_money = max(0, int(value))

    def all_vases_broken(self) -> bool:
        return not self.unopened

    def alive_zombies(self) -> list[nz.VbeZombie]:
        return [z for z in self.zombies if not z.dead]

    def alive_plants(self) -> list[Plant]:
        return [p for p in self.plants if not p.dead]

    def _sync_revealed(self) -> None:
        lanterns = [p for p in self.plants if not p.dead and p.seed_type == "PLANTERN"]
        for v in self.vases:
            if v.broken:
                v.revealed = True
                continue
            v.revealed = any(
                abs(p.row - v.row) <= 1 and abs(p.col - v.col) <= 1 for p in lanterns
            )

    def get_blind_obs(self) -> dict[str, Any]:
        self._sync_revealed()
        return {
            "stage": self.stage,
            "tick": self.tick_count,
            "sun": self.res.sun_money,
            "vases": [v.blind_dict() for v in self.vases],
            "hand_plants": self._hand_plants_obs(),
            "zombies": [self._zombie_obs(z) for z in self.alive_zombies()],
            "plants": [
                {
                    "row": p.row,
                    "col": p.col,
                    "seed_type": p.seed_type,
                    "hp": p.hp,
                    "state": p.state,
                }
                for p in self.alive_plants()
            ],
            "cherry_ready": self.res.cherry_bomb_packet.active,
            "cherry_refresh": self.res.cherry_bomb_packet.refresh_counter,
        }

    def _hand_plants_obs(self) -> dict[str, int]:
        hand: dict[str, int] = {}
        for packet in self._usable_seed_coins():
            if packet.is_being_collected:
                continue
            name = nr.SeedType(packet.usable_seed_type).name.removeprefix("SEED_")
            hand[name] = hand.get(name, 0) + 1
        if self.res.cursor.is_plant_in_cursor():
            name = self.res.cursor.seed_type.name.removeprefix("SEED_")
            hand[name] = hand.get(name, 0) + 1
        return hand

    def get_oracle_obs(self) -> dict[str, Any]:
        obs = self.get_blind_obs()
        obs["vases"] = [v.oracle_dict() for v in self.vases]
        return obs

    @staticmethod
    def _zombie_obs(z: nz.VbeZombie) -> dict[str, Any]:
        return {
            "row": z.row,
            "type": z.zombie_type.name,
            "x": round(z.pos_x, 2),
            "hp": z.body_health,
            "helm_hp": z.helm_health,
            "phase": z.phase.name if hasattr(z.phase, "name") else str(z.phase),
            "eating": z.is_eating,
        }

    def _usable_seed_coins(self) -> list[nr.CoinState]:
        return [
            c
            for c in self.res.coins.values()
            if not c.dead and c.coin_type == nr.CoinType.COIN_USABLE_SEED_PACKET
        ]

    def break_vase(self, row: int, col: int) -> bool:
        if self.cleared or self.overrun:
            return False
        vase = self._vase_by_cell.get((row, col))
        if vase is None or vase.broken:
            return False
        pot = vase._pot
        assert pot is not None
        vase.broken = True
        self.unopened.discard((col, row))
        self.res.unopened_vases = set(self.unopened)
        self.vases_broken += 1
        self.steps += 1

        if pot.pot_type == nl.ScaryPotType.SCARYPOT_SUN:
            self.res.on_vase_opened_sun(col, row, pot.sun_count)
            self.sun_spawned_total += pot.sun_count * SUN_VALUE
        elif pot.pot_type == nl.ScaryPotType.SCARYPOT_SEED:
            self.res.on_vase_opened_seed(col, row, _SEED_MAP[pot.seed_type.name])
        elif pot.pot_type == nl.ScaryPotType.SCARYPOT_ZOMBIE:
            self._spawn_zombie(pot.zombie_type.name, row, col)
        else:
            raise AssertionError(f"Unhandled pot type {pot.pot_type}")

        self._sync_revealed()
        self._check_stage_clear()
        return True

    def _spawn_zombie(self, zombie_name: str, row: int, col: int) -> nz.VbeZombie:
        ztype = _ZOMBIE_MAP[zombie_name]
        pot_x = float(LAWN_XMIN + col * CELL_W)
        pot_y = float(LAWN_YMIN + row * CELL_H)
        z = nz.spawn_vbe_zombie(
            ztype,
            row,
            pot_pixel_x=pot_x,
            rng=self.rng,
            is_scary_potter=True,
            pos_y=pot_y,
            timing_config=self.timing_config,
        )
        z.pos_x = pot_x
        self.zombies.append(z)
        return z

    def click_coin(self, coin_id: int) -> bool:
        return self.res.click_coin(coin_id).ok

    def collect_all_sun(self) -> int:
        n = 0
        for coin in list(self.res.coins.values()):
            if coin.dead or coin.is_being_collected:
                continue
            if coin.is_sun() and self.res.click_coin(coin.coin_id).ok:
                n += 1
        return n

    def collect_all_seed_packets(self) -> int:
        n = 0
        for coin in list(self.res.coins.values()):
            if coin.dead or coin.is_being_collected:
                continue
            if coin.coin_type == nr.CoinType.COIN_USABLE_SEED_PACKET:
                if self.res.click_coin(coin.coin_id).ok:
                    n += 1
        return n

    def _coin_for_seed(self, seed_name: str) -> Optional[nr.CoinState]:
        for coin in self._usable_seed_coins():
            if coin.usable_seed_type == _SEED_MAP[f"SEED_{seed_name}"]:
                return coin
        return None

    def _ensure_plant_in_cursor(self, seed_name: str) -> bool:
        if self.res.cursor.is_plant_in_cursor() and self.res.cursor.seed_type == _SEED_MAP[f"SEED_{seed_name}"]:
            return True
        if self.res.cursor.is_plant_in_cursor():
            self.res.cancel_cursor()
        if seed_name == "CHERRYBOMB":
            return self.res.click_bank_packet(0).ok
        coin = self._coin_for_seed(seed_name)
        if coin is None:
            return False
        return self.res.click_coin(coin.coin_id).ok

    def plant_from_coin(self, seed_name: str, row: int, col: int) -> bool:
        if self.cleared or self.overrun:
            return False
        if seed_name not in {k.removeprefix("SEED_") for k in _SEED_MAP}:
            raise ValueError(f"Unknown seed {seed_name}")
        if not self._ensure_plant_in_cursor(seed_name):
            return False
        result = self.res.place_selected_plant(col, row)
        if not result.ok:
            return False
        event = result.placement
        assert event is not None
        self._on_planted(event)
        self.steps += 1
        return True

    def plant_cherry(self, row: int, col: int) -> bool:
        if self.cleared or self.overrun:
            return False
        if not self.res.click_bank_packet(0).ok:
            return False
        result = self.res.place_selected_plant(col, row)
        if not result.ok:
            self.res.cancel_cursor()
            return False
        event = result.placement
        assert event is not None
        self._on_planted(event)
        self.cherry_uses += 1
        self.steps += 1
        return True

    def _on_planted(self, event: nr.PlantPlacementEvent) -> None:
        seed_name = event.seed_type.name.removeprefix("SEED_")
        if seed_name == "CHERRYBOMB":
            state, counter = "exploding", 100
        elif seed_name == "POTATOMINE":
            state, counter = "notready", 1500
        elif seed_name == "SQUASH":
            state, counter = "notready", 0
        else:
            state, counter = "idle", 0
        attack_counter = 0
        if seed_name in PLANT_ATTACK_DAMAGE:
            attack_counter = self.rng.rand_range_int(0, 150)
        plant = Plant(
            row=event.grid_y,
            col=event.grid_x,
            seed_type=seed_name,
            hp=PLANT_HP.get(seed_name, 300),
            state=state,
            state_counter=counter,
            attack_counter=attack_counter,
        )
        self.plants.append(plant)

    def reveal_plantern(self, row: int, col: int) -> int:
        if self.cleared or self.overrun:
            return 0
        if not self._ensure_plant_in_cursor("PLANTERN"):
            return 0
        result = self.res.place_selected_plant(col, row)
        if not result.ok:
            return 0
        event = result.placement
        assert event is not None
        self._on_planted(event)
        self.steps += 1
        self._sync_revealed()
        return sum(
            1
            for v in self.vases
            if not v.broken
            and v.revealed
            and abs(v.row - row) <= 1
            and abs(v.col - col) <= 1
        )

    def tick(self, ticks: int = 1) -> TickResult:
        if ticks < 0:
            raise ValueError("ticks must be >= 0")
        for _ in range(ticks):
            if self.cleared or self.overrun:
                break
            self._step_one_tick()
        return self._tick_result()

    def _tick_result(self) -> TickResult:
        return TickResult(
            tick=self.tick_count,
            stage=self.stage,
            cleared=self.cleared,
            overrun=self.overrun,
            sun=self.res.sun_money,
            alive_zombies=len(self.alive_zombies()),
            alive_plants=len(self.alive_plants()),
            vases_left=len(self.unopened),
        )

    def _step_one_tick(self) -> None:
        self.tick_count += 1
        self.res.step_tick(1)
        self._update_sun_credit()
        self._update_plants()
        self._update_zombies()
        self._update_projectiles()
        self._cleanup()
        self._sync_revealed()
        self._check_overrun()
        self._check_stage_clear()

    def _update_sun_credit(self) -> None:
        if self.res.sun_money > self._last_sun:
            self.sun_collected_total += self.res.sun_money - self._last_sun
        self._last_sun = self.res.sun_money

    def _update_plants(self) -> None:
        for p in list(self.plants):
            if p.dead:
                continue
            p.age += 1
            if p.seed_type == "CHERRYBOMB":
                p.state_counter -= 1
                if p.state_counter <= 0:
                    self._cherry_explode(p)
            elif p.seed_type == "POTATOMINE":
                self._update_potato(p)
            elif p.seed_type == "SQUASH":
                self._update_squash(p)
            elif p.seed_type in PLANT_ATTACK_DAMAGE:
                self._update_shooter(p)

    def _update_potato(self, p: Plant) -> None:
        if p.state == "notready":
            p.state_counter -= 1
            if p.state_counter <= 0:
                p.state, p.state_counter = "rising", 50
        elif p.state == "rising":
            p.state_counter -= 1
            if p.state_counter <= 0:
                p.state, p.state_counter = "armed", 0
        elif p.state == "armed":
            if self._zombie_in_radius(p.row, p.center_x, 0, POTATO_RADIUS):
                self._kill_plants_in_radius(p.center_x, p.center_y, POTATO_RADIUS)
                self._kill_zombies_in_radius(p.row, p.center_x, p.center_y, POTATO_RADIUS)
                p.dead = True
                self.res.clear_plant_cell(p.col, p.row)

    def _update_squash(self, p: Plant) -> None:
        target = self._nearest_zombie_in_row(p.row, p.center_x, 180)
        if p.state == "notready":
            if target is not None:
                p.state, p.state_counter = "look", 80
                p.target_row, p.target_col = target.row, int((target.pos_x - LAWN_XMIN) // CELL_W)
                p.target_x = target.pos_x - 10.0
        elif p.state == "look":
            p.state_counter -= 1
            if p.state_counter <= 0:
                p.state, p.state_counter = "prelaunch", 45
        elif p.state == "prelaunch":
            fresh = self._nearest_zombie_in_row(p.row, p.center_x, 180)
            if fresh is not None:
                p.target_row = fresh.row
                p.target_col = int((fresh.pos_x - LAWN_XMIN) // CELL_W)
                p.target_x = fresh.pos_x - 10.0
            p.state_counter -= 1
            if p.state_counter <= 0:
                p.state, p.state_counter = "rising", 50
        elif p.state == "rising":
            p.state_counter -= 1
            p.col = max(0, min(MAX_COLS - 1, int((p.target_x - LAWN_XMIN) // CELL_W)))
            p.target_col = p.col
            if p.state_counter <= 0:
                p.state, p.state_counter = "falling", 10
        elif p.state == "falling":
            p.state_counter -= 1
            if p.state_counter == 5:
                self._kill_zombies_in_radius(p.row, p.target_x + 52, p.center_y, 115)
            if p.state_counter <= 0:
                p.dead = True
                self.res.clear_plant_cell(p.col, p.row)

    def _update_shooter(self, p: Plant) -> None:
        p.attack_counter -= 1
        if p.attack_counter <= 0:
            self._fire_pea(p, p.row)
            p.attack_counter = 150 - self.rng.rand_int(15)
        if p.seed_type in ("LEFTPEATER", "REPEATER") and p.attack_counter == 25:
            self._fire_pea(p, p.row)

    def _row_has_zombie_ahead(self, row: int, x: float) -> bool:
        return any(
            not z.dead and z.row == row and z.pos_x + 60 > x and z.pos_x < 760
            for z in self.zombies
        )

    def _fire_pea(self, p: Plant, row: int) -> None:
        if not (0 <= row < MAX_ROWS):
            return
        if not self._row_has_zombie_ahead(row, p.center_x):
            return
        self.projectiles.append(
            Projectile(
                row=row,
                x=p.center_x + 20,
                y=p.center_y - 20,
                damage=PLANT_ATTACK_DAMAGE[p.seed_type],
                snow=p.seed_type == "SNOWPEA",
            )
        )
        if p.seed_type == "THREEPEATER":
            for rr in (row - 1, row + 1):
                if 0 <= rr < MAX_ROWS and self._row_has_zombie_ahead(rr, p.center_x):
                    self.projectiles.append(
                        Projectile(
                            row=rr,
                            x=p.center_x + 20,
                            y=LAWN_YMIN + rr * CELL_H + CELL_H / 2 - 20,
                            damage=20,
                        )
                    )

    def _update_projectiles(self) -> None:
        for proj in list(self.projectiles):
            if proj.dead:
                continue
            proj.x += 3.33
            if proj.x > 760:
                proj.dead = True
                continue
            for z in self.zombies:
                if z.dead or z.row != proj.row:
                    continue
                if z.pos_x - 20 <= proj.x <= z.pos_x + 80:
                    self._damage_zombie(z, proj.damage)
                    if proj.snow and not z.dead:
                        self._chill_zombie(z)
                    proj.dead = True
                    break
        self.projectiles = [p for p in self.projectiles if not p.dead]

    def _chill_zombie(self, z: nz.VbeZombie) -> None:
        nz.apply_chill(z)

    def _update_zombies(self) -> None:
        for z in list(self.zombies):
            if z.dead:
                continue
            target = self._find_plant_target(z)
            has_pot = self._zombie_has_pot_target(z)
            event = nz.step_tick(
                z,
                self.rng,
                has_plant_target=target is not None,
                has_scary_pot_target=has_pot,
                use_ground_cycle_average=True,
                imp_timing_config=self.timing_config,
            )
            if event.eat_damage > 0 and target is not None:
                target.hp -= event.eat_damage
                if target.hp <= 0:
                    self._kill_plant(target)
            if event.spawned_imp is not None:
                self.zombies.append(event.spawned_imp)
            if event.special_event:
                self._handle_special_event(z, event.special_event)

    def _handle_special_event(self, z: nz.VbeZombie, special: str) -> None:
        if special == "explode":
            self.jack_explosions += 1
            gx = self._pixel_to_grid_x(z.pos_x)
            gy = self._pixel_to_grid_y(z.pos_y)
            self._kill_plants_in_radius(z.pos_x + 20, z.pos_y + 40, 115)
            self._kill_zombies_in_radius(gy, z.pos_x + 20, z.pos_y + 40, 115, exclude=z)
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    self._break_pot_by_grid(gy + dy, gx + dx)
        elif special in ("smash_impact", "smash_impact_and_done"):
            gx = self._pixel_to_grid_x(z.pos_x)
            gy = self._pixel_to_grid_y(z.pos_y)
            for p in list(self.plants):
                if not p.dead and p.row == gy and p.col == gx:
                    p.hp -= GARG_SMASH_DAMAGE
                    if p.hp <= 0:
                        self._kill_plant(p)
            self._break_pot_by_grid(gy, gx)

    def _break_pot_by_grid(self, row: int, col: int) -> None:
        if (row, col) in self._vase_by_cell and not self._vase_by_cell[(row, col)].broken:
            self.break_vase(row, col)

    @staticmethod
    def _pixel_to_grid_x(x: float) -> int:
        return max(0, min(MAX_COLS - 1, int((x - LAWN_XMIN) // CELL_W)))

    @staticmethod
    def _pixel_to_grid_y(y: float) -> int:
        return max(0, min(MAX_ROWS - 1, int((y - LAWN_YMIN) // CELL_H)))

    def _find_plant_target(self, z: nz.VbeZombie) -> Optional[Plant]:
        for p in self.alive_plants():
            if p.row != z.row:
                continue
            if z.pos_x - 30 <= p.center_x + 30 and z.pos_x + 30 >= p.center_x - 30:
                return p
        return None

    def _zombie_has_pot_target(self, z: nz.VbeZombie) -> bool:
        gx = self._pixel_to_grid_x(z.pos_x + 10)
        gy = self._pixel_to_grid_y(z.pos_y)
        return (gy, gx) in self._vase_by_cell and not self._vase_by_cell[(gy, gx)].broken

    def _zombie_in_radius(self, row: int, x: float, y: float, radius: float) -> bool:
        return any(
            not z.dead and z.row == row and abs(z.pos_x - x) <= radius for z in self.zombies
        )

    def _nearest_zombie_in_row(self, row: int, x: float, radius: float) -> Optional[nz.VbeZombie]:
        candidates = [
            z
            for z in self.zombies
            if not z.dead and z.row == row and abs(z.pos_x - x) <= radius
        ]
        return min(candidates, key=lambda z: abs(z.pos_x - x)) if candidates else None

    def _damage_zombie(self, z: nz.VbeZombie, damage: int) -> None:
        remaining = damage
        if z.helm_health > 0:
            absorbed = min(z.helm_health, remaining)
            z.helm_health -= absorbed
            remaining -= absorbed
        if remaining > 0:
            z.body_health -= remaining
        if z.body_health <= 0:
            z.dead = True

    def _cherry_explode(self, p: Plant) -> None:
        self._kill_zombies_in_radius(p.row, p.center_x, p.center_y, CHERRY_RADIUS)
        p.dead = True
        self.res.clear_plant_cell(p.col, p.row)

    def _kill_zombies_in_radius(
        self, row: int, x: float, y: float, radius: float, *, exclude: Optional[nz.VbeZombie] = None
    ) -> int:
        killed = 0
        for z in self.zombies:
            if z.dead or z is exclude:
                continue
            if abs(z.row - row) > 1:
                continue
            zx = z.pos_x + 30
            zy = z.pos_y + 40
            if math.hypot(zx - x, zy - y) <= radius:
                z.dead = True
                killed += 1
        return killed

    def _kill_plants_in_radius(self, x: float, y: float, radius: float) -> int:
        killed = 0
        for p in self.plants:
            if p.dead:
                continue
            if math.hypot(p.center_x - x, p.center_y - y) <= radius:
                self._kill_plant(p)
                killed += 1
        return killed

    def _kill_plant(self, p: Plant) -> None:
        if p.dead:
            return
        p.dead = True
        self.res.clear_plant_cell(p.col, p.row)

    def _cleanup(self) -> None:
        for p in self.plants:
            if p.dead:
                self.res.clear_plant_cell(p.col, p.row)
        self.plants = [p for p in self.plants if not p.dead]
        self.zombies = [z for z in self.zombies if not z.dead]

    def _check_overrun(self) -> None:
        if self.overrun:
            return
        for z in self.zombies:
            if not z.dead and z.pos_x < 0:
                self.overrun = True
                self.failure_cause = f"zombie_{z.zombie_type.name.lower()}_entered_house_row_{z.row}"
                return

    def _check_stage_clear(self) -> None:
        if self.cleared or self.overrun:
            return
        if not self.all_vases_broken():
            return
        if any(not z.dead for z in self.zombies):
            return
        self.cleared = True
        self._cleared_tick = self.tick_count
        self.res.on_stage_clear()
        for _ in range(200):
            if not any(not c.dead and c.is_sun() for c in self.res.coins.values()):
                break
            self.res.step_tick(1)
            self._update_sun_credit()

    def next_stage(self) -> bool:
        """Advance to the next VBE stage, preserving sun and Cherry cooldown."""
        if not self.cleared:
            return False
        self.res.on_stage_clear()
        for _ in range(200):
            if not any(not c.dead and c.is_sun() for c in self.res.coins.values()):
                break
            self.res.step_tick(1)
            self._update_sun_credit()
        self._last_sun = self.res.sun_money
        self._debug_init_sun = self.res.sun_money
        self.stage += 1
        self.cleared = False
        self.overrun = False
        self.failure_cause = None
        self._cleared_tick = None
        self.tick_count = 0
        self.steps = 0
        self.vases_broken = 0
        self.jack_explosions = 0
        self.cherry_uses = 0
        self.sun_spawned_total = 0
        self.sun_collected_total = 0
        self.plants = []
        self.zombies = []
        self.projectiles = []
        self.res.unopened_vases = set()
        self.res.occupied_plants.clear()

        init = nl.init_vbe_level_state(self.rng, self.stage)
        self.layout = init.layout
        self.pots = list(init.layout.pots)
        self.vases = [self._make_vase(p) for p in self.pots]
        self._vase_by_cell = {(v.row, v.col): v for v in self.vases}
        self.unopened = {(v.col, v.row) for v in self.vases}
        self.res.unopened_vases = set(self.unopened)
        self._sync_revealed()
        return True

    def render_ascii(self, oracle: bool = False) -> str:
        obs = self.get_oracle_obs() if oracle else self.get_blind_obs()
        grid = [[" . " for _ in range(MAX_COLS)] for _ in range(MAX_ROWS)]
        for v in obs["vases"]:
            if v["broken"]:
                grid[v["row"]][v["col"]] = " _ "
            elif v["is_leaf"]:
                grid[v["row"]][v["col"]] = " L "
            elif v["revealed"]:
                ctype = v.get("content_type")
                if ctype == "SUN":
                    grid[v["row"]][v["col"]] = f"S{v.get('sun_count', 1)} "
                elif ctype == "SEED":
                    grid[v["row"]][v["col"]] = " P "
                elif v.get("zombie_type") == "GARGANTUAR":
                    grid[v["row"]][v["col"]] = " G "
                elif v.get("zombie_type") == "JACK_IN_THE_BOX":
                    grid[v["row"]][v["col"]] = " J "
                else:
                    grid[v["row"]][v["col"]] = " Z "
            else:
                grid[v["row"]][v["col"]] = " V "
        lines = [
            f"VBE stage={self.stage} seed={self.seed} tick={self.tick_count} sun={self.sun} "
            f"vases_left={len(self.unopened)} zombies={len(self.alive_zombies())}"
        ]
        lines.append("     " + " ".join(f"c{c}" for c in range(MAX_COLS)))
        for r in range(MAX_ROWS):
            lines.append(f"row{r} " + " ".join(grid[r]))
        return "\n".join(lines)

    def finalize_metrics(self) -> "VBEMetrics":
        return VBEMetrics(
            stage=self.stage,
            seed=self.seed,
            cleared=self.cleared,
            failure_cause=self.failure_cause,
            sun_start=self._debug_init_sun,
            sun_end=self.res.sun_money,
            sun_delta=self.res.sun_money - self._debug_init_sun,
            sun_dropped=self.sun_spawned_total,
            sun_collected=self.sun_collected_total,
            plantern_spend=0,
            cherry_spend=self.cherry_uses * CHERRY_COST,
            cherry_uses=self.cherry_uses,
            steps=self.steps,
            vases_broken=self.vases_broken,
            jack_explosions=self.jack_explosions,
            damage_taken_overrun=0,
            ticks=self.tick_count,
            evidence="source-aligned-diagnostic",
        )


@dataclass
class VBEMetrics:
    stage: int
    seed: int
    cleared: bool
    failure_cause: Optional[str]
    sun_start: int
    sun_end: int
    sun_delta: int
    sun_dropped: int
    sun_collected: int
    plantern_spend: int
    cherry_spend: int
    cherry_uses: int
    steps: int
    vases_broken: int
    jack_explosions: int
    damage_taken_overrun: int
    ticks: int
    evidence: str = "source-aligned-diagnostic"

    def to_dict(self) -> dict[str, Any]:
        return {
            "stage": self.stage,
            "seed": self.seed,
            "cleared": self.cleared,
            "failure_cause": self.failure_cause,
            "sun_start": self.sun_start,
            "sun_end": self.sun_end,
            "sun_delta": self.sun_delta,
            "sun_dropped": self.sun_dropped,
            "sun_collected": self.sun_collected,
            "plantern_spend": self.plantern_spend,
            "cherry_spend": self.cherry_spend,
            "cherry_uses": self.cherry_uses,
            "steps": self.steps,
            "vases_broken": self.vases_broken,
            "jack_explosions": self.jack_explosions,
            "damage_taken_overrun": self.damage_taken_overrun,
            "ticks": self.ticks,
            "evidence": self.evidence,
        }


def generate_vbe_board(stage: int, seed: int) -> list[Vase]:
    rng = nz.SexyMTRand(seed)
    init = nl.init_vbe_level_state(rng, stage)
    return [VBEGame._make_vase(p) for p in init.layout.pots]
