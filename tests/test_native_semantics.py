"""Source-level semantic checks for the native-source-aligned VBE engine.

These tests are NOT runtime golden-trace parity; they lock in the known
original semantics that the previous toy model violated.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from vbe import VBEGame
from vbe import native_layout as nl


class TestNativeSemantics(unittest.TestCase):
    def test_initial_sun_is_zero(self) -> None:
        game = VBEGame(stage=0, seed=42)
        self.assertEqual(game.sun, 0)

    def test_cannot_buy_plantern_without_dropped_packet(self) -> None:
        game = VBEGame(stage=0, seed=42)
        game.res.add_sun_money(1000)
        self.assertEqual(game.reveal_plantern(0, 0), 0)
        self.assertEqual(game.sun, 1000)
        self.assertFalse(game.plants)

    def test_sun_pot_spawns_clickable_coins_not_instant_sun(self) -> None:
        game = VBEGame(stage=0, seed=42)
        pot = next(v for v in game.vases if v.content_type.value == "SUN")
        game.break_vase(pot.row, pot.col)
        self.assertEqual(game.sun, 0)
        self.assertEqual(len([c for c in game.res.coins.values() if c.is_sun()]), pot.sun_count)
        game.collect_all_sun()
        for _ in range(200):
            game.tick(1)
            if not any(not c.dead and c.is_sun() for c in game.res.coins.values()):
                break
        self.assertEqual(game.sun, pot.sun_count * 25)

    def test_seed_pot_spawns_packet_not_auto_plant(self) -> None:
        game = VBEGame(stage=0, seed=42)
        pot = next(v for v in game.vases if v.content_type.value == "SEED")
        game.break_vase(pot.row, pot.col)
        self.assertFalse(game.plants)
        self.assertEqual(len(game._usable_seed_coins()), 1)

    def test_seed_packet_expires_on_lawn(self) -> None:
        game = VBEGame(stage=0, seed=42)
        pot = next(v for v in game.vases if v.content_type.value == "SEED")
        game.break_vase(pot.row, pot.col)
        for _ in range(1700):
            game.tick(1)
        self.assertFalse(game._usable_seed_coins())

    def test_cherry_has_recharge_and_cannot_be_used_twice(self) -> None:
        game = VBEGame(stage=0, seed=42)
        game.res.add_sun_money(300)
        self.assertTrue(game.plant_cherry(0, 0))
        self.assertFalse(game.res.cherry_bomb_packet.active)
        self.assertFalse(game.plant_cherry(0, 1))

    def test_jack_pops_then_explodes_after_countdown(self) -> None:
        game = VBEGame(stage=0, seed=42)
        pot = next(v for v in game.vases if v.zombie_type == "JACK_IN_THE_BOX")
        game.break_vase(pot.row, pot.col)
        z = game.zombies[0]
        self.assertEqual(z.phase_counter, 10)
        game.tick(11)
        self.assertEqual(z.phase.name, "JACK_IN_THE_BOX_POPPING")
        self.assertEqual(z.phase_counter, 109)
        game.tick(120)
        self.assertGreaterEqual(game.jack_explosions, 1)

    def test_gargantuar_can_throw_imp(self) -> None:
        game = VBEGame(stage=0, seed=42)
        pot = next(v for v in game.vases if v.zombie_type == "GARGANTUAR")
        game.break_vase(pot.row, pot.col)
        z = game.zombies[0]
        game._damage_zombie(z, 1600)
        self.assertLess(z.body_health, z.body_max_health // 2)
        for _ in range(200):
            game.tick(1)
            if any(zz.zombie_type.name == "IMP" for zz in game.zombies):
                break
        self.assertTrue(any(zz.zombie_type.name == "IMP" for zz in game.zombies))

    def test_layout_uses_native_weighted_grid(self) -> None:
        game = VBEGame(stage=0, seed=42)
        self.assertEqual(len(game.vases), 35)
        self.assertTrue(all(2 <= v.col <= 8 for v in game.vases))
        self.assertEqual(sum(1 for v in game.vases if v.is_leaf), 2)


if __name__ == "__main__":
    unittest.main()
