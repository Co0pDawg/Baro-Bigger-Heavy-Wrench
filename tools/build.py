"""Generate the mod from the installed game's current heavy wrench.

Copies the vanilla `heavywrench` item and applies only this mod's changes, so a
rebuild after a game update keeps everything else current.

Usage: python -I tools/build.py "<Barotrauma>" --out "<Barotrauma>/LocalMods/<name>"
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SOURCE = "Content/Items/Jobgear/Mechanic/mechanic_talent_items.xml"
PARENT_SOURCE = "Content/Items/Tools/tools.xml"
SPRITE = "Sprite/heavywrench_x2.png"
SPRITE_CHANGES = {"texture": f"%ModDir%/{SPRITE}", "sourcerect": "0,0,171,32"}
MELEE_CHANGES = {"range": "130", "handle1": "-25,0", "handle2": "-12.5,0.5"}
# Extra melee damage per quality level; the crowbar's value.
STRIKING_POWER = "0.1"


class BuildError(Exception):
    """The game data does not fit what the build expects."""


def find_item(path: Path, identifier: str) -> ET.Element:
    """Return the one item definition with this identifier."""
    found = [e for e in ET.parse(path).getroot() if e.get("identifier") == identifier]
    if len(found) != 1:
        raise BuildError(f"{path}: found {len(found)} {identifier!r} items, not 1")
    return found[0]


def only_child(element: ET.Element, tag: str) -> ET.Element:
    """Return the element's one child with this tag."""
    found = element.findall(tag)
    if len(found) != 1:
        raise BuildError(f"found {len(found)} <{tag}> in <{element.tag}>, not 1")
    return found[0]


def make_item(game: Path) -> ET.Element:
    """Return the vanilla heavy wrench with this mod's changes applied."""
    item = find_item(game / SOURCE, "heavywrench")
    parent = find_item(game / PARENT_SOURCE, "wrench")
    if item.get("variantof") != "wrench" or item.find("Quality") is not None:
        raise BuildError("vanilla changed how the heavy wrench gets its quality stats")
    only_child(item, "Sprite").attrib.update(SPRITE_CHANGES)
    only_child(item, "MeleeWeapon").attrib.update(MELEE_CHANGES)

    # Variants merge children by position, so the wrench's own stats must be
    # repeated first; a lone new stat would replace the repair speed bonus.
    quality = ET.SubElement(item, "Quality")
    for stat in only_child(parent, "Quality"):
        if stat.get("stattype") == "StrikingPowerMultiplier":
            raise BuildError("the vanilla wrench now has a melee quality stat")
        ET.SubElement(quality, stat.tag, stat.attrib)
    ET.SubElement(
        quality,
        "QualityStat",
        {"stattype": "StrikingPowerMultiplier", "value": STRIKING_POWER},
    )
    return item


def write_xml(root: ET.Element, path: Path) -> None:
    """Write indented UTF-8 XML."""
    ET.indent(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(ET.tostring(root, encoding="utf-8", xml_declaration=True) + b"\n")


def check_out(out: Path, config: dict[str, str]) -> None:
    """Refuse to write over another package or drop a published Workshop id."""
    filelist = out / "filelist.xml"
    if not filelist.exists():
        if out.exists() and any(out.iterdir()):
            raise BuildError(f"{out} is not empty and is not a content package")
        return
    root = ET.parse(filelist).getroot()
    if root.get("name") != config["name"]:
        raise BuildError(f"{out} holds another package: {root.get('name')!r}")
    if root.get("steamworkshopid", "") not in ("", config["steamworkshopid"]):
        raise BuildError("copy the published steamworkshopid into workshop.json first")


def build(game: Path, out: Path) -> None:
    """Write the content package to `out`."""
    config = json.loads((REPO / "workshop.json").read_text(encoding="utf-8"))
    check_out(out, config)
    item = make_item(game)
    vanilla = ET.parse(game / "Content/ContentPackages/Vanilla.xml").getroot()
    version = vanilla.get("gameversion")
    if not version:
        raise BuildError("Vanilla.xml has no gameversion")
    package = ET.Element(
        "contentpackage",
        {
            "name": config["name"],
            "modversion": config["modversion"],
            "corepackage": "false",
            "gameversion": version,
        },
    )
    if config["steamworkshopid"]:
        package.set("steamworkshopid", config["steamworkshopid"])
    ET.SubElement(package, "Item", {"file": "%ModDir%/Items/BiggerHeavyWrench.xml"})
    ET.SubElement(package, "Other", {"file": f"%ModDir%/{SPRITE}"})
    override = ET.Element("Override")
    ET.SubElement(override, "Items").append(item)
    write_xml(override, out / "Items/BiggerHeavyWrench.xml")
    (out / SPRITE).parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(REPO / "assets/heavywrench_x2.png", out / SPRITE)
    write_xml(package, out / "filelist.xml")


def main() -> int:
    """Run the command line."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game", type=Path)
    parser.add_argument("--out", type=Path, default=REPO / "build/mod")
    args = parser.parse_args()
    try:
        build(args.game, args.out)
    except (BuildError, OSError, ValueError, KeyError, ET.ParseError) as err:
        print(f"error: {err}", file=sys.stderr)
        return 1
    print(f"Wrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
