# MIU1 / MBC1 XDF region evidence — file extents only

[V] Read-only XML inspection of three authorized vendor-mirror archives.
Archive and member SHA256, exact member names, titles, internal versions and
region attributes are recorded in `miu-xdf-regions.json`. These XML files have
no PE sections or executable VAs. Their evidence locations are
`/XDFFORMAT/XDFHEADER/REGION` and `BASEOFFSET`.

Exact geometry-definition text (attribute order as supplied):

**MIU1_CM081701_22A3GS14_V0.03.xdf**, title `MIU1 CM081701 22A3GS14`:

```xml
<BASEOFFSET offset="0" subtract="0" />
<REGION type="0xFFFFFFFF" startaddress="0x0" size="0x50000" regionflags="0x0" name="Binary File" desc="This region describes the bin file edited by this XDF" />
```

[C] Archive/member filename says V0.03, but internal `fileversion` is `0.02`.
The defined file extent is 00000..4ffff inclusive. This is consistent with the
MIU writer candidate's 50000-byte file-length path at VA 4057c3..405805 and its
last transfer byte at file offset 4ffff. It does **not** independently prove
that this writer applies to CM081701/22A3GS14, that the file offset is a physical
ECU address, or that an ECU accepts the image or session.

**MBC1_BMW_C600_V1.01.xdf**, title `BMW MBC1 00268L63/8543645`:

```xml
<BASEOFFSET offset="0" subtract="0" />
<REGION type="0xFFFFFFFF" startaddress="0x0" size="0x80000" regionflags="0x0" name="Binary File" desc="This region describes the bin file edited by this XDF" />
```

**MBC1_Nuda_900_V1.00.xdf**, title `Husqvarna MBC1 `:

```xml
<BASEOFFSET offset="0" subtract="0" />
<REGION type="0xFFFFFFFF" startaddress="0x0" size="0x80000" regioncolor="0x0" regionflags="0x0" name="Binary File" desc="This region describes the bin file edited by this XDF" />
```

Both define binary-file extent 00000..7ffff inclusive. Their descriptions both
say addresses are based on BIN `00268L63/8543645`; they are therefore **not two
independent firmware confirmations**, nor two demonstrated accepted reads.
The MBC1 files also contain category label `IAW MUI3g`; an editor category is
not a reliable ECU applicability classifier.

These are separate definition artifacts in the same authorized distribution,
not a captured read, stock BIN, programming transaction, physical memory map,
erase geometry or security proof. No checksum range, session, accepted block
sequence, erase unit or key algorithm is derived from these region sizes.
MIU1/MBC1 completion remains unconfirmed. The three previously listed XDF
leads are now inspected for their header region definitions, not exhaustively
reverse-engineered table by table.
