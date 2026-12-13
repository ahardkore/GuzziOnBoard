# Rexxer PWG III — installer extraction

`SetupRexxer-EVO-User.exe` is an Inno Setup **5.4.2** installer for **PWG III**
(the ProgrammersWorkshop "PWG" suite), Rexxer's EVO user edition. This page
records what the payload contains and what was verified from its bytes — it is
installer forensics, not a description of any live service.

**Provenance.** `SetupRexxer-EVO-User.exe`, 2,556,112 bytes, SHA-256
`0b1b33d5…9c0e`. Extracted with `scripts/extract_inno5_installer.py`; 28 `zlb`
blocks, 27 decode to 21 managed .NET assemblies and 5 text resources.
`PWGChecksum.dll` is block 008, 11,782 bytes, SHA-256
`d9cb83383923f0be4a75c19f445b5dc844d065bd455552c4d43b135f90d86cd3`, PDB path
`D:\Source\PWGIII\PWGChecksum\obj\x86\Release\PWGChecksum.pdb`.

## Correction — the previous family table was not the DLL's

This page previously carried a 108-name table (with prose claiming 84) and
called the discrepancy "unresolved". It is now resolved, and the answer is that
**the table was not read from this DLL at all**. Checking all 109 backticked
`get_*` names in that table against the managed metadata of the shipped
`PWGChecksum.dll`:

| | count |
| --- | ---: |
| getters actually declared in the DLL | **83** |
| names the old table claimed | 109 |
| claimed names that exist in the DLL | **0** |
| real getters that were missing from the old table | **83** |

The old table's names (`get_bosch_motronic_5.2`, `get_marelli_4aa`,
`get_marelli_4mj`, `get_siemens_simos_3.1`, …) do not appear anywhere in the
payload. The real names have no dots and a different vocabulary
(`get_bosch_edc15_vag`, `get_marelli_iaw7SM`, `get_siemens_ms41`, …). Whatever
the old table was, it was not this installer's export list, and it was shipped
to the workspace UI as if it were. It has been replaced with the measured
census below.

## The measured census — 88 methods, 83 of them getters

`PWGCHECKSUM.CKS` declares **88 methods**: 83 `get_<family>` getters, plus
`CalcolaChecksum`, `SetDLLPath`, `SetDLLPath_DS`, and two constructors.
`CalcolaChecksum` is a single `switch` over 83 `call` edges — every getter is a
dispatch target, so the census is the dispatch table, not a string scan.

| Vendor | Families |
| --- | --- |
| Bosch | `get_bosch_edc15`, `get_bosch_edc15_vag`, `get_bosch_edc15_dde3`, `get_bosch_edc15_fal`, `get_bosch_edc15_jeep`, `get_bosch_edc15_mercedes`, `get_bosch_edc16`, `get_bosch_edc16_bmw`, `get_bosch_edc16_plus_bmw`, `get_bosch_edc17`, `get_bosch_edc17_bmw`, `get_bosch_edc17_land_rover`, `get_bosch_edc17_volvo`, `get_bosch_dme7_1_bmw`, `get_bosch_me7_2_porsche`, `get_bosch_me7_3_2_ferrari`, `get_bosch_me7_8_porsche`, `get_bosch_me7_8_2_porsche`, `get_bosch_me7_9_10_fal`, `get_bosch_me7_x_vag`, `get_bosch_me9_2_bmw`, `get_bosch_me9_x_opel`, `get_bosch_me17_8_3_jaguar_landrover`, `get_bosch_med9_1_5_vag`, `get_bosch_med9_5_vag`, `get_bosch_med9_6_1_ferrari`, `get_bosch_med17_ducati`, `get_bosch_med17_ford`, `get_bosch_medv17x_psa_vag`, `get_bosch_medv17x_vag_tprot`, `get_bosch_mev1746_bmw`, `get_bosch_mss60_65_bmw`, `get_bosch_mss70_msv70_bmw`, `get_bosch_msv80_msd80_bmw`, `get_bosch_mv946_bmw`, `get_bosch_bmsk` |
| Marelli | `get_marelli_iaw15M`, `get_marelli_iaw5SM`, `get_marelli_iaw7SM`, `get_marelli_8gxx`, `get_marelli_mjd`, `get_marelli_mj8DF` |
| Siemens | `get_siemens_ms41`, `get_siemens_ms42`, `get_siemens_ms43`, `get_siemens_ms45`, `get_siemens_ms46`, `get_siemens_mss50_52_54`, `get_siemens_sid201`, `get_siemens_sid208`, `get_siemens_sid802_sid804_sid901_ford`, `get_siemens_simos10_vag`, `get_siemens_simos12_simos18_vag`, `get_siemens_sdi3`, `get_siemens_ppd_vag` |
| Continental / VDO | `get_continental_M3C_ducati`, `get_continental_sdi6_7_8_9_porsche`, `get_continental_sid902_ford`, `get_continental_ems24xx_ford`, `get_continental_5wy8_ford`, `get_continental_sim2k_24x_kia` |
| Denso | `get_denso_toyota`, `get_denso_sh705x_denso`, `get_denso_necnbd_toyota`, `get_denso_land_rover`, `get_denso_opel`, `get_denso_mitsubishi`, `get_denso_vea_volvo`, `get_mazda_denso` |
| Delphi | `get_delphi_dcm_3_5_ford`, `get_delphi_dcm6_2_vag` |
| Delco | `get_delco_exx_opel`, `get_delco_e98_opel` |
| Melco | `get_melco_ducati` |
| Eldor | `get_eldor_mvagusta` |
| Visteon | `get_visteon_dcu102` |
| MEMS | `get_mems_td5` |
| Trionic | `get_trionic_78_saab` |
| KTM | `get_KTM` |
| Triumph | `get_triumph_all` |
| Ford | `get_eecv6_ford` |
| Lotus | `get_efi_lotus` |
| John Deere | `get_phoenix_john_deere` |

## The two that matter here: `iaw7SM` and `iaw5SM`

The census contains `get_marelli_iaw7SM` and `get_marelli_iaw5SM` — the exact
two Marelli families GuzziOnBoard computes program-frame checksums for. That is
a real corroboration of the family split this project already implements, and it
was previously invisible because the old table listed neither.

It is worth being precise about what it does **not** buy:

* Every one of the 83 getters has `il_size = 0`. They are `extern` P/Invoke
  properties — the dispatcher is in IL, the arithmetic is not.
* The single native import is **`Cktrl.dll`**, and `Cktrl.dll` is **not in this
  installer**. `SetDLLPath` / `SetDLLPath_DS` only point the loader at it.
* So Dimsport's own checksum length is supplied *to* the native layer, not
  derived here. The suite's only region-length symbol is the flat token
  `CKS_LENGHT`, alongside `Errore checksum` / `Verifica checksum in corso...`
  and `get_IDS_VERIFY_CKS` / `get_ERR_CKS`.

The 7SM and 5SM regions in `guzzionboard/xdfs/checksum_regions.json` remain
this project's own derivations. Nothing in this Installer supplies them, and
no `get_<ecu>` here was ever executed.

## Access control is a remote call, not a local algorithm

PWG III does have a seed/key unlock, and it is **not** implemented locally.
`PWGService.dll` and its generated `PWGService.XmlSerializers.dll` carry an
ASMX/SOAP service reference (`PWGService.ServiceReference.pwg3service`) pointed
at `http://www.alientech.to/`. Three operations are the access control:

```
Int64 getseed()                                   // fetch the ECU seed
Int32 auth(System.String, Byte[])                 // submit the key
UInt32 unlock(System.String, UInt32, Byte[])      // unlock the ECU
```

They sit beside the licence and credit operations (`get_lic`, `assign_lic`,
`trasfer_credit`, `get_cred_pro`, `get_cred_coder`, `generate_cfg_coder`). The
tool asks the vendor for a key; it does not compute one. That is a licence
boundary, not a technical one, and it is stated here as a fact about the
architecture rather than as a gap in this project's capability.

## What ships

The payload also carries `PWGCommand.dll` (the transport: `HidLibrary` USB HID,
section-based transfer guarded by CRC32, with `ERR_CKS` / `ERR_CRC` /
`SECTION_MISMATCH` / `SECTION_NOT_SUPPORTED_FOR_WRITE` outcomes), `PWGUser.exe`,
`PWGResources.dll`, `PWGCommonResources.dll`, ten satellite resource
assemblies, `Updater.exe`, and Italian/English language tables.

Rexxer's own subsystem names, from `PWGCommand`'s metadata:

```
PWGCOMMAND  PWGSERVICE  PWGSTRUCTURE  PWGTEMPLATE  PWGDATALOGGING
PWGBACKUPDEFS  PWGVEHICLELIST  PWGTYPE  PWGU  PWGIII
```

**`PWGECUInterface.dll` does not appear anywhere in the installer**, in the
payload or the extracted tree. `Cktrl.dll` appears exactly once, as an import
string inside `PWGChecksum.dll` itself — it is not shipped, so it is expected to
arrive by another route.

## Limits

* The census is metadata, not behaviour. No `get_<ecu>` was called, and whether
  any computes a correct checksum for its ECU is still open — that question lives
  in `docs/CHECKSUM_PLUGINS.md` and is not settled by an inventory.
* Blocks 2, 3, 5 and 6 of the container are truncated mid-stream and decode to
  partial assemblies; every fact above comes from blocks 008 (checksum),
  007 (command), 009 (resources), 010 (service), 012 (serializers) and 002,
  all of which decode completely.
* Nothing here is integrated into a reader, writer or protocol. `iaw7SM` being
  *named* changes no number in `tune_readiness.readiness_report()`.
