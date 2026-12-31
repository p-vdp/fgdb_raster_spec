#!/usr/bin/env bash
set -euo pipefail

for gdb in empty.gdb empty_raster.gdb all_ones.gdb; do
  name="${gdb%.gdb}"
  mkdir -p "dumps/py2/${name}" "dumps/py3/${name}"
done

pixi run -e py2 python -c '
import glob, os, subprocess, sys
for path in sorted(glob.glob("*.gdb/*.gdbtable")):
    gdb, fname = path.split(os.sep, 1)
    out = os.path.join("dumps", "py2", gdb[:-4], fname + ".txt")
    with open(out, "wb") as f:
        subprocess.check_call([sys.executable, "dump_gdb.py", path], stdout=f)
'

pixi run -e py3 python -c '
import glob, os, subprocess, sys
for path in sorted(glob.glob("*.gdb/*.gdbtable")):
    gdb, fname = path.split(os.sep, 1)
    out = os.path.join("dumps", "py3", gdb[:-4], f"{fname}.txt")
    with open(out, "wb") as f:
        subprocess.check_call([sys.executable, "dump_gdb_py3.py", path], stdout=f)
'

pixi run -e py3 python -c '
import glob, os, re

hex_field_re = re.compile(
    rb"^(Field: [^:\n]+ : \")([0-9a-f]{2}(?: [0-9a-f]{2})*)(\" \(len=\d+\))$", re.M
)

def unhex(m):
    return m.group(1) + bytes.fromhex(m.group(2).decode("ascii")) + m.group(3)

tables = sorted(glob.glob("*.gdb/*.gdbtable"))
assert tables, "No .gdbtable files found"
for path in tables:
    gdb, fname = path.split(os.sep, 1)
    p2 = os.path.join("dumps", "py2", gdb[:-4], f"{fname}.txt")
    p3 = os.path.join("dumps", "py3", gdb[:-4], f"{fname}.txt")
    with open(p2, "rb") as f2, open(p3, "rb") as f3:
        b2 = f2.read()
        b3 = f3.read()
    text3 = b3.decode("utf-8")
    ctrl = [ord(ch) for ch in text3 if ord(ch) < 32 and ch not in "\n\r\t"]
    assert not ctrl, f"Control chars in {p3}: {ctrl[:10]}"
    normalized_b3 = hex_field_re.sub(unhex, b3)
    assert normalized_b3[:len(b2)] == b2, f"Mismatch for {path}: {p2} != {p3}[:{len(b2)}]"
print(f"[OK] All {len(tables)} dumped .gdbtable.txt files are valid UTF-8 and match py2 output")
'
