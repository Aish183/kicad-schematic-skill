"""Unit tests that do not require a KiCad installation."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "kicad-schematic" / "scripts"))

from kiutils.items.common import Position  # noqa: E402

from kicad_sch import GRID, SchematicBuilder, snap  # noqa: E402


class Pin:
    def __init__(self, number, x, y):
        self.number = number
        self.position = Position(x, y)


class Unit:
    def __init__(self, pins):
        self.pins = pins


class FakeLib:
    def __init__(self, pins):
        self.units = [Unit(pins)]


class GeometryTests(unittest.TestCase):
    def test_snap(self):
        self.assertEqual(snap(25.39), 25.4)
        self.assertEqual(snap(25.41), 25.4)
        self.assertEqual(snap(1.9), 1.27)

    def test_refs_increment(self):
        b = SchematicBuilder(project="T")
        self.assertEqual(b.ref("R"), "R1")
        self.assertEqual(b.ref("R"), "R2")
        self.assertEqual(b.ref("C"), "C1")

    def test_bad_reference_rejected(self):
        b = SchematicBuilder(project="T")
        for bad in ("QLFP", "C5V", "R", "1R"):
            with self.assertRaises(ValueError):
                b.add_symbol("Device", "R", 10, 10, bad, "x")

    def test_cjk_rejected(self):
        b = SchematicBuilder(project="T")
        with self.assertRaises(ValueError):
            b.text("前左", 10, 10)
        with self.assertRaises(ValueError):
            b.label("前左", 10, 10)

    def test_pin_rotation_matches_kicad(self):
        # Device:R pin 1 is the top pin at 0 degrees.
        lib = FakeLib([Pin("1", 0, 3.81), Pin("2", 0, -3.81)])
        pins = SchematicBuilder._pin_positions(lib, 100.0, 100.0, 0)
        self.assertEqual(pins["1"], (100.0, 96.19))
        self.assertEqual(pins["2"], (100.0, 103.81))
        # At 90 degrees pin 1 moves to the left.
        pins = SchematicBuilder._pin_positions(lib, 100.0, 100.0, 90)
        self.assertEqual(pins["1"], (96.19, 100.0))
        self.assertEqual(pins["2"], (103.81, 100.0))

    def test_mirror_y_flips_x(self):
        lib = FakeLib([Pin("1", -5.08, 0), Pin("2", -5.08, -2.54)])
        pins = SchematicBuilder._pin_positions(lib, 100.0, 100.0, 0, mirror="y")
        self.assertEqual(pins["1"], (105.08, 100.0))
        self.assertEqual(pins["2"], (105.08, 102.54))

    def test_three_point_wire_splits(self):
        b = SchematicBuilder(project="T")
        b.wire([(0, 0), (10.16, 0), (10.16, 10.16)])
        wires = [i for i in b.sch.graphicalItems if i.type == "wire"]
        self.assertEqual(len(wires), 2)
        self.assertEqual(len(wires[0].points), 2)
        self.assertEqual(len(wires[1].points), 2)

    def test_off_grid_rejected(self):
        b = SchematicBuilder(project="T")
        with self.assertRaises(ValueError):
            b.wire([(0.5, 0), (10.16, 0)])
        with self.assertRaises(ValueError):
            b.junction(0.635, 1.27)

    def test_write_strips_angles_from_no_connect_and_junction(self):
        b = SchematicBuilder(project="T")
        b.junction(1.27, 1.27)
        b.no_connect(2.54, 2.54)
        b.label("N", 3.81, 3.81, extend="left")
        with tempfile.TemporaryDirectory() as tmp:
            path = b.write(Path(tmp) / "T.kicad_sch")
            text = path.read_text()
        self.assertIn("(no_connect (at 2.54 2.54)", text)
        self.assertNotIn("(no_connect (at 2.54 2.54 0)", text)
        self.assertIn("(junction (at 1.27 1.27)", text)
        self.assertNotIn("(junction (at 1.27 1.27 0)", text)

    def test_project_uuid_matches_sheet(self):
        b = SchematicBuilder(project="T")
        with tempfile.TemporaryDirectory() as tmp:
            files = b.write_bundle(tmp)
            self.assertIn(b.sch.uuid, files["project"].read_text())
            self.assertIn(b.sch.uuid, files["schematic"].read_text())


if __name__ == "__main__":
    unittest.main()


class HierarchyTests(unittest.TestCase):
    def test_header_matches_kicad10(self):
        b = SchematicBuilder(project="T")
        with tempfile.TemporaryDirectory() as tmp:
            path = b.write(Path(tmp) / "T.kicad_sch")
            text = path.read_text()
        self.assertIn("(version 20260306)", text)
        self.assertIn('(generator "eeschema")', text)
        self.assertIn('(generator_version "10.0")', text)

    def test_sheet_has_no_angle(self):
        b = SchematicBuilder(project="T")
        b.add_sheet("Power", "Power.kicad_sch", 50, 50, 80, 40, "2")
        with tempfile.TemporaryDirectory() as tmp:
            path = b.write(Path(tmp) / "T.kicad_sch")
            text = path.read_text()
        self.assertIn("(sheet (at 50 50)", text)
        self.assertNotIn("(sheet (at 50 50 0)", text)
        self.assertIn('"Sheetname" "Power"', text)
        self.assertIn('"Sheetfile" "Power.kicad_sch"', text)
        self.assertIn('(page "2")', text)
