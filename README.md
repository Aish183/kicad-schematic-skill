# kicad-schematic-skill

A public [OpenCode](https://opencode.ai) skill for generating **real KiCad 10
schematics** with Python, plus the small `kiutils` builder extracted from a
production board.

It exists because "ERC passes" is not enough: the first version of this
schematic passed every electrical check while every global label sat on top of
a resistor, transistor pin names were printed as `B C E`, and power symbols
sprouted `#PWR01` text. KiCad still opened it; a human could not read it.

The skill captures the format rules and layout recipes that fixed all of that:

- **0 errors / 0 warnings ERC** on the reference design.
- **Netlist assertions**, not just eyeballing: every named net checked against
  an expected pin list.
- **Readable labels**: global label side is controlled by `justify`, not
  `angle` — the #1 cause of "label on top of component".
- **No load failures**: two-point wires, angle fields where KiCad requires
  them, no angle where it forbids them.
- **Clean symbols**: power references and pin names/numbers hidden the way
  KiCad 10 actually stores the flags.
- **Reproducible**: the schematic is code; regenerate instead of hand-editing.
- **One project, multiple pages**: root sheet + child sheets, global-label
  connections, one ERC/netlist from the root.

## Reference design

`examples/ir_sensor_4ch.py` builds a 4-channel IR front end
(SFH4545 emitter + TEFT4300 receiver, 2N3904 driver, 12-pin interface) for a
micromouse. It is the regression test for the skill:

```text
ERC: 0 errors, 0 warnings
OK      LF_TX        J1.1 R2.1
OK      LF_ADC       C1.1 J1.5 R5.2
...
OK: 11 nets match
```

## Install as an OpenCode skill

Clone this repo somewhere stable, then point OpenCode at it:

```jsonc
// ~/.config/opencode/opencode.json
{
  "$schema": "https://opencode.ai/config.json",
  "skills": ["/absolute/path/to/kicad-schematic-skill"]
}
```

The skill ID is `kicad-schematic` (the directory containing `SKILL.md`).
OpenCode discovers it automatically; no restart needed.

Or copy/symlink the inner directory:

```bash
ln -s "$PWD/kicad-schematic" ~/.config/opencode/skills/kicad-schematic
```

## Use as a plain Python library

The builder has no OpenCode dependency:

```python
import sys
sys.path.insert(0, "path/to/kicad-schematic/scripts")
from kicad_sch import SchematicBuilder

b = SchematicBuilder(project="Demo", title="Demo board")
r, pins = b.add_symbol("Device", "R", 25.4, 25.4, b.ref("R"), "10k",
                       "Resistor_THT:R_Axial_DIN0207_L6.3mm_D2.5mm_P7.62mm_Horizontal",
                       angle=90)
b.power("+5V", *pins["1"])
b.label("SIG", *pins["2"], extend="right")
b.write_bundle("out")
```

## Requirements

- Python 3.9+
- [`kiutils`](https://github.com/mvnmgrx/kiutils) (`pip install --user kiutils`)
- KiCad 10 (for `kicad-cli` and the stock symbol/footprint libraries)

KiCad is auto-detected at `~/Applications/KiCad.app`, `/Applications/KiCad.app`,
`/usr/share/kicad`, or on `PATH`. Override with:

```bash
export KICAD_SYMBOL_DIR=/path/to/kicad/symbols
export KICAD_CLI=/path/to/kicad-cli
```

## Verify

```bash
./kicad-schematic/scripts/selftest.sh
```

or manually:

```bash
python3 kicad-schematic/examples/ir_sensor_4ch.py --out /tmp/ir-demo
python3 kicad-schematic/scripts/verify.py \
    /tmp/ir-demo/IR-Sensor.kicad_sch \
    --expect kicad-schematic/examples/ir_sensor_4ch.nets.json
```

Open `/tmp/ir-demo/IR-Sensor.kicad_pro` in KiCad to inspect it. Export a PDF
and look at it at high zoom before calling a schematic done — ERC cannot see
overlapping text.

## Structure

```text
kicad-schematic-skill/
├── README.md
├── LICENSE
├── .gitignore
└── kicad-schematic/
    ├── SKILL.md                     # skill instructions / API / workflow
    ├── scripts/
    │   ├── kicad_sch.py             # the builder
    │   ├── verify.py                # ERC + netlist assertions
    │   └── selftest.sh
    ├── references/
    │   ├── format-gotchas.md        # symptom → cause → fix
    │   └── layout-rules.md          # grid, pin tables, channel recipe
    └── examples/
        ├── ir_sensor_4ch.py
        ├── ir_sensor_4ch.nets.json
        ├── hierarchy_demo.py
        └── hierarchy_demo.nets.json
```

## Contributing / continuous optimization

This skill is meant to grow by adding bugs, not prose. When you find a new
KiCad quirk:

1. Add symptom → cause → fix to `references/format-gotchas.md`.
2. Add a regression check where possible (an example net, a verifier rule).
3. Keep the public API small; project-specific geometry belongs in examples.
4. Run `scripts/selftest.sh`; open the PDF; then commit.

Pull requests with a minimal reproduction are very welcome.

## Limitations

- Flat single sheet; hierarchical sheets are not implemented yet.
- The example uses THT footprints; swap the footprint strings for SMD.
- KiCad 10 file syntax; KiCad 9 may need different `hide` tokens.
- No PCB layout (only schematic).

## 中文简介

这是一个可公开复用的 OpenCode skill：用 `kiutils` 生成 KiCad 10 原理图，
并自动跑 ERC 与网表断言。它把这次 4 路 IR 原理图踩过的坑全部固化下来，
尤其是“全局标号压元件”“属性文字跟着旋转”“电源符号印出 #PWR”“多点 wire
导致 KiCad 打不开”这几类。改电路请改 Python 生成脚本，不要手改
`.kicad_sch`。欢迎提 issue/PR 持续补充新的 KiCad 坑。

## License

MIT. See `LICENSE`.
