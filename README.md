File Geodatabase Raster Specification
=====================================
This is an ongoing attempt to decipher the storage format for rasters' in an ESRI File Geodatabase.

Test Data
==========

``empty.gdb`` - empty geodatabase, what gets created when creating an new geodatbase through arccatalog
``empty_raster.gdb`` - same as above but with an empty raster added. The raster has a cell size of 5m, EPSG:27700 and no compression.

Raster Files
============
The following files are present in ``empty_raster.gdb`` but not ``empty.gdb``

|Name|Empty size|
|:---:|:-------:|
|a0000000a.gdbtable| 280  |
|a0000000b.gdbtable |138  |
|a0000000c.gdbtable |225  |
|a0000000d.gdbtable |598 |
|a00000009.gdbtable |2195 |
|a0000000c.blk_key_index.atx |4118 |
|a0000000c.col_index.atx |4118 |
|a0000000c.row_index.atx |4118 |
|a0000000c.band_index.atx |4118 |
|a0000000a.gdbindexes| 70  |
|a0000000b.gdbindexes| 66 |
|a0000000c.gdbindexes| 308 |
|a0000000d.gdbindexes| 86   |
|a00000009.gdbindexes| 112 |
|a00000009.gdbtablx |5152 |
|a0000000a.gdbtablx |5152 |
|a0000000b.gdbtablx |32 |
|a0000000c.gdbtablx |32  |
|a0000000d.gdbtablx |5152 |
|a00000009.spx| 4118 |

The above files are therefore the set of tables for a single raster.

Adding new rasters to the same GDB causes another set of 5 tables (each table has a .gdbtable, .gdbindexe and .gdbtablx) to be created.
In the test GDBs, each `.gdbtable` filename is `a{FID:08x}.gdbtable` from its 1-based row `FID` in `a00000001.gdbtable` (`GDB_SystemCatalog`) in lowercase hex (IDs 1–9 end in digits; 10–13 end in `a`–`d`).
In all three test GDBs, `FID = 8` (`GDB_ReplicaLog`) has `FileFormat = 2` and no `a00000008.gdbtable` on disk, while every other catalog entry has `FileFormat = 0` and a corresponding `.gdbtable` file.
In `GDB_SystemCatalog`, a raster `<name>`'s 5 tables are named `<name>` (`a00000009`), `fras_ras_<name>` (`a0000000a`), `fras_aux_<name>` (`a0000000b`), `fras_blk_<name>` (`a0000000c`), and `fras_bnd_<name>` (`a0000000d`).

The .gdbtable containing the actual pixel data shares the same name as the .blk_key_index.atx/.col_index.atx/.row_index.atx/.band_index.atx files, which
appear once per dataset.

Table Files
===========

From the above references, the `dump_gdb.py` tool created for the FGDB vector reverse engineering and by creating small rasters with tiny changes,
we can deduce structure/heirarchy of the .gdbtable files (these files contain the actual data).

a0000000a.gdbtable - Business Table/Raster Table
-------------------
Fields:

- `raster_id` Primary key of the raster table 
- `raster_flags`'bit map set according to characteristics of stored image'
- `description`? presuambly can store a string description
- `storage_def` Binary field, perhaps whether it is a managed raster, moasiac, 'raster as attribute'?

a0000000b.gdbtable - Raster Auxilliary Table
-------------------


Fields:

- `rasterband_id` 
    Foriegn key to the Raster Band tables' primary key.
    
- `type`
    'Bit map set according to the characteristics of data store in the object column'
    
- `object`
    ?? binary blob. Perhaps for statistics/colour maps


a0000000c.gdbtable - Raster Block Table
-------------------

Fields:

- `rasterband_id`
- `rrd_factor`
    'Reduced resolution dataset factor', determines position of the raster band block within the resolution pyramid. 0 For highest resolution
- `row_nbr`
    The block's row number
- `col_nbr`
    The blocks' column number
- `block_data`
    the pixel data for this block. Binary blob. Appears to have some form of header (?) before the actual data
- `block_key`

a0000000d.gdbtable - Raster Band Table
-------------------


Fields:

- `rasterband_id`
    The primary key of the raster band table that uniquely identifies each raster band
- `sequence_nbr`
    An optional sequential number that can be combined with the raster_id as a composite key as a second way to uniquely identify the raster band
- `raster_id`
    The foreign key reference to the raster tables primary key Uniquely identifies the raster band when combined with the sequence_nbr as a composite key
- `name`
    The name of the raster band
- `band_flags`
    A bit map set according to the characteristics of the raster band
- `band_width`
    The pixel width of the band
- `band_height`
    The pixel height of the band
- `band_types`
    A bitmap band compression data
- `block_width`
    The pixel width of the band's tiles
- `block_height`
    The pixel height of the band's tiles
- `block_origin_x`
    The left-most pixel
- `block_origin_y`
    The bottom-most pixel
- `eminx`
    The band's minimum X coordinate
- `eminy` 
    The band's minimum Y coordinate
- `emaxx`
    The band's maximum X coordinate
- `emaxy`
    The band's maximum Y coordinate
- `cdate`
    The creation date
- `mdate`
    The last modification date
- `srid`
    Some identifier for the SRID code. It is *not* EPSG


a00000009.gdbtable - Raster Dataset / Footprint Table
-------------------
Named `<name>` in `GDB_SystemCatalog`; a polygon feature table (`layer_geom_type = 4`, indexed by `a00000009.spx`) linking the raster footprint to `a0000000a.gdbtable` (`fras_ras_<name>`).

Fields:

- `OID`
    Primary key (`objectid`).
- `RASTER`
    Raster field (`type = 9`). Its field definition stores the CRS WKT and spatial domain (see byte layout below); for managed rasters (`raster_type = 1`), the row payload is a 4-byte `int32` `raster_id` (`1`, matching `FID = 1` in `a0000000a.gdbtable`).
- `FOOTPRINT`
    Polygon geometry (`type = 7`, 5-vertex closed rectangle) for the raster's outer bounding box. In `all_ones.gdb` this spans outer pixel edges (`[-0.5, 4.5] × [-4.5, 0.5]`, `5 × 5`), whereas `empty_raster.gdb` stores a placeholder square spanning `5%`–`95%` of the 53-bit XY integer domain.
- `FOOTPRINT_Length`
    Perimeter of the `FOOTPRINT` polygon (`2 * (width + height)`).
- `FOOTPRINT_Area`
    Area of the `FOOTPRINT` polygon (`width * height`).

#### `RASTER` field definition byte layout (`type = 9`)

| Field               | Size          | Encoding                      | Value / Meaning                                            |
| ------------------- | ------------- | ----------------------------- | ---------------------------------------------------------- |
| Field name          | `1 + 2*N`     | `uint8` char count + UTF-16LE | `"RASTER"` (`N = 6`)                                       |
| Field alias         | `1 + 2*M`     | `uint8` char count + UTF-16LE | `""` (`M = 0`)                                             |
| `type`              | `1`           | `uint8`                       | `9` (raster)                                               |
| `width`             | `1`           | `uint8`                       | `0`                                                        |
| `flag`              | `1`           | `uint8`                       | `5` (bit 0 = nullable) (1)                                 |
| `raster_column`     | `1 + 2*K`     | `uint8` char count + UTF-16LE | `"Raster Column"` (`K = 13`)                               |
| `crs_wkt_len`       | `2`           | `uint16` LE                   | Length of `crs_wkt` in **bytes** (not characters)          |
| `crs_wkt`           | `crs_wkt_len` | UTF-16LE                      | CRS WKT (`crs_wkt_len // 2` code units, no BOM/NUL)        |
| `magic3`            | `1`           | `uint8`                       | Domain/tolerance flag (`1` = XY, `7` = XY+M+Z) (2)         |
| Domain & tolerances | `32` / `80`   | `float64` LE                  | Spatial origins, scales, tolerances (`4`/`10` doubles) (2) |
| `raster_type`       | `1`           | `uint8`                       | `1` (`MANAGED`) in both test GDBs (3)                      |

In `empty_raster.gdb`, `crs_wkt_len = 834` bytes (`417` chars) storing `PROJCS["British_National_Grid",...]` (`magic3 = 7`). In `all_ones.gdb`, `crs_wkt_len = 76` bytes (`38` chars) storing `{B286C06B-0879-11D2-AACA-00C04FA33C20}` (ESRI's `UnknownCoordinateSystem` GUID, `magic3 = 1`).

Fixture caveats:
- (1) `flag`: bit 0 = nullable per `dump_gdb.py` (consistent with row 1's null bitmap); non-nullable (`flag & 1 == 0`) and bit 2 (`4`) are not verified by a fixture here.
- (2) `magic3` / domain & tolerances: only `1` (`4` doubles / `32` B, XY) and `7` (`10` doubles / `80` B, XY+M+Z) are observed in the fixtures; `0` (`0` B) and `5` (`7` doubles / `56` B, XY+Z) are from `dump_gdb.py`.
- (3) `raster_type`: per GDAL `OpenFileGDB` (`ogr/ogrsf_frmts/openfilegdb/filegdbtable.cpp`, `FileGDBRasterField::Type`), `0` = `EXTERNAL`, `1` = `MANAGED` (4-byte `int32` `raster_id` row payload), `2` = `INLINE` (`0` and `2` use a `varuint`-prefixed row payload); only `1` is observed in these fixtures.


References
===========
This work has largely been pieced together by the amazing work done here: https://github.com/rouault/dump_gdbtable
and various documentation snippets published by ESRI.

This page in particular gives an interesting snippet:
http://desktop.arcgis.com/en/arcmap/10.3/manage-data/raster-and-images/how-raster-data-is-stored-and-managed.htm

'The storage model of the file geodatabases is a hybrid of the enterprise geodatabase and the personal geodatabase'.
The Enterprise Geodatabase (ArcSDE) schema is fairly well documented here:
http://edndoc.esri.com/arcsde/9.2/concepts/rasters/dbschema/dbschema_diagram.htm

The personal geodatbaase is an MS Access database, so the schema can be inspected in MSAccess.

https://blogs.esri.com/esri/arcgis/2010/03/15/the-simplified-geodatabase-schema-in-arcgis-10/
http://edndoc.esri.com/arcsde/9.2/concepts/rasters/dbschema/dbschema_diagram.htm
http://help.arcgis.com/EN/ArcGISDesktop/10.0/Help/index.html#//009t0000002z000000
https://github.com/rouault/dump_gdbtable/wiki/FGDB-Spec
