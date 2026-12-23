"""Check a built package against the installed game. Does not import the build.

Merges the vanilla and the mod heavy wrench onto the vanilla wrench the way the
game's CreateVariantXML does, then fails unless the differences are exactly the
planned ones.

Usage: python -I tests/verify.py "<Barotrauma>" --out "<package folder>"
"""

from __future__ import annotations

import argparse
import copy
import struct
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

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


def find(root: ET.Element, identifier: str) -> ET.Element:
    """Return the item definition directly under `root`."""
    (item,) = [e for e in root if e.get("identifier") == identifier]
    return item


def check(game: Path, out: Path) -> list[str]:
    """Return the problems found."""
    items = game / "Content/Items"
    wrench = find(ET.parse(items / "Tools/tools.xml").getroot(), "wrench")
    heavy_file = items / "Jobgear/Mechanic/mechanic_talent_items.xml"
    heavy = find(ET.parse(heavy_file).getroot(), "heavywrench")
    package = ET.parse(out / "filelist.xml").getroot()
    vanilla = ET.parse(game / "Content/ContentPackages/Vanilla.xml").getroot()
    problems = []
    if package.get("gameversion") != vanilla.get("gameversion"):
        problems.append("built for another game version; rebuild")
    for entry in package:
        path = out / entry.get("file", "").removeprefix("%ModDir%/")
        if not path.is_file():
            problems.append(f"filelist names a missing file: {path}")
    override = ET.parse(out / "Items/BiggerHeavyWrench.xml").getroot()
    if override.tag != "Override" or [e.tag for e in override] != ["Items"]:
        return [*problems, "item file is not <Override><Items>"]
    if len(override[0]) != 1:
        problems.append("item file must hold exactly one item")
    before = flatten(merge(wrench, heavy))
    after = flatten(merge(wrench, find(override[0], "heavywrench")))
    actual = {
        key: (before.get(key), after.get(key))
        for key in before.keys() | after.keys()
        if before.get(key) != after.get(key)
    }
    for key in sorted(actual.keys() | EXPECTED.keys()):
        if actual.get(key) != EXPECTED.get(key):
            problems.append(f"{key}: {actual.get(key)}, planned {EXPECTED.get(key)}")
    if after.get("/quality[0]/qualitystat[0]@stattype") != "RepairSpeed":
        problems.append("the repair speed bonus is gone")
    data = (out / "Sprite/heavywrench_x2.png").read_bytes()
    width, height = struct.unpack(">II", data[16:24])
    if width < 171 or height < 32:
        problems.append("the sprite is smaller than its sourcerect")
    return problems


def main() -> int:
    """Run the command line."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        problems = check(args.game, args.out)
    except (OSError, ValueError, ET.ParseError, struct.error) as err:
        problems = [f"{type(err).__name__}: {err}"]
    for problem in problems:
        print(f"FAIL {problem}")
    if not problems:
        print(f"OK: only the {len(EXPECTED)} planned differences")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
