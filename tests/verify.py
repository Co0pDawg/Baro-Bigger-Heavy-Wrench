"""Check a built package against the installed game. Does not import the build.

Merges the vanilla and the mod heavy wrench onto the vanilla wrench the way the
game's CreateVariantXML does, then fails unless the differences are exactly the
planned ones.

Usage: python -I tests/verify.py "<Barotrauma>" --out "<package folder>"
"""

from __future__ import annotations

import argparse
import copy
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ITEM_FILE = "Items/BiggerHeavyWrench.xml"
SPRITE = "Sprite/heavywrench_x2.png"
REPO = Path(__file__).resolve().parent.parent
ASSET = REPO / "assets/heavywrench_x2.png"
# Vanilla value -> mod value. If a game update changes a vanilla value here, review
# whether the mod's value still makes sense, then update the pair.
EXPECTED = {
    "/sprite[0]@texture": (
        "Content/Items/Jobgear/TalentGear.png",
        "%ModDir%/Sprite/heavywrench_x2.png",
    ),
    "/sprite[0]@sourcerect": ("157,492,114,20", "0,0,171,32"),
    "/meleeweapon[0]@range": ("100", "130"),
    "/meleeweapon[0]@handle1": ("-10,0", "-25,0"),
    "/meleeweapon[0]@handle2": ("0,5", "-12.5,0.5"),
    "/quality[0]/qualitystat[1]": (None, ""),
    "/quality[0]/qualitystat[1]@stattype": (None, "StrikingPowerMultiplier"),
    "/quality[0]/qualitystat[1]@value": (None, "0.1"),
}


def merge(base: ET.Element, variant: ET.Element) -> ET.Element:
    """Merge a variant onto its parent as the game does (no `*`, `+` or clears)."""
    result = copy.deepcopy(base)
    names = {key.lower(): key for key in result.attrib}
    for key, value in variant.attrib.items():
        if value.startswith(("*", "+")):
            raise ValueError(f"{key}={value!r}: relative values are not supported")
        result.set(names.get(key.lower(), key), value)
    originals = list(result)
    seen: dict[str, int] = {}
    removed = []
    for child in variant:
        tag = child.tag.lower()
        if tag in ("clear", "clearall"):
            raise ValueError(f"<{child.tag}> is not supported")
        index = seen.get(tag, 0)
        seen[tag] = index + 1
        same = [e for e in originals if e.tag.lower() == tag]
        if index >= len(same):
            result.append(copy.deepcopy(child))
        elif not child.attrib and len(child) == 0:
            removed.append(same[index])
        else:
            position = list(result).index(same[index])
            merged = merge(same[index], child)
            result[position] = merged
            originals[originals.index(same[index])] = merged
    for child in removed:
        result.remove(child)
    return result


def flatten(element: ET.Element, path: str = "") -> dict[str, str]:
    """Return every element and attribute as path -> value."""
    flat = {path: ""}
    flat.update({f"{path}@{k.lower()}": v for k, v in element.attrib.items()})
    counts: dict[str, int] = {}
    for child in element:
        tag = child.tag.lower()
        index = counts.get(tag, 0)
        counts[tag] = index + 1
        flat.update(flatten(child, f"{path}/{tag}[{index}]"))
    return flat


def parse_xml(path: Path) -> ET.Element:
    """Return the file's root element, naming the file if it is not valid XML."""
    try:
        return ET.parse(path).getroot()
    except ET.ParseError as err:
        raise ValueError(f"{path}: {err}") from err


def find(path: Path, identifier: str) -> ET.Element:
    """Return the game file's one definition of an item."""
    found = [e for e in parse_xml(path) if e.get("identifier") == identifier]
    if len(found) != 1:
        raise ValueError(f"{path}: found {len(found)} {identifier!r} items, not 1")
    return found[0]


def check_filelist(game: Path, out: Path) -> list[str]:
    """Return the problems in the package's filelist."""
    package = parse_xml(out / "filelist.xml")
    vanilla = parse_xml(game / "Content/ContentPackages/Vanilla.xml")
    problems = []
    version = vanilla.get("gameversion")
    if not version or package.get("gameversion") != version:
        problems.append("built for another game version; rebuild")
    config = json.loads((REPO / "workshop.json").read_text(encoding="utf-8"))
    if package.tag != "contentpackage" or package.get("corepackage") != "false":
        problems.append("filelist is not a regular (non-core) content package")
    for key in ("name", "modversion"):
        if package.get(key) != config[key]:
            problems.append(f"filelist {key} is not the one in workshop.json")
    workshop_id = config["steamworkshopid"]
    if workshop_id and package.get("steamworkshopid") != workshop_id:
        problems.append("filelist steamworkshopid is not the one in workshop.json")
    entries = [(e.tag, e.get("file")) for e in package]
    if entries != [("Item", f"%ModDir%/{ITEM_FILE}"), ("Other", f"%ModDir%/{SPRITE}")]:
        problems.append(f"filelist entries are not the planned two: {entries}")
    return problems


def check_item(game: Path, out: Path) -> list[str]:
    """Return the unplanned differences from the vanilla heavy wrench."""
    items = game / "Content/Items"
    wrench = find(items / "Tools/tools.xml", "wrench")
    heavy = find(items / "Jobgear/Mechanic/mechanic_talent_items.xml", "heavywrench")
    override = parse_xml(out / ITEM_FILE)
    if override.tag != "Override" or [e.tag for e in override] != ["Items"]:
        return ["item file is not <Override><Items>"]
    if [(e.tag, e.get("identifier")) for e in override[0]] != [("Item", "heavywrench")]:
        return ["item file must hold exactly one <Item>, the heavywrench"]
    before = flatten(merge(wrench, heavy))
    after = flatten(merge(wrench, override[0][0]))
    problems = []
    for key in sorted(before.keys() | after.keys() | EXPECTED.keys()):
        change = (before.get(key), after.get(key))
        planned = EXPECTED.get(key)
        if change != planned and (planned or change[0] != change[1]):
            problems.append(f"{key}: {change}, planned {planned}")
    if after.get("/quality[0]/qualitystat[0]@stattype") != "RepairSpeed":
        problems.append("the repair speed bonus is gone")
    return problems


def check_sprite(_game: Path, out: Path) -> list[str]:
    """Return a problem if the packaged sprite is not the credited one."""
    if (out / SPRITE).read_bytes() != ASSET.read_bytes():
        return ["the sprite is not the one in assets/"]
    return []


def check(game: Path, out: Path) -> list[str]:
    """Return every problem found; one failed check does not hide the others."""
    problems = []
    for step in (check_filelist, check_item, check_sprite):
        try:
            problems += step(game, out)
        except (OSError, ValueError) as err:
            problems.append(str(err))
    return problems


def main() -> int:
    """Run the command line."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    problems = check(args.game, args.out)
    for problem in problems:
        print(f"FAIL {problem}")
    if not problems:
        print(f"OK: only the {len(EXPECTED)} planned differences")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
