"""VBE1331-P02: Native RNG and VBE Zombie Speed/State Distribution Module.

Independent clean-room Python port of the Vasebreaker Endless (Scary Potter)
relevant RNG primitives and zombie initial-state / speed / slow / eat / smash
mechanics from PvZ-Portable (pin 46d936bb8784b6820c6870bb5066245dcabbc068).

Status annotations used throughout this module:
- [VERIFIED]: Directly verified against PvZ-Portable C++ source files at the
  pinned commit (file:line anchors cited).
- [DERIVED]: Mathematically derived from verified C++ formulas (e.g., cycle
  average walking speed cancellation across _ground track frames).
- [UNVERIFIED_ASSET_DEPENDENCY]: Depends on original main.pak / properties /
  .reanim assets that are NOT present in the open-source C++ tree; therefore
  source-level parity here MUST NOT be claimed as full retail-binary parity.

Policy safety boundary:
- All randomness is injected via `RngSource`.
- Policies MUST ONLY receive `PolicyZombieObservation` (via
  `to_policy_observation`) and MUST NEVER read the underlying RNG handle,
  seed, MT19937 state vector, or hidden pre-rolled `vel_x` / `phase_counter`.
"""

from __future__ import annotations

from dataclasses import dataclass, field, is_dataclass, fields
from enum import Enum
import struct
from typing import Any, Iterable, Optional, Protocol, Sequence, Tuple, runtime_checkable


# =============================================================================
# Source Pin & Provenance Metadata
# =============================================================================

PVZ_PORTABLE_COMMIT = "46d936bb8784b6820c6870bb5066245dcabbc068"
PVZ_VBE_REPO_COMMIT = "dcbf4c336c46295cdc3b9f12bf93f4259c5362e4"


def _f32(value: float) -> float:
    """Round a Python float to IEEE-754 binary32 (C++ `float`)."""
    return struct.unpack("<f", struct.pack("<f", float(value)))[0]


# =============================================================================
# [VERIFIED] Native Engine Constants (PvZ-Portable)
# =============================================================================

# src/PvzpLib/Reanimator.h:55 -> constexpr const double SECONDS_PER_UPDATE = 0.01f;
SECONDS_PER_UPDATE: float = _f32(0.01)

# src/GameConstants.h:29 -> constexpr const int WIDE_BOARD_WIDTH = 800;
WIDE_BOARD_WIDTH: int = 800

# src/Lawn/Zombie.cpp:50-71
ZOMBIE_START_RANDOM_OFFSET: int = 40
ZOMBIE_LIMP_SPEED_FACTOR: int = 2
JACK_IN_THE_BOX_ZOMBIE_RADIUS: int = 115
JACK_IN_THE_BOX_PLANT_RADIUS: int = 90
TICKS_BETWEEN_EATS: int = 4
DAMAGE_PER_EAT: int = 4
THROWN_ZOMBIE_GRAVITY: float = _f32(0.05)  # C++ spelling: THOWN_ZOMBIE_GRAVITY
CHILLED_SPEED_FACTOR: float = _f32(0.4)

# src/Lawn/Zombie.cpp:6645, 6697
CHILLED_ANIM_RATE_MULTIPLIER: float = _f32(0.5)
REANIM_GROUND_SPEED_MULTIPLIER: float = _f32(47.0)

# [DERIVED] Exact cycle-average px/tick factor when walking on a _ground track:
# UpdateAnimSpeed: aAnimRate = mVelX * (mFrameCount / aDistance) * 47.0f / mScaleZombie
# ApplyAnimRate:   mAnimRate = aAnimRate * (0.5f if chilled else 1.0f)
# GetTrackVelocity: aDis * SECONDS_PER_UPDATE * mAnimRate * mScaleZombie
# Summed over one full cycle (sum(aDis) == aDistance), aDistance, mFrameCount,
# and mScaleZombie cancel identically, yielding 0.01f * 47.0f * mVelX = 0.47 * mVelX
# (unchilled) and 0.235 * mVelX (chilled).
GROUND_TRACK_AVG_PX_PER_TICK_UNCHILLED: float = _f32(SECONDS_PER_UPDATE * REANIM_GROUND_SPEED_MULTIPLIER)
GROUND_TRACK_AVG_PX_PER_TICK_CHILLED: float = _f32(GROUND_TRACK_AVG_PX_PER_TICK_UNCHILLED * CHILLED_ANIM_RATE_MULTIPLIER)

# src/Lawn/Zombie.cpp:7536-7540, 8531
CHILL_DURATION_TICKS: int = 1000
ICE_TRAP_CHILL_DURATION_TICKS: int = 2000
BUTTER_DURATION_TICKS: int = 400

# src/Lawn/Zombie.cpp:506-509, 2042
JACK_SCARY_POTTER_PHASE_COUNTER: int = 10
JACK_POPPING_DURATION_TICKS: int = 110

# src/Lawn/Zombie.cpp:2090, 2160, 2236, 2289, 2309
GARG_SMASH_ANIM_RATE: float = _f32(16.0)
GARG_SMASH_TRIGGER_TIME: float = _f32(0.64)
GARG_THROW_ANIM_RATE: float = _f32(24.0)
GARG_THROW_TRIGGER_TIME: float = _f32(0.74)
GARG_THROW_ORIGIN_OFFSET_X: float = _f32(360.0)
GARG_IMP_SPAWN_OFFSET_X: float = _f32(133.0)
GARG_IMP_START_ALTITUDE: float = _f32(88.0)
GARG_IMP_THROW_VEL_X: float = _f32(3.0)
IMP_LAND_ANIM_RATE: float = _f32(24.0)


# =============================================================================
# Enums & Basic Geometry
# =============================================================================

class VbeZombieType(str, Enum):
    """Vasebreaker Endless zombie subset covered by VBE1331-P02."""
    NORMAL = "ZOMBIE_NORMAL"
    PAIL = "ZOMBIE_PAIL"
    JACK_IN_THE_BOX = "ZOMBIE_JACK_IN_THE_BOX"
    GARGANTUAR = "ZOMBIE_GARGANTUAR"
    IMP = "ZOMBIE_IMP"


class ZombiePhase(str, Enum):
    """Subset of ZombiePhase relevant to VBE zombies (ConstEnums.h / Zombie.cpp)."""
    NORMAL = "PHASE_ZOMBIE_NORMAL"
    DYING = "PHASE_ZOMBIE_DYING"
    BURNED = "PHASE_ZOMBIE_BURNED"
    JACK_IN_THE_BOX_RUNNING = "PHASE_JACK_IN_THE_BOX_RUNNING"
    JACK_IN_THE_BOX_POPPING = "PHASE_JACK_IN_THE_BOX_POPPING"
    GARGANTUAR_THROWING = "PHASE_GARGANTUAR_THROWING"
    GARGANTUAR_SMASHING = "PHASE_GARGANTUAR_SMASHING"
    IMP_GETTING_THROWN = "PHASE_IMP_GETTING_THROWN"
    IMP_LANDING = "PHASE_IMP_LANDING"


class HelmType(str, Enum):
    NONE = "HELMTYPE_NONE"
    PAIL = "HELMTYPE_PAIL"


class ShieldType(str, Enum):
    NONE = "SHIELDTYPE_NONE"


@dataclass(frozen=True)
class Rect:
    x: int
    y: int
    width: int
    height: int


# =============================================================================
# Injectable RNG Interface & Native Sexy::MTRand Port
# =============================================================================

@dataclass(frozen=True)
class RngCallRecord:
    """Single recorded RNG draw for deterministic sequence inspection."""
    op: str
    args: Tuple[Any, ...]
    result: Any


@runtime_checkable
class RngSource(Protocol):
    """Injectable RNG interface. Never expose an RngSource instance to policies."""

    def rand_u31(self) -> int:
        """Return a 31-bit non-negative integer in [0, 0x7FFFFFFF]."""
        ...

    def rand_int(self, range_bound: int) -> int:
        """Return an integer in [0, range_bound - 1] via `rand_u31() % range_bound`."""
        ...

    def rand_float(self, range_bound: float) -> float:
        """Return float32 `(double)rand_u31() / (double)0x7FFFFFFF * range_bound`."""
        ...

    def rand_range_int(self, min_val: int, max_val: int) -> int:
        """Return inclusive integer in [min_val, max_val] (`Rand(max - min + 1) + min`)."""
        ...

    def rand_range_float(self, min_val: float, max_val: float) -> float:
        """Return float32 in [min_val, max_val] (`Rand(max - min) + min`)."""
        ...


class SexyMTRand:
    """[VERIFIED] Exact Python port of `Sexy::MTRand` + `PvzpCommon::RandRange*`.

    Source anchors (PvZ-Portable commit 46d936bb8784b6820c6870bb5066245dcabbc068):
    - src/SexyAppFramework/misc/MTRand.h:1-44
    - src/SexyAppFramework/misc/MTRand.cpp:42-218
    - src/SexyAppFramework/Common.cpp:36, 85-103
    - src/PvzpLib/PvzpCommon.cpp:383-394

    Key PopCap/SexyApp quirks preserved verbatim:
    1. Default seed is 4357; `srand(0)` maps seed 0 -> 4357.
    2. `NextNoAssert()` returns `y & 0x7FFFFFFF` (31-bit integer).
    3. `NextNoAssert(uint32_t range)` uses modulo `% range` (no rejection).
    4. `NextNoAssert(float range)` computes `(float)((double)NextNoAssert() / (double)0x7FFFFFFF * range)`.
    5. `Serialize()` emits 625 little-endian uint32 words (2500 bytes: `mt[0..623]` + `mti`).
    """

    MTRAND_N: int = 624
    MTRAND_M: int = 397
    MATRIX_A: int = 0x9908B0DF
    UPPER_MASK: int = 0x80000000
    LOWER_MASK: int = 0x7FFFFFFF
    TEMPERING_MASK_B: int = 0x9D2C5680
    TEMPERING_MASK_C: int = 0xEFC60000
    DEFAULT_SEED: int = 4357
    SERIALIZED_SIZE: int = MTRAND_N * 4 + 4  # 2500 bytes

    def __init__(self, seed: Optional[int] = None, *, trace: bool = False) -> None:
        self._mt: list[int] = [0] * self.MTRAND_N
        self._mti: int = self.MTRAND_N
        self._trace_enabled: bool = trace
        self._trace: list[RngCallRecord] = []
        if seed is None:
            self.srand(self.DEFAULT_SEED)
        else:
            self.srand(seed)

    @classmethod
    def from_serialized(cls, data: bytes, *, trace: bool = False) -> "SexyMTRand":
        inst = cls(seed=cls.DEFAULT_SEED, trace=trace)
        inst.srand_serialized(data)
        return inst

    def srand(self, seed: int) -> None:
        """[VERIFIED] MTRand::SRand(uint32_t seed) (MTRand.cpp:113-132)."""
        u32_seed = int(seed) & 0xFFFFFFFF
        if u32_seed == 0:
            u32_seed = self.DEFAULT_SEED
        mt = self._mt
        mt[0] = u32_seed
        for mti in range(1, self.MTRAND_N):
            prev = mt[mti - 1]
            mt[mti] = (1812433253 * (prev ^ (prev >> 30)) + mti) & 0xFFFFFFFF
        self._mti = self.MTRAND_N

    def srand_serialized(self, data: bytes) -> None:
        """[VERIFIED] MTRand::SRand(const std::string&) (MTRand.cpp:85-111)."""
        if len(data) == self.SERIALIZED_SIZE:
            words = struct.unpack(f"<{self.MTRAND_N + 1}I", data)
            mti = words[-1]
            if 1 <= mti <= self.MTRAND_N:
                self._mt = list(words[:-1])
                self._mti = int(mti)
                return
        self.srand(self.DEFAULT_SEED)

    def serialize(self) -> bytes:
        """[VERIFIED] MTRand::Serialize() (MTRand.cpp:193-218)."""
        return struct.pack(f"<{self.MTRAND_N + 1}I", *self._mt, self._mti & 0xFFFFFFFF)

    def clone(self, *, trace: Optional[bool] = None) -> "SexyMTRand":
        """Clone internal state for simulation branching (never expose to policies)."""
        cloned = SexyMTRand.from_serialized(
            self.serialize(),
            trace=self._trace_enabled if trace is None else trace,
        )
        return cloned

    def get_trace(self) -> Tuple[RngCallRecord, ...]:
        return tuple(self._trace)

    def clear_trace(self) -> None:
        self._trace.clear()

    def next_no_assert(self) -> int:
        """[VERIFIED] MTRand::NextNoAssert() -> uint32_t in [0, 0x7FFFFFFF] (MTRand.cpp:140-170)."""
        mt = self._mt
        if self._mti >= self.MTRAND_N:
            n = self.MTRAND_N
            m = self.MTRAND_M
            matrix_a = self.MATRIX_A
            upper = self.UPPER_MASK
            lower = self.LOWER_MASK

            for kk in range(0, n - m):
                y = (mt[kk] & upper) | (mt[kk + 1] & lower)
                mt[kk] = mt[kk + m] ^ (y >> 1) ^ (matrix_a if (y & 1) else 0)
            for kk in range(n - m, n - 1):
                y = (mt[kk] & upper) | (mt[kk + 1] & lower)
                mt[kk] = mt[kk + (m - n)] ^ (y >> 1) ^ (matrix_a if (y & 1) else 0)
            y = (mt[n - 1] & upper) | (mt[0] & lower)
            mt[n - 1] = mt[m - 1] ^ (y >> 1) ^ (matrix_a if (y & 1) else 0)
            self._mti = 0

        y = mt[self._mti]
        self._mti += 1
        y ^= (y >> 11)
        y ^= (y << 7) & self.TEMPERING_MASK_B
        y ^= (y << 15) & self.TEMPERING_MASK_C
        y ^= (y >> 18)
        return y & 0x7FFFFFFF

    def rand_u31(self) -> int:
        val = self.next_no_assert()
        if self._trace_enabled:
            self._trace.append(RngCallRecord("rand_u31", (), val))
        return val

    def rand_int(self, range_bound: int) -> int:
        """[VERIFIED] Sexy::Rand(int range) -> gMTRand.Next((uint32_t)range) (Common.cpp:90-93, MTRand.cpp:172-175)."""
        if range_bound <= 0:
            raise ValueError(f"range_bound must be > 0, got {range_bound}")
        val = self.next_no_assert() % (range_bound & 0xFFFFFFFF)
        if self._trace_enabled:
            self._trace.append(RngCallRecord("rand_int", (range_bound,), val))
        return val

    def rand_float(self, range_bound: float) -> float:
        """[VERIFIED] Sexy::Rand(float range) -> gMTRand.Next(range) (Common.cpp:95-98, MTRand.cpp:183-186)."""
        f_range = _f32(range_bound)
        raw = self.next_no_assert()
        val = _f32((float(raw) / float(0x7FFFFFFF)) * float(f_range))
        if self._trace_enabled:
            self._trace.append(RngCallRecord("rand_float", (f_range,), val))
        return val

    def rand_range_int(self, min_val: int, max_val: int) -> int:
        """[VERIFIED] RandRangeInt(int theMin, int theMax) (PvzpCommon.cpp:383-387)."""
        if min_val > max_val:
            raise ValueError(f"min_val ({min_val}) > max_val ({max_val})")
        val = (self.next_no_assert() % ((max_val - min_val + 1) & 0xFFFFFFFF)) + min_val
        if self._trace_enabled:
            self._trace.append(RngCallRecord("rand_range_int", (min_val, max_val), val))
        return val

    def rand_range_float(self, min_val: float, max_val: float) -> float:
        """[VERIFIED] RandRangeFloat(float theMin, float theMax) (PvzpCommon.cpp:389-393)."""
        f_min = _f32(min_val)
        f_max = _f32(max_val)
        if f_min > f_max:
            raise ValueError(f"min_val ({f_min}) > max_val ({f_max})")
        span = _f32(f_max - f_min)
        raw = self.next_no_assert()
        delta = _f32((float(raw) / float(0x7FFFFFFF)) * float(span))
        val = _f32(delta + f_min)
        if self._trace_enabled:
            self._trace.append(RngCallRecord("rand_range_float", (f_min, f_max), val))
        return val


class ScriptedRng:
    """Deterministic sequence-injectable RNG for tests and boundary checks.

    Feeds explicit 31-bit integers `[0, 0x7FFFFFFF]` into the exact same
    Sexy::MTRand modulo / float32 conversion formulas, recording every call.
    """

    def __init__(self, u31_sequence: Iterable[int]) -> None:
        self._seq: list[int] = [int(v) & 0x7FFFFFFF for v in u31_sequence]
        self._cursor: int = 0
        self.trace: list[RngCallRecord] = []

    @property
    def consumed(self) -> int:
        return self._cursor

    @property
    def remaining(self) -> int:
        return len(self._seq) - self._cursor

    def _pop(self) -> int:
        if self._cursor >= len(self._seq):
            raise IndexError(
                f"ScriptedRng exhausted after {self._cursor} draws; unexpected RNG call."
            )
        val = self._seq[self._cursor]
        self._cursor += 1
        return val

    def rand_u31(self) -> int:
        val = self._pop()
        self.trace.append(RngCallRecord("rand_u31", (), val))
        return val

    def rand_int(self, range_bound: int) -> int:
        if range_bound <= 0:
            raise ValueError(f"range_bound must be > 0, got {range_bound}")
        val = self._pop() % (range_bound & 0xFFFFFFFF)
        self.trace.append(RngCallRecord("rand_int", (range_bound,), val))
        return val

    def rand_float(self, range_bound: float) -> float:
        f_range = _f32(range_bound)
        val = _f32((float(self._pop()) / float(0x7FFFFFFF)) * float(f_range))
        self.trace.append(RngCallRecord("rand_float", (f_range,), val))
        return val

    def rand_range_int(self, min_val: int, max_val: int) -> int:
        if min_val > max_val:
            raise ValueError(f"min_val ({min_val}) > max_val ({max_val})")
        val = (self._pop() % ((max_val - min_val + 1) & 0xFFFFFFFF)) + min_val
        self.trace.append(RngCallRecord("rand_range_int", (min_val, max_val), val))
        return val

    def rand_range_float(self, min_val: float, max_val: float) -> float:
        f_min = _f32(min_val)
        f_max = _f32(max_val)
        if f_min > f_max:
            raise ValueError(f"min_val ({f_min}) > max_val ({f_max})")
        span = _f32(f_max - f_min)
        delta = _f32((float(self._pop()) / float(0x7FFFFFFF)) * float(span))
        val = _f32(delta + f_min)
        self.trace.append(RngCallRecord("rand_range_float", (f_min, f_max), val))
        return val


# =============================================================================
# Anti-Leak Policy Observation Boundary
# =============================================================================

_FORBIDDEN_POLICY_KEYS = frozenset({
    "seed",
    "rng",
    "mt",
    "_mt",
    "mti",
    "_mti",
    "vel_x",
    "phase_counter",
    "groan_counter",
    "walk_anim_variant",
})


@dataclass(frozen=True)
class PolicyZombieObservation:
    """Policy-safe zombie observation: strictly excludes RNG, seed, and hidden rolls."""
    zombie_type: VbeZombieType
    row: int
    pos_x: float
    pos_y: float
    altitude: float
    phase: ZombiePhase
    is_eating: bool
    body_health: int
    body_max_health: int
    helm_type: HelmType
    helm_health: int
    helm_max_health: int
    has_object: bool
    has_head: bool
    chilled_active: bool
    ice_trapped: bool
    buttered: bool
    dead: bool


def assert_no_rng_leak(obj: Any, *, path: str = "root") -> None:
    """Raise ValueError if a policy-facing object exposes an RngSource or hidden RNG keys."""
    if isinstance(obj, (SexyMTRand, ScriptedRng)) or isinstance(obj, RngSource):
        raise ValueError(f"Policy observation leak: RngSource exposed at {path}")
    if isinstance(obj, dict):
        for k, v in obj.items():
            if str(k) in _FORBIDDEN_POLICY_KEYS:
                raise ValueError(f"Policy observation leak: forbidden key '{k}' at {path}")
            assert_no_rng_leak(v, path=f"{path}.{k}")
    elif is_dataclass(obj) and not isinstance(obj, type):
        for f in fields(obj):
            if f.name in _FORBIDDEN_POLICY_KEYS:
                raise ValueError(f"Policy observation leak: forbidden field '{f.name}' at {path}")
            assert_no_rng_leak(getattr(obj, f.name), path=f"{path}.{f.name}")
    elif isinstance(obj, (list, tuple, set)):
        for idx, item in enumerate(obj):
            assert_no_rng_leak(item, path=f"{path}[{idx}]")


# =============================================================================
# Speed Distribution Specs & Injectable Reanim Asset Profiles
# =============================================================================

@dataclass(frozen=True)
class SpeedDistributionSpec:
    """Exact `Zombie::PickRandomSpeed()` distribution specification.

    All float bounds are IEEE-754 float32 matching C++ `RandRangeFloat`.
    """
    kind: str  # "uniform_f32" or "constant_f32"
    min_vel_x: float
    max_vel_x: float
    ground_avg_factor_unchilled: float
    ground_avg_factor_chilled: float
    fallback_chilled_factor: float
    source_anchor: str


def get_vbe_speed_distribution(
    zombie_type: VbeZombieType,
    *,
    is_izombie: bool = False,
) -> SpeedDistributionSpec:
    """[VERIFIED] Return exact C++ `PickRandomSpeed()` distribution for a VBE zombie.

    Source anchor: src/Lawn/Zombie.cpp:1170-1226.
    """
    if zombie_type == VbeZombieType.IMP and is_izombie:
        return SpeedDistributionSpec(
            kind="constant_f32",
            min_vel_x=_f32(0.9),
            max_vel_x=_f32(0.9),
            ground_avg_factor_unchilled=GROUND_TRACK_AVG_PX_PER_TICK_UNCHILLED,
            ground_avg_factor_chilled=GROUND_TRACK_AVG_PX_PER_TICK_CHILLED,
            fallback_chilled_factor=CHILLED_SPEED_FACTOR,
            source_anchor="src/Lawn/Zombie.cpp:1185-1188",
        )
    if zombie_type == VbeZombieType.JACK_IN_THE_BOX:
        return SpeedDistributionSpec(
            kind="uniform_f32",
            min_vel_x=_f32(0.66),
            max_vel_x=_f32(0.68),
            ground_avg_factor_unchilled=GROUND_TRACK_AVG_PX_PER_TICK_UNCHILLED,
            ground_avg_factor_chilled=GROUND_TRACK_AVG_PX_PER_TICK_CHILLED,
            fallback_chilled_factor=CHILLED_SPEED_FACTOR,
            source_anchor="src/Lawn/Zombie.cpp:1202-1206",
        )
    # NORMAL, PAIL, GARGANTUAR, and non-IZombie IMP all fall through to the else branch:
    # mVelX = RandRangeFloat(0.23f, 0.37f)
    return SpeedDistributionSpec(
        kind="uniform_f32",
        min_vel_x=_f32(0.23),
        max_vel_x=_f32(0.37),
        ground_avg_factor_unchilled=GROUND_TRACK_AVG_PX_PER_TICK_UNCHILLED,
        ground_avg_factor_chilled=GROUND_TRACK_AVG_PX_PER_TICK_CHILLED,
        fallback_chilled_factor=CHILLED_SPEED_FACTOR,
        source_anchor="src/Lawn/Zombie.cpp:1215-1225",
    )


@dataclass(frozen=True)
class GroundTrackProfile:
    """[UNVERIFIED_ASSET_DEPENDENCY] Injectable `_ground` track from main.pak `.reanim`.

    When real `.reanim` files from main.pak are available, inject the `mTransX`
    keyframe array for the `_ground` track along with `frame_start` and
    `frame_count` for `anim_walk` / `anim_walk2`.
    """
    trans_x: Tuple[float, ...]
    frame_start: int
    frame_count: int

    @property
    def total_distance(self) -> float:
        end_idx = self.frame_start + self.frame_count - 1
        return _f32(self.trans_x[end_idx] - self.trans_x[self.frame_start])


@dataclass(frozen=True)
class ReanimTimingConfig:
    """[UNVERIFIED_ASSET_DEPENDENCY] Optional `.reanim` frame counts from main.pak.

    None means the corresponding `.reanim` track frame count is not provided
    (main.pak absent). Callers must supply verified frame counts from main.pak
    before claiming tick-exact smash/throw/land durations.
    """
    walk_ground_profiles: Tuple[Optional[GroundTrackProfile], Optional[GroundTrackProfile]] = (None, None)
    smash_frame_count: Optional[int] = None
    throw_frame_count: Optional[int] = None
    imp_land_frame_count: Optional[int] = None


# =============================================================================
# VBE Zombie State & Native Mechanics
# =============================================================================

@dataclass
class VbeZombieState:
    """Native-aligned state slice for VBE zombies (NORMAL/PAIL/JACK/GARGANTUAR/IMP)."""
    zombie_type: VbeZombieType
    row: int
    pos_x: float
    pos_y: float = 0.0
    vel_x: float = 0.0
    vel_z: float = 0.0
    altitude: float = 0.0
    width: int = 120
    height: int = 120
    scale_zombie: float = _f32(1.0)
    phase: ZombiePhase = ZombiePhase.NORMAL
    phase_counter: int = 0
    zombie_age: int = 0
    groan_counter: int = 0
    anim_ticks_per_frame: int = 12
    anim_frames: int = 12
    original_anim_rate: float = 0.0
    effective_anim_rate: float = 0.0
    walk_anim_variant: int = 0
    walk_anim_name: str = "anim_walk"
    variant: bool = False
    is_eating: bool = False
    has_head: bool = True
    has_arm: bool = True
    has_object: bool = False
    chilled_counter: int = 0
    ice_trap_counter: int = 0
    buttered_counter: int = 0
    body_health: int = 270
    body_max_health: int = 270
    helm_type: HelmType = HelmType.NONE
    helm_health: int = 0
    helm_max_health: int = 0
    shield_type: ShieldType = ShieldType.NONE
    shield_health: int = 0
    shield_max_health: int = 0
    zombie_rect: Rect = field(default_factory=lambda: Rect(36, 0, 42, 115))
    attack_rect: Rect = field(default_factory=lambda: Rect(50, 0, 20, 115))
    pole_variant: int = 0
    dead: bool = False
    from_wave: int = 0
    reanim_time: float = 0.0
    reanim_last_time: float = 0.0
    reanim_loop_count: int = 0
    timing_config: ReanimTimingConfig = field(default_factory=ReanimTimingConfig)


def to_policy_observation(state: VbeZombieState) -> PolicyZombieObservation:
    """Convert internal VbeZombieState into a policy-safe observation (no RNG/seed/hidden rolls)."""
    return PolicyZombieObservation(
        zombie_type=state.zombie_type,
        row=state.row,
        pos_x=state.pos_x,
        pos_y=state.pos_y,
        altitude=state.altitude,
        phase=state.phase,
        is_eating=state.is_eating,
        body_health=state.body_health,
        body_max_health=state.body_max_health,
        helm_type=state.helm_type,
        helm_health=state.helm_health,
        helm_max_health=state.helm_max_health,
        has_object=state.has_object,
        has_head=state.has_head,
        chilled_active=state.chilled_counter > 0,
        ice_trapped=state.ice_trap_counter > 0,
        buttered=state.buttered_counter > 0,
        dead=state.dead,
    )


def is_immobilized(state: VbeZombieState) -> bool:
    """[VERIFIED] Zombie::IsImmobilizied() (Zombie.cpp:6591-6594)."""
    return state.ice_trap_counter > 0 or state.buttered_counter > 0


def is_moving_at_chilled_speed(state: VbeZombieState) -> bool:
    """[VERIFIED] Zombie::IsMovingAtChilledSpeed() for VBE types (Zombie.cpp:6596-6632)."""
    return state.chilled_counter > 0


def is_dead_or_dying(state: VbeZombieState) -> bool:
    return state.dead or state.phase in (ZombiePhase.DYING, ZombiePhase.BURNED)


def zombie_not_walking(state: VbeZombieState) -> bool:
    """[VERIFIED] Zombie::ZombieNotWalking() for VBE types (Zombie.cpp:3961-3996)."""
    if state.is_eating or is_immobilized(state):
        return True
    return state.phase in (
        ZombiePhase.JACK_IN_THE_BOX_POPPING,
        ZombiePhase.GARGANTUAR_THROWING,
        ZombiePhase.GARGANTUAR_SMASHING,
        ZombiePhase.IMP_GETTING_THROWN,
        ZombiePhase.IMP_LANDING,
    )


def _active_ground_profile(state: VbeZombieState) -> Optional[GroundTrackProfile]:
    profiles = state.timing_config.walk_ground_profiles
    idx = 0 if state.walk_anim_variant == 0 else 1
    if idx < len(profiles) and profiles[idx] is not None:
        return profiles[idx]
    return profiles[0] if profiles else None


def apply_anim_rate(state: VbeZombieState, anim_rate: float) -> float:
    """[VERIFIED] Zombie::ApplyAnimRate(float) (Zombie.cpp:6640-6647)."""
    rate = _f32(anim_rate)
    if is_moving_at_chilled_speed(state):
        rate = _f32(rate * CHILLED_ANIM_RATE_MULTIPLIER)
    state.effective_anim_rate = rate
    return rate


def update_anim_speed(state: VbeZombieState) -> float:
    """[VERIFIED] Zombie::UpdateAnimSpeed() for VBE types (Zombie.cpp:6649-6703)."""
    if is_immobilized(state):
        return apply_anim_rate(state, 0.0)
    if is_dead_or_dying(state):
        return apply_anim_rate(state, state.original_anim_rate)
    if state.is_eating:
        if state.zombie_type in (VbeZombieType.IMP, VbeZombieType.JACK_IN_THE_BOX):
            return apply_anim_rate(state, 20.0)
        return apply_anim_rate(state, 36.0)
    if zombie_not_walking(state):
        return apply_anim_rate(state, state.original_anim_rate)

    profile = _active_ground_profile(state)
    if profile is not None:
        dist = profile.total_distance
        if dist >= 1e-6:
            one_over_speed = _f32(float(profile.frame_count) / float(dist))
            anim_rate = _f32(
                _f32(_f32(state.vel_x * one_over_speed) * REANIM_GROUND_SPEED_MULTIPLIER)
                / state.scale_zombie
            )
            return apply_anim_rate(state, anim_rate)
    return apply_anim_rate(state, state.original_anim_rate)


def pick_random_speed(
    state: VbeZombieState,
    rng: RngSource,
    *,
    is_izombie: bool = False,
) -> float:
    """[VERIFIED] Zombie::PickRandomSpeed() for VBE types (Zombie.cpp:1170-1226)."""
    if state.zombie_type == VbeZombieType.IMP and is_izombie:
        state.vel_x = _f32(0.9)
    elif state.zombie_type == VbeZombieType.JACK_IN_THE_BOX:
        state.vel_x = rng.rand_range_float(0.66, 0.68)
    else:
        state.vel_x = rng.rand_range_float(0.23, 0.37)
        if state.vel_x < _f32(0.3):
            state.anim_ticks_per_frame = 12
        else:
            state.anim_ticks_per_frame = 15

    update_anim_speed(state)
    return state.vel_x


def start_walk_anim(
    state: VbeZombieState,
    rng: RngSource,
    *,
    is_izombie: bool = False,
) -> str:
    """[VERIFIED] Zombie::StartWalkAnim() (Zombie.cpp:6754-6798).

    CRITICAL NATIVE BEHAVIOR:
    Calls `PickRandomSpeed()` AND `Rand(2)` every time a zombie starts or
    resumes walking (including initial spawn via `LoadReanim`, `StopEating`,
    and after Gargantuar smash/throw or Imp landing).
    """
    pick_random_speed(state, rng, is_izombie=is_izombie)
    walk_variant = rng.rand_int(2)
    state.walk_anim_variant = walk_variant
    state.walk_anim_name = "anim_walk2" if walk_variant == 0 else "anim_walk"
    state.reanim_time = 0.0
    state.reanim_last_time = 0.0
    state.reanim_loop_count = 0
    update_anim_speed(state)
    return state.walk_anim_name


def spawn_vbe_zombie(
    zombie_type: VbeZombieType,
    row: int,
    pot_pixel_x: float,
    rng: RngSource,
    *,
    is_scary_potter: bool = True,
    is_izombie: bool = False,
    from_wave: int = 0,
    pos_y: float = 0.0,
    timing_config: Optional[ReanimTimingConfig] = None,
) -> VbeZombieState:
    """[VERIFIED] Exact RNG-ordered port of ScaryPotterOpenPot -> AddZombieInRow -> ZombieInitialize.

    Source anchors:
    - src/Lawn/Challenge.cpp:3883-3885 (`ScaryPotterOpenPot` sets `->mPosX = aXPos`)
    - src/Lawn/Board.cpp:2635-2661 (`AddZombieInRow` draws `aVariant = !Rand(5)`)
    - src/Lawn/Zombie.cpp:146-898 (`ZombieInitialize`)
    - src/Lawn/Zombie.cpp:1042-1071 (`LoadReanim` -> `StartWalkAnim(0)`)

    Exact RNG call sequence for on-board VBE spawn:
    1. `Rand(5)` -> `aVariant = !Rand(5)` (Board.cpp:2648)
    2. `Rand(40)` -> initial `mPosX = 780 + Rand(40)` (Zombie.cpp:161, later overwritten by `pot_pixel_x`)
    3. `RandRangeInt(300, 400)` -> `mGroanCounter` (Zombie.cpp:191)
    4. `PickRandomSpeed()` #1 (Zombie.cpp:240)
    5. `LoadReanim` -> `StartWalkAnim(0)`:
       a. `PickRandomSpeed()` #2 (Zombie.cpp:6760 — overwrites `mVelX`!)
       b. `Rand(2)` -> `aWalkAnimVariant` (Zombie.cpp:6777)
    6. Type-specific draws:
       - NORMAL / PAIL / IMP: none
       - GARGANTUAR: `Rand(10)` (Zombie.cpp:424), `Rand(100)` (Zombie.cpp:431)
       - JACK_IN_THE_BOX: `Rand(300)` (Zombie.cpp:499), `Rand(20)` (Zombie.cpp:500);
         then if `is_scary_potter`: `mPhaseCounter` is overwritten to `10` (Zombie.cpp:506-509)!
    """
    # 1. Board::AddZombieInRow (Board.cpp:2648)
    a_variant = (rng.rand_int(5) == 0)

    # 2. ZombieInitialize common prefix (Zombie.cpp:161, 191, 240-241)
    init_pos_x = _f32(780 + rng.rand_int(ZOMBIE_START_RANDOM_OFFSET))
    groan_counter = rng.rand_range_int(300, 400)

    state = VbeZombieState(
        zombie_type=zombie_type,
        row=row,
        pos_x=init_pos_x,
        pos_y=_f32(pos_y),
        variant=a_variant,
        groan_counter=groan_counter,
        from_wave=from_wave,
        timing_config=timing_config if timing_config is not None else ReanimTimingConfig(),
    )

    # 4. First PickRandomSpeed() (Zombie.cpp:240)
    pick_random_speed(state, rng, is_izombie=is_izombie)
    state.body_health = 270

    # 5. LoadReanim -> StartWalkAnim(0) (Zombie.cpp:248, 1066, 6754)
    start_walk_anim(state, rng, is_izombie=is_izombie)

    # 6. Type-specific switch (Zombie.cpp:251-688)
    if zombie_type == VbeZombieType.NORMAL:
        state.attack_rect = Rect(20, 0, 50, 115)  # LoadPlainZombieReanim (Zombie.cpp:1016)
    elif zombie_type == VbeZombieType.PAIL:
        state.attack_rect = Rect(20, 0, 50, 115)  # LoadPlainZombieReanim (Zombie.cpp:1016)
        state.helm_type = HelmType.PAIL
        state.helm_health = 1100
    elif zombie_type == VbeZombieType.GARGANTUAR:
        state.width = 180
        state.height = 180
        state.body_health = 3000
        state.anim_frames = 24
        state.anim_ticks_per_frame = 8
        state.pos_x = _f32(WIDE_BOARD_WIDTH + 45 + rng.rand_int(10))  # Zombie.cpp:424
        state.zombie_rect = Rect(-17, -38, 125, 154)
        state.attack_rect = Rect(-30, -38, 89, 154)
        state.variant = False
        state.has_object = True
        pole_hit = rng.rand_int(100)  # Zombie.cpp:431
        state.pole_variant = 2 if pole_hit < 10 else (1 if pole_hit < 35 else 0)
    elif zombie_type == VbeZombieType.JACK_IN_THE_BOX:
        state.body_health = 500
        state.anim_ticks_per_frame = 6
        distance = 450 + rng.rand_int(300)  # Zombie.cpp:499
        if rng.rand_int(20) == 0:  # Zombie.cpp:500
            distance //= 3
        state.phase_counter = int(_f32(distance) / state.vel_x) * ZOMBIE_LIMP_SPEED_FACTOR
        state.attack_rect = Rect(20, 0, 50, 115)
        if is_scary_potter:
            state.phase_counter = JACK_SCARY_POTTER_PHASE_COUNTER  # Zombie.cpp:506-509
        state.phase = ZombiePhase.JACK_IN_THE_BOX_RUNNING
    elif zombie_type == VbeZombieType.IMP:
        if is_izombie:
            state.body_health = 70

    # End of ZombieInitialize (Zombie.cpp:873-888)
    update_anim_speed(state)
    state.body_max_health = state.body_health
    state.helm_max_health = state.helm_health
    state.shield_max_health = state.shield_health
    state.dead = False

    # Challenge::ScaryPotterOpenPot overwrites mPosX with vase pixel X (Challenge.cpp:3884)
    if is_scary_potter:
        state.pos_x = _f32(pot_pixel_x)

    return state


# =============================================================================
# Slow / Freeze / Butter Updates
# =============================================================================

def apply_chill(state: VbeZombieState, *, is_ice_trap: bool = False) -> None:
    """[VERIFIED] Zombie::ApplyChill(bool theIsIceTrap) (Zombie.cpp:7526-7544)."""
    if is_dead_or_dying(state):
        return
    chill_time = ICE_TRAP_CHILL_DURATION_TICKS if is_ice_trap else CHILL_DURATION_TICKS
    state.chilled_counter = max(chill_time, state.chilled_counter)
    update_anim_speed(state)


def hit_ice_trap(
    state: VbeZombieState,
    rng: RngSource,
    *,
    in_pool: bool = False,
) -> None:
    """[VERIFIED] Zombie::HitIceTrap() for VBE types (Zombie.cpp:8392-8427)."""
    cold = (state.chilled_counter > 0 or state.ice_trap_counter != 0)
    apply_chill(state, is_ice_trap=True)
    if is_dead_or_dying(state):
        return
    if in_pool:
        state.ice_trap_counter = 300
    elif cold:
        state.ice_trap_counter = rng.rand_range_int(300, 400)
    else:
        state.ice_trap_counter = rng.rand_range_int(400, 600)
    state.body_health -= 20
    update_anim_speed(state)


def apply_butter(state: VbeZombieState) -> None:
    """[VERIFIED] Zombie::ApplyButter() for VBE types (Zombie.cpp:8524-8560)."""
    if not state.has_head or is_dead_or_dying(state):
        return
    state.buttered_counter = BUTTER_DURATION_TICKS
    update_anim_speed(state)


# =============================================================================
# Eating Updates
# =============================================================================

def start_eating(state: VbeZombieState) -> None:
    """[VERIFIED] Zombie::StartEating() for VBE types (Zombie.cpp:6722-6751)."""
    if state.is_eating:
        return
    state.is_eating = True
    update_anim_speed(state)


def stop_eating(
    state: VbeZombieState,
    rng: RngSource,
    *,
    is_izombie: bool = False,
) -> None:
    """[VERIFIED] Zombie::StopEating() for VBE types (Zombie.cpp:6800-6818).

    CRITICAL NATIVE BEHAVIOR: calls `StartWalkAnim(20)` which re-rolls
    `PickRandomSpeed()` and `Rand(2)`.
    """
    if not state.is_eating:
        return
    state.is_eating = False
    start_walk_anim(state, rng, is_izombie=is_izombie)
    update_anim_speed(state)


def should_chew_this_tick(state: VbeZombieState) -> bool:
    """[VERIFIED] Zombie::CheckIfPreyCaught() cadence check (Zombie.cpp:6823-6874)."""
    if state.zombie_type == VbeZombieType.GARGANTUAR:
        return False
    if not state.has_head or is_immobilized(state):
        return False
    if state.phase in (ZombiePhase.IMP_GETTING_THROWN, ZombiePhase.IMP_LANDING):
        return False
    ticks_between_eats = TICKS_BETWEEN_EATS * (2 if state.chilled_counter > 0 else 1)
    return (state.zombie_age % ticks_between_eats) == 0


def compute_eat_damage_this_tick(state: VbeZombieState) -> int:
    """[VERIFIED] Damage dealt by EatPlant() on the current tick (Zombie.cpp:6866-6874, 7090-7103)."""
    if not should_chew_this_tick(state):
        return 0
    if state.chilled_counter > 0 and (state.zombie_age % 2) == 1:
        return 0
    return DAMAGE_PER_EAT


# =============================================================================
# Walking, Jack-in-the-Box, Gargantuar Smash/Throw, and Thrown Imp Steps
# =============================================================================

def _advance_reanim_loop(
    state: VbeZombieState,
    frame_count: int,
    *,
    loop: bool,
) -> Tuple[float, float]:
    """[VERIFIED] Reanimation::Update() time step (Reanimator.cpp:426-468)."""
    state.reanim_last_time = state.reanim_time
    if frame_count > 0 and state.effective_anim_rate > 0.0:
        dt = float(SECONDS_PER_UPDATE) * float(state.effective_anim_rate) / float(frame_count)
        state.reanim_time = _f32(state.reanim_time + dt)
        if loop:
            while state.reanim_time >= 1.0:
                state.reanim_loop_count += 1
                state.reanim_time = _f32(state.reanim_time - 1.0)
        else:
            if state.reanim_time >= 1.0:
                state.reanim_loop_count = 1
                state.reanim_time = _f32(1.0)
    return state.reanim_last_time, state.reanim_time


def _should_trigger_timed_event(prev_time: float, curr_time: float, target: float) -> bool:
    return prev_time < target <= curr_time


def step_walking_displacement(
    state: VbeZombieState,
    *,
    use_ground_cycle_average: bool = True,
) -> float:
    """Compute and apply 1-tick walking displacement `delta_x` (`mPosX -= delta_x`).

    - If `GroundTrackProfile` is injected (from main.pak `.reanim`): uses the
      exact C++ `Reanimation::GetTrackVelocity("_ground") * mScaleZombie` formula
      (Zombie.cpp:4135, Reanimator.cpp:1255-1265).
    - Otherwise, if `use_ground_cycle_average=True` ([DERIVED]): uses exact
      cycle-average `_ground` speed `0.47 * vel_x` (unchilled) / `0.235 * vel_x`
      (chilled).
    - If `use_ground_cycle_average=False` ([VERIFIED] no-reanim fallback): uses
      `vel_x * (0.4 if chilled else 1.0)` (Zombie.cpp:4138-4145).
    """
    if zombie_not_walking(state):
        return 0.0

    profile = _active_ground_profile(state)
    if profile is not None:
        update_anim_speed(state)
        exact_frame = float(profile.frame_start) + float(state.reanim_time) * float(profile.frame_count - 1)
        before_idx = int(exact_frame)
        after_idx = min(before_idx + 1, profile.frame_start + profile.frame_count - 1)
        dis = _f32(profile.trans_x[after_idx] - profile.trans_x[before_idx])
        speed = _f32(
            _f32(_f32(dis * SECONDS_PER_UPDATE) * state.effective_anim_rate)
            * state.scale_zombie
        )
        _advance_reanim_loop(state, profile.frame_count, loop=True)
    elif use_ground_cycle_average:
        factor = (
            GROUND_TRACK_AVG_PX_PER_TICK_CHILLED
            if is_moving_at_chilled_speed(state)
            else GROUND_TRACK_AVG_PX_PER_TICK_UNCHILLED
        )
        speed = _f32(state.vel_x * factor)
    else:
        speed = state.vel_x
        if is_moving_at_chilled_speed(state):
            speed = _f32(speed * CHILLED_SPEED_FACTOR)

    state.pos_x = _f32(state.pos_x - speed)
    return speed


def step_jack_in_the_box(state: VbeZombieState) -> Optional[str]:
    """[VERIFIED] Zombie::UpdateZombieJackInTheBox() (Zombie.cpp:2036-2083).

    Returns `"pop_start"` when transitioning RUNNING -> POPPING, `"explode"`
    when the explosion fires (and marks `state.dead = True`), or `None`.
    """
    if state.zombie_type != VbeZombieType.JACK_IN_THE_BOX:
        return None
    if state.phase == ZombiePhase.JACK_IN_THE_BOX_RUNNING:
        if state.phase_counter <= 0 and state.has_head:
            state.phase_counter = JACK_POPPING_DURATION_TICKS
            state.phase = ZombiePhase.JACK_IN_THE_BOX_POPPING
            state.original_anim_rate = _f32(28.0)
            update_anim_speed(state)
            return "pop_start"
    elif state.phase == ZombiePhase.JACK_IN_THE_BOX_POPPING:
        if state.phase_counter <= 0:
            state.dead = True
            return "explode"
    return None


def can_gargantuar_throw_imp(state: VbeZombieState) -> bool:
    """[VERIFIED] Imp throw trigger condition (Zombie.cpp:2158, 2233)."""
    if state.zombie_type != VbeZombieType.GARGANTUAR:
        return False
    if is_immobilized(state) or not state.has_head:
        return False
    if state.phase != ZombiePhase.NORMAL:
        return False
    throwing_distance = _f32(state.pos_x - GARG_THROW_ORIGIN_OFFSET_X)
    return (
        state.has_object
        and state.body_health < (state.body_max_health // 2)
        and throwing_distance > _f32(40.0)
    )


def start_gargantuar_smash(state: VbeZombieState) -> bool:
    """[VERIFIED] Enter PHASE_GARGANTUAR_SMASHING (Zombie.cpp:2284-2290)."""
    if state.zombie_type != VbeZombieType.GARGANTUAR:
        return False
    if is_immobilized(state) or not state.has_head or state.phase != ZombiePhase.NORMAL:
        return False
    state.phase = ZombiePhase.GARGANTUAR_SMASHING
    state.original_anim_rate = GARG_SMASH_ANIM_RATE
    state.reanim_time = 0.0
    state.reanim_last_time = 0.0
    state.reanim_loop_count = 0
    update_anim_speed(state)
    return True


def step_gargantuar_smash(
    state: VbeZombieState,
    rng: RngSource,
) -> Optional[str]:
    """[VERIFIED] Advance PHASE_GARGANTUAR_SMASHING (Zombie.cpp:2087-2156).

    Requires `state.timing_config.smash_frame_count` (from main.pak `.reanim`).
    Returns `"smash_impact"` on crossing 0.64f, `"smash_done"` on loop finish
    (which calls `start_walk_anim` -> re-rolls speed), or `None`.
    """
    if state.phase != ZombiePhase.GARGANTUAR_SMASHING:
        return None
    fc = state.timing_config.smash_frame_count
    if fc is None:
        raise ValueError(
            "smash_frame_count is None ([UNVERIFIED_ASSET_DEPENDENCY]: requires main.pak .reanim)"
        )
    prev_t, curr_t = _advance_reanim_loop(state, fc, loop=False)
    event: Optional[str] = None
    if _should_trigger_timed_event(prev_t, curr_t, GARG_SMASH_TRIGGER_TIME):
        event = "smash_impact"
    if state.reanim_loop_count > 0:
        state.phase = ZombiePhase.NORMAL
        start_walk_anim(state, rng)
        return "smash_done" if event is None else "smash_impact_and_done"
    return event


def start_gargantuar_throw(state: VbeZombieState) -> bool:
    """[VERIFIED] Enter PHASE_GARGANTUAR_THROWING (Zombie.cpp:2233-2238)."""
    if not can_gargantuar_throw_imp(state):
        return False
    state.phase = ZombiePhase.GARGANTUAR_THROWING
    state.original_anim_rate = GARG_THROW_ANIM_RATE
    state.reanim_time = 0.0
    state.reanim_last_time = 0.0
    state.reanim_loop_count = 0
    update_anim_speed(state)
    return True


def step_gargantuar_throw(
    state: VbeZombieState,
    rng: RngSource,
    *,
    imp_timing_config: Optional[ReanimTimingConfig] = None,
) -> Tuple[Optional[str], Optional[VbeZombieState]]:
    """[VERIFIED] Advance PHASE_GARGANTUAR_THROWING (Zombie.cpp:2158-2228).

    Requires `state.timing_config.throw_frame_count` (from main.pak `.reanim`).
    Note: in full native C++, `mBoard->AddZombie(ZOMBIE_IMP, mFromWave)` also
    calls `PickRowForNewZombie` before `AddZombieInRow`; that board-level row
    picker RNG draw is NOT reproduced in this standalone slice and is noted in
    RESULT.md.
    """
    if state.phase != ZombiePhase.GARGANTUAR_THROWING:
        return None, None
    fc = state.timing_config.throw_frame_count
    if fc is None:
        raise ValueError(
            "throw_frame_count is None ([UNVERIFIED_ASSET_DEPENDENCY]: requires main.pak .reanim)"
        )
    prev_t, curr_t = _advance_reanim_loop(state, fc, loop=False)
    spawned_imp: Optional[VbeZombieState] = None
    event: Optional[str] = None

    if _should_trigger_timed_event(prev_t, curr_t, GARG_THROW_TRIGGER_TIME):
        state.has_object = False
        spawned_imp = spawn_vbe_zombie(
            VbeZombieType.IMP,
            row=state.row,
            pot_pixel_x=0.0,
            rng=rng,
            is_scary_potter=False,
            from_wave=state.from_wave,
            pos_y=state.pos_y,
            timing_config=imp_timing_config,
        )
        throwing_distance = _f32(state.pos_x - GARG_THROW_ORIGIN_OFFSET_X)
        min_throw_distance = _f32(40.0)
        if throwing_distance < min_throw_distance:
            throwing_distance = min_throw_distance
        elif throwing_distance > _f32(140.0):
            throwing_distance = _f32(throwing_distance - rng.rand_range_float(0.0, 100.0))

        spawned_imp.pos_x = _f32(state.pos_x - GARG_IMP_SPAWN_OFFSET_X)
        spawned_imp.pos_y = state.pos_y
        spawned_imp.variant = False
        spawned_imp.altitude = GARG_IMP_START_ALTITUDE
        spawned_imp.phase = ZombiePhase.IMP_GETTING_THROWN
        spawned_imp.vel_x = GARG_IMP_THROW_VEL_X
        spawned_imp.chilled_counter = state.chilled_counter
        spawned_imp.vel_z = _f32(
            _f32(_f32(0.5) * _f32(throwing_distance / spawned_imp.vel_x)) * THROWN_ZOMBIE_GRAVITY
        )
        spawned_imp.original_anim_rate = _f32(18.0)
        update_anim_speed(spawned_imp)
        event = "imp_thrown"

    if state.reanim_loop_count > 0:
        state.phase = ZombiePhase.NORMAL
        start_walk_anim(state, rng)
        event = "throw_done" if event is None else "imp_thrown_and_done"

    return event, spawned_imp


def step_thrown_imp(state: VbeZombieState, rng: RngSource) -> Optional[str]:
    """[VERIFIED] Zombie::UpdateZombieImp() (Zombie.cpp:2293-2319)."""
    if state.zombie_type != VbeZombieType.IMP:
        return None
    if state.phase == ZombiePhase.IMP_GETTING_THROWN:
        state.vel_z = _f32(state.vel_z - THROWN_ZOMBIE_GRAVITY)
        state.altitude = _f32(state.altitude + state.vel_z)
        state.pos_x = _f32(state.pos_x - state.vel_x)
        if state.altitude <= 0.0:
            state.altitude = _f32(0.0)
            state.phase = ZombiePhase.IMP_LANDING
            state.original_anim_rate = IMP_LAND_ANIM_RATE
            state.reanim_time = 0.0
            state.reanim_last_time = 0.0
            state.reanim_loop_count = 0
            update_anim_speed(state)
            return "imp_touchdown"
    elif state.phase == ZombiePhase.IMP_LANDING:
        fc = state.timing_config.imp_land_frame_count
        if fc is None:
            raise ValueError(
                "imp_land_frame_count is None ([UNVERIFIED_ASSET_DEPENDENCY]: requires main.pak .reanim)"
            )
        _advance_reanim_loop(state, fc, loop=False)
        if state.reanim_loop_count > 0:
            state.phase = ZombiePhase.NORMAL
            start_walk_anim(state, rng)
            return "imp_landed"
    return None


@dataclass(frozen=True)
class TickResult:
    """Structured summary of a single 10ms (`SECONDS_PER_UPDATE`) zombie tick."""
    walk_delta_x: float
    eat_damage: int
    special_event: Optional[str] = None
    spawned_imp: Optional[VbeZombieState] = None


def step_tick(
    state: VbeZombieState,
    rng: RngSource,
    *,
    has_plant_target: bool = False,
    has_scary_pot_target: bool = False,
    use_ground_cycle_average: bool = True,
    imp_timing_config: Optional[ReanimTimingConfig] = None,
) -> TickResult:
    """[VERIFIED] Advance one 10ms tick matching Zombie::Update() / UpdatePlaying().

    Source anchor: src/Lawn/Zombie.cpp:4320-4368, 4583-4660.
    Order preserved:
    1. `mZombieAge++`
    2. `if (mPhaseCounter > 0 && !IsImmobilizied()) mPhaseCounter--`
    3. Decrement `mIceTrapCounter`, `mChilledCounter`, `mButteredCounter`
       (calling `UpdateAnimSpeed()` when any expires).
    4. If `!IsImmobilizied()`:
       a. Type-specific action (`JackInTheBox` / `Gargantuar` / `Imp`)
       b. `UpdateZombieWalking()`
       c. `CheckIfPreyCaught()` eating cadence (`TICKS_BETWEEN_EATS`, `StopEating` re-roll)
    """
    if state.dead:
        return TickResult(walk_delta_x=0.0, eat_damage=0)

    state.zombie_age += 1

    if state.phase_counter > 0 and not is_immobilized(state):
        state.phase_counter -= 1

    if state.ice_trap_counter > 0:
        state.ice_trap_counter -= 1
        if state.ice_trap_counter == 0:
            update_anim_speed(state)

    if state.chilled_counter > 0:
        state.chilled_counter -= 1
        if state.chilled_counter == 0:
            update_anim_speed(state)

    if state.buttered_counter > 0:
        state.buttered_counter -= 1
        if state.buttered_counter == 0:
            update_anim_speed(state)

    if is_immobilized(state):
        return TickResult(walk_delta_x=0.0, eat_damage=0)

    special_event: Optional[str] = None
    spawned_imp: Optional[VbeZombieState] = None

    # 4a. UpdateActions()
    if state.zombie_type == VbeZombieType.JACK_IN_THE_BOX:
        special_event = step_jack_in_the_box(state)
    elif state.zombie_type == VbeZombieType.GARGANTUAR:
        if state.phase == ZombiePhase.GARGANTUAR_SMASHING:
            special_event = step_gargantuar_smash(state, rng)
        elif state.phase == ZombiePhase.GARGANTUAR_THROWING:
            special_event, spawned_imp = step_gargantuar_throw(
                state, rng, imp_timing_config=imp_timing_config
            )
        elif can_gargantuar_throw_imp(state):
            start_gargantuar_throw(state)
            special_event = "throw_start"
        elif has_plant_target or has_scary_pot_target:
            start_gargantuar_smash(state)
            special_event = "smash_start"
    elif state.zombie_type == VbeZombieType.IMP:
        special_event = step_thrown_imp(state, rng)

    if state.dead:
        return TickResult(
            walk_delta_x=0.0,
            eat_damage=0,
            special_event=special_event,
            spawned_imp=spawned_imp,
        )

    # 4b. UpdateZombiePosition() -> UpdateZombieWalking()
    walk_dx = step_walking_displacement(
        state, use_ground_cycle_average=use_ground_cycle_average
    )

    # 4c. CheckIfPreyCaught()
    eat_dmg = 0
    if should_chew_this_tick(state):
        if has_plant_target:
            start_eating(state)
            eat_dmg = compute_eat_damage_this_tick(state)
        elif state.is_eating:
            stop_eating(state, rng)

    return TickResult(
        walk_delta_x=walk_dx,
        eat_damage=eat_dmg,
        special_event=special_event,
        spawned_imp=spawned_imp,
    )
