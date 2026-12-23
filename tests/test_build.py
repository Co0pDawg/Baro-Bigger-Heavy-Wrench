"""Tests for the generator and the verifier, on an invented game folder."""

from __future__ import annotations

import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from types import ModuleType

import pytest

import build
import verify

VANILLA = "Content/ContentPackages/Vanilla.xml"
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
      <Attack structuredamage="9" itemdamage="9" />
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
        VANILLA: '<contentpackage gameversion="9.9" />',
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
    wrench = verify.find(game / build.PARENT_SOURCE, "wrench")
    override = ET.parse(out / build.ITEM_FILE).getroot()
    merged = verify.merge(wrench, override[0][0])
    stats = {s.get("stattype"): s.get("value") for s in merged.iter("QualityStat")}
    assert stats == {"RepairSpeed": "0.1", "StrikingPowerMultiplier": "0.1"}


def test_rebuild_over_own_package_works(game: Path, out: Path) -> None:
    build.build(game, out)
    assert verify.check(game, out) == []


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ('<QualityStat stattype="RepairSpeed" value="0.1" />', "", "repair speed"),
        ('"RepairSpeed" value="0.1"', '"RepairSpeed" value="0"', "qualitystat[0]"),
        ('structuredamage="9"', 'structuredamage="15"', "@structuredamage"),
        ('itemdamage="9"', 'itemdamage="15"', "@itemdamage"),
        ("tool,heavy", "tool", "@tags"),
        ("<InventoryIcon />", "", "/inventoryicon[0]"),
        ('range="130"', 'range="131"', "@range"),
        ('range="130"', 'range="100"', "@range"),
        ('range="130"', 'range="*1.3"', "relative values"),
        ("<InventoryIcon />", "<Clear />", "<Clear> is not supported"),
        ("Override>", "Wrong>", "not <Override><Items>"),
        ("<Items>", '<Items><Item identifier="x" />', "exactly one <Item>"),
    ],
)
def test_verify_catches_unplanned_change(
    game: Path, out: Path, old: str, new: str, message: str
) -> None:
    edit(out / build.ITEM_FILE, old, new)
    assert any(message in problem for problem in verify.check(game, out))


def test_verify_catches_item_turned_into_a_container(game: Path, out: Path) -> None:
    edit(out / build.ITEM_FILE, "<Item ", "<Items ")
    edit(out / build.ITEM_FILE, "</Item>", "</Items>")
    (problem,) = verify.check(game, out)
    assert "exactly one <Item>" in problem


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ('gameversion="9.9"', 'gameversion="9.8"', "another game version"),
        ("<Item file", "<Other file", "planned two"),
        ("contentpackage", "package", "non-core"),
        ('corepackage="false"', 'corepackage="true"', "non-core"),
        ("H&amp;H Updated", "Other", "filelist name"),
        ("modversion=", "version=", "filelist modversion"),
        ("<contentpackage", "<<", "filelist.xml: "),
    ],
)
def test_verify_catches_bad_filelist(
    game: Path, out: Path, old: str, new: str, message: str
) -> None:
    edit(out / "filelist.xml", old, new)
    (problem,) = verify.check(game, out)
    assert message in problem


def test_verify_needs_a_known_game_version(game: Path, out: Path) -> None:
    edit(game / VANILLA, 'gameversion="9.9"', "")
    edit(out / "filelist.xml", 'gameversion="9.9"', "")
    assert verify.check(game, out) == ["built for another game version; rebuild"]


def test_verify_catches_truncated_sprite(game: Path, out: Path) -> None:
    sprite = out / build.SPRITE
    sprite.write_bytes(sprite.read_bytes()[:24])
    assert verify.check(game, out) == ["the sprite is not the one in assets/"]


def run(
    module: ModuleType, monkeypatch: pytest.MonkeyPatch, game: Path, out: Path
) -> int:
    """Call a script's main() as the command line would."""
    monkeypatch.setattr(sys, "argv", ["script", str(game), "--out", str(out)])
    code = module.main()
    assert isinstance(code, int)
    return code


def test_command_lines_report_success(
    game: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert run(build, monkeypatch, game, tmp_path / "mod") == 0
    assert run(verify, monkeypatch, game, tmp_path / "mod") == 0
    assert "OK: only the 8 planned differences" in capsys.readouterr().out


def test_verify_prints_every_problem_when_a_file_is_missing(
    game: Path,
    out: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    edit(out / "filelist.xml", 'gameversion="9.9"', 'gameversion="9.8"')
    edit(out / build.ITEM_FILE, 'range="130"', 'range="131"')
    (out / build.SPRITE).unlink()
    assert run(verify, monkeypatch, game, out) == 1
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 3
    assert all(line.startswith("FAIL ") for line in lines)


@pytest.mark.parametrize(
    ("source", "old", "new", "message"),
    [
        (build.SOURCE, "<InventoryIcon />", "<Quality />", "quality stats"),
        (build.SOURCE, 'variantof="wrench"', 'variantof="x"', "quality stats"),
        (build.SOURCE, 'identifier="heavywrench"', 'identifier="x"', "found 0"),
        (build.SOURCE, "<InventoryIcon />", "<Sprite />", "found 2 <Sprite>"),
        (build.SOURCE, "MeleeWeapon", "Weapon", "found 0 <MeleeWeapon>"),
        (build.PARENT_SOURCE, "RepairSpeed", "StrikingPowerMultiplier", "now has"),
        (build.PARENT_SOURCE, "Quality>", "Other>", "found 0 <Quality>"),
        (build.PARENT_SOURCE, "</Items>", "", "tools.xml: "),
        (VANILLA, 'gameversion="9.9"', "", "no gameversion"),
    ],
)
def test_build_stops_before_writing_when_vanilla_changed(
    game: Path, tmp_path: Path, source: str, old: str, new: str, message: str
) -> None:
    edit(game / source, old, new)
    with pytest.raises(build.BuildError, match=message):
        build.build(game, tmp_path / "mod")
    assert not (tmp_path / "mod").exists()


def test_build_without_the_sprite_writes_nothing(
    game: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(build, "ASSET", tmp_path / "missing.png")
    assert run(build, monkeypatch, game, tmp_path / "mod") == 1
    assert capsys.readouterr().err.startswith("error: ")
    assert not (tmp_path / "mod").exists()


def test_build_refuses_another_package(game: Path, tmp_path: Path) -> None:
    folder = tmp_path / "other"
    folder.mkdir()
    (folder / "filelist.xml").write_text(
        '<contentpackage name="Other" />', encoding="utf-8"
    )
    with pytest.raises(build.BuildError, match="another package"):
        build.build(game, folder)


def test_build_refuses_folder_that_is_not_a_package(game: Path, tmp_path: Path) -> None:
    (tmp_path / "notes").mkdir()
    (tmp_path / "notes/a.txt").write_text("keep", encoding="utf-8")
    with pytest.raises(build.BuildError, match="not empty"):
        build.build(game, tmp_path / "notes")


def write_config(path: Path, **changes: object) -> Path:
    """Write a copy of workshop.json with some values changed."""
    config = json.loads(build.WORKSHOP_CONFIG.read_text(encoding="utf-8"))
    path.write_text(json.dumps(config | changes), encoding="utf-8")
    return path


def test_workshop_id_is_written_and_never_dropped(game: Path, tmp_path: Path) -> None:
    out = tmp_path / "mod"
    without = write_config(tmp_path / "without.json", steamworkshopid="")
    published = write_config(tmp_path / "published.json", steamworkshopid="123")
    build.build(game, out, published)
    assert ET.parse(out / "filelist.xml").getroot().get("steamworkshopid") == "123"
    with pytest.raises(build.BuildError, match="steamworkshopid"):
        build.build(game, out, without)


def test_verify_catches_a_wrong_workshop_id(
    game: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    published = write_config(repo / "workshop.json", steamworkshopid="123")
    build.build(game, tmp_path / "mod", published)
    monkeypatch.setattr(verify, "REPO", repo)
    assert verify.check(game, tmp_path / "mod") == []
    edit(tmp_path / "mod/filelist.xml", ' steamworkshopid="123"', "")
    (problem,) = verify.check(game, tmp_path / "mod")
    assert "steamworkshopid" in problem


def test_build_never_lowers_the_version(game: Path, tmp_path: Path) -> None:
    out = tmp_path / "mod"
    build.build(game, out, write_config(tmp_path / "new.json", modversion="1.10.0"))
    with pytest.raises(build.BuildError, match="newer modversion"):
        build.build(game, out, write_config(tmp_path / "old.json", modversion="1.9.0"))


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"steamworkshopid": 123}, "quoted text"),
        ({"steamworkshopid": "0"}, "Workshop id"),
        ({"modversion": "1.0"}, "look like 1.0.0"),
        ({"extra": ""}, "exactly the keys"),
        ({"name": ""}, "with a name"),
    ],
)
def test_build_refuses_bad_config(
    game: Path, tmp_path: Path, changes: dict[str, object], message: str
) -> None:
    config = write_config(tmp_path / "bad.json", **changes)
    with pytest.raises(build.BuildError, match=message):
        build.build(game, tmp_path / "mod", config)


def test_build_names_a_config_that_is_not_json(game: Path, tmp_path: Path) -> None:
    (tmp_path / "bad.json").write_text("{", encoding="utf-8")
    with pytest.raises(build.BuildError, match="bad.json"):
        build.build(game, tmp_path / "mod", tmp_path / "bad.json")
