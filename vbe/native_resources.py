"""Legal seed packet and sun state machine for Vasebreaker Endless (Scary Potter Endless).

Ticket: VBE1331-P03
Source pin: PvZ-Portable commit 46d936bb8784b6820c6870bb5066245dcabbc068

Scope & Boundaries
------------------
- Independent resource/card/sun/cursor/placement-legality state machine only.
- Does NOT implement combat, projectile/zombie simulation, vase generation RNG tables,
  or rendering.
- Because original PC GOTY ``main.pak`` and ``properties`` assets are not present,
  source-level parity with PvZ-Portable C++ is documented here and CANNOT be claimed
  as live-binary/live-machine equivalence.

Verification Legend
-------------------
- [确证] Directly verified in PvZ-Portable C++ source at pinned commit.
- [推导] Logically derived from verified C++ code paths or constants.
- [未验证] Depends on missing ``main.pak`` / ``properties`` assets or unexecuted runtime.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
import math
import random
from typing import Dict, List, Optional, Set, Tuple


PVZ_PORTABLE_COMMIT_PIN = "46d936bb8784b6820c6870bb5066245dcabbc068"

# ---------------------------------------------------------------------------
# Constants anchored to PvZ-Portable source
# ---------------------------------------------------------------------------

# [确证] src/GameConstants.h:26-35, 42-43
MAX_GRID_SIZE_X = 9
MAX_GRID_SIZE_Y = 6
SCARY_POTTER_USABLE_ROWS = 5  # [确证] Board.cpp:886-888 (BACKGROUND_2_NIGHT), Challenge.cpp:3542
BOARD_WIDTH = 800
BOARD_HEIGHT = 600
LAWN_XMIN = 40
LAWN_YMIN = 80
GRID_CELL_WIDTH = 80  # [确证] Board.cpp:8936
GRID_CELL_HEIGHT_NIGHT = 100  # [确证] Board.cpp:8991
SEED_PACKET_WIDTH = 50  # [确证] GameConstants.h:42, SeedPacket.cpp:48
SEED_PACKET_HEIGHT = 70  # [确证] GameConstants.h:43, SeedPacket.cpp:49

# [确证] src/Lawn/Board.cpp:8514, 8558; src/Lawn/SeedPacket.cpp:781
MAX_SUN_MONEY = 9990
OUT_OF_MONEY_COUNTER_TICKS = 70

# [确证] src/Lawn/Coin.cpp:59-60, 501-517, 536-539, 610-614, 667-713, 1289-1292, 1346-1355, 1497-1517
SUN_COIN_WIDTH = 60
SUN_COIN_HEIGHT = 60
SUN_VALUE_NORMAL = 25
SUN_VALUE_SMALL = 15
SUN_VALUE_LARGE = 50
SUN_DISAPPEAR_TICKS = 750
USABLE_SEED_DISAPPEAR_TICKS_SCARY_POTTER = 1500
COIN_FADE_TICKS = 15
USABLE_SEED_FIRST_DROP_CAP_TICKS = 1200
COIN_MOTION_FROM_PLANT_GRAVITY = 0.09
SUN_COLLECT_DEST_X = 15.0
SUN_COLLECT_DEST_Y = 0.0
SUN_COLLECT_STEP_DIVISOR = 21.0
SUN_SCORING_DISTANCE = 8.0

# [确证] src/Lawn/Challenge.cpp:3498 (Rand(3) + 1)
SCARY_POT_SUN_MIN_COINS = 1
SCARY_POT_SUN_MAX_COINS = 3


class SeedType(str, Enum):
    """Subset of SeedType relevant to Vasebreaker Endless.

    [确证] Permanent SeedBank slot: Board.cpp:1516-1520 (SEED_CHERRYBOMB only).
    [确证] Vase drop pool in GAMEMODE_SCARY_POTTER_ENDLESS: Challenge.cpp:3729-3736.
    """

    SEED_NONE = "SEED_NONE"
    SEED_CHERRYBOMB = "SEED_CHERRYBOMB"
    SEED_LEFTPEATER = "SEED_LEFTPEATER"
    SEED_SNOWPEA = "SEED_SNOWPEA"
    SEED_PEASHOOTER = "SEED_PEASHOOTER"
    SEED_THREEPEATER = "SEED_THREEPEATER"
    SEED_SQUASH = "SEED_SQUASH"
    SEED_POTATOMINE = "SEED_POTATOMINE"
    SEED_WALLNUT = "SEED_WALLNUT"
    SEED_PLANTERN = "SEED_PLANTERN"


@dataclass(frozen=True)
class PlantDef:
    """Plant cost and recharge definition from gPlantDefs.

    [确证] src/Lawn/Plant.cpp:47-100.
    """

    seed_type: SeedType
    seed_cost: int
    refresh_time: int  # in 100 Hz game ticks


# [确证] src/Lawn/Plant.cpp:47-100
PLANT_DEFS: Dict[SeedType, PlantDef] = {
    SeedType.SEED_PEASHOOTER: PlantDef(SeedType.SEED_PEASHOOTER, 100, 750),
    SeedType.SEED_CHERRYBOMB: PlantDef(SeedType.SEED_CHERRYBOMB, 150, 5000),
    SeedType.SEED_WALLNUT: PlantDef(SeedType.SEED_WALLNUT, 50, 3000),
    SeedType.SEED_POTATOMINE: PlantDef(SeedType.SEED_POTATOMINE, 25, 3000),
    SeedType.SEED_SNOWPEA: PlantDef(SeedType.SEED_SNOWPEA, 175, 750),
    SeedType.SEED_SQUASH: PlantDef(SeedType.SEED_SQUASH, 50, 3000),
    SeedType.SEED_THREEPEATER: PlantDef(SeedType.SEED_THREEPEATER, 325, 750),
    SeedType.SEED_PLANTERN: PlantDef(SeedType.SEED_PLANTERN, 25, 3000),
    SeedType.SEED_LEFTPEATER: PlantDef(SeedType.SEED_LEFTPEATER, 200, 750),
}

# [确证] src/Lawn/Challenge.cpp:3729-3736
VBE_VASE_SEED_POOL = frozenset(
    {
        SeedType.SEED_LEFTPEATER,
        SeedType.SEED_SNOWPEA,
        SeedType.SEED_PEASHOOTER,
        SeedType.SEED_THREEPEATER,
        SeedType.SEED_SQUASH,
        SeedType.SEED_POTATOMINE,
        SeedType.SEED_WALLNUT,
        SeedType.SEED_PLANTERN,
    }
)


class CoinType(str, Enum):
    """Relevant CoinType values in Vasebreaker Endless.

    [确证] src/Lawn/Coin.cpp:481-485, 1244-1254, 1289-1292.
    """

    COIN_SUN = "COIN_SUN"
    COIN_SMALLSUN = "COIN_SMALLSUN"
    COIN_LARGESUN = "COIN_LARGESUN"
    COIN_USABLE_SEED_PACKET = "COIN_USABLE_SEED_PACKET"


class CoinMotion(str, Enum):
    """Coin launch motion used by ScaryPotterOpenPot.

    [确证] src/Lawn/Challenge.cpp:3906, 3916 (COIN_MOTION_FROM_PLANT).
    """

    COIN_MOTION_FROM_PLANT = "COIN_MOTION_FROM_PLANT"


class CursorType(str, Enum):
    """Cursor states relevant to Vasebreaker Endless card selection/placement.

    [确证] src/Lawn/Board.cpp:1992-1999, 3866-3886;
           src/Lawn/SeedPacket.cpp:855-858; src/Lawn/Coin.cpp:1248-1250.
    """

    CURSOR_TYPE_NORMAL = "CURSOR_TYPE_NORMAL"
    CURSOR_TYPE_PLANT_FROM_BANK = "CURSOR_TYPE_PLANT_FROM_BANK"
    CURSOR_TYPE_PLANT_FROM_USABLE_COIN = "CURSOR_TYPE_PLANT_FROM_USABLE_COIN"


class PlantingReason(str, Enum):
    """Subset of PlantingReason relevant to Vasebreaker Endless night lawn.

    [确证] src/Lawn/Board.cpp:2714-2923.
    """

    PLANTING_OK = "PLANTING_OK"
    PLANTING_NOT_HERE = "PLANTING_NOT_HERE"


class IllegalResourceActionError(ValueError):
    """Raised when a caller attempts an action forbidden by PC GOTY VBE rules.

    Examples:
    - Purchasing Plantern or any non-Cherry-Bomb card out of thin air from SeedBank.
    - Auto-deploying a vase-dropped plant directly onto the vase row without clicking
      the dropped COIN_USABLE_SEED_PACKET and selecting a legal target cell.
    """


def grid_to_pixel_x(grid_x: int, grid_y: int) -> int:
    """Convert (col, row) to board pixel X on night lawn.

    [确证] src/Lawn/Board.cpp:8921-8937.
    """
    if not (0 <= grid_x < MAX_GRID_SIZE_X and 0 <= grid_y < MAX_GRID_SIZE_Y):
        raise ValueError(f"Grid coordinate out of range: ({grid_x}, {grid_y})")
    return grid_x * GRID_CELL_WIDTH + LAWN_XMIN


def grid_to_pixel_y_night(grid_x: int, grid_y: int) -> int:
    """Convert (col, row) to board pixel Y on night lawn (BACKGROUND_2_NIGHT).

    [确证] src/Lawn/Board.cpp:886-888, 8956-8992.
    """
    if not (0 <= grid_x < MAX_GRID_SIZE_X and 0 <= grid_y < MAX_GRID_SIZE_Y):
        raise ValueError(f"Grid coordinate out of range: ({grid_x}, {grid_y})")
    return grid_y * GRID_CELL_HEIGHT_NIGHT + LAWN_YMIN


def get_plant_cost(seed_type: SeedType) -> int:
    """Return sun cost for a seed packet from SeedBank in Vasebreaker Endless.

    [确证] src/Lawn/Plant.cpp:4975-5037 (Plant::GetCost) and
           src/Lawn/Board.cpp:9449-9462 (no accelerated pricing outside Survival Endless).
    """
    if seed_type not in PLANT_DEFS:
        raise KeyError(f"Unknown or unsupported SeedType for VBE: {seed_type}")
    return PLANT_DEFS[seed_type].seed_cost


def get_plant_refresh_time(seed_type: SeedType) -> int:
    """Return recharge duration in 100 Hz ticks from gPlantDefs.

    [确证] src/Lawn/Plant.cpp:5061-5078 (Plant::GetRefreshTime).
    """
    if seed_type not in PLANT_DEFS:
        raise KeyError(f"Unknown or unsupported SeedType for VBE: {seed_type}")
    return PLANT_DEFS[seed_type].refresh_time


@dataclass
class SeedPacketState:
    """Permanent SeedBank slot state.

    In Vasebreaker Endless, Board::GetNumSeedsInBank() == 1 and slot 0 is exclusively
    SEED_CHERRYBOMB ([确证] Board.cpp:1516-1520, 8640-8645).

    Initial state in Scary Potter:
    - SeedPacket::SetPacketType returns early for IsScaryPotterLevel() with
      mActive=true, mRefreshing=false, mRefreshCounter=0, mRefreshTime=0
      ([确证] SeedPacket.cpp:1132-1151).
    """

    index: int = 0
    packet_type: SeedType = SeedType.SEED_CHERRYBOMB
    active: bool = True
    refreshing: bool = False
    refresh_counter: int = 0
    refresh_time: int = 0
    times_used: int = 0

    def activate(self) -> None:
        """[确证] src/Lawn/SeedPacket.cpp:132-136."""
        assert self.packet_type != SeedType.SEED_NONE
        self.active = True

    def deactivate(self) -> None:
        """[确证] src/Lawn/SeedPacket.cpp:138-144."""
        self.active = False
        self.refresh_counter = 0
        self.refresh_time = 0
        self.refreshing = False

    def was_planted(self) -> None:
        """Start recharge after planting from SeedBank.

        [确证] src/Lawn/SeedPacket.cpp:898-922.
        """
        assert self.packet_type != SeedType.SEED_NONE
        self.times_used += 1
        self.refreshing = True
        self.refresh_time = get_plant_refresh_time(self.packet_type)

    def update(self) -> bool:
        """Advance one 100 Hz tick. Returns True if packet just finished refreshing.

        [确证] src/Lawn/SeedPacket.cpp:154-179:
        Uses strict inequality ``mRefreshCounter > mRefreshTime`` so a 5000-tick
        refresh completes on tick 5001.
        """
        if self.packet_type == SeedType.SEED_NONE:
            return False
        if not self.active and self.refreshing:
            self.refresh_counter += 1
            if self.refresh_counter > self.refresh_time:
                self.refresh_counter = 0
                self.refreshing = False
                self.activate()
                return True
        return False


@dataclass
class CoinState:
    """Dropped sun coin or usable seed packet coin on the board.

    [确证] src/Lawn/Coin.cpp:51-472 (CoinInitialize), 501-753 (UpdateFade/Fall/Collected/Update),
           1244-1292 (Collect/GetSunValue), 1346-1355 (DroppedUsableSeed), 1497-1517 (GetDisappearTime).
    [未验证] Exact IMAGE_SEEDS cel width/height from main.pak; defaults to SEED_PACKET_WIDTH/HEIGHT (50x70).
    """

    coin_id: int
    coin_type: CoinType
    pos_x: float
    pos_y: float
    vel_x: float
    vel_y: float
    ground_y: int
    width: int
    height: int
    coin_motion: CoinMotion = CoinMotion.COIN_MOTION_FROM_PLANT
    usable_seed_type: SeedType = SeedType.SEED_NONE
    scale: float = 0.4
    coin_age: int = 0
    disappear_counter: int = 0
    fade_count: int = 0
    is_being_collected: bool = False
    hit_ground: bool = False
    times_dropped: int = 0
    collection_distance: float = 0.0
    dead: bool = False

    def is_sun(self) -> bool:
        """[确证] src/Lawn/Coin.cpp:481-484."""
        return self.coin_type in (
            CoinType.COIN_SUN,
            CoinType.COIN_SMALLSUN,
            CoinType.COIN_LARGESUN,
        )

    def get_sun_value(self) -> int:
        """[确证] src/Lawn/Coin.cpp:1289-1292."""
        if self.coin_type == CoinType.COIN_SUN:
            return SUN_VALUE_NORMAL
        if self.coin_type == CoinType.COIN_SMALLSUN:
            return SUN_VALUE_SMALL
        if self.coin_type == CoinType.COIN_LARGESUN:
            return SUN_VALUE_LARGE
        return 0

    def get_sun_scale(self) -> float:
        """[确证] src/Lawn/Coin.cpp:1284-1287."""
        if self.coin_type == CoinType.COIN_SMALLSUN:
            return 0.5
        if self.coin_type == CoinType.COIN_LARGESUN:
            return 2.0
        return 1.0

    def get_disappear_time(self) -> int:
        """[确证] src/Lawn/Coin.cpp:1497-1517 (ScaryPotter level)."""
        if self.coin_type == CoinType.COIN_USABLE_SEED_PACKET:
            return USABLE_SEED_DISAPPEAR_TICKS_SCARY_POTTER
        return SUN_DISAPPEAR_TICKS

    def start_fade(self) -> None:
        """[确证] src/Lawn/Coin.cpp:501-504."""
        self.fade_count = COIN_FADE_TICKS

    def dropped_usable_seed(self) -> None:
        """Return a held COIN_USABLE_SEED_PACKET back to the lawn.

        [确证] src/Lawn/Coin.cpp:1346-1355:
        First drop caps mDisappearCounter to min(mDisappearCounter, 1200).
        Subsequent drops do not reset/cap the counter.
        """
        self.is_being_collected = False
        if self.times_dropped == 0:
            self.disappear_counter = min(
                self.disappear_counter, USABLE_SEED_FIRST_DROP_CAP_TICKS
            )
        self.times_dropped += 1


@dataclass
class CursorState:
    """Active cursor holding state.

    [确证] src/Lawn/Board.cpp:1992-2033, 4523-4553.
    """

    cursor_type: CursorType = CursorType.CURSOR_TYPE_NORMAL
    seed_type: SeedType = SeedType.SEED_NONE
    seed_bank_index: int = -1
    coin_id: Optional[int] = None

    def is_plant_in_cursor(self) -> bool:
        """[确证] src/Lawn/Board.cpp:1992-1999 (VBE subset)."""
        return self.cursor_type in (
            CursorType.CURSOR_TYPE_PLANT_FROM_BANK,
            CursorType.CURSOR_TYPE_PLANT_FROM_USABLE_COIN,
        )

    def clear(self) -> None:
        """[确证] src/Lawn/Board.cpp:4544-4551."""
        self.cursor_type = CursorType.CURSOR_TYPE_NORMAL
        self.seed_type = SeedType.SEED_NONE
        self.seed_bank_index = -1
        self.coin_id = None


@dataclass(frozen=True)
class PlantPlacementEvent:
    """Emitted when a legal placement succeeds; consumed by external combat/board layer."""

    grid_x: int
    grid_y: int
    seed_type: SeedType
    source: CursorType
    sun_spent: int
    tick: int


@dataclass(frozen=True)
class ActionResult:
    """Structured outcome for resource/card/cursor state transitions."""

    ok: bool
    reason: str
    placement: Optional[PlantPlacementEvent] = None
    spawned_coin_ids: Tuple[int, ...] = ()


class VasebreakerResourceMachine:
    """Original-parity (source-level) resource, card, sun, and cursor state machine for VBE.

    Key invariants enforced against toy-simulator bugs:
    1. Permanent SeedBank contains ONLY 1 slot: SEED_CHERRYBOMB (cost 150, refresh 5000 ticks,
       starts ready at level start with 0 initial cooldown).
    2. Initial sun is 0, and NO sky sun spawns in Scary Potter levels.
    3. Opening a plant vase NEVER auto-places a plant; it spawns a COIN_USABLE_SEED_PACKET
       that must be clicked (selected) and manually placed on a legal (col, row) before expiry.
    4. Opening a sun vase spawns 1..3 COIN_SUN coins (25 sun each) that must be clicked
       before expiry (750 ticks on ground + 15 ticks fade).
    5. Purchasing Plantern (or any other plant) from SeedBank is strictly forbidden.
    6. In-flight sun coins count toward CanTakeSunMoney() immediately upon click, and
       TakeSunMoney() may drive internal sun_money temporarily negative until the coin lands
       at (15, 0) and calls AddSunMoney().
    """

    def __init__(
        self,
        rng: Optional[random.Random] = None,
        unopened_vases: Optional[Set[Tuple[int, int]]] = None,
        occupied_plants: Optional[Set[Tuple[int, int]]] = None,
    ) -> None:
        self._rng = rng if rng is not None else random.Random(0)
        self.paused: bool = False
        self.main_counter: int = 0
        self.sun_money: int = 0  # [确证] Board.cpp:1365-1368
        self.out_of_money_counter: int = 0  # [确证] Board.cpp:5765-5768, 8558
        self.seed_bank: Tuple[SeedPacketState, ...] = (
            SeedPacketState(
                index=0,
                packet_type=SeedType.SEED_CHERRYBOMB,
                active=True,
                refreshing=False,
                refresh_counter=0,
                refresh_time=0,
                times_used=0,
            ),
        )  # [确证] Board.cpp:1516-1520, 8640-8645; SeedPacket.cpp:1148-1151
        self.cursor: CursorState = CursorState()
        self.coins: Dict[int, CoinState] = {}
        self._next_coin_id: int = 1

        # External board occupancy views (maintained via callbacks/methods; no combat here)
        self.unopened_vases: Set[Tuple[int, int]] = (
            set(unopened_vases) if unopened_vases is not None else set()
        )
        self.occupied_plants: Set[Tuple[int, int]] = (
            set(occupied_plants) if occupied_plants is not None else set()
        )

    # -----------------------------------------------------------------------
    # Queries & Sun Economy (Board.cpp:8511-8565)
    # -----------------------------------------------------------------------

    @property
    def cherry_bomb_packet(self) -> SeedPacketState:
        """Return the sole permanent SeedBank packet (slot 0: SEED_CHERRYBOMB)."""
        return self.seed_bank[0]

    @property
    def displayed_sun(self) -> int:
        """Displayed sun in SeedBank UI.

        [确证] src/Lawn/SeedPacket.cpp:969: std::max(mBoard->mSunMoney, 0).
        """
        return max(self.sun_money, 0)

    def add_sun_money(self, amount: int) -> None:
        """Credit sun to mSunMoney, clamped to 9990.

        [确证] src/Lawn/Board.cpp:8511-8517.
        """
        self.sun_money = min(self.sun_money + amount, MAX_SUN_MONEY)

    def count_sun_being_collected(self) -> int:
        """Sum sun value of all alive in-flight sun coins.

        [确证] src/Lawn/Board.cpp:8519-8531.
        """
        total = 0
        for coin in self.coins.values():
            if not coin.dead and coin.is_being_collected and coin.is_sun():
                total += coin.get_sun_value()
        return total

    def can_take_sun_money(self, amount: int) -> bool:
        """Check whether amount is affordable including in-flight collected sun.

        [确证] src/Lawn/Board.cpp:8562-8565.
        """
        return amount <= self.sun_money + self.count_sun_being_collected()

    def take_sun_money(self, amount: int) -> bool:
        """Deduct sun if affordable; otherwise trigger out-of-money counter (70 ticks).

        [确证] src/Lawn/Board.cpp:8549-8560.
        """
        if self.can_take_sun_money(amount):
            self.sun_money -= amount
            return True
        self.out_of_money_counter = OUT_OF_MONEY_COUNTER_TICKS
        return False

    def can_pick_up_bank_packet(self, slot_index: int = 0) -> bool:
        """Mirror SeedPacket::CanPickUp() for VBE permanent SeedBank.

        [确证] src/Lawn/SeedPacket.cpp:693-730.
        """
        if self.paused or slot_index < 0 or slot_index >= len(self.seed_bank):
            return False
        packet = self.seed_bank[slot_index]
        if packet.packet_type == SeedType.SEED_NONE or not packet.active:
            return False
        cost = get_plant_cost(packet.packet_type)
        return self.can_take_sun_money(cost)

    # -----------------------------------------------------------------------
    # External Vase-Open Hooks (Challenge.cpp:3900-3924)
    # -----------------------------------------------------------------------

    def _spawn_coin_from_plant(
        self,
        pos_x: int,
        pos_y: int,
        coin_type: CoinType,
        usable_seed_type: SeedType = SeedType.SEED_NONE,
    ) -> CoinState:
        """Mirror Board::AddCoin + Coin::CoinInitialize(COIN_MOTION_FROM_PLANT).

        [确证] src/Lawn/Board.cpp:1982-1990; src/Lawn/Coin.cpp:51-76, 200-204, 427-433.
        """
        vel_y = -1.7 - self._rng.uniform(0.0, 1.7)
        vel_x = -0.4 + self._rng.uniform(0.0, 0.8)
        ground_y = pos_y + 15 + self._rng.randrange(20)
        if coin_type == CoinType.COIN_USABLE_SEED_PACKET:
            width = SEED_PACKET_WIDTH
            height = SEED_PACKET_HEIGHT
            scale = 0.4
        else:
            width = SUN_COIN_WIDTH
            height = SUN_COIN_HEIGHT
            scale_mult = (
                0.5
                if coin_type == CoinType.COIN_SMALLSUN
                else 2.0
                if coin_type == CoinType.COIN_LARGESUN
                else 1.0
            )
            scale = 0.4 * scale_mult

        coin_id = self._next_coin_id
        self._next_coin_id += 1
        coin = CoinState(
            coin_id=coin_id,
            coin_type=coin_type,
            pos_x=float(pos_x),
            pos_y=float(pos_y),
            vel_x=vel_x,
            vel_y=vel_y,
            ground_y=ground_y,
            width=width,
            height=height,
            coin_motion=CoinMotion.COIN_MOTION_FROM_PLANT,
            usable_seed_type=usable_seed_type,
            scale=scale,
        )
        self.coins[coin_id] = coin
        return coin

    def on_vase_opened_seed(
        self,
        grid_x: int,
        grid_y: int,
        seed_type: SeedType,
        *,
        auto_deploy: bool = False,
    ) -> ActionResult:
        """Handle opening a SCARYPOT_SEED vase: drops a COIN_USABLE_SEED_PACKET only.

        [确证] src/Lawn/Challenge.cpp:3900-3907:
        ``mBoard->AddCoin(aXPos + 20, aYPos, COIN_USABLE_SEED_PACKET, COIN_MOTION_FROM_PLANT)->mUsableSeedType = theScaryPot->mSeedType;``
        Removes the vase from ``unopened_vases`` and NEVER auto-places a plant.
        """
        if auto_deploy:
            raise IllegalResourceActionError(
                "Auto-deploying vase plants on the vase row is forbidden in PC GOTY VBE "
                "(Challenge.cpp:3905-3906 drops COIN_USABLE_SEED_PACKET only)."
            )
        if seed_type not in VBE_VASE_SEED_POOL:
            raise IllegalResourceActionError(
                f"SeedType {seed_type} is not in the GAMEMODE_SCARY_POTTER_ENDLESS vase pool "
                "(Challenge.cpp:3729-3736)."
            )
        if not (0 <= grid_x < MAX_GRID_SIZE_X and 0 <= grid_y < SCARY_POTTER_USABLE_ROWS):
            raise ValueError(f"Invalid VBE vase cell: ({grid_x}, {grid_y})")

        self.unopened_vases.discard((grid_x, grid_y))
        px = grid_to_pixel_x(grid_x, grid_y) + 20
        py = grid_to_pixel_y_night(grid_x, grid_y)
        coin = self._spawn_coin_from_plant(
            px, py, CoinType.COIN_USABLE_SEED_PACKET, usable_seed_type=seed_type
        )
        return ActionResult(
            ok=True,
            reason="DROPPED_USABLE_SEED_PACKET",
            spawned_coin_ids=(coin.coin_id,),
        )

    def on_vase_opened_sun(
        self,
        grid_x: int,
        grid_y: int,
        sun_count: Optional[int] = None,
    ) -> ActionResult:
        """Handle opening a SCARYPOT_SUN vase: drops 1..3 COIN_SUN coins.

        [确证] src/Lawn/Challenge.cpp:3496-3499 (mSunCount = Rand(3) + 1) and
               src/Lawn/Challenge.cpp:3912-3919 (AddCoin(aXPos + 15 * i, aYPos, COIN_SUN, COIN_MOTION_FROM_PLANT)).
        """
        if not (0 <= grid_x < MAX_GRID_SIZE_X and 0 <= grid_y < SCARY_POTTER_USABLE_ROWS):
            raise ValueError(f"Invalid VBE vase cell: ({grid_x}, {grid_y})")

        count = (
            self._rng.randint(SCARY_POT_SUN_MIN_COINS, SCARY_POT_SUN_MAX_COINS)
            if sun_count is None
            else sun_count
        )
        if not (SCARY_POT_SUN_MIN_COINS <= count <= SCARY_POT_SUN_MAX_COINS):
            raise ValueError(
                f"SCARYPOT_SUN count must be in [{SCARY_POT_SUN_MIN_COINS}, {SCARY_POT_SUN_MAX_COINS}], got {count}"
            )

        self.unopened_vases.discard((grid_x, grid_y))
        base_x = grid_to_pixel_x(grid_x, grid_y)
        base_y = grid_to_pixel_y_night(grid_x, grid_y)
        ids: List[int] = []
        for i in range(count):
            coin = self._spawn_coin_from_plant(
                base_x + 15 * i, base_y, CoinType.COIN_SUN
            )
            ids.append(coin.coin_id)
        return ActionResult(
            ok=True,
            reason="DROPPED_SUN_COINS",
            spawned_coin_ids=tuple(ids),
        )

    # -----------------------------------------------------------------------
    # Player Click Actions: Bank Select, Coin Collect/Select, Cancel, Place
    # -----------------------------------------------------------------------

    def buy_seed_from_bank(self, seed_type: SeedType) -> ActionResult:
        """Explicitly validate bank selection by SeedType; forbids buying Plantern etc.

        [确证] src/Lawn/Board.cpp:1516-1520, 8640-8645:
        Only slot 0 (SEED_CHERRYBOMB) exists in Scary Potter SeedBank.
        """
        if seed_type != SeedType.SEED_CHERRYBOMB:
            raise IllegalResourceActionError(
                f"Cannot select/buy {seed_type.value} from SeedBank in Vasebreaker Endless: "
                "only slot 0 (SEED_CHERRYBOMB) exists (Board.cpp:1516-1520, 8640-8645)."
            )
        return self.click_bank_packet(slot_index=0)

    def click_bank_packet(self, slot_index: int = 0) -> ActionResult:
        """Click permanent SeedBank slot (slot 0 = SEED_CHERRYBOMB).

        [确证] src/Lawn/Board.cpp:4152-4161 (MouseHitTest requires CURSOR_TYPE_NORMAL);
               src/Lawn/SeedPacket.cpp:732-896 (MouseDown checks active, CanTakeSunMoney,
               sets CURSOR_TYPE_PLANT_FROM_BANK, calls Deactivate()).
        """
        if self.paused:
            return ActionResult(ok=False, reason="PAUSED")
        if self.cursor.cursor_type != CursorType.CURSOR_TYPE_NORMAL:
            return ActionResult(ok=False, reason="CURSOR_BUSY")
        if slot_index != 0:
            raise IllegalResourceActionError(
                f"Invalid SeedBank slot {slot_index}: Scary Potter has mNumPackets == 1 (Board.cpp:8642-8645)."
            )

        packet = self.seed_bank[0]
        if not packet.active:
            return ActionResult(ok=False, reason="SEED_REFRESHING")

        cost = get_plant_cost(packet.packet_type)
        if not self.can_take_sun_money(cost):
            self.out_of_money_counter = OUT_OF_MONEY_COUNTER_TICKS
            return ActionResult(ok=False, reason="NOT_ENOUGH_SUN")

        self.cursor.cursor_type = CursorType.CURSOR_TYPE_PLANT_FROM_BANK
        self.cursor.seed_type = packet.packet_type
        self.cursor.seed_bank_index = 0
        self.cursor.coin_id = None
        packet.deactivate()
        return ActionResult(ok=True, reason="SELECTED_BANK_PACKET")

    def click_coin(self, coin_id: int) -> ActionResult:
        """Click a dropped sun coin or usable seed packet coin.

        [确证] src/Lawn/Board.cpp:4167-4191 (Board::MouseHitTest checks coins only when
               mCursorType == CURSOR_TYPE_NORMAL);
               src/Lawn/Coin.cpp:1357-1371 (MouseDown), 1115-1282 (Collect), 1396-1406 (MouseHitTest).
        """
        if self.paused:
            return ActionResult(ok=False, reason="PAUSED")
        if self.cursor.cursor_type != CursorType.CURSOR_TYPE_NORMAL:
            return ActionResult(ok=False, reason="CURSOR_BUSY")

        coin = self.coins.get(coin_id)
        if coin is None or coin.dead:
            return ActionResult(ok=False, reason="COIN_NOT_FOUND")
        if coin.is_being_collected:
            return ActionResult(ok=False, reason="ALREADY_BEING_COLLECTED")

        coin.is_being_collected = True
        coin.fade_count = 0

        if coin.coin_type == CoinType.COIN_USABLE_SEED_PACKET:
            # [确证] src/Lawn/Coin.cpp:1244-1254
            self.cursor.cursor_type = CursorType.CURSOR_TYPE_PLANT_FROM_USABLE_COIN
            self.cursor.seed_type = coin.usable_seed_type
            self.cursor.seed_bank_index = -1
            self.cursor.coin_id = coin.coin_id
            coin.ground_y = int(coin.pos_y)
            return ActionResult(ok=True, reason="SELECTED_USABLE_SEED_COIN")

        if coin.is_sun():
            # [确证] src/Lawn/Coin.cpp:1256-1276 (in-flight sun toward (15, 0))
            return ActionResult(ok=True, reason="COLLECTING_SUN_COIN")

        return ActionResult(ok=False, reason="UNSUPPORTED_COIN_TYPE")

    def cancel_cursor(self) -> ActionResult:
        """Right-click or off-grid click while holding a plant: return card cleanly.

        [确证] src/Lawn/Board.cpp:2022-2033 (RefreshSeedPacketFromCursor),
               src/Lawn/Board.cpp:3613-3634 (right-click / off-grid in MouseDownWithPlant).
        """
        if not self.cursor.is_plant_in_cursor():
            self.cursor.clear()
            return ActionResult(ok=False, reason="NOTHING_IN_CURSOR")

        if self.cursor.cursor_type == CursorType.CURSOR_TYPE_PLANT_FROM_USABLE_COIN:
            coin_id = self.cursor.coin_id
            if coin_id is not None and coin_id in self.coins:
                self.coins[coin_id].dropped_usable_seed()
        elif self.cursor.cursor_type == CursorType.CURSOR_TYPE_PLANT_FROM_BANK:
            self.seed_bank[self.cursor.seed_bank_index].activate()

        self.cursor.clear()
        return ActionResult(ok=True, reason="CANCELLED_CURSOR")

    def can_plant_at(
        self, grid_x: int, grid_y: int, seed_type: SeedType
    ) -> PlantingReason:
        """Check grid placement legality on Vasebreaker Endless night lawn.

        [确证] src/Lawn/Board.cpp:2714-2923:
        - Bounds: 0 <= grid_x < 9, 0 <= grid_y < 5 (row 5 is GRIDSQUARE_NONE on night lawn).
        - Unopened vase blocks planting: GetScaryPotAt(x, y) -> PLANTING_NOT_HERE (Board.cpp:2784).
        - Occupied normal plant cell blocks planting -> PLANTING_NOT_HERE (Board.cpp:2907).
          (Wall-nut First Aid on damaged Wall-nut is omitted from this combat-free slice
           and documented as a boundary dependency on plant HP / store purchases.)
        """
        if not (0 <= grid_x < MAX_GRID_SIZE_X and 0 <= grid_y < SCARY_POTTER_USABLE_ROWS):
            return PlantingReason.PLANTING_NOT_HERE
        if seed_type == SeedType.SEED_NONE:
            return PlantingReason.PLANTING_NOT_HERE
        if (grid_x, grid_y) in self.unopened_vases:
            return PlantingReason.PLANTING_NOT_HERE
        if (grid_x, grid_y) in self.occupied_plants:
            return PlantingReason.PLANTING_NOT_HERE
        return PlantingReason.PLANTING_OK

    def place_selected_plant(
        self,
        grid_x: int,
        grid_y: int,
        *,
        occupy_cell: Optional[bool] = None,
    ) -> ActionResult:
        """Attempt to plant the currently held card at (grid_x, grid_y).

        [确证] src/Lawn/Board.cpp:3611-3976 (Board::MouseDownWithPlant):
        - Off-grid clicks cancel/drop the held card (Board.cpp:3629-3634).
        - In-grid illegal clicks keep the card in cursor (Board.cpp:3769-3774; Scary Potter
          is neither Glove nor Whack-a-Zombie).
        - CURSOR_TYPE_PLANT_FROM_BANK deducts sun via TakeSunMoney(), calls WasPlanted(),
          and clears cursor (Board.cpp:3800-3805, 3873-3885, 3975).
        - CURSOR_TYPE_PLANT_FROM_USABLE_COIN costs 0 sun, kills the coin, and clears cursor
          (Board.cpp:3866-3872, 3975).

        Parameters
        ----------
        occupy_cell:
            Optional override for whether the placed plant should be added to
            ``self.occupied_plants``. By default, ``SEED_CHERRYBOMB`` is instant-use in
            combat (still occupies briefly in native until detonation, controlled by combat
            module) while non-instant plants occupy the cell until removed by combat.
            Defaults to True for all plants (caller's combat layer calls
            ``clear_plant_cell`` when instant/destroyed plants die).
        """
        if self.paused:
            return ActionResult(ok=False, reason="PAUSED")
        if not self.cursor.is_plant_in_cursor():
            return ActionResult(ok=False, reason="NO_PLANT_IN_CURSOR")

        # Off-grid click drops/cancels cursor (Board.cpp:3629-3634)
        if not (0 <= grid_x < MAX_GRID_SIZE_X and 0 <= grid_y < SCARY_POTTER_USABLE_ROWS):
            self.cancel_cursor()
            return ActionResult(ok=False, reason="OFF_GRID_CANCELLED")

        seed_type = self.cursor.seed_type
        if self.can_plant_at(grid_x, grid_y, seed_type) != PlantingReason.PLANTING_OK:
            # In Scary Potter, invalid in-grid click keeps card in cursor (Board.cpp:3769-3774)
            return ActionResult(ok=False, reason="PLANTING_NOT_HERE")

        source = self.cursor.cursor_type
        sun_spent = 0

        if source == CursorType.CURSOR_TYPE_PLANT_FROM_BANK:
            cost = get_plant_cost(seed_type)
            if not self.take_sun_money(cost):
                return ActionResult(ok=False, reason="NOT_ENOUGH_SUN")
            sun_spent = cost
            self.seed_bank[self.cursor.seed_bank_index].was_planted()
        elif source == CursorType.CURSOR_TYPE_PLANT_FROM_USABLE_COIN:
            coin_id = self.cursor.coin_id
            assert coin_id is not None and coin_id in self.coins
            coin = self.coins[coin_id]
            self.cursor.coin_id = None  # Mirror Board.cpp:3870 before Die()
            coin.dead = True
        else:
            raise AssertionError(f"Unexpected cursor type: {source}")

        if occupy_cell is None or occupy_cell:
            self.occupied_plants.add((grid_x, grid_y))

        self.cursor.clear()
        event = PlantPlacementEvent(
            grid_x=grid_x,
            grid_y=grid_y,
            seed_type=seed_type,
            source=source,
            sun_spent=sun_spent,
            tick=self.main_counter,
        )
        return ActionResult(ok=True, reason="PLANTED", placement=event)

    # -----------------------------------------------------------------------
    # External Board/Combat Occupancy Sync & Stage Clear
    # -----------------------------------------------------------------------

    def clear_plant_cell(self, grid_x: int, grid_y: int) -> None:
        """Called by combat/board layer when a plant dies or finishes detonating."""
        self.occupied_plants.discard((grid_x, grid_y))

    def on_stage_clear(self) -> None:
        """Mirror Challenge::PuzzleNextStageClear() resource transitions.

        [确证] src/Lawn/Challenge.cpp:3970-3994:
        - Returns any held card via RefreshSeedPacketFromCursor().
        - Kills all remaining COIN_USABLE_SEED_PACKET coins.
        - Auto-collects all remaining COIN_SUN coins via TryAutoCollectAfterLevelAward().
        - Preserves mSunMoney and permanent SeedBank Cherry Bomb cooldown across stages.
        - Clears all plants and grid items (vases) for the next stage.
        """
        if self.cursor.is_plant_in_cursor():
            self.cancel_cursor()

        for coin in self.coins.values():
            if coin.dead:
                continue
            if coin.coin_type == CoinType.COIN_USABLE_SEED_PACKET:
                coin.dead = True
            elif coin.is_sun():
                # [确证] src/Lawn/Coin.cpp:1053-1071 (TryAutoCollectAfterLevelAward -> Collect)
                coin.is_being_collected = True
                coin.fade_count = 0

        self.occupied_plants.clear()
        self.unopened_vases.clear()
        self._prune_dead_coins()

    # -----------------------------------------------------------------------
    # 100 Hz Tick Update (Board.cpp:4979-5023, 5657-5685, 5765-5768)
    # -----------------------------------------------------------------------

    def _update_coin(self, coin: CoinState) -> None:
        """Advance one coin by one 100 Hz tick.

        [确证] src/Lawn/Coin.cpp:506-753.
        """
        coin.coin_age += 1

        if coin.fade_count != 0:
            # Coin::UpdateFade (Coin.cpp:506-517)
            coin.fade_count -= 1
            if coin.fade_count == 0:
                coin.dead = True
            return

        if not coin.is_being_collected:
            # Coin::UpdateFall (Coin.cpp:519-599)
            if coin.pos_y + coin.vel_y < coin.ground_y:
                coin.pos_y += coin.vel_y
                coin.vel_y += COIN_MOTION_FROM_PLANT_GRAVITY
                coin.pos_x += coin.vel_x
                max_x = float(BOARD_WIDTH - coin.width)
                if coin.pos_x > max_x:
                    coin.pos_x = max_x
                    coin.vel_x = -0.4 - self._rng.uniform(0.0, 0.4)
                elif coin.pos_x < 0.0:
                    coin.pos_x = 0.0
                    coin.vel_x = 0.4 + self._rng.uniform(0.0, 0.4)
            else:
                if not coin.hit_ground:
                    coin.hit_ground = True
                coin.pos_y = float(coin.ground_y)
                coin.pos_x = float(int(math.floor(coin.pos_x + 0.5)))
                coin.disappear_counter += 1
                if coin.disappear_counter >= coin.get_disappear_time():
                    coin.start_fade()

            if coin.coin_motion == CoinMotion.COIN_MOTION_FROM_PLANT:
                final_scale = coin.get_sun_scale()
                if coin.scale < final_scale:
                    coin.scale += 0.02
                else:
                    coin.scale = final_scale
            return

        # Coin::UpdateCollected (Coin.cpp:607-717)
        if coin.coin_type == CoinType.COIN_USABLE_SEED_PACKET:
            # [确证] Coin.cpp:651-656: counter increments while held, does not fade while held
            coin.disappear_counter += 1
            return

        if coin.is_sun():
            delta_x = abs(coin.pos_x - SUN_COLLECT_DEST_X)
            delta_y = abs(coin.pos_y - SUN_COLLECT_DEST_Y)
            if coin.pos_x > SUN_COLLECT_DEST_X:
                coin.pos_x -= delta_x / SUN_COLLECT_STEP_DIVISOR
            elif coin.pos_x < SUN_COLLECT_DEST_X:
                coin.pos_x += delta_x / SUN_COLLECT_STEP_DIVISOR

            if coin.pos_y > SUN_COLLECT_DEST_Y:
                coin.pos_y -= delta_y / SUN_COLLECT_STEP_DIVISOR
            elif coin.pos_y < SUN_COLLECT_DEST_Y:
                coin.pos_y += delta_y / SUN_COLLECT_STEP_DIVISOR

            coin.collection_distance = math.hypot(delta_x, delta_y)
            if coin.collection_distance < SUN_SCORING_DISTANCE:
                # Coin::ScoreCoin (Coin.cpp:489-499)
                coin.dead = True
                self.add_sun_money(coin.get_sun_value())
            else:
                clamped = min(max(coin.collection_distance * 0.05, 0.5), 1.0)
                coin.scale = clamped * coin.get_sun_scale()

    def _prune_dead_coins(self) -> None:
        """Remove dead coins (mirrors Board::ProcessDeleteQueue, Board.cpp:8567)."""
        dead_ids = [cid for cid, coin in self.coins.items() if coin.dead]
        for cid in dead_ids:
            del self.coins[cid]

    def step_tick(self, ticks: int = 1) -> None:
        """Advance the resource state machine by ``ticks`` 100 Hz frames.

        Tick order mirrors Board::Update -> UpdateGame -> UpdateGameObjects:
        1. Decrement mOutOfMoneyCounter (Board.cpp:5765-5768).
        2. Update alive Coins (Board.cpp:5002-5007).
        3. Update SeedBank packets (Board.cpp:5019-5022).
        4. Increment mMainCounter (Board.cpp:5682).
        5. UpdateSunSpawning is a no-op in Scary Potter (Board.cpp:5210-5220).
        6. Prune dead coins (Board::ProcessDeleteQueue).
        """
        if ticks < 0:
            raise ValueError(f"ticks must be non-negative, got {ticks}")
        if self.paused:
            return

        for _ in range(ticks):
            if self.out_of_money_counter > 0:
                self.out_of_money_counter -= 1

            for coin in list(self.coins.values()):
                if not coin.dead:
                    self._update_coin(coin)

            for packet in self.seed_bank:
                packet.update()

            self.main_counter += 1
            self._prune_dead_coins()
