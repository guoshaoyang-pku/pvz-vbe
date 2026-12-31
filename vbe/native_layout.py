"""Native-parity Vasebreaker Endless (GAMEMODE_SCARY_POTTER_ENDLESS) layout and
level initialization slice, ported from PvZ-Portable C++ source.

Source pin:
    PvZ-Portable commit 46d936bb8784b6820c6870bb5066245dcabbc068
Primary source anchors:
    - src/Lawn/Challenge.cpp:
        MAX_SCARY_POTS (L64), Challenge::Challenge (L67-80),
        Challenge::InitLevel (L120-166),
        Challenge::ScaryPotterDontPlaceInCol (L3455-3464),
        Challenge::ScaryPotterPlacePot (L3482-3503),
        Challenge::ScaryPotterChangePotType (L3505-3533),
        Challenge::ScaryPotterPopulate (L3535-3752; Endless branch L3724-3747),
        Challenge::ScaryPotterCountPots (L3808-3820),
        Challenge::ScaryPotterCountSunInPot (L3863-3866),
        Challenge::ScaryPotterOpenPot (L3868-3915),
        Challenge::PuzzleNextStageClear (L3929-3976)
    - src/PvzpLib/PvzpCommon.cpp:
        PvzpPickArrayItemFromWeightedArray (L118-142),
        PvzpPickFromWeightedGridArray (L144-169)
    - src/PvzpLib/DataArray.h:
        DataArray::DataArrayAlloc / DataArrayFree / Iterator (L85-185)
    - src/SexyAppFramework/misc/MTRand.cpp:
        MTRand::SRand / NextNoAssert / Next(uint32_t) (L104-182)
    - src/SexyAppFramework/Common.cpp:
        Sexy::Rand(int) (L90-93)
    - src/Lawn/Board.cpp:
        PickBackground (L944-945), InitLevel (L1349-1551),
        InitLawnMowers (L1614-1635), UpdateLevelEndSequence (L1726-1736),
        IsFinalScaryPotterStage (L5152-5163), RemoveDead (L8615-8620),
        GetNumSeedsInBank (L8639-8643)
    - src/Lawn/Coin.cpp:
        Coin::GetSunValue (L1300-1303)
    - src/GameConstants.h (L26-27) & src/ConstEnums.h (L516-525, L1024-1114, L1341-1375)

Boundary notice:
    - Does NOT import or use Python's `random` module (`random.shuffle` is NOT
      equivalent to PvZ's column-major weighted array extraction + Sexy::MTRand
      modulo sampling).
    - Original PC GOTY `main.pak`/properties assets are absent; source-level
      parity with PvZ-Portable cannot by itself claim full binary/retail parity.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum
from typing import Generic, Iterator, Protocol, Sequence, TypeVar

T = TypeVar("T")

# ---------------------------------------------------------------------------
# Source-verified constants (GameConstants.h:26-27, Challenge.cpp:64,3724-3747)
# ---------------------------------------------------------------------------

MAX_GRID_SIZE_X: int = 9
MAX_GRID_SIZE_Y: int = 6
PLAYABLE_ROWS: int = MAX_GRID_SIZE_Y - 1  # 5 rows: y in 0..4
MAX_SCARY_POTS: int = 54
GRID_CELL_COUNT: int = MAX_GRID_SIZE_X * PLAYABLE_ROWS  # 45 cells in aGridArray

ENDLESS_EXCLUDED_COLS: tuple[int, ...] = (0, 1)
ENDLESS_ACTIVE_COLS: tuple[int, ...] = (2, 3, 4, 5, 6, 7, 8)
ENDLESS_TOTAL_POTS: int = 35
ENDLESS_SEED_POT_COUNT: int = 19
ENDLESS_SUN_POT_COUNT: int = 1
ENDLESS_ZOMBIE_POT_COUNT: int = 15
ENDLESS_LEAF_POT_COUNT: int = 2
ENDLESS_SQUASH_COUNT: int = 5  # Strictly 5 Squashes (Challenge.cpp:3733)
ENDLESS_MAX_EXTRA_GARGANTUARS: int = 8  # std::clamp(mSurvivalStage / 10, 0, 8)
ENDLESS_RNG_CALLS_PER_STAGE: int = 38  # 19 seed + 1 sun pos + 1 sun count + 15 zombie + 2 leaf

SUN_COIN_VALUE: int = 25  # Coin.cpp:1300-1303 (COIN_SUN -> 25)
SUN_POT_MIN_COINS: int = 1  # Rand(3) + 1 -> {1, 2, 3}
SUN_POT_MAX_COINS: int = 3

ENDLESS_INITIAL_SUN: int = 0  # Board.cpp:1365-1369
ENDLESS_LAWN_MOWER_COUNT: int = 0  # Board.cpp:1627-1634
ENDLESS_BACKGROUND: str = "BACKGROUND_2_NIGHT"  # Board.cpp:944-945
ENDLESS_CHINA_SHOP_STAGE: int = 15  # Challenge.cpp:3743-3744


# ---------------------------------------------------------------------------
# Enums matching src/ConstEnums.h
# ---------------------------------------------------------------------------


class ScaryPotType(IntEnum):
    """src/ConstEnums.h:1024-1030"""

    SCARYPOT_NONE = 0
    SCARYPOT_SEED = 1
    SCARYPOT_ZOMBIE = 2
    SCARYPOT_SUN = 3


class GridItemState(IntEnum):
    """src/ConstEnums.h:516-525 (Scary Potter subset)"""

    GRIDITEM_STATE_NORMAL = 0
    GRIDITEM_STATE_SCARY_POT_QUESTION = 3
    GRIDITEM_STATE_SCARY_POT_LEAF = 4
    GRIDITEM_STATE_SCARY_POT_ZOMBIE = 5


class SeedType(IntEnum):
    """src/ConstEnums.h:1036-1114 (VBE-relevant subset)"""

    SEED_NONE = -1
    SEED_PEASHOOTER = 0
    SEED_CHERRYBOMB = 2
    SEED_WALLNUT = 3
    SEED_POTATOMINE = 4
    SEED_SNOWPEA = 5
    SEED_SQUASH = 17
    SEED_THREEPEATER = 18
    SEED_PLANTERN = 25
    SEED_LEFTPEATER = 52


class ZombieType(IntEnum):
    """src/ConstEnums.h:1341-1375 (VBE-relevant subset)"""

    ZOMBIE_INVALID = -1
    ZOMBIE_NORMAL = 0
    ZOMBIE_PAIL = 4
    ZOMBIE_JACK_IN_THE_BOX = 15
    ZOMBIE_GARGANTUAR = 23


ENDLESS_INITIAL_SEED_BANK: tuple[SeedType, ...] = (SeedType.SEED_CHERRYBOMB,)


# ---------------------------------------------------------------------------
# Injectable Native RNG Interface & Reference Sexy::MTRand
# ---------------------------------------------------------------------------


class NativeRngProtocol(Protocol):
    """Minimal native RNG interface corresponding to Sexy::Rand(int range)."""

    def rand_int(self, range_max: int) -> int:
        """Return an integer in [0, range_max - 1] matching Sexy::Rand(range_max)."""
        ...


class SexyMTRand:
    """Source-faithful port of Sexy::MTRand (src/SexyAppFramework/misc/MTRand.cpp).

    Key native details preserved:
        - seed == 0 remaps to 4357 (MTRand.cpp:106-107).
        - Initialization uses Knuth multiplier 1812433253U (MTRand.cpp:117).
        - NextNoAssert() masks output to 31 bits: `y & 0x7FFFFFFF` (MTRand.cpp:170).
        - Next(uint32_t range) uses modulo `NextNoAssert() % range` (MTRand.cpp:175),
          NOT Python's unbiased rejection sampling.
    """

    MTRAND_N: int = 624
    MTRAND_M: int = 397
    MATRIX_A: int = 0x9908B0DF
    UPPER_MASK: int = 0x80000000
    LOWER_MASK: int = 0x7FFFFFFF
    TEMPERING_MASK_B: int = 0x9D2C5680
    TEMPERING_MASK_C: int = 0xEFC60000
    DEFAULT_SEED: int = 4357

    def __init__(self, seed: int = DEFAULT_SEED) -> None:
        self.mt: list[int] = [0] * self.MTRAND_N
        self.mti: int = self.MTRAND_N
        self.srand(seed)

    def srand(self, seed: int) -> None:
        s = seed & 0xFFFFFFFF
        if s == 0:
            s = self.DEFAULT_SEED
        self.mt[0] = s
        for i in range(1, self.MTRAND_N):
            prev = self.mt[i - 1]
            self.mt[i] = (1812433253 * (prev ^ (prev >> 30)) + i) & 0xFFFFFFFF
        self.mti = self.MTRAND_N

    def next_uint31(self) -> int:
        """Equivalent to Sexy::MTRand::NextNoAssert() -> uint32_t in [0, 0x7FFFFFFF]."""
        if self.mti >= self.MTRAND_N:
            mt = self.mt
            n = self.MTRAND_N
            m = self.MTRAND_M
            for kk in range(n - m):
                y = (mt[kk] & self.UPPER_MASK) | (mt[kk + 1] & self.LOWER_MASK)
                mt[kk] = mt[kk + m] ^ (y >> 1) ^ (self.MATRIX_A if (y & 1) else 0)
            for kk in range(n - m, n - 1):
                y = (mt[kk] & self.UPPER_MASK) | (mt[kk + 1] & self.LOWER_MASK)
                mt[kk] = mt[kk + (m - n)] ^ (y >> 1) ^ (self.MATRIX_A if (y & 1) else 0)
            y = (mt[n - 1] & self.UPPER_MASK) | (mt[0] & self.LOWER_MASK)
            mt[n - 1] = mt[m - 1] ^ (y >> 1) ^ (self.MATRIX_A if (y & 1) else 0)
            self.mti = 0

        y = self.mt[self.mti]
        self.mti += 1
        y ^= y >> 11
        y ^= (y << 7) & self.TEMPERING_MASK_B
        y ^= (y << 15) & self.TEMPERING_MASK_C
        y ^= y >> 18
        return y & 0x7FFFFFFF

    def rand_int(self, range_max: int) -> int:
        """Equivalent to Sexy::Rand(int range) -> gMTRand.Next(uint32_t(range))."""
        if range_max <= 0:
            raise ValueError(f"range_max must be positive, got {range_max}")
        return self.next_uint31() % range_max


class RecordingRng:
    """Wrapper around any NativeRngProtocol that logs every (range_max, value) call."""

    def __init__(self, inner: NativeRngProtocol) -> None:
        self._inner = inner
        self.calls: list[tuple[int, int]] = []

    def rand_int(self, range_max: int) -> int:
        val = self._inner.rand_int(range_max)
        if not (0 <= val < range_max):
            raise ValueError(
                f"Injected RNG returned out-of-range value {val} for range_max={range_max}"
            )
        self.calls.append((range_max, val))
        return val


# ---------------------------------------------------------------------------
# Weighted Array Primitives (src/PvzpLib/PvzpCommon.cpp:118-169)
# ---------------------------------------------------------------------------


@dataclass
class WeightedGridCell:
    """Equivalent to PvzpWeightedGridArray (PvzpCommon.h:54-59)."""

    x: int
    y: int
    weight: int = 1


@dataclass
class WeightedItem(Generic[T]):
    """Equivalent to PvzpWeightedArray (PvzpCommon.h:48-52)."""

    item: T
    weight: int = 1


def pick_from_weighted_grid_array(
    grid_array: Sequence[WeightedGridCell],
    rng: NativeRngProtocol,
) -> WeightedGridCell:
    """Exact port of PvzpPickFromWeightedGridArray (PvzpCommon.cpp:144-169).

    Sums all weights, draws `target = rng.rand_int(total_weight)`, and returns
    the first element where running `target -= elem.weight` drops below 0.
    """
    if not grid_array:
        raise ValueError("grid_array must not be empty")

    total_weight = sum(cell.weight for cell in grid_array)
    if total_weight <= 0:
        raise ValueError(f"total_weight must be positive, got {total_weight}")

    remaining = rng.rand_int(total_weight)
    if not (0 <= remaining < total_weight):
        raise ValueError(
            f"Injected RNG returned {remaining}, expected [0, {total_weight - 1}]"
        )

    for cell in grid_array:
        remaining -= cell.weight
        if remaining < 0:
            return cell

    raise RuntimeError("Unreachable: weighted grid selection exhausted without match")


def pick_array_item_from_weighted_array(
    items: Sequence[WeightedItem[T]],
    rng: NativeRngProtocol,
) -> WeightedItem[T]:
    """Exact port of PvzpPickArrayItemFromWeightedArray (PvzpCommon.cpp:118-142)."""
    if not items:
        raise ValueError("items must not be empty")

    total_weight = sum(entry.weight for entry in items)
    if total_weight <= 0:
        raise ValueError(f"total_weight must be positive, got {total_weight}")

    remaining = rng.rand_int(total_weight)
    if not (0 <= remaining < total_weight):
        raise ValueError(
            f"Injected RNG returned {remaining}, expected [0, {total_weight - 1}]"
        )

    for entry in items:
        remaining -= entry.weight
        if remaining < 0:
            return entry

    raise RuntimeError("Unreachable: weighted item selection exhausted without match")


# ---------------------------------------------------------------------------
# GridItem / ScaryPot Model & Native DataArray<GridItem> Slot Pool
# ---------------------------------------------------------------------------


@dataclass
class ScaryPot:
    """Native GRIDITEM_SCARY_POT fields initialized in ScaryPotterPlacePot.

    Source: Challenge.cpp:3488-3500, GridItem.cpp:41-61.
    Note: mRenderOrder is omitted from pure logic state because it is purely
    visual (Board::MakeRenderOrder(RENDER_LAYER_PLANT, aGrid->mY, 0)).
    """

    slot_index: int
    grid_x: int
    grid_y: int
    pot_type: ScaryPotType
    state: GridItemState
    seed_type: SeedType
    zombie_type: ZombieType
    sun_count: int = 0
    dead: bool = False


def scary_potter_count_sun_in_pot(pot: ScaryPot) -> int:
    """Exact port of Challenge::ScaryPotterCountSunInPot (Challenge.cpp:3863-3866)."""
    return pot.sun_count


def scary_potter_sun_value_in_pot(pot: ScaryPot) -> int:
    """Total sun value spawned when opening a SCARYPOT_SUN pot.

    Source: Challenge.cpp:3880-3886 spawns `aSunCount` COIN_SUN items;
    Coin.cpp:1300-1303 gives each COIN_SUN a value of 25 sun.
    """
    return scary_potter_count_sun_in_pot(pot) * SUN_COIN_VALUE


class NativeGridItemPool:
    """Models DataArray<GridItem> LIFO free-list allocation and index-ascending
    iteration (src/PvzpLib/DataArray.h:85-185).

    Why this matters for Stage > 0:
        ScaryPotterChangePotType iterates `mBoard->mGridItems` in ascending
        slot-index order (DataArray::Iterator). On Stage 0 the pool is empty,
        so newly allocated pots occupy slots 0..34 in placement order. On
        Stage > 0, freed slots from previously broken pots / cleared items are
        reused LIFO via `mFreeListHead`, which can permute the slot order of
        the 19 seed pots relative to placement order.
    """

    def __init__(self, max_size: int = 128) -> None:
        self._max_size = max_size
        self._slots: list[ScaryPot | None] = []
        self._free_stack: list[int] = []

    @property
    def max_used_count(self) -> int:
        return len(self._slots)

    def alloc_pot(
        self,
        *,
        grid_x: int,
        grid_y: int,
        pot_type: ScaryPotType,
        state: GridItemState,
        seed_type: SeedType,
        zombie_type: ZombieType,
        sun_count: int = 0,
    ) -> ScaryPot:
        if self._free_stack:
            slot_idx = self._free_stack.pop()
            pot = ScaryPot(
                slot_index=slot_idx,
                grid_x=grid_x,
                grid_y=grid_y,
                pot_type=pot_type,
                state=state,
                seed_type=seed_type,
                zombie_type=zombie_type,
                sun_count=sun_count,
                dead=False,
            )
            self._slots[slot_idx] = pot
            return pot

        if len(self._slots) >= self._max_size:
            raise RuntimeError(f"NativeGridItemPool full (max_size={self._max_size})")

        slot_idx = len(self._slots)
        pot = ScaryPot(
            slot_index=slot_idx,
            grid_x=grid_x,
            grid_y=grid_y,
            pot_type=pot_type,
            state=state,
            seed_type=seed_type,
            zombie_type=zombie_type,
            sun_count=sun_count,
            dead=False,
        )
        self._slots.append(pot)
        return pot

    def free_dead(self) -> None:
        """Equivalent to Board::RemoveDead for mGridItems (Board.cpp:8615-8620).

        Iterates in ascending slot index order and pushes freed indices onto
        the LIFO free list (DataArray::DataArrayFree, DataArray.h:85-93).
        """
        for idx, item in enumerate(self._slots):
            if item is not None and item.dead:
                self._slots[idx] = None
                self._free_stack.append(idx)

    def iter_live(self) -> Iterator[ScaryPot]:
        """Index-ascending live-slots-only iteration (DataArray::Iterator)."""
        for item in self._slots:
            if item is not None and not item.dead:
                yield item

    def count_live_pots(self) -> int:
        """Equivalent to Challenge::ScaryPotterCountPots (Challenge.cpp:3808-3820)."""
        return sum(1 for _ in self.iter_live())


# ---------------------------------------------------------------------------
# Deck Specification & Core ScaryPotterPopulate Functions
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PotPlacementSpec:
    """Single ScaryPotterPlacePot call specification in exact C++ order."""

    pot_type: ScaryPotType
    zombie_type: ZombieType
    seed_type: SeedType
    count: int


def extra_gargantuars_for_stage(survival_stage: int) -> int:
    """Exact port of `std::clamp(mSurvivalStage / 10, 0, 8)` (Challenge.cpp:3726).

    Stage 0..9   -> 0 extra (8 normal, 1 gargantuar)
    Stage 10..19 -> 1 extra (7 normal, 2 gargantuars)
    ...
    Stage 70..79 -> 7 extra (1 normal, 8 gargantuars)
    Stage >= 80  -> 8 extra (0 normal, 9 gargantuars)
    """
    if survival_stage < 0:
        raise ValueError(f"survival_stage must be non-negative, got {survival_stage}")
    return min(survival_stage // 10, ENDLESS_MAX_EXTRA_GARGANTUARS)


def build_vbe_deck_spec(survival_stage: int) -> tuple[PotPlacementSpec, ...]:
    """Return the exact 13-step ScaryPotterPlacePot sequence for VBE stage.

    Source: Challenge.cpp:3726-3741.
    Guarantees:
        - Strictly 5 SEED_SQUASH pots at every stage.
        - 19 seed pots + 1 sun pot + 15 zombie pots = 35 total pots.
        - Normal zombies = 8 - extra; Gargantuars = 1 + extra.
    """
    extra = extra_gargantuars_for_stage(survival_stage)
    return (
        PotPlacementSpec(ScaryPotType.SCARYPOT_SEED, ZombieType.ZOMBIE_INVALID, SeedType.SEED_LEFTPEATER, 6),
        PotPlacementSpec(ScaryPotType.SCARYPOT_SEED, ZombieType.ZOMBIE_INVALID, SeedType.SEED_SNOWPEA, 2),
        PotPlacementSpec(ScaryPotType.SCARYPOT_SEED, ZombieType.ZOMBIE_INVALID, SeedType.SEED_PEASHOOTER, 1),
        PotPlacementSpec(ScaryPotType.SCARYPOT_SEED, ZombieType.ZOMBIE_INVALID, SeedType.SEED_THREEPEATER, 2),
        PotPlacementSpec(ScaryPotType.SCARYPOT_SEED, ZombieType.ZOMBIE_INVALID, SeedType.SEED_SQUASH, ENDLESS_SQUASH_COUNT),
        PotPlacementSpec(ScaryPotType.SCARYPOT_SEED, ZombieType.ZOMBIE_INVALID, SeedType.SEED_POTATOMINE, 1),
        PotPlacementSpec(ScaryPotType.SCARYPOT_SEED, ZombieType.ZOMBIE_INVALID, SeedType.SEED_WALLNUT, 1),
        PotPlacementSpec(ScaryPotType.SCARYPOT_SEED, ZombieType.ZOMBIE_INVALID, SeedType.SEED_PLANTERN, 1),
        PotPlacementSpec(ScaryPotType.SCARYPOT_SUN, ZombieType.ZOMBIE_INVALID, SeedType.SEED_NONE, 1),
        PotPlacementSpec(ScaryPotType.SCARYPOT_ZOMBIE, ZombieType.ZOMBIE_NORMAL, SeedType.SEED_NONE, 8 - extra),
        PotPlacementSpec(ScaryPotType.SCARYPOT_ZOMBIE, ZombieType.ZOMBIE_PAIL, SeedType.SEED_NONE, 5),
        PotPlacementSpec(ScaryPotType.SCARYPOT_ZOMBIE, ZombieType.ZOMBIE_JACK_IN_THE_BOX, SeedType.SEED_NONE, 1),
        PotPlacementSpec(ScaryPotType.SCARYPOT_ZOMBIE, ZombieType.ZOMBIE_GARGANTUAR, SeedType.SEED_NONE, 1 + extra),
    )


def build_initial_grid_array() -> list[WeightedGridCell]:
    """Build column-major 9x5 grid array (45 entries, weight=1).

    Source: Challenge.cpp:3537-3550:
        for (int aGridX = 0; aGridX < MAX_GRID_SIZE_X; aGridX++)
            for (int aGridY = 0; aGridY < MAX_GRID_SIZE_Y - 1; aGridY++)
    """
    grid: list[WeightedGridCell] = []
    for grid_x in range(MAX_GRID_SIZE_X):
        for grid_y in range(PLAYABLE_ROWS):
            grid.append(WeightedGridCell(x=grid_x, y=grid_y, weight=1))
    return grid


def scary_potter_dont_place_in_col(
    col: int,
    grid_array: Sequence[WeightedGridCell],
) -> None:
    """Exact port of Challenge::ScaryPotterDontPlaceInCol (Challenge.cpp:3455-3464)."""
    for cell in grid_array:
        if cell.x == col:
            cell.weight = 0


def scary_potter_place_pot(
    *,
    pot_type: ScaryPotType,
    zombie_type: ZombieType,
    seed_type: SeedType,
    count: int,
    grid_array: Sequence[WeightedGridCell],
    pool: NativeGridItemPool,
    rng: NativeRngProtocol,
) -> list[ScaryPot]:
    """Exact port of Challenge::ScaryPotterPlacePot (Challenge.cpp:3482-3503).

    For each pot while count > 0:
        1. Pick cell via PvzpPickFromWeightedGridArray (consumes 1 Sexy::Rand).
        2. Allocate GridItem in pool with state GRIDITEM_STATE_SCARY_POT_QUESTION.
        3. Set cell.weight = 0.
        4. If pot_type == SCARYPOT_SUN: set sun_count = rng.rand_int(3) + 1
           (consumes 1 additional Sexy::Rand(3)).
    """
    placed: list[ScaryPot] = []
    remaining_count = count
    while remaining_count > 0:
        cell = pick_from_weighted_grid_array(grid_array, rng)
        cell.weight = 0
        sun_count = 0
        if pot_type == ScaryPotType.SCARYPOT_SUN:
            sun_count = rng.rand_int(3) + 1
        pot = pool.alloc_pot(
            grid_x=cell.x,
            grid_y=cell.y,
            pot_type=pot_type,
            state=GridItemState.GRIDITEM_STATE_SCARY_POT_QUESTION,
            seed_type=seed_type,
            zombie_type=zombie_type,
            sun_count=sun_count,
        )
        placed.append(pot)
        remaining_count -= 1
    return placed


def scary_potter_change_pot_type(
    *,
    pool: NativeGridItemPool,
    pot_state: GridItemState,
    count: int,
    rng: NativeRngProtocol,
) -> list[ScaryPot]:
    """Exact port of Challenge::ScaryPotterChangePotType (Challenge.cpp:3505-3533).

    Scans live pots in `pool.iter_live()` (DataArray slot-index ascending order):
        - If pot_state == GRIDITEM_STATE_SCARY_POT_LEAF:
          candidates are pots with pot_type == SCARYPOT_SEED.
        - If pot_state == GRIDITEM_STATE_SCARY_POT_ZOMBIE:
          candidates are pots with zombie_type == ZOMBIE_GARGANTUAR.
    Picks `min(count, len(candidates))` without replacement via
    PvzpPickArrayItemFromWeightedArray and updates `pot.state = pot_state`.
    """
    candidates: list[WeightedItem[ScaryPot]] = []
    for pot in pool.iter_live():
        if (
            pot_state == GridItemState.GRIDITEM_STATE_SCARY_POT_LEAF
            and pot.pot_type == ScaryPotType.SCARYPOT_SEED
        ) or (
            pot_state == GridItemState.GRIDITEM_STATE_SCARY_POT_ZOMBIE
            and pot.zombie_type == ZombieType.ZOMBIE_GARGANTUAR
        ):
            candidates.append(WeightedItem(item=pot, weight=1))

    actual_count = min(count, len(candidates))
    changed: list[ScaryPot] = []
    for _ in range(actual_count):
        picked = pick_array_item_from_weighted_array(candidates, rng)
        picked.weight = 0
        picked.item.state = pot_state
        changed.append(picked.item)
    return changed


@dataclass(frozen=True)
class VbeStageLayout:
    """Complete output of Challenge::ScaryPotterPopulate() for VBE."""

    survival_stage: int
    extra_gargantuars: int
    pots: tuple[ScaryPot, ...]
    pots_by_coord: dict[tuple[int, int], ScaryPot]
    scary_potter_pots: int
    leaf_pot_coords: tuple[tuple[int, int], ...]
    sun_pot_coord: tuple[int, int]
    sun_coin_count: int
    sun_total_value: int
    china_shop_achievement_triggered: bool


@dataclass(frozen=True)
class VbeLevelInitState:
    """Verified Board::InitLevel + Challenge::InitLevel state for VBE."""

    survival_stage: int
    background: str
    initial_sun: int
    seed_bank: tuple[SeedType, ...]
    lawn_mower_count: int
    layout: VbeStageLayout


def populate_vbe_stage(
    survival_stage: int,
    rng: NativeRngProtocol,
    grid_item_pool: NativeGridItemPool | None = None,
) -> VbeStageLayout:
    """Execute GAMEMODE_SCARY_POTTER_ENDLESS branch of ScaryPotterPopulate().

    Source: Challenge.cpp:3535-3550, 3724-3752.
    Args:
        survival_stage: 0-based mSurvivalStage (0 for Stage 1 / Streak 0, ...,
            80+ for capped 9-Gargantuar stages).
        rng: Injected native RNG implementing NativeRngProtocol (`Sexy::Rand`).
        grid_item_pool: Optional NativeGridItemPool carrying prior-stage
            DataArray<GridItem> free-list state. Defaults to a fresh empty pool
            (exact Stage 0 behavior).
    """
    extra = extra_gargantuars_for_stage(survival_stage)
    pool = grid_item_pool if grid_item_pool is not None else NativeGridItemPool()

    grid_array = build_initial_grid_array()
    for excluded_col in ENDLESS_EXCLUDED_COLS:
        scary_potter_dont_place_in_col(excluded_col, grid_array)

    all_placed: list[ScaryPot] = []
    for spec in build_vbe_deck_spec(survival_stage):
        placed = scary_potter_place_pot(
            pot_type=spec.pot_type,
            zombie_type=spec.zombie_type,
            seed_type=spec.seed_type,
            count=spec.count,
            grid_array=grid_array,
            pool=pool,
            rng=rng,
        )
        all_placed.extend(placed)

    leaf_pots = scary_potter_change_pot_type(
        pool=pool,
        pot_state=GridItemState.GRIDITEM_STATE_SCARY_POT_LEAF,
        count=ENDLESS_LEAF_POT_COUNT,
        rng=rng,
    )

    pots_by_coord: dict[tuple[int, int], ScaryPot] = {}
    sun_pot: ScaryPot | None = None
    for pot in all_placed:
        coord = (pot.grid_x, pot.grid_y)
        if coord in pots_by_coord:
            raise RuntimeError(f"Duplicate pot coordinate detected: {coord}")
        pots_by_coord[coord] = pot
        if pot.pot_type == ScaryPotType.SCARYPOT_SUN:
            sun_pot = pot

    if sun_pot is None:
        raise RuntimeError("No SCARYPOT_SUN pot was placed in VBE layout")

    sun_coins = scary_potter_count_sun_in_pot(sun_pot)
    return VbeStageLayout(
        survival_stage=survival_stage,
        extra_gargantuars=extra,
        pots=tuple(all_placed),
        pots_by_coord=pots_by_coord,
        scary_potter_pots=pool.count_live_pots(),
        leaf_pot_coords=tuple((p.grid_x, p.grid_y) for p in leaf_pots),
        sun_pot_coord=(sun_pot.grid_x, sun_pot.grid_y),
        sun_coin_count=sun_coins,
        sun_total_value=scary_potter_sun_value_in_pot(sun_pot),
        china_shop_achievement_triggered=(survival_stage == ENDLESS_CHINA_SHOP_STAGE),
    )


def init_vbe_level_state(
    rng: NativeRngProtocol,
    survival_stage: int = 0,
    grid_item_pool: NativeGridItemPool | None = None,
) -> VbeLevelInitState:
    """Initialize VBE level parameters + stage layout per Board::InitLevel().

    Source:
        - Board.cpp:944-945 (BACKGROUND_2_NIGHT)
        - Board.cpp:1365-1369 (mSunMoney = 0)
        - Board.cpp:1512-1516, 8639-8643 (1 seed packet: SEED_CHERRYBOMB)
        - Board.cpp:1627-1634 (0 lawn mowers in Scary Potter Endless)
        - Challenge.cpp:163-166 -> ScaryPotterPopulate()
    """
    layout = populate_vbe_stage(
        survival_stage=survival_stage,
        rng=rng,
        grid_item_pool=grid_item_pool,
    )
    return VbeLevelInitState(
        survival_stage=survival_stage,
        background=ENDLESS_BACKGROUND,
        initial_sun=ENDLESS_INITIAL_SUN,
        seed_bank=ENDLESS_INITIAL_SEED_BANK,
        lawn_mower_count=ENDLESS_LAWN_MOWER_COUNT,
        layout=layout,
    )
