#!/usr/bin/env python3
"""Run ERC and assert netlist connectivity for a KiCad schematic.

The point is not just "ERC passes": a schematic can pass ERC with a label on
the wrong side of a resistor (it is electrically fine but unreadable), or with
the wrong pin in a net. This script checks both the report and the netlist.

Example:
    python3 scripts/verify.py out/IR-Sensor.kicad_sch \
        --expect examples/ir_sensor_4ch.nets.json
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

NET_RE = re.compile(
    r'\(net\s*\(code\s*"?\d+"?\)\s*\(name\s*"([^"]+)"\)(.*?)(?=\(net\s*\(code|\Z)',
    re.S,
)
NODE_RE = re.compile(r'\(node\s*\(ref\s*"([^"]+)"\)\s*\(pin\s*"([^"]+)"\)')


def find_kicad_cli() -> str:
    env = os.environ.get("KICAD_CLI")
    candidates = []
    if env:
        candidates.append(Path(env).expanduser())
    candidates += [
        Path.home() / "Applications/KiCad.app/Contents/MacOS/kicad-cli",
        Path("/Applications/KiCad.app/Contents/MacOS/kicad-cli"),
        Path("/usr/bin/kicad-cli"),
        Path("/usr/local/bin/kicad-cli"),
        Path("C:/Program Files/KiCad/10.0/bin/kicad-cli.exe"),
    ]
    for path in candidates:
        if path.exists():
            return str(path)
    found = shutil.which("kicad-cli")
    if found:
        return found
    raise SystemExit("kicad-cli not found; set KICAD_CLI to its path")


def run(cmd: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, text=True, capture_output=True)


def parse_erc(report: Path) -> tuple[int, int]:
    text = report.read_text(errors="replace")
    match = re.search(r"Errors\s+(\d+)\s+Warnings\s+(\d+)", text)
    if match:
        return int(match.group(1)), int(match.group(2))
    return text.count("; error"), text.count("; warning")


def parse_nets(netlist: Path) -> dict[str, set[str]]:
    text = netlist.read_text(errors="replace")
    nets: dict[str, set[str]] = {}
    for match in NET_RE.finditer(text):
        name = match.group(1)
        nodes = {f"{ref}.{pin}" for ref, pin in NODE_RE.findall(match.group(2))}
        if nodes:
            nets[name] = nodes
    return nets


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("schematic", type=Path)
    parser.add_argument("--expect", type=Path,
                        help="JSON: {\"NET\": [\"R1.1\", ...]}")
    parser.add_argument("--subset", action="store_true",
                        help="allow extra nodes on expected nets")
    args = parser.parse_args()

    schematic = args.schematic.resolve()
    if not schematic.exists():
        print(f"FAIL: schematic not found: {schematic}", file=sys.stderr)
        return 2
    cli = find_kicad_cli()

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        erc = tmp_dir / "erc.rpt"
        result = run([cli, "sch", "erc", "-o", str(erc), str(schematic)])
        if result.returncode != 0 or not erc.exists():
            print("FAIL: ERC did not run", file=sys.stderr)
            print(result.stderr[-2000:], file=sys.stderr)
            return 2
        errors, warnings = parse_erc(erc)
        print(f"ERC: {errors} errors, {warnings} warnings")
        if errors or warnings:
            print(erc.read_text(errors="replace")[:4000])
            return 1

        if not args.expect:
            print("OK (ERC only; pass --expect to check nets)")
            return 0

        netlist = tmp_dir / "board.net"
        result = run([cli, "sch", "export", "netlist", "-o", str(netlist),
                      str(schematic)])
        if result.returncode != 0 or not netlist.exists():
            print("FAIL: netlist export did not run", file=sys.stderr)
            print(result.stderr[-2000:], file=sys.stderr)
            return 2
        actual = parse_nets(netlist)

    expected = json.loads(args.expect.read_text())
    failed = False
    for net, nodes in expected.items():
        want = set(nodes)
        got = actual.get(net)
        if got is None:
            print(f"MISSING {net:12s} expected {' '.join(sorted(want))}")
            failed = True
            continue
        missing = want - got
        extra = got - want
        if missing or (extra and not args.subset):
            print(f"BAD     {net:12s} missing={sorted(missing)} extra={sorted(extra)}")
            failed = True
        else:
            suffix = f" (+{len(extra)} extra)" if extra else ""
            print(f"OK      {net:12s} {' '.join(sorted(got))}{suffix}")

    if failed:
        return 1
    print(f"OK: {len(expected)} nets match")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
