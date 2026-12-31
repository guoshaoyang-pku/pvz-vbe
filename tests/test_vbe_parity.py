#!/usr/bin/env python3
"""Parity and sanity unit tests matching PvZ-Portable ScaryPotterPopulate()."""

from __future__ import annotations

import sys
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from vbe import PLANTERN_COST, VBEGame, VaseContentType, generate_vbe_board


class TestVBEParity(unittest.TestCase):
    def test_plantern_cost_matches_native(self) -> None:
        self.assertEqual(PLANTERN_COST, 25)

    def test_pot_counts_and_garg_scaling(self) -> None:
        for stage, expected_garg in [(0, 1), (9, 1), (10, 2), (50, 6), (80, 9), (120, 9)]:
            vases = generate_vbe_board(stage=stage, seed=42)
            self.assertEqual(len(vases), 35)
            # Columns 0 and 1 excluded
            self.assertTrue(all(2 <= v.col <= 8 for v in vases))
            self.assertTrue(all(0 <= v.row <= 4 for v in vases))
            # Exactly 2 leaf vases, both plants
            leaves = [v for v in vases if v.is_leaf]
            self.assertEqual(len(leaves), 2)
            self.assertTrue(all(v.content_type == VaseContentType.SEED for v in leaves))
            # Sun drop count in [1, 3]
            suns = [v for v in vases if v.content_type == VaseContentType.SUN]
            self.assertEqual(len(suns), 1)
            self.assertIn(suns[0].sun_count, (1, 2, 3))
            # Zombies total = 15 with exact Garg scaling
            zcounts = Counter(v.zombie_type for v in vases if v.content_type == VaseContentType.ZOMBIE)
            self.assertEqual(zcounts["GARGANTUAR"], expected_garg)
            self.assertEqual(zcounts["NORMAL"], 9 - expected_garg)
            self.assertEqual(zcounts["PAIL"], 5)
            self.assertEqual(zcounts["JACK_IN_THE_BOX"], 1)
            self.assertEqual(sum(zcounts.values()), 15)

    def test_determinism(self) -> None:
        a = [(v.row, v.col, v.content_type, v.seed_type, v.zombie_type, v.sun_count, v.is_leaf) for v in generate_vbe_board(15, 777)]
        b = [(v.row, v.col, v.content_type, v.seed_type, v.zombie_type, v.sun_count, v.is_leaf) for v in generate_vbe_board(15, 777)]
        self.assertEqual(a, b)

    def test_blind_obs_does_not_leak_hidden_contents(self) -> None:
        game = VBEGame(stage=0, seed=42)
        obs = game.get_blind_obs()
        for v in obs["vases"]:
            if not v["revealed"] and not v["broken"]:
                self.assertNotIn("content_type", v)
                self.assertNotIn("zombie_type", v)
                self.assertNotIn("seed_type", v)


if __name__ == "__main__":
    unittest.main()
