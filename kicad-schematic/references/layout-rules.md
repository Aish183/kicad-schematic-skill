# Layout rules that survived review

The IR example is the reference. Copy its geometry and adjust the pitch; do
not invent a new style per channel.

## Grid and page

- Connection grid: **1.27 mm** (all pins, wires, labels, junctions).
- Default sheet: **A4 landscape**, title text at 12.7 mm from the top edge.
- Usable width 297 mm; leave 10 mm margins. Two 104 mm channels fit side by
  side with a 66 mm gutter.
- Channel rows: first at y=30.48, second at y=81.28. Frame height 33 mm.
- Title block is bottom-right; keep J1/power area above y=175.

## Common symbol pins (schematic coordinates, y grows down)

| Symbol | Angle | Pin 1 | Pin 2 | Pin 3 |
|---|---|---|---|---|
| `Device:R` | 0 | `(x, y-3.81)` | `(x, y+3.81)` | — |
| `Device:R` | 90 | `(x-3.81, y)` left | `(x+3.81, y)` right | — |
| `Device:LED` | 0 | `(x-3.81, y)` K left | `(x+3.81, y)` A right | — |
| `Device:LED` | 180 | `(x+3.81, y)` K right | `(x-3.81, y)` A left | — |
| `Device:C` | 0 | `(x, y-3.81)` top | `(x, y+3.81)` bottom | — |
| `Q_NPN_BCE` | 0 | B `(x-5.08, y)` | C `(x+2.54, y-5.08)` | E `(x+2.54, y+5.08)` |
| `Conn_01x12` | 0 | pin n: `(x-5.08, y-12.7+(n-1)*2.54)` | | |
| power / PWR_FLAG | 0 | `(x, y)` | — | — |

`SchematicBuilder.add_symbol` returns these coordinates; use the dict rather
than recomputing.

## Property text placement

| Symbol / angle | Reference | Value | Justify |
|---|---|---|---|
| R, C at 0 (vertical) | `(x-2.79, y-2.54)` | `(x-2.79, y+2.54)` | right |
| R at 90 (horizontal) | `(x, y-2.79)` | `(x, y+2.79)` | center |
| Q_NPN, connector | `(x+3.81, y-2.54)` | `(x+3.81, y+2.54)` | left |
| LED at 0/180 | `(x, y-2.79)` | `(x, y+2.79)` | center |

For a 90-degree symbol, set both property angles to 90; otherwise the text is
vertical (see `format-gotchas.md` #5).

## Channel recipe (4-channel IR, 104 mm wide)

Relative to channel origin `(bx, y)`:

| Part | Position | Notes |
|---|---|---|
| Title | `(bx, y-8.89)` | size 1.8, left |
| Frame | `(bx-2.54, y-6.35)` to `(bx+104.14, y+26.67)` | 0.1 mm stroke |
| R39 39Ω | `(bx+12.7, y)` angle 90 | +5V at pin 1 |
| D LED | `(bx+27.94, y)` angle 180 | A left, K right |
| Q 2N3904 | `(bx+43.18, y+7.62)` | C to LED K, E to GND |
| R330 | `(bx+20.32, y+7.62)` angle 90 | pin 2 to Q.B |
| Base junction | `(bx+29.21, y+7.62)` | 3 wires + pin 2 of 10k |
| R10k | `(bx+29.21, y+16.51)` | top to junction, bottom GND |
| R1.8k | `(bx+60.96, y+3.81)` | +3V3 at top |
| Q phototransistor | `(bx+60.96, y+12.7)` | B no-connect, C to 100R |
| R100 | `(bx+74.93, y+7.62)` angle 90 | pin 1 to collector |
| C100n | `(bx+78.74, y+16.51)` | top to ADC node, bottom GND |

Signal labels:

- TX at R330 pin 1, `extend="left"`.
- ADC at R100 pin 2, `extend="right"`.

The emitter current path is horizontal at `y`; the base row at `y+7.62`; keep
them visually distinct. Do not stack labels on the base row.

## Connector fan-out

A 1×12 header at `(266.7, 140.97)` has pins at `x-5.08`, 2.54 mm apart. Labels
placed directly on pins collide with the body and with each other.

Recipe:

1. For each pin, draw a 10.16 mm wire to `(px-10.16, py)`.
2. Put the label at the wire end, `extend="left"`.
3. Hide pin names and numbers on the connector symbol.

This turns a wall of text into a ribbon cable and makes pin order obvious.

## Power and flags

- Put `+5V`, `+3V3`, `GND` symbols at the consumer pin, not in a corner.
- One `PWR_FLAG` per rail somewhere free (e.g. beside the bulk capacitor).
- A bulk 100 µF on +5V is shared by all channels; each receiver has its own
  100 nF at the ADC node.
- Hide `#PWR`/`#FLG` references; keep the power value visible (`+5V`, `GND`).
- Do **not** place a `PWR_FLAG` at the same coordinate as the power symbol: the
  diamond overlaps the arrow. Offset it 5.08 mm with a short wire.
- For a horizontal capacitor (angle 90), put reference/value at `y ± 5.08`,
  not `±2.79`; the plates are taller than a resistor body.

## Visual QA (ERC cannot do this)

1. Export PDF and rasterize at 300+ DPI (`qlmanage -t -s 2600` works on macOS).
2. Inspect each channel at ~2× page width.
3. Check:
   - every global label is entirely outside component bodies;
   - references/values do not touch pins or wires;
   - no `#PWR`/`#FLG` and no `Pin_1` text;
   - text is not clipped by the sheet border or title block;
   - pin numbers 1/2/3 of transistors do not collide with values.
4. Only then export SVG/PDF as deliverables.

## Anti-patterns

- One label per pin with no wires: electrically fine, visually unreadable.
- Global labels centered on pins (the default without `justify`).
- Stacking `+5V`, `+3V3`, `GND` power symbols vertically at 2.54 mm pitch;
  their graphics overlap. Give each 12.7 mm or fan them out.
- Rotating a symbol but leaving property positions "above/below" in symbol
  space; positions are absolute, so update them explicitly.
- Putting the title text at y=12.7 with size 2.0 and the first channel title at
  y=16.51; they touch. Use y=13.97 and rows at 30.48/81.28.
