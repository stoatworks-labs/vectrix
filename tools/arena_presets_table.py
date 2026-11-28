#!/usr/bin/env python3
"""
presets/arena.json from source/Presets.h, so Resolume's own preset menu and the
plugin's Preset control cannot disagree. One table, two plugins: the Vectrix
source and the Vectrix Trace effect.

Vectrix hides a pedal's controls until the pedal is on, and a source's until it
is chosen, and Arena lists only the controls showing -- so the harvested schema
holds 28 of a row's 56. A row writes those 28 and its Preset choice; the plugin
applies the rest when Arena sets the choice, as it does for its own menu.

    tools/arena_presets_table.py           rewrite presets/arena.json
    tools/arena_presets_table.py --check   exit 1 if it is stale (tools/verify.sh)

Each row of Presets.h becomes an Arena preset that sets every control the row
covers AND the plugin's own Preset choice to the row's name. Choices are written
by option NAME: the row's number is looked up in presets/arena-schema.json's
`values`, never used as a position in the list, so a reordered list cannot shift
a preset onto the wrong option. The schema is harvested from Arena by
stoatworks-backend/resolume-presets/arena_presets.py. Arena-only presets, which
the plugin's table does not have, live in presets/arena-extra.json under "both"
(or the plugin's name) and are appended. Each starts from a factory row
("base") and changes only controls the row does not cover.

Arena lists a preset by its file name with any comma dropped, so a row whose
name has a comma is written to the file without it; the Preset choice it sets
keeps the comma, since that is the plugin's own option name.

`keep` is what Presets.h says a preset leaves alone, plus Arena's own Opacity on
an effect. The kit writes every control it is not told to keep at its default,
so anything the Preset control leaves alone has to be named here.

After this, `arena_presets.py build <repo>` turns arena.json into the XML that
CMake compiles in.
"""
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent

PLUGINS = [("SW Vectrix", "source", "VX01"), ("SW Vectrix Trace", "effect", "VX02")]

# Presets.h: not Seed or Detail, not the tube's framing (its shape, size and
# corners, and where the picture sits), not Mix. Nor the modulation matrix and
# the Audio routing, which the Preset control leaves alone too.
KEEP = ["Seed", "Detail",
        "Face Aspect", "Corner Radius", "Screen Size", "Curvature", "Vignette", "Offset X", "Offset Y",
        "Mix", "Audio",
        "LFO 1 Rate", "LFO 1 Depth", "LFO 2 Rate", "LFO 2 Depth",
        "Mod 1", "Mod 1 Amount", "Mod 1 Band", "Mod 2", "Mod 2 Amount", "Mod 2 Band",
        "Mod 3", "Mod 3 Amount", "Mod 3 Band", "Mod 4", "Mod 4 Amount", "Mod 4 Band"]


def preset_order():
    """The names Arena shows for presets::Param, in order: read from
    Vectrix.cpp's kPresetParamIDs and the names it declares, so this list
    cannot drift from the plugin."""
    src = (ROOT / "source/Vectrix.cpp").read_text()
    ids = re.findall(r"PT_\w+", re.search(r"kPresetParamIDs\[\] = \{(.*?)\};", src, re.S).group(1))
    names = {}
    for m in re.finditer(r'\(\s*(?:this\s*,\s*)?(PT_\w+)\s*,\s*"([^"]+)"', src):
        names.setdefault(m.group(1), m.group(2))
    missing = [i for i in ids if i not in names]
    if missing:
        sys.exit(f"Vectrix.cpp declares no name for {missing}")
    return [names[i] for i in ids]


ORDER = preset_order()


def keep_for(kind):
    return KEEP if kind == "source" else KEEP + ["Opacity"]


def file_name(name):
    """What Arena will list the preset as: its file name, without commas."""
    return re.sub(r"\s+", " ", name.replace(",", "")).strip()


def rows():
    src = (ROOT / "source/Presets.h").read_text()
    src = re.sub(r"/\*.*?\*/", " ", src, flags=re.S)
    src = re.sub(r"//[^\n]*", " ", src)
    consts = {m.group(1): m.group(2) for m in
              re.finditer(r"inline\s+constexpr\s+float\s+(\w+)\s*=\s*(-?\d*\.?\d+)f?\s*;", src)}
    enum = re.search(r"enum Param\s*\{(.*?)\};", src, re.S).group(1)
    names = re.findall(r"\bk[A-Z]\w*", enum)
    if len(names) != len(ORDER) + 1:  # + kParamCount
        sys.exit(f"presets::Param has {len(names) - 1} entries and ORDER {len(ORDER)}: update ORDER")
    table = src[src.index("kPresets[]"):]
    out = []
    for m in re.finditer(r'\{\s*"([^"]+)",\s*\{(.*?)\}\s*\}', table, re.S):
        vals = []
        for tok in (t.strip() for t in m.group(2).split(",")):
            if not tok:
                continue
            if tok in consts:
                tok = consts[tok]
            if not re.fullmatch(r"-?\d*\.?\d+f?", tok):
                sys.exit(f"{m.group(1)}: cannot read {tok!r}; name it in Presets.h as an inline constexpr float")
            vals.append(float(tok.rstrip("f")))
        if len(vals) != len(ORDER):
            sys.exit(f"{m.group(1)}: {len(vals)} values, expected {len(ORDER)}")
        out.append((m.group(1), vals))
    return out


def option(p, value):
    """The name of the option a choice control stores as `value`."""
    for name, v in zip(p["options"], p["values"]):
        if v == value:
            return name
    sys.exit(f"{p['name']}: no option has the value {value}; re-harvest the schema")


def build():
    schema = json.loads((ROOT / "presets/arena-schema.json").read_text())
    extra = json.loads((ROOT / "presets/arena-extra.json").read_text())
    table = rows()
    out = {}
    for display, kind, uid in PLUGINS:
        by_name = {p["name"]: p for p in schema[display]["params"]}
        presets = []
        for index, (name, vals) in enumerate(table, start=1):
            params = {}
            for n, v in zip(ORDER, vals):
                if n not in by_name:
                    # Hidden until its pedal or source is on: Arena does not
                    # list it, and the Preset choice below sets it.
                    continue
                p = by_name[n]
                if p["type"] == "choice":
                    params[n] = option(p, v)
                elif p["type"] == "bool":
                    params[n] = bool(v)
                else:
                    params[n] = v
            # Preset choice values are the row's place in the table, 1-based.
            if option(by_name["Preset"], float(index)) != name:
                sys.exit(f"{display}: Presets.h row {index} is {name}, but Arena's Preset choice "
                         f"stores {option(by_name['Preset'], float(index))} as {index}: re-harvest the schema")
            params["Preset"] = name
            presets.append({"name": file_name(name), "params": params})
        if len(by_name["Preset"]["options"]) != len(table) + 1:
            sys.exit(f"{display}: Arena lists {len(by_name['Preset']['options']) - 1} presets and "
                     f"Presets.h has {len(table)}: re-harvest the schema")
        rowed = {p["name"]: p for p in presets}
        for e in extra.get("both", []) + extra.get(display, []):
            # An extra starts from a factory row: its Preset choice sets the
            # controls Arena cannot see, and the row's visible values are
            # restated so nothing drops it to Custom. Its own changes are to
            # controls the row does not cover, which the Preset choice leaves
            # alone -- one it covers would drop the instance to Custom.
            base = rowed.get(file_name(e["base"])) if "base" in e else None
            if "base" in e and base is None:
                sys.exit(f"{display}: extra {e['name']!r} starts from {e['base']!r}, which Presets.h does not have")
            covered = [k for k in e["params"] if k in ORDER]
            if covered:
                sys.exit(f"{display}: extra {e['name']!r} changes {covered}, which its base row covers")
            params = dict(base["params"]) if base else {}
            params.update(e["params"])
            bad = [k for k in params if k in keep_for(kind)]
            if bad:
                sys.exit(f"{display}: extra {e['name']!r} sets {bad}, which a preset keeps")
            missing = [k for k in params if k not in by_name]
            if missing:
                sys.exit(f"{display}: extra {e['name']!r} sets {missing}, which Arena does not show")
            presets.append({"name": e["name"], "params": params})
        out[display] = {"kind": kind, "uid": uid, "keep": keep_for(kind), "presets": presets}
    return json.dumps(out, indent=2) + "\n"


def main():
    want = build()
    path = ROOT / "presets/arena.json"
    if "--check" in sys.argv[1:]:
        if not path.exists() or path.read_text() != want:
            print("presets/arena.json is stale against source/Presets.h: run tools/arena_presets_table.py, "
                  "then arena_presets.py build")
            return 1
        print("   presets/arena.json agrees with source/Presets.h")
        return 0
    path.write_text(want)
    print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
