"""Tests for the generator and the verifier, on an invented game folder."""

from __future__ import annotations

import json
import shutil
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

import build
import verify

WRENCH = """<Items>
  <Item identifier="wrench" Tags="tool">
    <Sprite texture="Content/base.png" sourcerect="0,0,9,9" />
    <InventoryIcon texture="Content/icon.png" />
    <MeleeWeapon range="50" handle1="-8,0"><Attack itemdamage="2" /></MeleeWeapon>
    <Quality><QualityStat stattype="RepairSpeed" value="0.1" /></Quality>
  </Item>
</Items>"""
HEAVY = """<Items>
  <Item identifier="heavywrench" variantof="wrench" tags="tool,heavy">
    <InventoryIcon />
    <Sprite texture="Content/Items/Jobgear/TalentGear.png"
      sourcerect="157,492,114,20" />
    <MeleeWeapon range="100" handle1="-10,0" handle2="0,5">
      <Attack itemdamage="9" />
    </MeleeWeapon>
  </Item>
</Items>"""


@pytest.fixture
def game(tmp_path: Path) -> Path:
    """Return a minimal invented game folder."""
    root = tmp_path / "game"
    files = {
        build.PARENT_SOURCE: WRENCH,
        build.SOURCE: HEAVY,
        "Content/ContentPackages/Vanilla.xml": '<contentpackage gameversion="9.9" />',
    }
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root


@pytest.fixture
def out(game: Path, tmp_path: Path) -> Path:
    """Return a package freshly built from the invented game."""
    folder = tmp_path / "mod"
    build.build(game, folder)
    return folder


def edit(path: Path, old: str, new: str) -> None:
    """Replace text that must be present in a file."""
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new), encoding="utf-8")


def test_built_package_has_only_planned_differences(game: Path, out: Path) -> None:
    assert verify.check(game, out) == []


def test_merged_item_keeps_both_quality_stats(game: Path, out: Path) -> None:
    wrench = verify.find(ET.fromstring(WRENCH), "wrench")
    override = ET.parse(out / "Items/BiggerHeavyWrench.xml").getroot()
    merged = verify.merge(wrench, verify.find(override[0], "heavywrench"))
    stats = {s.get("stattype"): s.get("value") for s in merged.iter("QualityStat")}
    assert stats == {"RepairSpeed": "0.1", "StrikingPowerMultiplier": "0.1"}


def test_rebuild_over_own_package_works(game: Path, out: Path) -> None:
    build.build(game, out)
    assert verify.check(game, out) == []


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ('<QualityStat stattype="RepairSpeed" value="0.1" />', ""),
        ('itemdamage="9"', 'itemdamage="15"'),
        ("tool,heavy", "tool"),
        ("<InventoryIcon />", ""),
        ('range="130"', 'range="131"'),
    ],
)
def test_verify_catches_unplanned_change(
    game: Path, out: Path, old: str, new: str
) -> None:
    edit(out / "Items/BiggerHeavyWrench.xml", old, new)
    assert verify.check(game, out)


def test_verify_catches_missing_sprite(game: Path, out: Path) -> None:
    (out / build.SPRITE).unlink()
    with pytest.raises(FileNotFoundError):
        verify.check(game, out)


def test_verify_catches_old_game_version(game: Path, out: Path) -> None:
    edit(out / "filelist.xml", 'gameversion="9.9"', 'gameversion="9.8"')
    assert verify.check(game, out) == ["built for another game version; rebuild"]


@pytest.mark.parametrize(
    ("source", "old", "new", "message"),
    [
        (build.SOURCE, "<InventoryIcon />", "<Quality />", "quality stats"),
        (build.SOURCE, 'variantof="wrench"', 'variantof="x"', "quality stats"),
        (build.SOURCE, 'identifier="heavywrench"', 'identifier="x"', "found 0"),
        (build.PARENT_SOURCE, "RepairSpeed", "StrikingPowerMultiplier", "now has"),
    ],
)
def test_build_stops_when_vanilla_changed(
    game: Path, tmp_path: Path, source: str, old: str, new: str, message: str
) -> None:
    edit(game / source, old, new)
    with pytest.raises(build.BuildError, match=message):
        build.build(game, tmp_path / "mod")
    assert not (tmp_path / "mod").exists()


def test_build_refuses_another_package(game: Path, tmp_path: Path) -> None:
    folder = tmp_path / "other"
    folder.mkdir()
    (folder / "filelist.xml").write_text('<contentpackage name="Other" />')
    with pytest.raises(build.BuildError, match="another package"):
        build.build(game, folder)


def test_build_refuses_folder_that_is_not_a_package(game: Path, tmp_path: Path) -> None:
    (tmp_path / "notes").mkdir()
    (tmp_path / "notes/a.txt").write_text("keep")
    with pytest.raises(build.BuildError, match="not empty"):
        build.build(game, tmp_path / "notes")


def test_workshop_id_is_written_and_never_dropped(
    game: Path, out: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    edit(out / "filelist.xml", "corepackage=", 'steamworkshopid="123" corepackage=')
    with pytest.raises(build.BuildError, match="steamworkshopid"):
        build.build(game, out)

    repo = tmp_path / "repo"
    shutil.copytree(build.REPO / "assets", repo / "assets")
    config = json.loads((build.REPO / "workshop.json").read_text(encoding="utf-8"))
    config["steamworkshopid"] = "123"
    (repo / "workshop.json").write_text(json.dumps(config), encoding="utf-8")
    monkeypatch.setattr(build, "REPO", repo)
    build.build(game, out)
    assert ET.parse(out / "filelist.xml").getroot().get("steamworkshopid") == "123"
