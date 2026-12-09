# KiCad 10 format gotchas (learned the hard way)

Every item below was hit while building the 4-channel IR schematic. Symptoms
are copied from KiCad 10.0.8 / kiutils 0.6.x on macOS. The builder in
`scripts/kicad_sch.py` applies all the fixes; this file explains why.

---

## 1. A wire may have exactly two points

**Symptom:** `kicad-cli sch export svg` prints `加载原理图失败` ("failed to load
schematic") with no line number. The file is valid s-expression and parses in
Python.

**Cause:** `(wire (pts (xy a b) (xy c d) (xy e f)) (stroke ...))` — a wire is a
single segment in `.kicad_sch`, not a polyline. KiCad's parser rejects 3+
points.

**Fix:** Split every polyline into adjacent pairs:

```python
for (x1, y1), (x2, y2) in zip(points, points[1:]):
    emit_wire((x1, y1), (x2, y2))
```

Freeform graphics use `(polyline ...)`, but connectivity needs `wire`.

---

## 2. Properties and labels need `(at x y angle)`

**Symptom:** load failed, same generic message.

**Cause:** kiutils writes two-value `(at 25.4 22.61)` for properties and
labels; KiCad 10 requires the third angle token.

**Fix:** Post-process:

```python
text = re.sub(r"\(at (-?\d+(?:\.\d+)?) (-?\d+(?:\.\d+)?)\)",
              r"(at \1 \2 0)", text)
```

---

## 3. `no_connect` and `junction` must NOT have an angle

**Symptom:** load failed.

**Cause:** after fix #2, `(no_connect (at 94.92 100 0))` and
`(junction (at 100 100 0))` gain an angle they must not have. KiCad writes
`(no_connect (at x y) (uuid ...))`.

**Fix:** Undo the angle for just these two items:

```python
text = re.sub(r"\(no_connect \(at ([^)]+?) 0\)", r"(no_connect (at \1)", text)
text = re.sub(r"\(junction \(at ([^)]+?) 0\)", r"(junction (at \1)", text)
```

`no_connect` also needs a uuid; kiutils omits it unless set.

---

## 4. Global label side = `justify`, not `angle`

**Symptom:** the label text sits on top of the resistor/transistor, whichever
`angle` you pick.

**Cause:** KiCad places the label body relative to the anchor using the text
justification. With no `justify`, it centers the body on the anchor, so half
the label covers the component. `angle` only rotates the arrow/tip.

**Proof:** a label at `(80, 60)` with `justify left` renders entirely to the
right; the same label with `justify right` renders entirely to the left.

**Fix:**

```python
GlobalLabel(text=..., position=Position(x, y, 0),
            effects=Effects(font=..., justify=Justify(horizontally="right")))
```

Builder mapping:

| Want body | justify | angle |
|---|---|---|
| left of anchor | `right` | 0 |
| right of anchor | `left` | 180 |

Give labels their own 10.16 mm fan-out wire at connectors; even a correctly
justified label is hard to read when it touches a 2.54 mm pin.

---

## 5. Property text rotates with the symbol

**Symptom:** a horizontal resistor (symbol angle 90) shows its value "39Ω"
rotated 90 degrees, often on top of the body.

**Cause:** the rendered text angle is `property angle - symbol angle` (KiCad
normalizes 180 to horizontal). With property angle 0 and symbol angle 90 the
text is vertical.

**Fix:** set the property angle to 90 when the symbol angle is 90. For symbol
angle 180, leave the property at 0.

```python
prop_angle = 90 if symbol_angle == 90 else 0
```

Property positions are absolute sheet coordinates, not symbol-relative. The
rotation only affects the glyphs.

---

## 6. Power symbol references must be hidden explicitly

**Symptom:** `#PWR01`, `#PWR02` … printed all over the sheet.

**Cause:** KiCad 10 libraries store `(hide yes)` as a property-level token;
kiutils 0.6 parses the property but drops the hide flag. The copied library
symbol therefore renders its reference.

**Fix:** after copying a power symbol, force `Reference.effects.hide = True`.
Keep the `Value` visible (that is the `+5V` / `GND` text). Hide the value for
`PWR_FLAG`.

---

## 7. Pin name/number hide flags are lost too

**Symptom:** `Q_NPN_BCE` shows `B C E`; every power symbol shows a tiny `1`;
LEDs show `K A` and `1 2`; a 1×12 header shows `Pin_1 … Pin_12`.

**Cause:** the same dropped `(hide yes)` but on `pin_names` / `pin_numbers` in
the library symbol. kiutils exposes `pinNamesHide` / `hidePinNumbers`, but
does not populate them from KiCad 10 syntax.

**Fix:** inspect the raw library text for the symbol block and set the flags
before serializing:

```python
head = raw[start:raw.find("(property", start)]
if re.search(r"\(pin_names\s*(?:\(offset [^)]*\)\s*)?\(hide yes\)", head):
    symbol.pinNamesHide = True
if re.search(r"\(pin_numbers\s*\(hide yes\)", head):
    symbol.hidePinNumbers = True
```

Then rewrite the legacy output token:

```python
text = text.replace("(pin_numbers hide)", "(pin_numbers (hide yes))")
text = re.sub(r"\(pin_names \(offset ([0-9.]+)\) hide\)",
              r"(pin_names (offset \1) (hide yes))", text)
```

For a labeled header, hide both names and numbers; the net labels carry the
meaning.

---

## 8. No CJK in schematic text

**Symptom:** Chinese characters render as garbage/boxes in PDF/SVG, or the
text is clipped.

**Cause:** KiCad's stroke font has no CJK glyphs.

**Fix:** Keep all schematic text ASCII. `Ω` and `µ` are fine (Latin-1/Greek);
Chinese belongs in the project README/HTML. The builder raises on CJK ranges.

---

## 9. References must be letter(s)+digits

**Symptom:** `kicad-cli sch export netlist` warns
`原理图存在批注错误` ("annotation errors") and may emit no components; ERC can
still say 0/0.

**Cause:** references such as `QLFP`, `C5V`, or `RLF39` do not end in a digit,
so KiCad considers them unannotated.

**Fix:** use normal annotation: R1…R20, C1…C5, D1…D4, Q1…Q8, J1. Put channel
identity in the value or net name, not in the reference.

---

## 10. Library tables are required for ERC warnings to disappear

**Symptom:** ERC reports hundreds of
`lib_symbol_issues: current configuration does not include symbol library
'Device'` and `footprint_link_issues` warnings, even though the schematic
itself is correct.

**Cause:** a project without `sym-lib-table` / `fp-lib-table` cannot resolve
the embedded `lib_id` strings.

**Fix:** write both tables next to the project:

```text
(sym_lib_table
  (version 7)
  (lib (name "Device")(type "KiCad")(uri "${KICAD10_SYMBOL_DIR}/Device.kicad_sym")(options "")(descr ""))
)
```

Use `${KICAD10_FOOTPRINT_DIR}` for footprints. In KiCad 9 the variable is
`${KICAD9_...}`; the builder takes `kicad_major="10"`. An absolute path also
works but is not portable.

---

## 11. PWR_FLAG is needed for power pins

**Symptom:** `power_pin_not_driven` errors on `+5V`, `+3V3`, `GND`.

**Cause:** a power symbol's pin is a power input; something must declare the
net driven.

**Fix:** place a `PWR_FLAG` symbol at the same coordinate as one power symbol
per rail. The flag's pin and the power symbol's pin then share a node. The
flag can sit in free space because power symbols are global nets.

---

## 12. The project root UUID must match the sheet

**Symptom:** KiCad opens the schematic but the project tree is empty, or ERC
behaves as if no project exists.

**Cause:** `IR-Sensor.kicad_pro` contains
`"sheets": [["<root-uuid>", "Root"]]`; the schematic's root uuid is generated
randomly per run.

**Fix:** regenerate the `.kicad_pro` after every schematic generation, using
`builder.sch.uuid`. The builder's `write_project()` does this.

A minimal project JSON works:

```json
{
  "meta": {"filename": "Board.kicad_pro", "version": 3},
  "sheets": [["<root-uuid>", "Root"]],
  "boards": [],
  "libraries": {"pinned_footprint_libs": [], "pinned_symbol_libs": []}
}
```

---

## 13. `PageSettings` uses `portrait`, not `landscape`

**Symptom:** `TypeError: __init__() got an unexpected keyword argument
'landscape'`.

**Fix:** `PageSettings(paperSize="A4", portrait=False)`. A4 landscape is the
default orientation.

---

## 14. SVG export expects a directory

**Symptom:** `kicad-cli sch export svg -o out.svg` creates a directory named
`out.svg` containing `Board.svg`.

**Fix:** pass a directory (`-o out/svg`) or accept the nested file. PDF export
takes a file path.

---

## 15. `(hide yes)` is the KiCad 10 syntax

kiutils still emits `hide` as a bare token for many objects. KiCad 10 accepts
most of it, but for `pin_numbers` / `pin_names` the bare token is ignored. When
in doubt, write `(hide yes)` and re-run ERC/export as a regression test.

---

## 16. Absolute vs relative coordinates

- Symbol property `(at ...)` is **absolute** sheet coordinates.
- The glyph angle still depends on the symbol angle (see #5).
- Wires, labels, junctions, no-connects are absolute.
- The `(symbol (lib_id ...) (at ...))` origin is absolute; pin positions are
  computed by rotating the library pin offsets (y axis flips).

The builder returns pin coordinates from the same math; use them instead of
guessing.

---

## 17. Hierarchical sheets: `(at x y)` and child instance paths

**Symptom:** a root schematic with `(sheet ...)` objects reports
`加载原理图失败` ("failed to load"), even though each child sheet loads alone.

**Cause:** kiutils writes `(sheet (at x y 0) ...)`. Hierarchical sheet symbols
must use `(at x y)` with **no angle**, like `no_connect` / `junction`. Also,
child symbols must use the hierarchy path:

```text
/<root-schematic-uuid>/<sheet-object-uuid>
```

and child files should **not** carry their own `(sheet_instances)` section.

**Fix:**

```python
text = re.sub(r"\(sheet \(at ([^)]+?) 0\)", r"(sheet (at \1)", text)
```

In the builder: `add_sheet(...)`, `instance_path=...`, `root=False`.

**Also:** every child builder starts `#PWR01` / `#FLG01` at 1. In a hierarchy
that gives duplicate power refs across pages; the netlist exporter prints
`原理图存在批注错误` (annotation errors) even though all real components are
unique. Offset the counters in the second child:

```python
b._pwr = 100
b._flg = 100
```

## 18. Use KiCad's current format version

**Symptom:** KiCad opens the file with a yellow banner:
"此文件由较旧版本的 KiCad 创建，保存文件时将转换为新版格式"
("This file was created by an older version of KiCad").

**Cause:** `(version 20231120)` is the KiCad 8 format. KiCad 10.0.8 writes
`(version 20260306)` and `(generator_version "10.0")`.

**Fix:** emit the current version, quoted generator, and generator_version:

```text
(kicad_sch (version 20260306) (generator "eeschema")
  (generator_version "10.0")
```

The builder does this; `tests/test_builder.py::test_header_matches_kicad10`
guards it. If KiCad changes the format again, update the header and the test.

## Regression loop

Any new quirk should come with:

1. a note here (symptom / cause / fix),
2. a minimal reproduction if possible,
3. a line in `examples/` or a check in `scripts/verify.py`,
4. `scripts/selftest.sh` green on a clean machine.
