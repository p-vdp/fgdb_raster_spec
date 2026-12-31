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
    out = os.path.join("dumps", "py2", gdb[:-4], fname)
    with open(out, "wb") as f:
        subprocess.check_call([sys.executable, "dump_gdb.py", path], stdout=f)
'

pixi run -e py3 python -c '
import glob, os, subprocess, sys
for path in sorted(glob.glob("*.gdb/*.gdbtable")):
    gdb, fname = path.split(os.sep, 1)
    out = os.path.join("dumps", "py3", gdb[:-4], fname)
    with open(out, "wb") as f:
        subprocess.check_call([sys.executable, "dump_gdb_py3.py", path], stdout=f)
'

pixi run -e py3 python -c '
import glob, os
tables = sorted(glob.glob("*.gdb/*.gdbtable"))
assert tables, "No .gdbtable files found"
for path in tables:
    gdb, fname = path.split(os.sep, 1)
    p2 = os.path.join("dumps", "py2", gdb[:-4], fname)
    p3 = os.path.join("dumps", "py3", gdb[:-4], fname)
    with open(p2, "rb") as f2, open(p3, "rb") as f3:
        b2 = f2.read()
        b3 = f3.read(len(b2))
    assert b3 == b2, f"Mismatch for {path}: {p2} != {p3}[:{len(b2)}]"
print(f"[OK] All {len(tables)} dumped .gdbtable files match py2 output byte-for-byte")
'
