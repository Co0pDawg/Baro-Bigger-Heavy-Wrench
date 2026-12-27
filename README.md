# Bigger Heavy Wrench - H&H Updated

**This is not my original work.** It updates
[Bigger Heavy Wrench](https://steamcommunity.com/sharedfiles/filedetails/?id=2947379906) by
[Azra](https://steamcommunity.com/profiles/76561198072645889). All original art and design are theirs;
removed on request.

A small XML mod for Barotrauma. No LuaCs needed.

**Get it on the Steam Workshop:**
[Bigger Heavy Wrench - H&H Updated](https://steamcommunity.com/sharedfiles/filedetails/?id=3863359554).

## What it does

- **Bigger wrench:** the original mod's larger heavy wrench, held nearer its end so it reaches slightly further.
  The hit area is still vanilla's size. Bots start swinging from further away (130 instead of 100).
- **Melee damage scales with quality:** +10% per quality level, up to +30% on a masterwork, the same as the
  crowbar. It applies to damage against creatures, walls and items. Vanilla gives the heavy wrench no melee
  bonus for quality.
- **Repair speed still scales with quality:** +10% per level, as in vanilla.

Everything else matches the vanilla heavy wrench of game version 1.15.41.0.

## Changes from the original mod

The original was a copy of the item from game version 1.0.7. Rebuilding it on the current item brings back:

- the `meleeweapon` tag and the "needs 40 mechanical" hint;
- the game's fix for unskilled users not being stunned by their own swing;
- pirate and outpost storage containers;
- the current wall and item damage: 9. The old copy had 15.

## Compatibility

Don't enable it together with the original. It conflicts with mods that replace the heavy wrench
(`heavywrench`); the one higher in the mod list wins. If another mod changes the basic wrench's quality
bonuses, the heavy wrench keeps the vanilla repair speed bonus instead of picking up that change.

## Testing

Played in game by the maintainer on game version 1.15.41.0, with no problems found. Multiplayer has not been
tested, and the damage and repair bonuses come from the item's values, not from in-game measurements.

## Building

The mod is generated from your own game install. Rebuild after every game update, with Python 3.12:

```sh
python -I tools/build.py "<Barotrauma>" --out "<Barotrauma>/LocalMods/Bigger Heavy Wrench - H&H Updated"
python -I tests/verify.py "<Barotrauma>" --out "<Barotrauma>/LocalMods/Bigger Heavy Wrench - H&H Updated"
```

Raise `modversion` in `workshop.json`, not in the built package, then rebuild. The mod's
Workshop id is in `workshop.json` too; keep it there. The build stops if either would be lost.

If the check still fails after a rebuild on an updated game, vanilla changed a value this mod replaces. Review
it, then update `EXPECTED` in `tests/verify.py`.

See [CREDITS.md](CREDITS.md) for credits and licensing.

<sub>🤖 Generated with [Claude Code](https://claude.com/claude-code), built with [Orc-istration](https://github.com/Co0pDawg/Orc-istration) 🧌 in [Orca ADE](https://github.com/stablyai/orca) 🐋</sub>
