#!/usr/bin/env python3
"""Minimal two-page hierarchy: one project, two sheets, shared nets N1/N2.

Used by selftest.sh to prove that a root sheet with hierarchical sheet symbols
loads in KiCad, ERC walks both pages, and global labels connect across pages.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from kicad_sch import SchematicBuilder  # noqa: E402


def build(out: Path) -> dict[str, Path]:
    out = Path(out)
    root = SchematicBuilder(project="HierarchyDemo", title="Hierarchy demo",
                            paper="A3")
    s1 = root.add_sheet("Sheet-A", "A.kicad_sch", 50.8, 50.8, 80.0, 40.0, "2")
    s2 = root.add_sheet("Sheet-B", "B.kicad_sch", 160.0, 50.8, 80.0, 40.0, "3")

    def child(name: str, filename: str, ref: str, uid: str):
        b = SchematicBuilder(project="HierarchyDemo", title=name, paper="A3",
                             instance_path=f"/{root.sch.uuid}/{uid}", root=False)
        _, pins = b.add_symbol("Device", "R", 101.6, 101.6, ref, "10k", "")
        b.label("N1", *pins["1"], extend="right")
        b.label("N2", *pins["2"], extend="right")
        return b

    a_builder = child("Sheet A", "A.kicad_sch", "R1", s1)
    b_builder = child("Sheet B", "B.kicad_sch", "R2", s2)
    a = a_builder.write(out / "A.kicad_sch")
    b = b_builder.write(out / "B.kicad_sch")
    root_path = root.write(out / "HierarchyDemo.kicad_sch")
    project = root.write_project(out / "HierarchyDemo.kicad_pro", sheets=[
        [root.sch.uuid, "Root"], [s1, "Sheet-A"], [s2, "Sheet-B"],
    ])
    # One child writes the shared Device lib table.
    a_builder.write_lib_tables(out)
    return {"root": root_path, "a": a, "b": b, "project": project}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=Path.cwd() / "hierarchy-out")
    args = parser.parse_args()
    for kind, path in build(args.out).items():
        print(f"{kind:8s} {path}")


if __name__ == "__main__":
    main()
