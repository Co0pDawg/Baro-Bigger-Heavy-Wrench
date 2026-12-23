"""Generate the mod from the installed game's current heavy wrench.

Copies the vanilla `heavywrench` item and applies only this mod's changes, so a
rebuild after a game update keeps everything else current.

Usage: python -I tools/build.py "<Barotrauma>" --out "<Barotrauma>/LocalMods/<name>"
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SOURCE = "Content/Items/Jobgear/Mechanic/mechanic_talent_items.xml"
PARENT_SOURCE = "Content/Items/Tools/tools.xml"
ITEM_FILE = "Items/BiggerHeavyWrench.xml"
SPRITE = "Sprite/heavywrench_x2.png"
ASSET = REPO / "assets/heavywrench_x2.png"
WORKSHOP_CONFIG = REPO / "workshop.json"
VERSION_RE = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+")
WORKSHOP_ID_RE = re.compile(r"(?:[1-9][0-9]*)?")
SPRITE_CHANGES = {"texture": f"%ModDir%/{SPRITE}", "sourcerect": "0,0,171,32"}
# `range` only tells bots when to swing; the grip is what moves the wrench outward.
MELEE_CHANGES = {"range": "130", "handle1": "-25,0", "handle2": "-12.5,0.5"}
# Extra melee damage per quality level; the crowbar's value.
STRIKING_POWER = "0.1"


class BuildError(Exception):
    """The game data does not fit what the build expects."""


def parse_xml(path: Path) -> ET.Element:
    """Return the file's root element, naming the file if it is not valid XML."""
    try:
        return ET.parse(path).getroot()
    except ET.ParseError as err:
        raise BuildError(f"{path}: {err}") from err


def find_item(path: Path, identifier: str) -> ET.Element:
    """Return the one item definition with this identifier."""
    found = [e for e in parse_xml(path) if e.get("identifier") == identifier]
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


def to_xml(root: ET.Element) -> bytes:
    """Return the element as indented UTF-8 XML."""
    ET.indent(root)
    data: bytes = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    return data + b"\n"


def parse_version(text: str, source: Path) -> tuple[int, ...]:
    """Return a `1.0.0` style version as numbers."""
    if not VERSION_RE.fullmatch(text):
        raise BuildError(f"{source}: modversion {text!r} must look like 1.0.0")
    return tuple(int(part) for part in text.split("."))


def load_config(path: Path) -> dict[str, str]:
    """Read and check workshop.json."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as err:
        raise BuildError(f"{path}: {err}") from err
    keys = {"name", "modversion", "steamworkshopid"}
    if not isinstance(data, dict) or set(data) != keys:
        raise BuildError(f"{path}: must have exactly the keys {sorted(keys)}")
    if not all(isinstance(value, str) for value in data.values()) or not data["name"]:
        raise BuildError(f"{path}: every value must be quoted text, with a name")
    parse_version(data["modversion"], path)
    if not WORKSHOP_ID_RE.fullmatch(data["steamworkshopid"]):
        raise BuildError(f"{path}: steamworkshopid must be empty or a Workshop id")
    return data


def check_out(out: Path, config: dict[str, str]) -> None:
    """Refuse to overwrite another package or anything published since."""
    filelist = out / "filelist.xml"
    if not filelist.exists():
        if out.exists() and any(out.iterdir()):
            raise BuildError(f"{out} is not empty and is not a content package")
        return
    root = parse_xml(filelist)
    if root.get("name") != config["name"]:
        raise BuildError(f"{out} holds another package: {root.get('name')!r}")
    if root.get("steamworkshopid", "") not in ("", config["steamworkshopid"]):
        raise BuildError("copy the published steamworkshopid into workshop.json first")
    built = parse_version(root.get("modversion", ""), filelist)
    if built > parse_version(config["modversion"], WORKSHOP_CONFIG):
        raise BuildError(
            f"{filelist} has a newer modversion; raise it in workshop.json first"
        )


def build(game: Path, out: Path, config_path: Path = WORKSHOP_CONFIG) -> None:
    """Write the content package to `out`.

    Everything is read and checked before the first write. The filelist goes first,
    so a build cut short by a disk error can simply be run again.
    """
    config = load_config(config_path)
    check_out(out, config)
    item = make_item(game)
    vanilla = game / "Content/ContentPackages/Vanilla.xml"
    version = parse_xml(vanilla).get("gameversion")
    if not version:
        raise BuildError(f"{vanilla} has no gameversion")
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
    ET.SubElement(package, "Item", {"file": f"%ModDir%/{ITEM_FILE}"})
    ET.SubElement(package, "Other", {"file": f"%ModDir%/{SPRITE}"})
    override = ET.Element("Override")
    ET.SubElement(override, "Items").append(item)
    files = {
        "filelist.xml": to_xml(package),
        ITEM_FILE: to_xml(override),
        SPRITE: ASSET.read_bytes(),
    }
    for name, data in files.items():
        (out / name).parent.mkdir(parents=True, exist_ok=True)
        (out / name).write_bytes(data)


def main() -> int:
    """Run the command line."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game", type=Path)
    parser.add_argument("--out", type=Path, default=REPO / "build/mod")
    args = parser.parse_args()
    try:
        build(args.game, args.out)
    except (BuildError, OSError) as err:
        print(f"error: {err}", file=sys.stderr)
        return 1
    print(f"Wrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
