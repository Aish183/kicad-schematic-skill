"""Small, battle-tested KiCad 10 schematic builder on top of kiutils.

The public API is deliberately narrow: symbols, wires, labels, power, frames.
It exists because kiutils is a good serializer but a poor KiCad-format
validator: a few KiCad-10 rules (multi-point wires, the angle field on
properties, label justification, legacy hide flags) will silently produce a
schematic that KiCad refuses to load or renders as an unreadable pile.

Everything learned the hard way lives in ../references/format-gotchas.md.
"""
from __future__ import annotations

import copy
import datetime as _dt
import json
import math
import os
import re
import uuid
from pathlib import Path

from kiutils.items.common import (
    ColorRGBA, Effects, Fill, Font, Justify, Position, Property, Stroke,
)
from kiutils.schematic import (
    Connection, GlobalLabel, HierarchicalSheet, HierarchicalSheetInstance,
    HierarchicalSheetProjectInstance, HierarchicalSheetProjectPath, Junction,
    LocalLabel, NoConnect, PageSettings, Rectangle, Schematic,
    SchematicSymbol, Text, TitleBlock, SymbolProjectInstance,
    SymbolProjectPath,
)
from kiutils.symbol import SymbolLib

GRID = 1.27
PROJECT_VERSION = 3

_CJK = re.compile(r"[\u2e80-\u9fff\uf900-\ufaff\uff00-\uffef\u3000-\u303f]")


def snap(value: float, grid: float = GRID) -> float:
    """Snap a coordinate to the connection grid."""
    return round(round(value / grid) * grid, 6)


def find_kicad_symbols() -> Path:
    """Locate KiCad's stock symbol directory without hard-coding one OS."""
    env = os.environ.get("KICAD_SYMBOL_DIR")
    candidates = []
    if env:
        candidates.append(Path(env).expanduser())
    candidates += [
        Path.home() / "Applications/KiCad.app/Contents/SharedSupport/symbols",
        Path("/Applications/KiCad.app/Contents/SharedSupport/symbols"),
        Path("/usr/share/kicad/symbols"),
        Path("/usr/local/share/kicad/symbols"),
        Path("C:/Program Files/KiCad/10.0/share/kicad/symbols"),
        Path("C:/Program Files/KiCad/share/kicad/symbols"),
    ]
    for path in candidates:
        if (path / "Device.kicad_sym").exists():
            return path
    raise FileNotFoundError(
        "KiCad symbol directory not found. Set KICAD_SYMBOL_DIR to the "
        "directory containing Device.kicad_sym."
    )


def _check_text(text: str) -> None:
    if _CJK.search(text):
        raise ValueError(
            f"KiCad's stroke font cannot render CJK text: {text!r}. "
            "Keep schematic text ASCII/Latin-1; put Chinese in Markdown docs."
        )


class SchematicBuilder:
    """Build one KiCad 10 `.kicad_sch` plus its project and library tables."""

    def __init__(
        self,
        project: str,
        title: str = "",
        paper: str = "A4",
        portrait: bool = False,
        company: str = "",
        date: str | None = None,
        revision: str = "A",
        symbols_dir: str | Path | None = None,
        kicad_major: str = "10",
        instance_path: str | None = None,
        root: bool = True,
    ) -> None:
        self.project = project
        # Resolve lazily: geometry/label tests do not need a KiCad installation.
        self.symbols_dir = Path(symbols_dir) if symbols_dir else None
        self.kicad_major = kicad_major
        self.sch = Schematic(
            version="20260306",
            generator="eeschema",
            uuid=str(uuid.uuid4()),
            paper=PageSettings(paperSize=paper, portrait=portrait),
        )
        self.instance_path = instance_path or f"/{self.sch.uuid}"
        self.is_root = root
        self.sch.titleBlock = TitleBlock(
            title=title or project,
            date=date or _dt.date.today().isoformat(),
            revision=revision,
            company=company,
        )
        self._libs: dict[str, SymbolLib] = {}
        self._raw: dict[str, str] = {}
        self._cache: dict[str, object] = {}
        self._refs: dict[str, int] = {}
        self._pwr = 0
        self._flg = 0
        self._used_symbols: set[str] = set()
        self._used_footprints: set[str] = set()

    # ------------------------------------------------------------------ libs
    def _lib(self, name: str):
        if self.symbols_dir is None:
            self.symbols_dir = find_kicad_symbols()
        if name not in self._libs:
            path = self.symbols_dir / f"{name}.kicad_sym"
            if not path.exists():
                raise FileNotFoundError(f"symbol library not found: {path}")
            self._libs[name] = SymbolLib().from_file(str(path))
            self._raw[name] = path.read_text()
        return self._libs[name]

    def _find(self, lib: str, entry: str):
        for symbol in self._lib(lib).symbols:
            if symbol.entryName == entry:
                return symbol
        raise KeyError(f"{lib}:{entry} not found in {self.symbols_dir}")

    def _add_lib_symbol(self, lib: str, entry: str, hide_names, hide_numbers):
        key = f"{lib}:{entry}"
        if key in self._cache:
            return self._cache[key]
        symbol = copy.deepcopy(self._find(lib, entry))
        symbol.libraryNickname = lib

        # kiutils (0.6.x) drops KiCad 10's "(hide yes)" on pin_names /
        # pin_numbers. Without this, Q_NPN_BCE prints B/C/E and every power
        # symbol prints a stray "1".
        raw = self._raw[lib]
        start = raw.find(f'(symbol "{entry}"')
        head = raw[start:raw.find("(property", start)] if start >= 0 else ""
        if re.search(r"\(pin_names\s*(?:\(offset [^)]*\)\s*)?\(hide yes\)", head):
            symbol.pinNamesHide = True
        if re.search(r"\(pin_numbers\s*\(hide yes\)", head):
            symbol.hidePinNumbers = True
        if hide_names is not None:
            symbol.pinNamesHide = bool(hide_names)
        if hide_numbers is not None:
            symbol.hidePinNumbers = bool(hide_numbers)

        self.sch.libSymbols.append(symbol)
        self._cache[key] = symbol
        return symbol

    # ---------------------------------------------------------------- refs
    def ref(self, prefix: str) -> str:
        """Return the next annotated reference, e.g. R1, C2, Q3."""
        self._refs[prefix] = self._refs.get(prefix, 0) + 1
        return f"{prefix}{self._refs[prefix]}"

    @staticmethod
    def _check_ref(ref: str) -> None:
        if not re.fullmatch(r"#(PWR|FLG)\d+|[A-Za-z]+\d+", ref):
            raise ValueError(
                f"invalid reference {ref!r}: use letter(s)+digits, e.g. R1; "
                "KiCad annotation errors otherwise."
            )

    # ------------------------------------------------------------- geometry
    @staticmethod
    def _on_grid(*points: tuple[float, float]) -> None:
        for x, y in points:
            for value, axis in ((x, "x"), (y, "y")):
                if abs(value / GRID - round(value / GRID)) > 1e-6:
                    raise ValueError(
                        f"point ({x}, {y}) is off the {GRID} mm grid on {axis}; "
                        "the ERC will report endpoint_off_grid."
                    )

    # -------------------------------------------------------------- symbols
    def add_symbol(
        self,
        lib: str,
        entry: str,
        x: float,
        y: float,
        ref: str,
        value: str,
        footprint: str = "",
        angle: int = 0,
        in_bom: bool = True,
        on_board: bool = True,
        hide_pin_names: bool | None = None,
        hide_pin_numbers: bool | None = None,
        mirror: str | None = None,
    ):
        """Place a symbol and return (symbol, {pin_number: (x, y)})."""
        self._check_ref(ref)
        self._on_grid((x, y))
        if footprint:
            lib_name = footprint.split(":", 1)[0]
            self._used_footprints.add(lib_name)
        self._used_symbols.add(lib)

        lib_symbol = self._add_lib_symbol(lib, entry, hide_pin_names, hide_pin_numbers)
        symbol = SchematicSymbol(
            libraryNickname=lib,
            entryName=entry,
            position=Position(x, y, angle),
            unit=1,
            inBom=in_bom,
            onBoard=on_board,
            dnp=False,
            mirror=mirror,
            uuid=str(uuid.uuid4()),
        )
        symbol.pins = {
            str(pin.number): str(uuid.uuid4())
            for unit in lib_symbol.units
            for pin in unit.pins
        }

        if lib == "power":
            lib_props = {p.key: p for p in lib_symbol.properties}
            ref_prop, value_prop = lib_props["Reference"], lib_props["Value"]
            ref_effects = copy.deepcopy(ref_prop.effects)
            ref_effects.hide = True  # kiutils loses the library's hide flag
            value_effects = copy.deepcopy(value_prop.effects)
            if entry == "PWR_FLAG":
                value_effects.hide = True
            symbol.properties = [
                Property(key="Reference", value=ref,
                         position=Position(x + ref_prop.position.X,
                                           y - ref_prop.position.Y, 0),
                         effects=ref_effects),
                Property(key="Value", value=value,
                         position=Position(x + value_prop.position.X,
                                           y - value_prop.position.Y, 0),
                         effects=value_effects),
                Property(key="Footprint", value=footprint,
                         position=Position(x, y, 0), effects=Effects(hide=True)),
                Property(key="Datasheet", value="~",
                         position=Position(x, y, 0), effects=Effects(hide=True)),
            ]
        else:
            symbol.properties = self._component_properties(
                entry, x, y, angle, ref, value, footprint, mirror
            )

        symbol.instances = [
            SymbolProjectInstance(
                name=self.project,
                paths=[SymbolProjectPath(
                    sheetInstancePath=self.instance_path,
                    reference=ref,
                    unit=1,
                )],
            )
        ]
        self.sch.schematicSymbols.append(symbol)
        return symbol, self._pin_positions(lib_symbol, x, y, angle, mirror)

    @staticmethod
    def _pin_positions(lib_symbol, x: float, y: float, angle: int,
                       mirror: str | None = None):
        theta = math.radians(angle)
        cos_a, sin_a = math.cos(theta), math.sin(theta)
        pins = {}
        for unit in lib_symbol.units:
            for pin in unit.pins:
                dx = pin.position.X * cos_a - pin.position.Y * sin_a
                dy = -(pin.position.X * sin_a + pin.position.Y * cos_a)
                if mirror == "y":      # horizontal flip (KiCad `(mirror y)`)
                    dx = -dx
                elif mirror == "x":    # vertical flip
                    dy = -dy
                pins[str(pin.number)] = (round(x + dx, 6), round(y + dy, 6))
        return pins

    @staticmethod
    def _component_properties(entry, x, y, angle, ref, value, footprint, mirror=None):
        font = Font(height=1.27, width=1.27)
        if mirror == "y":
            ref_pos = Position(x - 3.81, y - 2.54, 0)
            val_pos = Position(x - 3.81, y + 2.54, 0)
            justify = Justify(horizontally="right")
        elif entry.startswith("Q_") or entry.startswith("Conn_"):
            ref_pos = Position(x + 3.81, y - 2.54, 0)
            val_pos = Position(x + 3.81, y + 2.54, 0)
            justify = Justify(horizontally="left")
        elif angle == 90:
            ref_pos = Position(x, y - 2.79, 0)
            val_pos = Position(x, y + 2.79, 0)
            justify = None
        elif angle == 0 and entry in ("R", "C", "C_Polarized"):
            ref_pos = Position(x - 2.79, y - 2.54, 0)
            val_pos = Position(x - 2.79, y + 2.54, 0)
            justify = Justify(horizontally="right")
        else:
            ref_pos = Position(x, y - 2.79, 0)
            val_pos = Position(x, y + 2.79, 0)
            justify = None

        def effects():
            return Effects(font=font, justify=justify) if justify else Effects(font=font)

        # KiCad renders property text at (property angle - symbol angle).
        # 90 cancels a 90-degree symbol rotation; 180 is normalized to 0.
        prop_angle = 90 if angle == 90 else 0
        ref_pos = Position(ref_pos.X, ref_pos.Y, prop_angle)
        val_pos = Position(val_pos.X, val_pos.Y, prop_angle)
        return [
            Property(key="Reference", value=ref, position=ref_pos,
                     effects=effects()),
            Property(key="Value", value=value, position=val_pos,
                     effects=effects()),
            Property(key="Footprint", value=footprint,
                     position=Position(x, y, 0), effects=Effects(hide=True)),
            Property(key="Datasheet", value="~",
                     position=Position(x, y, 0), effects=Effects(hide=True)),
        ]

    # --------------------------------------------------------------- wiring
    def wire(self, points) -> None:
        """Add a polyline as separate 2-point wires (KiCad rejects 3+ points)."""
        self._on_grid(*points)
        for (x1, y1), (x2, y2) in zip(points, points[1:]):
            if (x1, y1) == (x2, y2):
                continue
            self.sch.graphicalItems.append(Connection(
                type="wire",
                points=[Position(x1, y1, 0), Position(x2, y2, 0)],
                stroke=Stroke(width=0.0, type="default"),
                uuid=str(uuid.uuid4()),
            ))

    def junction(self, x: float, y: float) -> None:
        self._on_grid((x, y))
        self.sch.junctions.append(Junction(
            position=Position(x, y, 0), diameter=1.016,
            uuid=str(uuid.uuid4()),
        ))

    def no_connect(self, x: float, y: float) -> None:
        self._on_grid((x, y))
        self.sch.noConnects.append(NoConnect(
            position=Position(x, y, 0), uuid=str(uuid.uuid4()),
        ))

    # --------------------------------------------------------------- labels
    def label(
        self,
        text: str,
        x: float,
        y: float,
        extend: str = "right",
        angle: int | None = None,
        size: float = 1.27,
        shape: str = "bidirectional",
        local: bool = False,
    ) -> None:
        """Add a net label.

        `extend` is the only reliable way to choose which side of the anchor
        the label body grows: "right" -> justify left, "left" -> justify right.
        `angle` only changes the arrow direction; it does not flip the body.
        """
        _check_text(text)
        self._on_grid((x, y))
        if extend not in ("left", "right"):
            raise ValueError("extend must be 'left' or 'right'")
        if angle is None:
            angle = 180 if extend == "right" else 0
        justify = Justify(horizontally="left" if extend == "right" else "right")
        effects = Effects(font=Font(height=size, width=size), justify=justify)
        if local:
            self.sch.labels.append(LocalLabel(
                text=text, position=Position(x, y, angle), effects=effects,
            ))
        else:
            self.sch.globalLabels.append(GlobalLabel(
                text=text, shape=shape, position=Position(x, y, angle),
                effects=effects,
            ))

    # ---------------------------------------------------------------- power
    def power(self, net: str, x: float, y: float) -> None:
        self._pwr += 1
        self.add_symbol("power", net, x, y, f"#PWR{self._pwr:02d}", net,
                        in_bom=False, on_board=False)

    def pwr_flag(self, x: float, y: float) -> None:
        self._flg += 1
        self.add_symbol("power", "PWR_FLAG", x, y, f"#FLG{self._flg:02d}",
                        "PWR_FLAG", in_bom=False, on_board=False)

    # ------------------------------------------------------------- graphics
    def text(self, text: str, x: float, y: float, size: float = 1.27) -> None:
        _check_text(text)
        self.sch.texts.append(Text(
            text=text,
            position=Position(x, y, 0),
            effects=Effects(
                font=Font(height=size, width=size),
                justify=Justify(horizontally="left"),
            ),
        ))

    def frame(self, x0: float, y0: float, x1: float, y1: float) -> None:
        self.sch.shapes.append(Rectangle(
            start=Position(x0, y0, 0),
            end=Position(x1, y1, 0),
            stroke=Stroke(width=0.1, type="default"),
            fill=Fill(type="none"),
            uuid=str(uuid.uuid4()),
        ))

    # ------------------------------------------------------- hierarchy
    def add_sheet(
        self,
        name: str,
        filename: str,
        x: float,
        y: float,
        width: float,
        height: float,
        page: str,
        uuid_str: str | None = None,
    ) -> str:
        """Add a hierarchical sheet symbol to the current (root) sheet."""
        sheet_uuid = uuid_str or str(uuid.uuid4())
        sheet = HierarchicalSheet(
            position=Position(x, y),
            width=width,
            height=height,
            fieldsAutoplaced=True,
            uuid=sheet_uuid,
            stroke=Stroke(width=0.1524, type="solid"),
            fill=ColorRGBA(0, 0, 0, 0, precision=4),
        )
        sheet.sheetName = Property(
            key="Sheetname", value=name, position=Position(x, y - 0.7116),
            effects=Effects(
                font=Font(height=1.27, width=1.27),
                justify=Justify(horizontally="left", vertically="bottom"),
            ),
        )
        sheet.fileName = Property(
            key="Sheetfile", value=filename,
            position=Position(x, y + height + 2.6246),
            effects=Effects(
                font=Font(height=1.27, width=1.27),
                justify=Justify(horizontally="left", vertically="top"),
            ),
        )
        sheet.instances = [HierarchicalSheetProjectInstance(
            name=self.project,
            paths=[HierarchicalSheetProjectPath(
                sheetInstancePath=f"/{self.sch.uuid}", page=page,
            )],
        )]
        self.sch.sheets.append(sheet)
        return sheet_uuid

    # ---------------------------------------------------------------- write
    def write(self, path: str | Path) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.sch.sheetInstances = (
            [HierarchicalSheetInstance(instancePath="/", page="1")]
            if self.is_root else []
        )
        self.sch.to_file(str(path))
        text = path.read_text()

        # KiCad 10 header: quoted generator + generator_version, current format.
        text = text.replace("(generator eeschema)", '(generator "eeschema")', 1)
        text = text.replace('(generator "eeschema")',
                            '(generator "eeschema")\n  (generator_version "10.0")', 1)

        # (at x y) is invalid for properties and labels; KiCad wants an angle.
        text = re.sub(r"\(at (-?\d+(?:\.\d+)?) (-?\d+(?:\.\d+)?)\)",
                      r"(at \1 \2 0)", text)
        # no_connect/junction, however, must NOT have an angle.
        text = re.sub(r"\(no_connect \(at ([^)]+?) 0\)",
                      r"(no_connect (at \1)", text)
        text = re.sub(r"\(junction \(at ([^)]+?) 0\)",
                      r"(junction (at \1)", text)
        # Hierarchical sheets use (at x y), not (at x y angle).
        text = re.sub(r"\(sheet \(at ([^)]+?) 0\)",
                      r"(sheet (at \1)", text)
        # KiCad 10 syntax; kiutils still emits the legacy token.
        text = text.replace("(pin_numbers hide)", "(pin_numbers (hide yes))")
        text = re.sub(r"\(pin_names \(offset ([0-9.]+)\) hide\)",
                      r"(pin_names (offset \1) (hide yes))", text)
        path.write_text(text)
        return path

    def write_project(self, path: str | Path,
                      sheets: list[list[str]] | None = None) -> Path:
        """Write a minimal `.kicad_pro`; `sheets` lists [uuid, name] pairs."""
        path = Path(path)
        project = {
            "meta": {"filename": path.name, "version": PROJECT_VERSION},
            "sheets": sheets or [[self.sch.uuid, "Root"]],
            "boards": [],
            "libraries": {
                "pinned_footprint_libs": [],
                "pinned_symbol_libs": [],
            },
        }
        path.write_text(json.dumps(project, ensure_ascii=False, indent=2) + "\n")
        return path

    def write_lib_tables(self, directory: str | Path) -> tuple[Path, Path]:
        """Write sym-lib-table/fp-lib-table for the libs actually used."""
        directory = Path(directory)
        sym = ["(sym_lib_table", "  (version 7)"]
        for name in sorted(self._used_symbols):
            sym.append(
                f'  (lib (name "{name}")(type "KiCad")'
                f'(uri "${{KICAD{self.kicad_major}_SYMBOL_DIR}}/{name}.kicad_sym")'
                '(options "")(descr ""))'
            )
        sym.append(")")
        sym_path = directory / "sym-lib-table"
        sym_path.write_text("\n".join(sym) + "\n")

        fp = ["(fp_lib_table", "  (version 7)"]
        for name in sorted(self._used_footprints):
            fp.append(
                f'  (lib (name "{name}")(type "KiCad")'
                f'(uri "${{KICAD{self.kicad_major}_FOOTPRINT_DIR}}/{name}.pretty")'
                '(options "")(descr ""))'
            )
        fp.append(")")
        fp_path = directory / "fp-lib-table"
        fp_path.write_text("\n".join(fp) + "\n")
        return sym_path, fp_path

    def write_bundle(self, directory: str | Path) -> dict[str, Path]:
        """Write schematic + project + library tables into `directory`."""
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        return {
            "schematic": self.write(directory / f"{self.project}.kicad_sch"),
            "project": self.write_project(directory / f"{self.project}.kicad_pro"),
            "sym_lib_table": self.write_lib_tables(directory)[0],
            "fp_lib_table": directory / "fp-lib-table",
        }
