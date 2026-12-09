---
name: KiCad Schematic
description: Generate and verify production-ready KiCad 10 schematics with kiutils - symbols, footprints, net labels, ERC 0/0, netlist assertions, PDF/SVG export. Use for new boards, multi-channel analog front ends, or repairing schematics that fail to load or have overlapping labels.
---

# KiCad Schematic

Build a real `.kicad_sch` that opens in KiCad 10, passes ERC with **0 errors /
0 warnings**, and has net labels that do not sit on top of components.

This skill exists because `kiutils` serializes almost everything, but a handful
of KiCad-10 rules are not enforced by it. Violating them gives either
"加载原理图失败" (load failed) or a technically-valid but unreadable drawing.
Read `references/format-gotchas.md` before hand-editing any `.kicad_sch`.

## When to use

- A new schematic or a new sheet in an existing KiCad project.
- Multi-channel analog front ends (IR, encoders, sensors) where layout repeats.
- A schematic that KiCad refuses to load, or ERC floods with lib/footprint
  warnings.
- A drawing where global labels overlap resistors/transistors.

## Non-negotiable rules

1. **Wires have exactly two points.** A three-point `(wire (pts ...))` makes
   KiCad reject the whole file. `SchematicBuilder.wire()` splits polylines.
2. **Every `(at x y)` needs an angle**: properties and labels are
   `(at x y 0)`. `no_connect` and `junction` are the exception: `(at x y)`
   with no angle.
3. **A global label's side is controlled by `justify`, not `angle`.**
   `justify right` grows the body to the left of the anchor; `justify left`
   grows it to the right. Use `label(..., extend="left"|"right")`.
4. **Property text rotates with its symbol.** For a 90-degree symbol set the
   property angle to 90 to keep the text horizontal. KiCad normalizes 180.
5. **Hide power references explicitly.** kiutils loses the library's
   `(hide yes)`; otherwise `#PWR01` is printed on the sheet.
6. **Recover pin name/number hide flags from the raw library.** Otherwise
   `Q_NPN_BCE` prints B/C/E and power symbols print a stray "1".
7. **Keep connection points on the 1.27 mm grid.** Off-grid pins produce
   `endpoint_off_grid` warnings.
8. **No CJK inside the schematic.** KiCad's stroke font cannot render it;
   Chinese belongs in Markdown/HTML docs next to the project.
9. **References must end in digits** (`R1`, `C2`, `Q3`). `QLFP` or `C5V`
   triggers annotation errors and an empty netlist.
10. **Generate, never hand-edit.** Iterate the Python builder; rerunning it
    overwrites GUI edits.
11. **Hierarchical sheets use `(at x y)`, no angle**, and every child symbol
    must use the path `/<root-uuid>/<sheet-uuid>`. Power symbol refs must be
    unique across sheets too. See "Multi-page hierarchy" below.

## Prerequisites

```bash
python3 -m pip install --user kiutils
# KiCad 10 installed; the builder auto-detects the app bundle or /usr/share/kicad
# Override with: export KICAD_SYMBOL_DIR=/path/to/symbols
```

`kicad-cli` is used for ERC/export. It is auto-detected from
`~/Applications/KiCad.app`, `/Applications/KiCad.app`, `PATH`, or `KICAD_CLI`.

## Quick start

```bash
python3 examples/ir_sensor_4ch.py --out /tmp/ir-demo
python3 scripts/verify.py /tmp/ir-demo/IR-Sensor.kicad_sch \
    --expect examples/ir_sensor_4ch.nets.json
```

Expected:

```text
ERC: 0 errors, 0 warnings
OK      LF_TX        J1.1 R2.1
...
OK: 11 nets match
```

Open `/tmp/ir-demo/IR-Sensor.kicad_pro` in KiCad to inspect the result.

## API

```python
from kicad_sch import SchematicBuilder

b = SchematicBuilder(project="MyBoard", title="My Board", company="...")
sym, pins = b.add_symbol("Device", "R", 25.4, 25.4, b.ref("R"), "10k",
                         "Resistor_THT:R_Axial_...", angle=90)

b.wire([pins["2"], led["2"]])          # polyline -> 2-point wires
b.label("LF_TX", x, y, extend="left")  # body grows left of anchor
b.power("+5V", x, y)                   # power symbol, hidden ref
b.pwr_flag(x, y)                       # PWR_FLAG at the same node
b.no_connect(x, y)
b.junction(x, y)
b.text("note", 12.7, 180.0, size=1.27) # left-justified
b.frame(x0, y0, x1, y1)                # per-channel box

# Optional horizontal flip (pins exit right, pin 1 stays at the top):
sym, pins = b.add_symbol(..., mirror="y")

b.write_bundle("/tmp/out")             # .kicad_sch + .kicad_pro + lib tables
```

`add_symbol` returns absolute pin coordinates, computed with the same rotation
as KiCad, so `b.wire([pins["1"], other])` is always correct.

### Label direction

| Want the body on | Call | Internal |
|---|---|---|
| left of anchor | `extend="left"` | `justify right`, angle 0 |
| right of anchor | `extend="right"` | `justify left`, angle 180 |

Never set `angle` to flip a label; it only changes the arrow.

## Multi-page hierarchy

One project can have a root page plus child pages. Cross-page nets can use
global labels (no root pins needed):

```python
root = SchematicBuilder(project="Board", title="Board", paper="A3")
s1 = root.add_sheet("Power-MCU", "Power-MCU.kicad_sch",
                    30, 55, 160, 100, page="2")
child = SchematicBuilder(project="Board", title="Power",
                         instance_path=f"/{root.sch.uuid}/{s1}",
                         root=False)
# ... build child ...
child.write(out / "Power-MCU.kicad_sch")
root.write_project(out / "Board.kicad_pro", sheets=[
    [root.sch.uuid, "Root"], [s1, "Power-MCU"],
])
```

- Root `add_sheet` writes the sheet symbol and its page number.
- Child builders pass `root=False` (no `sheet_instances`) and the full
  `instance_path`.
- Child symbols' references must be unique across the whole project; power
  symbols (`#PWR01` …) start at 1 in each builder, so offset one child
  (`b._pwr = 100; b._flg = 100`) to avoid the annotator warning.
- ERC on the root recurses into all pages; export one netlist from the root.

## Workflow

1. **Sketch the channel geometry** from `references/layout-rules.md`.
   Keep every pin/wire/label on 1.27 mm.
2. **Place symbols** with `add_symbol`; use the returned pin dict for wiring.
3. **Wire** with `wire([...])`; add a `junction` wherever three or more
   wire ends/pins meet.
4. **Label** with `extend`; fan out connector labels by 10.16 mm so they clear
   the header body.
5. **Power**: add `power(net, x, y)` at the consumer pin. Add one
   `pwr_flag` + `power` pair per rail somewhere free; otherwise ERC reports
   `power_pin_not_driven`.
6. **Write** with `write_bundle`.
7. **Verify** with `scripts/verify.py` and an expectations JSON.
8. **Export** for review:
   ```bash
   kicad-cli sch export pdf -o out/Board.pdf out/Board.kicad_sch
   kicad-cli sch export svg -o out/svg out/Board.kicad_sch
   ```
   SVG output is a directory, not a file.
9. **Visually inspect the PDF at high zoom.** ERC cannot see overlapping text.
   Check: labels clear of bodies, ref/value clear of pins, no clipped text.

## Deliverables checklist

- [ ] `.kicad_sch` loads in `kicad-cli` and KiCad GUI.
- [ ] ERC 0 errors / 0 warnings.
- [ ] Netlist assertions pass for every named net.
- [ ] Every footprint link resolves (no `footprint_link_issues`).
- [ ] No `#PWR`/`#FLG` text or pin numbers on the sheet.
- [ ] No label sits on a component body; connector labels fan out.
- [ ] PDF and SVG exported; page size and title block correct.
- [ ] `README.md` documents the net/pin table.

## Extending the skill

When you hit a new KiCad quirk:

1. Add it to `references/format-gotchas.md` with symptom → cause → fix.
2. Add a regression check to `examples/` or `scripts/verify.py` if possible.
3. Keep the public API small; put project-specific geometry in examples.
4. Run `scripts/selftest.sh` before committing.

## Limitations

- Hierarchical sheets are supported at one level (root + children); deeper
  nesting is untested.
- THT footprints in the example; swap footprint strings for SMD.
- KiCad 10 file syntax. KiCad 9 may load it but `(hide yes)`/`(pin_numbers ...)`
  details can differ.
- No PCB layout; use `kicad-cli pcb drc` after routing.
