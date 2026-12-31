#!/usr/bin/env python
###############################################################################
# $Id$
#
# Project:  GDAL/OGR
# Purpose:  Dump FileGDB .gdbtable content
# Author:   Even Rouault <even dot rouault at mines dash paris dot org>
#
###############################################################################
# Copyright (c) 2013, Even Rouault <even dot rouault at mines dash paris dot org>
#
# Permission is hereby granted, free of charge, to any person obtaining a
# copy of this software and associated documentation files (the "Software"),
# to deal in the Software without restriction, including without limitation
# the rights to use, copy, modify, merge, publish, distribute, sublicense,
# and/or sell copies of the Software, and to permit persons to whom the
# Software is furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included
# in all copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS
# OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL
# THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING
# FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER
# DEALINGS IN THE SOFTWARE.
###############################################################################

# WARNING: proof-of-concept code of the https://github.com/rouault/dump_gdbtable/wiki/FGDB-Spec
# not production ready, not all cases handled, etc...

import io
import math
import os
import struct
import sys
import tempfile
from typing import NamedTuple


class FieldDesc:
    name: str = ""
    alias: str = ""
    type: int = 0
    nullable: bool = True
    width: int = 0


def read_int16(f):
    v = f.read(2)
    return struct.unpack("h", v)[0]


def read_int32(f):
    v = f.read(4)
    return struct.unpack("i", v)[0]


def read_float32(f):
    v = f.read(4)
    return struct.unpack("f", v)[0]


def read_float64(f):
    v = f.read(8)
    return struct.unpack("d", v)[0]


def read_varint(f):

    b = ord(f.read(1))
    ret = b & 0x3F
    sign = 1
    if (b & 0x40) != 0:
        sign = -1
    if (b & 0x80) == 0:
        return sign * ret
    shift = 6

    while True:
        b = ord(f.read(1))
        ret = ret | ((b & 0x7F) << shift)
        if (b & 0x80) == 0:
            break
        shift = shift + 7
    return sign * ret


def read_varuint(f):
    shift = 0
    ret = 0
    while True:
        b = ord(f.read(1))
        ret = ret | ((b & 0x7F) << shift)
        if (b & 0x80) == 0:
            break
        shift = shift + 7
    return ret


def read_bbox(f):
    vi = read_varuint(f)
    minx = vi / xyscale + xorig
    print(f"minx = {minx:.15f}")
    vi = read_varuint(f)
    miny = vi / xyscale + yorig
    print(f"miny = {miny:.15f}")
    vi = read_varuint(f)
    maxx = minx + vi / xyscale
    print(f"maxx = {maxx:.15f}")
    vi = read_varuint(f)
    maxy = miny + vi / xyscale
    print(f"maxy = {maxy:.15f}")
    return (minx, miny, maxx, maxy)


def read_tab_nbpoints(f, nb_geoms, nb_total_points):
    nb_acc = 0
    tab_nb_points = []
    for i_part in range(nb_geoms - 1):
        nb_points = read_varuint(f)
        nb_acc = nb_acc + nb_points
        print(f"nb_points[{i_part:d}] = {nb_points:d}")
        tab_nb_points.append(nb_points)
    tab_nb_points.append(nb_total_points - nb_acc)
    print(f"nb_points[{nb_geoms - 1:d}] = {nb_total_points - nb_acc:d}")
    return tab_nb_points


def read_tab_xy(f, nb_geoms, tab_nb_points):
    dx_int = dy_int = 0
    for i_part in range(nb_geoms):
        nb_points = tab_nb_points[i_part]
        for i_point in range(nb_points):
            vi = read_varint(f)
            dx_int = dx_int + vi
            x = dx_int / xyscale + xorig
            dy_int = dy_int + read_varint(f)
            y = dy_int / xyscale + yorig
            if i_point < 10 or i_point > nb_points - 10:
                print(f"[{i_point + 1:d}] {x:.15f} {y:.15f}")

        print()


def read_tab_z(f, nb_geoms, tab_nb_points):
    dz_int = 0
    for i_part in range(nb_geoms):
        nb_points = tab_nb_points[i_part]
        for i_point in range(nb_points):
            dz_int = dz_int + read_varint(f)
            z = dz_int / zscale + zorig
            if i_point < 10 or i_point > nb_points - 10:
                print(f"[{i_point + 1:d}] z={z:.15f}")

        print()


def read_tab_m(f, nb_geoms, tab_nb_points):

    # 0x42 seems to be a special value to indicate absence of m array !
    if ord(f.read(1)) == 0x42:
        return
    f.seek(-1, 1)

    for i_part in range(nb_geoms):
        nb_points = tab_nb_points[i_part]
        for i_point in range(nb_points):
            if i_point == 0 and i_part == 0:
                vi = read_varint(f)
                m0 = vi / mscale + morig
                dm_int = 0
                print(f"[{i_point + 1:d}] m={m0:.15f}")
            else:
                dm_int = dm_int + read_varint(f)
                m = m0 + dm_int / mscale
                print(f"[{i_point + 1:d}] m={m:.15f}")

        print()


def field_type_to_str(type):
    if type == 0:
        return "int16"
    if type == 1:
        return "int32"
    if type == 2:
        return "float32"
    if type == 3:
        return "float64"
    if type == 4:
        return "string"
    if type == 5:
        return "datetime"
    if type == 6:
        return "objectid"
    if type == 7:
        return "geometry"
    if type == 8:
        return "binary"
    if type == 9:
        return "raster"
    if type == 10:
        return "UUID"
    if type == 11:
        return "UUID"
    if type == 12:
        return "XML"
    return "unknown"


def multipatch_part_type_to_str(type):
    if type == 0:
        return "triangle strip"
    if type == 1:
        return "triangle fan"
    if type == 2:
        return "outer ring"
    if type == 3:
        return "inner ring"
    if type == 4:
        return "first ring"
    if type == 5:
        return "ring"
    if type == 6:
        return "triangles"
    return "unknown"


# GDB_SystemCatalog is always table ID 1 in an ESRI File Geodatabase.
CATALOG_TABLE = "a00000001.gdbtable"
CATALOG_INDEX = "a00000001.gdbtablx"
RASTER_KINDS = ("ras", "aux", "blk", "bnd")


def read_system_catalog(gdb_dir: str) -> dict[int, str]:
    """Read 1-based {fid: name} entries from GDB_SystemCatalog in gdb_dir."""
    table_path = os.path.join(gdb_dir, CATALOG_TABLE)
    tablx_path = os.path.join(gdb_dir, CATALOG_INDEX)
    with open(tablx_path, "rb") as fx, open(table_path, "rb") as f:
        fx.seek(8, 0)
        nfeaturesx = read_int32(fx)
        size_tablx_offsets = read_int32(fx)
        catalog: dict[int, str] = {}
        for fid in range(nfeaturesx):
            fx.seek(16 + fid * size_tablx_offsets, 0)
            feature_offset = read_int32(fx)
            if feature_offset == 0:
                continue
            f.seek(feature_offset, 0)
            f.read(4)
            name = f.read(read_varuint(f)).decode("utf-8")
            catalog[fid + 1] = name
        return catalog


def infer_table_role(name: str, catalog_names: frozenset[str]) -> str:
    """Classify a catalog table name as system, raster component, footprint, or table."""
    if name.startswith("GDB_"):
        return "system"
    for kind in RASTER_KINDS:
        if (base := name.removeprefix(f"fras_{kind}_")) != name:
            return f"raster_{kind} ({base})"
    if f"fras_ras_{name}" in catalog_names:
        return f"raster_footprint ({name})"
    return "table"


def format_system_catalog(
    catalog: dict[int, str],
    table_file: str,
    on_disk: frozenset[str],
) -> str:
    """Format catalog identity for table_file and directory hex-ID match summary."""
    by_file = {f"a{fid:08x}.gdbtable": (fid, name) for fid, name in catalog.items()}
    matched = on_disk & by_file.keys()
    unmatched = on_disk - by_file.keys()
    lines = [f"table_file = {table_file}"]
    if (current := by_file.get(table_file)) is not None:
        fid, name = current
        role = infer_table_role(name, frozenset(catalog.values()))
        lines.extend(
            (
                f"catalog_id = {fid:d} (0x{fid:08x})",
                f"table_name = {name}",
                f"table_role = {role}",
            )
        )
    else:
        lines.append("table_in_catalog = 0")
    lines.append(f"matched_hex_ids = {len(matched):d}/{len(on_disk):d}")
    lines.append(f"unmatched_files = {len(unmatched):d}")
    return "\n".join(lines)


UNKNOWN_CRS_GUID = "{B286C06B-0879-11D2-AACA-00C04FA33C20}"
RASTER_TYPES = {0: "EXTERNAL", 1: "MANAGED", 2: "INLINE"}


class RasterField(NamedTuple):
    width: int
    crs_wkt_len_bytes: int
    crs_wkt: str
    raster_type: int


def format_raster_footprint(
    rows: list[dict],
    raster_field: RasterField | None,
    domain: tuple[float, float, float] | None,
) -> str:
    """Format verified footprint metadata for a raster dataset table."""
    lines: list[str] = []
    if raster_field is not None:
        lines.extend(
            (
                f"raster_width = {raster_field.width:d}",
                f"crs_wkt_len_bytes = {raster_field.crs_wkt_len_bytes:d}",
                f"crs_wkt_chars = {raster_field.crs_wkt_len_bytes // 2:d}",
                f"crs_wkt = {raster_field.crs_wkt}",
                f"unknown_crs = {raster_field.crs_wkt == UNKNOWN_CRS_GUID:d}",
                f"raster_type = {raster_field.raster_type:d} ({RASTER_TYPES.get(raster_field.raster_type, 'unknown')})",
            )
        )
    for row in rows:
        lines.extend((f"FID = {row['fid']:d}", f"raster_id = {row['raster_id']:d}"))
        if (bbox := row.get("bbox")) is not None:
            minx, miny, maxx, maxy = bbox
            w, h = maxx - minx, maxy - miny
            lines.extend((f"bbox_width = {w:f}", f"bbox_height = {h:f}"))
            if (length := row.get("FOOTPRINT_Length")) is not None:
                lines.append(
                    f"length_matches_perimeter = {math.isclose(length, 2 * (w + h), rel_tol=1e-9):d}"
                )
            if (area := row.get("FOOTPRINT_Area")) is not None:
                lines.append(
                    f"area_matches_bbox = {math.isclose(area, w * h, rel_tol=1e-9):d}"
                )
            if domain is not None:
                xorig_d, yorig_d, xyscale_d = domain
                p05, p95 = 0.05 * (2**53) / xyscale_d, 0.95 * (2**53) / xyscale_d
                expected = (
                    xorig_d + p05,
                    yorig_d + p05,
                    xorig_d + p95,
                    yorig_d + p95,
                )
                is_placeholder = all(
                    math.isclose(got, want, rel_tol=1e-9)
                    for got, want in zip(bbox, expected, strict=True)
                )
                lines.append(f"empty_domain_placeholder = {is_placeholder:d}")
    return "\n".join(lines)


if len(sys.argv) != 2:
    print("Usage: dump_gdbtable.py some_file.gdbtable")
    sys.exit(1)

if isinstance(sys.stdout, io.TextIOWrapper):
    sys.stdout.reconfigure(encoding="utf-8")

filename = sys.argv[1]
filenamex = filename[0:-1] + "x"
with (
    open(filenamex, "rb") as fx,
    open(f"{tempfile.gettempdir()}/binfile.bin", "wb") as binfile,
    open(filename, "rb") as f,
):
    fx.seek(8, 0)
    nfeaturesx = read_int32(fx)

    print("--------HEADER--------")
    print(f"nfeaturesx = {nfeaturesx:d}")

    size_tablx_offsets = read_int32(fx)
    print(f"size_tablx_offsets = {size_tablx_offsets:d}")
    f.seek(4, 0)
    nfeatures = read_int32(f)
    print(f"nfeatures = {nfeatures:d}")

    f.seek(32, 0)
    header_offset = read_int32(f)
    print(f"header_offset = {header_offset:d}")

    f.seek(header_offset, 0)
    header_length = read_int32(f)
    print(f"header_length = {header_length:d}")

    f.read(4)

    layer_geom_type = ord(f.read(1))
    print(f"layer_geom_type = {layer_geom_type:d}")
    if layer_geom_type == 0:
        print("no geometry (raster?)")
    if layer_geom_type == 1:
        print("point")
    if layer_geom_type == 2:
        print("multipoint")
    if layer_geom_type == 3:
        print("polyline")
    if layer_geom_type == 4:
        print("polygon")
    if layer_geom_type == 9:
        print("multipatch")

    # skip 3 bytes
    f.seek(3, 1)
    nfields = ord(f.read(1))
    nfields += ord(f.read(1)) * 256
    print(f"nfields = {nfields:d}")

    xorig = yorig = 0.0
    xyscale = None

    fields = []
    has_flags = False
    nullable_fields = 0
    raster_field: RasterField | None = None
    raster_rows = []

    print("\n------FIELD DEFINITIONS------")
    for i in range(nfields):
        fd = FieldDesc()
        # print(f.tell())

        print(f"\nField {i + 1}:")
        nbcar = ord(f.read(1))

        if False:
            # obsolete logic since we have discovered default values
            # PreNIS.gdb/a00000009.gdbtable has 0's after some fields !
            while nbcar == 0:
                print("skipping zero byte")
                nbcar = ord(f.read(1))

        print(f"nbcar = {nbcar:d}")
        name = ""
        for j in range(nbcar):
            name = name + chr(ord(f.read(1)))
            f.read(1)
        print(f"name = {name}")
        fd.name = name

        nbcar = ord(f.read(1))
        print(f"nbcar_alias = {nbcar:d}")
        alias = ""
        for j in range(nbcar):
            alias = alias + chr(ord(f.read(1)))
            f.read(1)
        print(f"alias = {alias}")
        fd.alias = alias

        type = ord(f.read(1))
        fd.type = type
        fd.nullable = True

        print(f"type = {type:d} ({field_type_to_str(type)})")
        # objectid
        if type == 6:
            print(f"magic1 = {ord(f.read(1)):d}")
            print(f"magic2 = {ord(f.read(1)):d}")
            fd.nullable = False

        # shape
        elif type == 7:
            magic1 = ord(f.read(1))  # 0
            flag = ord(f.read(1))  # 6 or 7
            if (flag & 1) == 0:
                fd.nullable = False

            print(f"magic1 = {magic1:d}")
            print(f"flag = {flag:d}")
            wkt_len = ord(f.read(1))
            wkt_len += ord(f.read(1)) * 256

            wkt = ""
            for j in range(wkt_len // 2):
                wkt = wkt + chr(ord(f.read(1)))
                f.read(1)
            print(f"wkt = {wkt}")

            magic3 = ord(f.read(1))
            print(f"magic3 = {magic3:d}")

            has_m = False
            has_z = False
            if magic3 == 5:
                has_z = True
            if magic3 == 7:
                has_m = True
                has_z = True

            xorig = read_float64(f)
            print(f"xorigin = {xorig:.15f}")
            yorig = read_float64(f)
            print(f"yorigin = {yorig:.15f}")
            xyscale = read_float64(f)
            print(f"xyscale = {xyscale:.15f}")
            if has_m:
                morig = read_float64(f)
                print(f"morigin = {morig:.15f}")
                mscale = read_float64(f)
                print(f"mscale = {mscale:.15f}")
            if has_z:
                zorig = read_float64(f)
                print(f"zorigin = {zorig:.15f}")
                zscale = read_float64(f)
                print(f"zscale = {zscale:.15f}")
            xytolerance = read_float64(f)
            print(f"xytolerance = {xytolerance:.15f}")
            if has_m:
                mtolerance = read_float64(f)
                print(f"mtolerance = {mtolerance:.15f}")
            if has_z:
                ztolerance = read_float64(f)
                print(f"ztolerance = {ztolerance:.15f}")

            xmin = read_float64(f)
            print(f"xmin = {xmin:.15f}")
            ymin = read_float64(f)
            print(f"ymin = {ymin:.15f}")
            xmax = read_float64(f)
            print(f"xmax = {xmax:.15f}")
            ymax = read_float64(f)
            print(f"ymax = {ymax:.15f}")

            cur_pos = f.tell()
            print(f"cur_pos = {cur_pos:d}")
            while True:
                read5 = f.read(5)
                if (
                    read5[0] != 0
                    or read5[1] not in (1, 2, 3)
                    or read5[2] != 0
                    or read5[3] != 0
                    or read5[4] != 0
                ):
                    f.seek(-5, 1)
                    print(read_float64(f))
                else:
                    for i in range(read5[1]):
                        print(read_float64(f))
                    break

        # string
        elif type == 4:
            width = read_int32(f)
            fd.width = width
            print(f"width = {width:d}")
            flag = ord(f.read(1))
            if (flag & 1) == 0:
                fd.nullable = False
            print(f"flag = {flag:d}")
            default_value_length = read_varuint(f)
            print(f"default_value_length = {default_value_length:d}")
            if (flag & 4) != 0 and default_value_length > 0:
                print(
                    f"default value: {f.read(default_value_length).decode('utf-8', errors='replace')}"
                )

        # binary
        elif type == 8:
            f.read(1)
            flag = ord(f.read(1))
            if (flag & 1) == 0:
                fd.nullable = False
            print(f"flag = {flag:d}")

        # raster
        elif type == 9:
            raster_width = ord(f.read(1))
            flag = ord(f.read(1))
            if (flag & 1) == 0:
                fd.nullable = False
            print(f"flag = {flag:d}")

            nbcar = ord(f.read(1))
            print(f"nbcar = {nbcar:d}")
            raster_column = ""
            for j in range(nbcar):
                raster_column = raster_column + chr(ord(f.read(1)))
                f.read(1)
            print(f"raster_column = {raster_column}")

            wkt_len = ord(f.read(1))
            wkt_len += ord(f.read(1)) * 256

            wkt_raw = f.read(wkt_len)
            wkt = "".join(chr(wkt_raw[2 * j]) for j in range(wkt_len // 2))
            print(f"wkt = {wkt}")

            # f.read(82)

            magic3 = ord(f.read(1))
            print(f"magic3 = {magic3:d}")

            if magic3 > 0:
                raster_has_m = False
                raster_has_z = False
                if magic3 == 5:
                    raster_has_z = True
                if magic3 == 7:
                    raster_has_m = True
                    raster_has_z = True

                raster_xorig = read_float64(f)
                print(f"xorigin = {raster_xorig:.15f}")
                raster_yorig = read_float64(f)
                print(f"yorigin = {raster_yorig:.15f}")
                raster_xyscale = read_float64(f)
                print(f"xyscale = {raster_xyscale:.15f}")
                if raster_has_m:
                    raster_morig = read_float64(f)
                    print(f"morigin = {raster_morig:.15f}")
                    raster_mscale = read_float64(f)
                    print(f"mscale = {raster_mscale:.15f}")
                if raster_has_z:
                    raster_zorig = read_float64(f)
                    print(f"zorigin = {raster_zorig:.15f}")
                    raster_zscale = read_float64(f)
                    print(f"zscale = {raster_zscale:.15f}")
                raster_xytolerance = read_float64(f)
                print(f"xytolerance = {raster_xytolerance:.15f}")
                if raster_has_m:
                    raster_mtolerance = read_float64(f)
                    print(f"mtolerance = {raster_mtolerance:.15f}")
                if raster_has_z:
                    raster_ztolerance = read_float64(f)
                    print(f"ztolerance = {raster_ztolerance:.15f}")

            raster_type = ord(f.read(1))
            print(raster_type)
            raster_field = RasterField(
                width=raster_width,
                crs_wkt_len_bytes=wkt_len,
                crs_wkt=wkt_raw.decode("utf-16le"),
                raster_type=raster_type,
            )

        # UUID or XML
        elif type == 11 or type == 10 or type == 12:
            width = ord(f.read(1))
            print(f"width = {width:d}")
            flag = ord(f.read(1))
            if (flag & 1) == 0:
                fd.nullable = False
            print(f"flag = {flag:d}")

        else:
            width = ord(f.read(1))
            print(f"width = {width:d}")
            flag = ord(f.read(1))
            if (flag & 1) == 0:
                fd.nullable = False
            print(f"flag = {flag:d}")
            default_value_length = ord(f.read(1))
            print(f"default_value_length = {default_value_length:d}")
            if (flag & 4) != 0:
                if type == 0 and default_value_length == 2:
                    print(f"default_value = {read_int16(f):d}")
                elif type == 1 and default_value_length == 4:
                    print(f"default_value = {read_int32(f):d}")
                elif type == 2 and default_value_length == 4:
                    print(f"default_value = {read_float32(f):f}")
                elif (
                    type == 3
                    and default_value_length == 8
                    or type == 5
                    and default_value_length == 8
                ):
                    print(f"default_value = {read_float64(f):f}")
                else:
                    f.read(default_value_length)

        if fd.nullable:
            has_flags = True
            nullable_fields = nullable_fields + 1
        print(f"nullable = {fd.nullable:d} ")

        if type != 6:
            fields.append(fd)

    print()

    print("------ROWS (FEATURES)------")
    for fid in range(nfeaturesx):
        # for fid in [29863]:
        # for fid in [31590]:

        fx.seek(16 + fid * size_tablx_offsets, 0)
        feature_offset = read_int32(fx)

        if feature_offset == 0:
            continue

        print()
        print(f"FID = {fid + 1:d}")
        print(f"feature_offset = {feature_offset:d}")

        f.seek(feature_offset, 0)

        blob_len = read_int32(f)
        print(f"blob_len = {blob_len:d}")

        if has_flags:
            flags = []
            nremainingflags = nullable_fields
            while nremainingflags > 0:
                flags.append(ord(f.read(1)))
                nremainingflags -= 8
            print(f"flags = {flags}")

        row = {"fid": fid + 1}
        ifield_for_flag_test = 0
        for ifield in range(len(fields)):
            if has_flags and fields[ifield].nullable:
                test = flags[ifield_for_flag_test >> 3] & (
                    1 << (ifield_for_flag_test % 8)
                )
                ifield_for_flag_test = ifield_for_flag_test + 1
                if test != 0:
                    print(f"Field: {fields[ifield].name} : NULL")
                    continue

            if fields[ifield].type == 0:
                val = read_int16(f)
                print(f"Field: {fields[ifield].name} : {val:d}")

            elif fields[ifield].type == 1:
                val = read_int32(f)
                print(f"Field: {fields[ifield].name} : {val:d}")

            elif fields[ifield].type == 2:
                val = read_float32(f)
                print(f"Field: {fields[ifield].name} : {val:f}")

            elif fields[ifield].type == 3:
                val = read_float64(f)
                print(f"Field: {fields[ifield].name} : {val:f}")
                if fields[ifield].name in ("FOOTPRINT_Length", "FOOTPRINT_Area"):
                    row[fields[ifield].name] = val

            elif fields[ifield].type == 4 or fields[ifield].type == 12:
                length = read_varuint(f)
                val = f.read(length)
                print(
                    f'Field: {fields[ifield].name} : "{val.decode("utf-8", errors="replace")}"'
                )

            elif fields[ifield].type == 5:
                val = read_float64(f)
                print(f"Field: {fields[ifield].name} : {val:f} days since 1899/12/30")

            elif fields[ifield].type == 8:
                length = read_varuint(f)
                val = f.read(length)
                print(
                    f'Field: {fields[ifield].name} : "{val.hex(" ")}" (len={length:d})'
                )

                # Put binary stuff in a file
                binfile.write(val)

            elif fields[ifield].type == 9:
                length = read_int32(f)
                # length = read_varuint(f)
                # val = f.read(length)
                val = ""
                print(f'Field: {fields[ifield].name} : "{val}" (len={length:d})')
                row["raster_id"] = length

            elif fields[ifield].type == 10 or fields[ifield].type == 11:
                val = f.read(16)
                print(f'Field: {fields[ifield].name} : "{val.hex()}"')

            elif fields[ifield].type == 7:
                geom_len = read_varuint(f)
                print(f"geom_len = {geom_len:d}")

                saved_offset = f.tell()

                geom_type = read_varuint(f)
                print(f"geom_type = {geom_type:d} --> {geom_type & 0xFF:d}")
                if geom_type == 1:
                    print("point")
                elif geom_type == 9:
                    print("pointz")
                elif geom_type == 8:
                    print("multipoint")
                elif geom_type == 18:
                    print("multipoint zm")
                elif geom_type == 20:
                    print("multipoint z")
                elif geom_type == 3:
                    print("polyline")
                elif geom_type == 10:
                    print("polyline z")
                elif geom_type == 13:
                    print("polyline zm")
                elif geom_type == 23:
                    print("polyline m")
                elif geom_type == 5:
                    print("polygon")
                elif geom_type == 19:
                    print("polygon z")
                # BikeInventory.gdb/a00000009.gdbtable, FID = 29864
                elif geom_type & 0xFF == 50:
                    print("generalpolyline")
                    if (geom_type & 0x80000000) != 0:
                        print(" has z")
                    if (geom_type & 0x40000000) != 0:
                        print(" has m")
                    if (geom_type & 0x20000000) != 0:
                        print(" has curves")
                # http://frap.cdf.ca.gov/data/frapgisdata-sw-cdfadmin13_1_download.php
                elif geom_type & 0xFF == 51:
                    print("generalpolygon")
                    if (geom_type & 0x80000000) != 0:
                        print(" has z")
                    if (geom_type & 0x40000000) != 0:
                        print(" has m")
                    if (geom_type & 0x20000000) != 0:
                        print(" has curves")
                # /home/even/FileGDB_API/samples/data/Shapes.gdb/a00000027.gdbtable
                elif geom_type & 0xFF == 54:
                    print("multipatch")
                    if (geom_type & 0x80000000) != 0:
                        print(" has z")
                    if (geom_type & 0x40000000) != 0:
                        print(" has m")
                else:
                    print("unhandled geom_type")

                if geom_type & 0xFF == 50:
                    nb_total_points = read_varuint(f)
                    print(f"nb_total_points: {nb_total_points:d}")

                    nb_geoms = read_varuint(f)
                    print(f"nb_geoms = {nb_geoms:d}")

                    # TODO ? Conditionnally or unconditionnally present ?
                    if (geom_type & 0x20000000) != 0:
                        nb_curves = read_varuint(f)
                        print(f"nb_curves: {nb_curves:d}")

                    read_bbox(f)
                    tab_nb_points = read_tab_nbpoints(f, nb_geoms, nb_total_points)
                    read_tab_xy(f, nb_geoms, tab_nb_points)

                    if (geom_type & 0x80000000) != 0:
                        read_tab_z(f, nb_geoms, tab_nb_points)

                    if (geom_type & 0x40000000) != 0:
                        read_tab_m(f, nb_geoms, tab_nb_points)

                    if (geom_type & 0x20000000) != 0:
                        print("curves:")
                        for i in range(nb_curves):
                            print(f"curve {i:d}:")
                            start_index = read_varuint(f)
                            curve_type = read_varuint(f)
                            print(f"start_index = {start_index:d}")
                            print(f"curve_type = {curve_type:d}")
                            if curve_type == 1:
                                print(" --> circular arc")
                                print(f"d1 = {read_float64(f):f}")
                                print(f"d2 = {read_float64(f):f}")
                                print(f"bits = {read_int32(f):d}")
                            elif curve_type == 2:
                                print(" --> line arc")
                                print("should not happen")
                            elif curve_type == 3:
                                print(" --> spiral arc")
                                print("undocumented")
                            elif curve_type == 4:
                                print(" --> bezier arc")
                                print(f"p0.x = {read_float64(f):f}")
                                print(f"p0.y = {read_float64(f):f}")
                                print(f"p1.x = {read_float64(f):f}")
                                print(f"p1.y = {read_float64(f):f}")
                            elif curve_type == 5:
                                print(" --> elliptic arc")
                                print(f"p0.x = {read_float64(f):f}")
                                print(f"p0.y = {read_float64(f):f}")
                                print(f"p1.x = {read_float64(f):f}")
                                print(f"p1.y = {read_float64(f):f}")
                                print(f"rotation or fromv = {read_float64(f):f}")
                                print(f"semimajor = {read_float64(f):f}")
                                print(
                                    f"minormajorratio or deltav = {read_float64(f):f}"
                                )
                                print(f"bits = {read_int32(f):d}")
                            else:
                                print("unexpected value")

                if geom_type & 0xFF == 51:
                    nb_total_points = read_varuint(f)
                    print(f"nb_total_points: {nb_total_points:d}")

                    nb_geoms = read_varuint(f)
                    print(f"nb_geoms: {nb_geoms:d}")

                    # TODO ? Conditionnally or unconditionnally present ?
                    if (geom_type & 0x20000000) != 0:
                        nb_curves = read_varuint(f)
                        print(f"nb_curves: {nb_curves:d}")

                    read_bbox(f)
                    tab_nb_points = read_tab_nbpoints(f, nb_geoms, nb_total_points)
                    read_tab_xy(f, nb_geoms, tab_nb_points)

                    if (geom_type & 0x80000000) != 0:
                        read_tab_z(f, nb_geoms, tab_nb_points)

                    if (geom_type & 0x40000000) != 0:
                        read_tab_m(f, nb_geoms, tab_nb_points)

                    # print("actual_length = %d vs %d" % (f.tell() - saved_offset, geom_len))

                if geom_type & 0xFF == 54:
                    nb_total_points = read_varuint(f)
                    print(f"nb_total_points: {nb_total_points:d}")

                    # what's that ???
                    magic = read_varuint(f)
                    print(f"magic = {magic:d}")

                    nb_geoms = read_varuint(f)
                    print(f"nb_geoms: {nb_geoms:d}")

                    read_bbox(f)
                    tab_nb_points = read_tab_nbpoints(f, nb_geoms, nb_total_points)

                    subgeomtype = []
                    for i_part in range(nb_geoms):
                        type = read_varuint(f)
                        # only keep lower 4 bits. See extended-shapefile-format.pdf
                        # page 8. Above bits are for priority, material index
                        type = type & 0xF
                        print(
                            f"type[{i_part:d}] = {type:d} ({multipatch_part_type_to_str(type)})"
                        )
                        subgeomtype.append(type)

                    read_tab_xy(f, nb_geoms, tab_nb_points)

                    if (geom_type & 0x80000000) != 0:
                        read_tab_z(f, nb_geoms, tab_nb_points)

                    if (geom_type & 0x40000000) != 0:
                        read_tab_m(f, nb_geoms, tab_nb_points)

                    # print("actual_length = %d vs %d" % (f.tell() - saved_offset, geom_len))

                if geom_type == 8 or geom_type == 18 or geom_type == 20:
                    nb_total_points = read_varuint(f)
                    print(f"nb_total_points: {nb_total_points:d}")

                    read_bbox(f)

                    dx_int = dy_int = 0
                    for i in range(nb_total_points):
                        vi = read_varint(f)
                        dx_int = dx_int + vi
                        x = dx_int / xyscale + xorig
                        vi = read_varint(f)
                        dy_int = dy_int + vi
                        y = dy_int / xyscale + yorig
                        print(f"[{i:d}] x={x:.15f} y={y:.15f}")

                    if geom_type == 18 or geom_type == 20:
                        dz_int = 0
                        for i in range(nb_total_points):
                            vi = read_varint(f)
                            dz_int = dz_int + vi
                            z = dz_int / zscale + zorig
                            print(f"[{i:d}] z={z:.15f}")

                if geom_type == 1:
                    vi = read_varuint(f) - 1
                    x0 = vi / xyscale + xorig
                    vi = read_varuint(f) - 1
                    y0 = vi / xyscale + yorig
                    print(f"{x0:.15f} {y0:.15f}")

                if geom_type == 9:
                    vi = read_varuint(f) - 1
                    x0 = vi / xyscale + xorig
                    vi = read_varuint(f) - 1
                    y0 = vi / xyscale + yorig
                    vi = read_varuint(f) - 1
                    z0 = vi / zscale + zorig
                    print(f"{x0:.15f} {y0:.15f} {z0:.15f}")

                if (
                    geom_type == 3
                    or geom_type == 5
                    or geom_type == 10
                    or geom_type == 13
                    or geom_type == 23
                    or geom_type == 19
                ):
                    nb_total_points = read_varuint(f)
                    print(f"nb_total_points: {nb_total_points:d}")
                    nb_geoms = read_varuint(f)
                    print(f"nb_geoms: {nb_geoms:d}")

                    row["bbox"] = read_bbox(f)
                    tab_nb_points = read_tab_nbpoints(f, nb_geoms, nb_total_points)
                    read_tab_xy(f, nb_geoms, tab_nb_points)

                    # z
                    if geom_type == 10 or geom_type == 13 or geom_type == 19:
                        read_tab_z(f, nb_geoms, tab_nb_points)

                    print(f"cur_offset = {f.tell():d}")

                f.seek(saved_offset + geom_len, 0)

            else:
                print(f"unhandled type : {fields[ifield].type:d}")

        if "raster_id" in row:
            raster_rows.append(row)

    gdb_dir = os.path.dirname(filename) or "."
    dir_entries = frozenset(os.listdir(gdb_dir))
    if CATALOG_TABLE in dir_entries and CATALOG_INDEX in dir_entries:
        catalog = read_system_catalog(gdb_dir)
        on_disk = frozenset(name for name in dir_entries if name.endswith(".gdbtable"))
        print()
        print("------SYSTEM CATALOG------")
        print(format_system_catalog(catalog, os.path.basename(filename), on_disk))

    if raster_rows or raster_field is not None:
        domain = (xorig, yorig, xyscale) if xyscale is not None else None
        print()
        print("------RASTER FOOTPRINT------")
        print(format_raster_footprint(raster_rows, raster_field, domain))
