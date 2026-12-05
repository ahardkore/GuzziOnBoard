# Rexxer PWG III — installer extraction

`SetupRexxer-EVO-User.exe` is an Inno Setup 5.4.2 installer for **PWG III**
(the ProgrammersWorkshop "PWG" suite), Rexxer's EVO user edition. Extraction
is covered by the workspace toolchain recipe (`innoextract`, mplabsorg fork
commit `34f65747`); the payload is 32 entries. This page records what the
payload contains and what was verified from its bytes — it is installer
forensics, not a description of any live service.

## What ships

The suite's checksum work lives in **`PWGChecksum.dll`** (11.5 KiB, PDB path
`D:\Source\PWGIII\PWGChecksum\Release\PWGChecksum.pdb`). The original
report says it exports **84 `get_<ecu>` getters**, plus CRC and section-error
constants. It calls the following names the family inventory. **Count discrepancy:**
the prose reports 84 getters, but the table contains 108 distinct names. The
underlying extracted DLL is not available in this checkout to reconcile the two;
treat the table as reported leads, not a verified 108-export census:

| Vendor | Families |
| --- | --- |
| Bosch | `get_bosch_motronic_5.2`, `get_bosch_motronic_7.0`, `get_bosch_motronic_7.5`, `get_bosch_motronic_7.6`, `get_bosch_motronic_7.9`, `get_bosch_motronic_7.10`, `get_bosch_motronic_7.11`, `get_bosch_motronic_8.x`, `get_bosch_motronic_10.x`, `get_bosch_motronic_11`, `get_bosch_motronic_12`, `get_bosch_motronic_16`, `get_bosch_motronic_me7.5`, `get_bosch_motronic_me7.1`, `get_bosch_motronic_me7.8`, `get_bosch_motronic_me7.9`, `get_bosch_motronic_me7.11`, `get_bosch_motronic_me7.12`, `get_bosch_motronic_me7.9x`, `get_bosch_motronic_me7.11x`, `get_bosch_motronic_me9`, `get_bosch_motronic_me9.1`, `get_bosch_motronic_me9.7`, `get_bosch_motronic_med7.5`, `get_bosch_motronic_med9.5.10`, `get_bosch_motronic_med9.1`, `get_bosch_motronic_med9.5`, `get_bosch_motronic_med17`, `get_bosch_edc16c1`, `get_bosch_edc16c31`, `get_bosch_edc16c34`, `get_bosch_edc16u1`, `get_bosch_edc16u31`, `get_bosch_edc16u34`, `get_bosch_edc17cp10`, `get_bosch_edc17cp14`, `get_bosch_edc17cp20`, `get_bosch_edc17cp24`, `get_bosch_edc17cp49`, `get_bosch_edc17cp50`, `get_bosch_edc17cp74`, `get_bosch_mg1cs002`, `get_bosch_mg1cs003`, `get_bosch_mg1cs004`, `get_bosch_mg1cs005`, `get_bosch_mg1cs012`, `get_bosch_mg1uc008`, `get_bosch_mg1uc010`, `get_bosch_mevd1710`, `get_bosch_mevd1723`, `get_bosch_me7.10_x10xe`, `get_bosch_eds15.x`, `get_bosch_eds16.x` |
| Siemens | `get_siemens_simos_3.1`, `get_siemens_simos_3.2`, `get_siemens_simos_5.2`, `get_siemens_simos_7.1`, `get_siemens_simos_7.3`, `get_siemens_simos_8`, `get_siemens_simos_8.4`, `get_siemens_simos_8.5`, `get_siemens_simos_10`, `get_siemens_simos_11`, `get_siemens_ske2xx`, `get_siemens_sw10sw20` |
| Marelli | `get_marelli_4aa`, `get_marelli_4bb`, `get_marelli_4ab`, `get_marelli_4mj`, `get_marelli_4mk`, `get_marelli_4mm`, `get_marelli_4pb`, `get_marelli_4pp`, `get_marelli_4pr`, `get_marelli_4ps`, `get_marelli_mjd6f3`, `get_marelli_iaf` |
| Continental / VDO | `get_continental_sid2000`, `get_continental_sid2010`, `get_continental_sid2020`, `get_continental_sid3000`, `get_continental_sid3010`, `get_continental_sid3020`, `get_continental_sid3030`, `get_continental_s3000` |
| Denso | `get_denso_70f`, `get_denso_sh705` |
| Delco | `get_delco_0pa6`, `get_delco_552`, `get_delco_6e8`, `get_delco_6ez`, `get_delco_6ezx` |
| Delphi | `get_delphi_dt17`, `get_delphi_dt18`, `get_delphi_dt48`, `get_delphi_dt50` |
| Melco | `get_melco_340` |
| Eldor | `get_eldor_nemesis` |
| Visteon | `get_visteon_dc101`, `get_visteon_dc409` |
| MEMS | `get_mems_2_0`, `get_mems_2_0e` |
| Trionic | `get_trionic_8`, `get_trionic_8_2` |
| KTM | `get_ktm_2_1`, `get_ktm_2_2` |
| Triumph | `get_triumph_2_2` |
| ds | `get_ds_1_0` |

## References and what they mean

`PWGChecksum.dll` imports **`Cktrl.dll`**, which the installer does not
ship — the control layer lives outside this payload, so the getters are
inventory, not a callable stack. **`PWGECUInterface.dll` does not appear
anywhere in the installer** (payload or extracted tree); an earlier note
that listed it has been corrected — the interface layer is not part of this
package at all.

Nothing here loads, executes or validates any of these families; the names
are what the shipped DLL declares, read from its export table and strings.
Whether a given `get_<ecu>` actually computes a correct checksum for its
ECU is exactly the question `docs/CHECKSUM_PLUGINS.md` keeps open, and it
is not settled by the installer's own inventory.
