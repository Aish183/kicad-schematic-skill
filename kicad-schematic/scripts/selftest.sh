#!/usr/bin/env bash
# Regression test: build the reference design, run ERC, assert the netlist.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT="$(mktemp -d)"
trap 'rm -rf "$OUT"' EXIT

echo "== build =="
python3 "$ROOT/examples/ir_sensor_4ch.py" --out "$OUT"

echo "== verify (ERC + netlist) =="
python3 "$ROOT/scripts/verify.py" \
  "$OUT/IR-Sensor.kicad_sch" \
  --expect "$ROOT/examples/ir_sensor_4ch.nets.json"

echo "== hierarchy =="
HOUT="$OUT/hierarchy"
python3 "$ROOT/examples/hierarchy_demo.py" --out "$HOUT"
python3 "$ROOT/scripts/verify.py" \
  "$HOUT/HierarchyDemo.kicad_sch" \
  --expect "$ROOT/examples/hierarchy_demo.nets.json"

echo "== pass =="
