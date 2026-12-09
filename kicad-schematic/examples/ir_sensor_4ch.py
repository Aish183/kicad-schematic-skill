#!/usr/bin/env python3
"""Reference design: 4-channel IR sensor (SFH4545 + TEFT4300), KiCad 10.

This reproduces the schematic used to validate the skill:
4 channels, ADC1 receivers, one emitter on at a time, 12-pin interface.
Run:

    python3 examples/ir_sensor_4ch.py --out /tmp/ir-demo

Then:

    python3 scripts/verify.py /tmp/ir-demo/IR-Sensor.kicad_sch \
        --expect examples/ir_sensor_4ch.nets.json
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from kicad_sch import SchematicBuilder  # noqa: E402

R_FP = "Resistor_THT:R_Axial_DIN0207_L6.3mm_D2.5mm_P7.62mm_Horizontal"


def channel(b: SchematicBuilder, prefix: str, name: str, bx: float, y: float) -> None:
    """One IR channel: emitter left, receiver right, all on the 1.27 grid."""
    b.text(f"{name} ({prefix})", bx, y - 8.89, size=1.8)
    b.frame(bx - 2.54, y - 6.35, bx + 104.14, y + 26.67)

    # Emitter: +5V -> 39R -> SFH4545 -> Q collector; Q base <- 330R <- TX
    _, r39 = b.add_symbol("Device", "R", bx + 12.7, y, b.ref("R"), "39Ω",
                          R_FP, angle=90)
    b.power("+5V", *r39["1"])

    _, led = b.add_symbol("Device", "LED", bx + 27.94, y, b.ref("D"), "SFH4545",
                          "LED_THT:LED_D5.0mm", angle=180)
    b.wire([r39["2"], led["2"]])

    _, q = b.add_symbol("Transistor_BJT", "Q_NPN_BCE", bx + 43.18, y + 7.62,
                        b.ref("Q"), "2N3904", "Package_TO_SOT_THT:TO-92_Inline")
    b.wire([led["1"], (q["2"][0], y), q["2"]])
    b.power("GND", *q["3"])

    _, r330 = b.add_symbol("Device", "R", bx + 20.32, y + 7.62, b.ref("R"), "330Ω",
                           R_FP, angle=90)
    b.wire([q["1"], (bx + 29.21, y + 7.62)])
    b.junction(bx + 29.21, y + 7.62)
    b.wire([(bx + 29.21, y + 7.62), r330["2"]])
    b.label(f"{prefix}_TX", *r330["1"], extend="left")

    _, r10 = b.add_symbol("Device", "R", bx + 29.21, y + 16.51, b.ref("R"), "10k",
                          R_FP)
    b.wire([(bx + 29.21, y + 7.62), r10["1"]])
    b.power("GND", *r10["2"])

    # Receiver: +3V3 -> 1.8k -> TEFT4300 -> 100R -> ADC, 100nF at the ADC node
    _, r18 = b.add_symbol("Device", "R", bx + 60.96, y + 3.81, b.ref("R"), "1.8kΩ",
                          R_FP)
    b.power("+3V3", *r18["1"])

    _, qp = b.add_symbol("Transistor_BJT", "Q_NPN_BCE", bx + 60.96, y + 12.7,
                         b.ref("Q"), "TEFT4300", "LED_THT:LED_D3.0mm")
    b.wire([r18["2"], qp["2"]])
    b.no_connect(*qp["1"])
    b.power("GND", *qp["3"])

    _, r100 = b.add_symbol("Device", "R", bx + 74.93, y + 7.62, b.ref("R"), "100Ω",
                           R_FP, angle=90)
    b.wire([qp["2"], r100["1"]])
    b.label(f"{prefix}_ADC", *r100["2"], extend="right")

    _, c100 = b.add_symbol("Device", "C", bx + 78.74, y + 16.51, b.ref("C"), "100nF",
                           "Capacitor_THT:C_Disc_D5.0mm_W2.5mm_P5.00mm")
    b.wire([r100["2"], c100["1"]])
    b.power("GND", *c100["2"])


def build(out_dir: str | Path) -> dict[str, Path]:
    out_dir = Path(out_dir)
    b = SchematicBuilder(
        project="IR-Sensor",
        title="IR Sensor 4ch (SFH4545 + TEFT4300)",
        company="DianNaoshub",
        date="2026-12-09",
    )
    b.text("IR Sensor 4ch — ADC1 — one emitter on at a time", 12.7, 13.97, size=2.0)
    channel(b, "LF", "CH1 Front-Left", 12.7, 30.48)
    channel(b, "L", "CH2 Left", 172.72, 30.48)
    channel(b, "R", "CH3 Right", 12.7, 81.28)
    channel(b, "RF", "CH4 Front-Right", 172.72, 81.28)

    # Shared bulk capacitor on 5 V
    _, bulk = b.add_symbol("Device", "C_Polarized", 215.9, 140.97, b.ref("C"),
                           "100µF", "Capacitor_THT:CP_Radial_D5.0mm_P2.00mm")
    b.power("+5V", *bulk["1"])
    b.power("GND", *bulk["2"])

    # One PWR_FLAG per rail so ERC accepts the power pins
    for net, y in (("+5V", 128.27), ("+3V3", 140.97), ("GND", 153.67)):
        b.power(net, 238.76, y)
        b.pwr_flag(238.76, y)

    # Interface header, labels fanned out 10.16 mm so they clear the body
    _, header = b.add_symbol(
        "Connector_Generic", "Conn_01x12", 266.7, 140.97, "J1", "IR Interface",
        "Connector_PinHeader_2.54mm:PinHeader_1x12_P2.54mm_Vertical",
        hide_pin_names=True, hide_pin_numbers=True,
    )
    nets = ["LF_TX", "L_TX", "R_TX", "RF_TX",
            "LF_ADC", "L_ADC", "R_ADC", "RF_ADC",
            "+5V", "+3V3", "GND", "GND"]
    for number in range(1, 13):
        px, py = header[str(number)]
        b.wire([(px, py), (px - 10.16, py)])
        b.label(nets[number - 1], px - 10.16, py, extend="left")

    b.text("J1 pinout: 1-4 TX, 5-8 ADC, 9 +5V, 10 +3V3, 11-12 GND", 200.0, 170.0)
    b.text("C5 = 100 µF bulk on +5V.", 196.0, 116.0)
    b.text("The three PWR_FLAG symbols only drive the power nets for ERC.",
           196.0, 121.0)
    b.text("TEFT4300 is a phototransistor: base is left open (no-connect), "
           "collector pulled up by 1.8k.", 12.7, 184.15)

    return b.write_bundle(out_dir)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=Path.cwd() / "out",
                        help="output directory (default: ./out)")
    args = parser.parse_args()
    files = build(args.out)
    for kind, path in files.items():
        print(f"{kind:12s} {path}")


if __name__ == "__main__":
    main()
