# HTTP API reference

Every route the local server (or the desktop shell, which serves the same
API) answers. The route table lives in `guzzionboard/server.py`; this page
is generated from it and `tests/test_api_reference.py` fails when the two
drift.

The hosted browser demo answers a subset of these from `web/demo-api.js`
and `web/demo-lab.js` and explicitly refuses the rest; `tests/
test_demo_mode.py` fails if a route is in neither. A refusal is HTTP 501
with `code: demo_local_only`, never a fake success.

## Conventions

* Base URL: `http://127.0.0.1:8000` (console) or the desktop shell's port.
  The console server binds loopback only. A wider bind is an explicit
  `--host`, and it is never anonymous: the bind mints a per-launch session
  token (or takes `--token`/`GOB_TOKEN`), prints the URL to open, and answers
  `403` to any `/api/` request that does not carry it. The page learns the
  token from that URL, keeps it for the tab and strips it from the address
  bar, so a phone or a second laptop on the same bench works without anyone
  typing a secret.
* `GET` routes take query parameters; `POST` routes take one JSON object.
  `Content-Length` is required, must be numeric, must not exceed 16 MiB, and
  a body containing `NaN`/`Infinity` is refused.
* `HEAD` is answered for static files only. On any `/api/` path it is
  `405` with an `Allow` header, because `HEAD` is sent by link prefetchers,
  monitoring probes and security scanners, and must never perform a poll or
  write to the session log.
* Every answer carries `X-Content-Type-Options: nosniff`,
  `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer` and a
  `Content-Security-Policy` with `frame-ancestors 'none'`: this window can
  pulse actuators, so it must not be embeddable in another page at all.
* Static assets are served with `Cache-Control: no-cache` and a weak `ETag`,
  so a reload costs one `304` per file instead of refetching the UI, and with
  gzip when the client offers it.
* Every answer is a JSON object. Failures carry `error` and `code`:
  `bad_request` (400), `safety`/`token`/`refused` (403), `not_connected`/
  `programming` (409), `no_driver`/`no_key_provider` (501), `transport`/
  `protocol` (502), `internal` (500, with no internal detail echoed).
* The desktop shell requires `X-GuzziOnBoard-Token` on every `/api/*` call;
  the console server has no token and relies on the loopback bind plus the
  origin check.
* A page from another origin cannot call the API: `Origin` is compared with
  the `Host` the request addressed (and the loopback aliases), and a
  malformed `Origin` is a refusal, not an error.

## Read routes (GET)

| Route | Handler | What it answers |
| --- | --- | --- |
| `GET /api/catalog` | `get_catalog` | answers `summary`, `makes`, `models`, `vehicles`, `ecus`, `model`, `variants`, `make`, … |
| `GET /api/catalog/resolve` | `get_resolve` | answers `model`, `make`, `year`, `ambiguous`, `matches`, `ecu_detail` |
| `GET /api/status` | `get_status` | — |
| `GET /api/identify` | `get_identify` | — |
| `GET /api/live` | `get_live` | answers `at`, `samples`, `derived`, `findings`, `analysis_note` |
| `GET /api/derived` | `get_derived_catalog` | answers `channels`, `key`, `name`, `unit`, `group`, `sources`, `note`, `delta` |
| `GET /api/sim` | `get_sim` | answers `available`, `transport`, `faults`, `reason` |
| `GET /api/parameters` | `get_parameters` | answers `parameters`, `error` |
| `GET /api/dtcs` | `get_dtcs` | answers `context_note`, `clear` |
| `GET /api/actuators` | `get_actuators` | answers `actuators`, `active`, `decision` |
| `GET /api/routines` | `get_routines` | answers `routines`, `decision` |
| `GET /api/sessions` | `get_sessions` | answers `sessions`, each with `partial` and `corrupt_lines` |
| `GET /api/sessions/events` | `get_session_events` | answers `name`, `total`, `events`, `partial`, `corrupt_lines`, `note`, `error` |
| `GET /api/sessions/replay` | `get_session_replay` | Scrubbable snapshots, with derived values and findings redone; answers `definition` (`recorded`, `used`, `matched`, `warning`), `partial`, `corrupt_lines` |
| `GET /api/procedures` | `get_procedures` | answers `procedures`, `run`, `note` |
| `GET /api/report` | `get_report` | answers `report`, `temp_unit`, `text` |
| `GET /api/maps` | `get_maps` | answers `directory`, `bundled_directory`, `xdfs`, `groups`, `vehicle`, `base_map`, `build`, `make`, … Each `xdfs` row carries `authored` and `review_status`: definitions read from the authoring tool's `authored-xdfs/` directory are listed, and say they are `authored-not-reviewed`. |
| `GET /api/maps/library` | `get_map_library` | Table-level index of the bundled definitions, for the library finder. |
| `GET /api/tune/readiness` | `get_tune_readiness` | Per-make tuning readiness: five ordered stages per profile, the first blocker, `flash_open`, and `orphan_definitions`. The `checksum` stage resolves each definition's declared checksum name against the shipped providers, so it answers `status`, `route` (`provider`, `in-image` or `program-frame`), `providers` and `families`. Read-only and image-free; see [tuning per motorcycle](TUNING_PER_MOTORCYCLE.md). |
| `GET /api/tune/definitions` | `get_tune_definitions` | Definition-coverage gap: `gaps.makes_without_definitions`, plus the screen/build help text. |
| `GET /api/checksum-providers` | `get_checksum_providers` | answers `directory`, `providers`, `errors`, `note` |
| `GET /api/recommendations` | `get_recommendation_packages` | answers `directory`, `packages`, `errors`, `bundled`, `note` |
| `GET /api/physical-validation` | `get_physical_validation` | answers `directory`, `records`, `errors`, `physically_validated`, `complete_evidence_records`, `note` |
| `GET /api/protocol-updates` | `get_protocol_updates` | answers `ecu`, `family`, `confidence`, `capabilities`, `effective_capabilities`, `physical_supported`, `field_confirmation`, `path`, … |
| `GET /api/memory` | `get_memory` | answers `base_map`, `capabilities`, `job`, `checkpoints`, `acknowledgement`, `programming_enabled`, `unverified_keys_accepted`, `unverified_hardware_writes_enabled`, … |
| `GET /api/memory/progress` | `get_memory_progress` | — |
| `GET /api/memory/basemap` | `get_basemap` | answers `base_map`, `restore`, `vault`, `directory` |
| `GET /api/security` | `get_security` | answers `providers`, `plugin_dir`, `unverified_keys_accepted` |
| `GET /api/adapter` | `get_adapter` | answers `report`, `text`, `ports` |
| `GET /api/adapter/j2534` | `get_j2534` | — |
| `GET /api/tools/gearing` | `get_gearing` | answers `final_drive`, `tyre`, `primary` |
| `GET /api/sessions/export` | `get_export` | A recorded session as CSV or JSON.; answers `format`, `name`, `filename`, `rows`, `content`, `csv`, `note`, `error` |
| `GET /api/desktop` | `get_desktop` | answers `available`, `reason` |
| `GET /api/desktop/ping` | `get_desktop_ping` | Cheap liveness probe, used to recognise our own earlier launch.; answers `ok`, `app`, `version`, `desktop` |
| `GET /api/preferences` | `get_preferences` | — |
| `GET /api/preferences/browse` | `get_preferences_browse` | — |

## Action routes (POST)

These change state: a session, a connection, a file, a stored record.
Each is gated by the safety layer described in
[Programming](PROGRAMMING.md) and [Architecture](ARCHITECTURE.md); a
403 with `code: safety` carries the decision that refused it.

| Route | Handler | What it answers |
| --- | --- | --- |
| `POST /api/select` | `post_select` | answers `error` |
| `POST /api/connect` | `post_connect` | — |
| `POST /api/disconnect` | `post_disconnect` | — |
| `POST /api/checklist` | `post_checklist` | — |
| `POST /api/dtcs/clear` | `post_dtcs_clear` | — |
| `POST /api/actuators/pulse` | `post_actuator_pulse` | — |
| `POST /api/actuators/release` | `post_actuator_release` | — |
| `POST /api/routines/run` | `post_routine_run` | — |
| `POST /api/discover` | `post_discover` | — |
| `POST /api/memory/backup` | `post_memory_backup` | — |
| `POST /api/memory/attest-backup` | `post_memory_attest_backup` | answers `error` |
| `POST /api/memory/basemap` | `post_basemap_save` | File an image that is already on disk as this ECU's base map.; answers `base_map`, `result`, `error` |
| `POST /api/memory/basemap/restore` | `post_basemap_restore` | The plan for putting the base map back.; answers `restore`, `error`, `base_map` |
| `POST /api/memory/read` | `post_memory_read` | answers `path`, `describe`, `research_only` |
| `POST /api/memory/validate` | `post_memory_validate` | answers `error` |
| `POST /api/memory/write` | `post_memory_write` | answers `error` |
| `POST /api/memory/check-write` | `post_memory_check_write` | answers `error` |
| `POST /api/maps/render` | `post_maps_render` | answers `image`, `source`, `error`, `path`, `sha256`, `is_base_map`, `base_map` |
| `POST /api/maps/diff` | `post_maps_diff` | answers `image`, `error` |
| `POST /api/maps/validate-definition` | `post_maps_validate_definition` | answers `declared`, `declared_regions`, `compatible_providers`, `plugin_errors`, `selection_required`, `error` |
| `POST /api/maps/analyze-log` | `post_maps_analyze_log` | Overlay an offline log and propose bounded, non-writing fuel edits.; answers `error` |
| `POST /api/maps/preview` | `post_maps_preview` | Quantize and diff staged edits without writing a file.; answers `diff`, `writes_file`, `error` |
| `POST /api/maps/research-preview` | `post_maps_research_preview` | Preview user-supplied XDF edits without creating an image or certifying fitment.; answers `research_only`, `writes_file`, `source`, `xdf`, `address_base`, `changes`, `diff`, `candidate_sha256`, … |
| `POST /api/maps/harley-research-export` | `post_maps_harley_research_export` | Export using the one source-described Delphi layout. |
| `POST /api/maps/research-export` | `post_maps_research_export` | Export within an operator-declared file range, without ECU access. |
| `POST /api/tune/sessions` | `post_tune_session` | Open a guided tuning session for a make/profile the readiness view offers; answers `step`, `status`. |
| `POST /api/tune/definition` | `post_tune_definition` | Pin one bundled definition and hash its exact bytes; answers `definition`, `status`. |
| `POST /api/tune/source` | `post_tune_source` | Load and hash the image, with the resolved address base; answers `source`, `definition_matches_size`, `status`. |
| `POST /api/tune/log-suggestions` | `post_tune_log_suggestions` | Bin an offline wideband log against one table of the session's pinned definition; answers `cells`, `candidates`, `not_representable`. Stages no edit. |
| `POST /api/tune/edits` | `post_tune_edits` | Validate explicit edits and return the reviewed plan hash; nothing is written. |
| `POST /api/tune/finalize` | `post_tune_finalize` | Build the tune file through the ordinary tuning gate; answers `path`, `manifest`, `checksum`, `repaired`, `checklist`, `checklist_files`. Accepts `measured` (operator statement) and never a field that could tick source identity, fitment, programming or recovery. |
| `POST /api/tune/definitions/screen` | `post_tune_screen` | List the regions of a dump a definition could claim - never a table name. |
| `POST /api/tune/definitions/build` | `post_tune_definition_build` | Write an authored, unreviewed definition under the user data directory; refused without per-table provenance. The file is readable from the library and the tune panel, labelled `authored-not-reviewed`. |
| `POST /api/maps/build` | `post_maps_build` | Create a new, provenance-carrying image from explicit XDF edits.; answers `error`, `source_sha256`, `output_sha256`, `output_path`, `xdf`, `changes`, `base_map_source`, `recommendation`, … |
| `POST /api/recommendations/validate` | `post_recommendation_validate` | answers `valid`, `package`, `error` |
| `POST /api/physical-validation/validate` | `post_physical_validation_validate` | answers `valid`, `record`, `error` |
| `POST /api/protocol-updates/check` | `post_protocol_updates_check` | Fetch a pack and describe exactly what applying it would change.; answers `ok`, `url`, `preview`, `envelope`, `note` |
| `POST /api/protocol-updates/apply` | `post_protocol_updates_apply` | Apply the exact bytes the caller previewed. |
| `POST /api/protocol-updates/revert` | `post_protocol_updates_revert` | — |
| `POST /api/protocol-updates/pin-key` | `post_protocol_updates_pin_key` | — |
| `POST /api/protocol-updates/unpin-key` | `post_protocol_updates_unpin_key` | — |
| `POST /api/confirmations/build` | `post_confirmations_build` | Freeze this session into a bundle the operator can submit.; answers `bundle`, `stored`, `submission`, `note`, `id`, `claims`, `capture_sha256` |
| `POST /api/confirmations/verify` | `post_confirmations_verify` | Recompute a bundle's claims from the capture it names.; answers `ok`, `bundle_path`, `report` |
| `POST /api/confirmations/validate` | `post_confirmations_validate` | answers `ok`, `bundle` |
| `POST /api/programming/enable` | `post_programming_enable` | answers `programming_enabled`, `unverified_keys_accepted`, `unverified_hardware_writes_enabled` |
| `POST /api/programming/disable` | `post_programming_disable` | answers `programming_enabled`, `unverified_hardware_writes_enabled` |
| `POST /api/programming/unlock-writer` | `post_programming_unlock_writer` | answers `unverified_hardware_writes_enabled`, `unverified_keys_accepted` |
| `POST /api/programming/lock-writer` | `post_programming_lock_writer` | answers `unverified_hardware_writes_enabled` |
| `POST /api/security/unverified` | `post_security_unverified` | The operator's explicit, audited, session-scoped acceptance of key; answers `allow_unverified_keys`, `note` |
| `POST /api/adapter/latency` | `post_adapter_latency` | answers `ok`, `latency_ms`, `instructions` |
| `POST /api/tools/canlog` | `post_tools_canlog` | Analyse a passively sniffed CAN capture: which ids are the pair?; answers `error` |
| `POST /api/tools/harley-hdlan-listen` | `post_tools_harley_hdlan_listen` | Explicit, bounded SocketCAN receive; never submits a CAN frame.; answers `error` |
| `POST /api/tools/jetdrive` | `post_tools_jetdrive` | Observe a bounded local Dynojet multicast window, optionally request metadata.; answers `error` |
| `POST /api/tools/bikestudio` | `post_tools_bikestudio` | Fetch one explicitly requested public source page, never a caller URL.; answers `error` |
| `POST /api/tools/buell-ddfi` | `post_tools_buell_ddfi` | Explicit TTL serial Buell version, runtime or bounded EEPROM GET; `import`, `archive-publish` and `archive-restore` are offline file actions with no port and no confirmation. answers `error`, `token`, `expires_seconds`, `read_token`, `original_path`, `original_verified`, `map_xdf`, `saved_path`, `archive_sha256` |
| `POST /api/tools/tunerpro` | `post_tools_tunerpro` | Inspect user-supplied PE32 plug-in or UTF-8 ADX bytes (base64, max 2 MiB) as data; never execute a DLL or contact an ECU; answers `kind`, `sha256`, `result`, `validation`, `note` |
| `POST /api/tools/harley-memory` | `post_tools_harley_memory` | Explicit opt-in source-scoped Delphi memory research, local only.; answers `error`, `token`, `expires_seconds` |
| `POST /api/tools/ecu-tune` | `post_tools_ecu_tune` | Read-only local PowerTRONIC .cdat inspection; accepts absolute `path` and optional five-digit `component_id`; returns artifact SHA-256, component statistics and optional raw cells. No ECU access or writes. See [format and limits](POWERTRONIC_CDAT.md). |
| `POST /api/tools/triumph-hex` | `post_tools_triumph_hex` | Offline local Triumph Keihin TuneECU `.hex` container tool (`hdr[0]=103`, 543/545 map IDs across 22 `eAddr` rows incl. `0x30000` and `ValidMod` `chkMap`; `action`: `inspect`, `verify`, `preview`, `build`, `export-xdf`); accepts absolute `path`; `build` requires `confirm="BUILD RESEARCH TRIUMPH HEX"`, `expected_source_sha256`, and `expected_output_sha256`, and writes an atomic copy plus JSON manifest under `data_root()/research/triumph-hex/`. Never opens an ECU transport (`hardware_tested=false`). See [Triumph Keihin .hex guide](TRIUMPH_KEIHIN_HEX.md). |
| `POST /api/tools/m3c-tpi` | `post_tools_m3c_tpi` | Offline local Continental M3C (250/300 TPI 2020–2023) 256 KiB `.bin` tool (`action`: `inspect`, `verify`, `preview`, `build`, `export-xdf`); accepts absolute `path`; gated to 8 verified calibration IDs, exact `APP_CRC`, valid `continental_m3c` CRC-16/MODBUS descriptors, and monotonic axes across 5 verified maps; `build` requires `confirm="BUILD RESEARCH M3C TPI BIN"`, `expected_source_sha256`, and `expected_output_sha256`, writing an exclusive copy plus JSON manifest under `data_root()/research/m3c-tpi/`. Never opens an ECU transport or reads the static ECU key (`hardware_tested=false`). See [Continental M3C TPI guide](M3C_TPI_OFFLINE.md). |
| `POST /api/tools/suzuki-denso` | `post_tools_suzuki_denso` | Offline local Suzuki 1 MiB Denso M32R `.bin` tool (`action`: `inspect`, `verify`, `preview`, `build`, `export-xdf`); accepts absolute `path`; gated to 24 verified `DJ*SE*` ECU IDs (2 more checksum-only), runtime `denso_lookup` descriptor validation, monotonic axes, and `suzuki_denso_m32r` `0xFFFF8` (`0x5AA5`) checksum repair; `build` requires `confirm="BUILD RESEARCH SUZUKI DENSO BIN"`, `expected_source_sha256`, and `expected_output_sha256`, writing an exclusive copy plus JSON manifest under `data_root()/research/suzuki-denso/`. Never opens an ECU transport or applies binary/opcode patches (`hardware_tested=false`). See [Suzuki Denso M32R guide](SUZUKI_DENSO_M32R.md). |
| `POST /api/tools/suzuki-denso-sh` | `post_tools_suzuki_denso_sh` | Offline local Suzuki 256 KiB Denso SH7052/SH7055 `.bin` tool (`action`: `inspect`, `verify`, `preview`, `build`, `export-xdf`); accepts absolute `path`; gated to Hayabusa Gen 1 2002–2007 `BB34BB51` (EU) / `BB34BB35` (US) with 49 runtime-validated `denso_lookup` descriptors (incl. `ign_dwell`) + 14 pure calibration scalars and GSX-R1000 K5/K6 `D47ASE02` (`32920-41G00`) with 61 SH-2-verified descriptors (raw `u8` ignition) + 10 pure scalars, avoiding upstream `G1/Fuelmap.vb:454` (`&H2DA6C` vs `0x2DAC6`), and `suzuki_denso_sh` `0x3FFF8` (`0x5AA5`) checksum repair; `build` requires `confirm="BUILD RESEARCH SUZUKI DENSO SH BIN"`, `expected_source_sha256`, and `expected_output_sha256`, writing an exclusive copy plus JSON manifest under `data_root()/research/suzuki-denso-sh/`. No binaries bundled; never opens an ECU transport or applies binary/opcode patches (`hardware_tested=false`). See [Suzuki Denso SH guide](SUZUKI_DENSO_SH.md). |
| `POST /api/tools/suzuki-denso-rh850` | `post_tools_suzuki_denso_rh850` | Offline local Suzuki 2 MiB Denso RH850 (`R7F701201`) `.bin` tool (`action`: `inspect`, `verify`, `preview`, `build`, `export-xdf`); accepts absolute `path`; editable for plaintext Hayabusa Gen 3 `5JCZSJ10`, `5JCZSJB0`, and `5JCZSNC0` (43 active runtime-validated inline LE `denso_lookup` maps + 8 rev-limiter scalars); checksum-only + 791 inline descriptor summary for GSX-R1000/R M7 `8J16ST01`/`11`/`21`/`30` (`32990-48L00..30`); repairs Field 1 CRC-16/CCITT-FALSE (`0x1FFAFE`), Field 3a `sum32le == 0x5AA5A55A` (`0x1FFEF8`), and Field 3b `sum32be == 0x5AA55AA5` (`0x1FFEFC`) via `suzuki_denso_rh850`; preserves OBD-II CVN constant `0x1FFED4` untouched; refuses scrambled non-plaintext reads (e.g. bundled `docs/Hayabusa gen 3 stock.bin` `5JCXSJ10`); `build` requires `confirm="BUILD RESEARCH SUZUKI DENSO RH850 BIN"`, `expected_source_sha256`, and `expected_output_sha256`, writing an exclusive copy plus JSON manifest under `data_root()/research/suzuki-denso-rh850/`. Never opens an ECU transport (`hardware_tested=false`). See [Suzuki Denso RH850 guide](SUZUKI_DENSO_RH850.md). |
| `POST /api/tools/yamaha-denso-rh850` | `post_tools_yamaha_denso_rh850` | Offline local Yamaha 1 MiB padded Denso RH850 (768 KiB active + 256 KiB `0xFF` tail, `PBL_RH_TMC_010B_S`) `.bin` tool (`action`: `inspect`, `verify`, `preview`, `build`, `export-xdf`); accepts absolute `path`; editable for Aerox 155 VVA Connected `BBP-H594A-01` (`3X30Y051` / `BBP1`) and `BBP-H594A-11` (`3X30Y061` / `BBP2`, 10 runtime-validated candidate inline 3D maps incl. signed `i16le` `ignition_timing_1`/`2`, plus 70 read-only inline header summary); repairs only the 4-byte BE32 word at `0xBFBFC` (`sum32be[0x00000..0xBFE00) == 0x5AA55AA5`) via `yamaha_denso_rh850`; refuses modified PBL (`sum32be[0x00000..0x10000) != 0`), altered boot stamps, non-blank tails, and trimmed 768 KiB reads; `build` requires `confirm="BUILD RESEARCH YAMAHA DENSO RH850 BIN"`, `expected_source_sha256`, and `expected_output_sha256`, writing an exclusive copy plus JSON manifest under `data_root()/research/yamaha-denso-rh850/`. Never opens an ECU transport (`hardware_tested=false`). See [Yamaha Denso RH850 guide](YAMAHA_DENSO_RH850.md). |
| `POST /api/tools/honda-shindengen` | `post_tools_honda_shindengen` | Offline local Honda Shindengen ACG V850/RH850 (`30400-*`, 256/384 KiB) `.bin` tool (`action`: `inspect`, `verify`, `preview`, `build`, `export-xdf`); accepts absolute `path`; editable for 6 stock IDs (BeAT 110 eSP `30400-K1A-N01`/`N11`/`N12` `35x29`, PCX 150 `30400-K97G-N01`/`N31` `35x25`, Vario 125 eSP `30400-K60R-B71` `29x25`, raw fuel/ignition units + `rev_limit_primary`, `mov imm32` pointer-verified); checksum-only for other 256/384 KiB Shindengen dumps carrying a unique slot anchor; checks `0xA5A5A5A5` `@0x10000`, bypass byte `0x10004 == 0x00`, `0x5A5A5A5A` `@len-4`, and `sum32le[0..len) == 0` via `honda_shindengen`, repairing only the 4-byte LE32 compensating slot (bootloader `[0x00000, 0x10000)` read-only); `build` requires `confirm="BUILD RESEARCH HONDA SHINDENGEN BIN"`, `expected_source_sha256`, and `expected_output_sha256`, writing an exclusive copy plus JSON manifest under `data_root()/research/honda-shindengen/`. Never opens an ECU transport or exposes opaque bootloader constants (`hardware_tested=false`). See [Honda Shindengen guide](HONDA_SHINDENGEN.md). |
| `POST /api/tools/harley-delphi` | `post_tools_harley_delphi` | Offline local Harley-Davidson Delphi CAN/J1850 & TechnoResearch Centurion `.ori` tool (`action`: `inspect`, `verify`, `preview`, `build`, `extract-raw`, `export-xdf`); accepts absolute `path` for `168,189` B CAN `.ori`, `67,952` B J1850 `.ori`, raw CAN 160 KiB cal / 16 KiB `BLK2` tune, and raw J1850 64 KiB cal / 2 KiB-aligned `BLK2` tune; verifies/repairs per-block `u16be` two's-complement byte sum `(stored + sum(bytes[2:])) & 0xFFFF == 0` (`harley_delphi`, outer `BLK1` skips nested `BLK2`; `BLK0`/`BLK6` read-only); bounded `BLK2` editing gated to verified CAN `cal_version` 617 (`41000184F`, `41000210C`, `FP3:15T1031900`) and 621 (`621SGH203-01`; 7 tables/scalars each), plus single-sample-verified J1850 `cal_version` 9 (`34427-10C`, 7 maps), 141 (`34232-06`, 7 maps), and 127 (`127NG002-000`, 5 maps; RPM-limit block excluded); other CAN and J1850 revisions are checksum-only; preserves Centurion header, VIN slot, `config_low`, `config_mid`, and page separators opaque and untouched (stripped on `extract-raw`); `build` requires `confirm="BUILD RESEARCH HARLEY DELPHI IMAGE"`, `expected_source_sha256`, and `expected_output_sha256`; `extract-raw` requires `confirm="EXTRACT RESEARCH HARLEY DELPHI RAW"`; writes exclusive `0600` files under `data_root()/research/harley-delphi/`. Refuses non-`Delphi` `.ori`, partial CAN `.ori`, and early `65,904` B J1850 (`32772-01`). No customer files bundled (`hardware_tested=false`). See [Harley Delphi offline guide](HARLEY_DELPHI_OFFLINE.md). |
| `POST /api/tools/ktm-hex` | `post_tools_ktm_hex` | Offline local KTM / Husqvarna Keihin TuneECU 2.5.x `.hex` container tool (`hdr[0]=97`; `action`: `inspect`, `verify`, `preview`, `build`, `export-xdf`); accepts absolute `path`; covers 37 `valid_mod=0` `mType` IDs across 12 `eAddr` rows (28 FI + 9 EP, 64 KiB and 128 KiB calibration windows), preserves `header[4:20]` verbatim, and repairs `cal_end - 2` + dual `u32le` trailer sums (`ktm_keihin_hex`); `build` requires `confirm="BUILD RESEARCH KTM KEIHIN HEX"`, `expected_source_sha256`, and `expected_output_sha256`, writing an exclusive copy plus JSON manifest under `data_root()/research/ktm-keihin/`. No real KTM `.hex` is bundled (`live_binary_verified=false`, `hardware_tested=false`); no emissions-device switches exposed. See [KTM Keihin .hex guide](KTM_KEIHIN_HEX.md). |
| `POST /api/tools/sagem-hex` | `post_tools_sagem_hex` | Offline local Sagem MC1000/MC2000 TuneECU 2.5.x `.hex` container tool (`hdr[0]=100`; `action`: `inspect`, `verify`, `preview`, `build`, `export-xdf`); accepts absolute `path`; covers 100 `valid_mod=0` `mType` IDs across 13 `eAddr` rows (61 Triumph triple, 8 Triumph four, 19 Aprilia V-twin, 12 Benelli Tornado Tre 900; 32 KiB `0x08000..0x10000` calibration window; column-major 2D maps, LE16 words), checks `header[24:28]` seed `p6` and `0x6000..0x7FFF` low-firmware sum, and repairs only BE16 `header[14:16]` + dual `u32le` trailer sums (`sagem_tuneecu_hex`); `build` requires `confirm="BUILD RESEARCH SAGEM HEX"`, `expected_source_sha256`, and `expected_output_sha256`, writing an exclusive copy plus JSON manifest under `data_root()/research/sagem-tuneecu/`. No real Sagem `.hex` is bundled (`live_binary_verified=false`, `hardware_tested=false`); no emissions-device switches exposed. See [Sagem TuneECU .hex guide](SAGEM_TUNEECU_HEX.md). |
| `POST /api/tools/delphi-mt05` | `post_tools_delphi_mt05` | Offline local Delphi MT05.2 (Infineon XC164CS, 256 KiB) `.bin` tool (`action`: `inspect`, `verify`, `preview`, `build`, `export-xdf`); accepts absolute `path`; verifies the 128-slot `JMPS` (`0xFA`) vector table, `0x10000` trampoline, `0x3FFFC` magic, and all three BE16-word-sum / LE16-stored checksums (`delphi_mt05_2`: boot `0x01FFE`, calibration `0x0AFFE`, application `0x3FFFE` excluding `0x3FFFC`); repair updates only `0x0AFFE` and refuses corrupt boot/app or `0xAA00` bypass magic; table editing and XDF export are gated to `ht007r1504` / `D000101` / `28097344` (10 tables: 1× 9×9 candidate VE/load + 9 provisional 1D curves, raw counts / 0-based index axes); `build` requires `confirm="BUILD RESEARCH DELPHI MT05 BIN"`, `expected_source_sha256`, and `expected_output_sha256`, writing an exclusive copy plus JSON manifest under `data_root()/research/delphi-mt05/` while preserving the adaptation log (`0x04000..0x04D00`). Verified on 4 upstream read dumps (unflashed, no binary bundled, `hardware_tested=false`); refuses 128 KiB MT05, MT05.3 CAN, and Harley-Davidson Delphi CAN. See [Delphi MT05.2 guide](DELPHI_MT05_2_OFFLINE.md). |
| `POST /api/tools/walbro-hex` | `post_tools_walbro_hex` | Offline local Walbro ECUA-1 (Benelli) TuneECU 2.5.x `.hex` container tool (`hdr[0]=104`; `action`: `inspect`, `verify`, `preview`, `build`, `export-xdf`); accepts absolute `path`; covers all 34 `valid_mod=0` `mType` IDs across 6 `eAddr` rows (`55..60`) and 7 `eBloc` layouts (`60..66`) — 28 dual-map 1130 IDs (TnT/Tornado/Tre-K/R160) and 6 single-map 899 IDs (`typT=2058`, 64 KiB `0x10000..0x20000` window; column-major 32×16 2D maps, BE16 words); preserves `header[0:28]` verbatim and repairs only the 8-byte dual `u32le` trailer (`walbro_tuneecu_hex`, `cal_end` primary, `cal_base` accepted), while reporting the synthesized BE16 `0x1FFFE` flash calibration checksum (not stored inside `.hex`); fixes upstream `IMap.cs:1427` Map 1 fan-off hysteresis read; `build` requires `confirm="BUILD RESEARCH WALBRO HEX"`, `expected_source_sha256`, and `expected_output_sha256`, writing an exclusive copy plus JSON manifest under `data_root()/research/walbro-tuneecu/`. No real Walbro `.hex` is bundled (`live_binary_verified=false`, `hardware_tested=false`); no O2-sensor switches exposed. See [Walbro ECUA-1 TuneECU .hex guide](WALBRO_ECUA_TUNEECU_HEX.md). |
| `POST /api/tools/rusefi-read` | `post_tools_rusefi_read` | Explicit aftermarket rusEFI reads and separately reviewed calibration burn.; answers `error`, `token`, `expires_seconds` |
| `POST /api/tools/yamaha-mt03-listen` | `post_tools_yamaha_mt03_listen` | Receive one bounded Yamaha dashboard stream window; send no request.; answers `error` |
| `POST /api/tools/klinelog` | `post_tools_klinelog` | Characterise a K-Line capture: which local identifiers answered?; answers `error` |
| `POST /api/tools/z2dif` | `post_tools_z2dif` | Convert a Zeitronix ZT-2 (ZDL) CSV log to LogWorks DIF.; answers `error` |
| `POST /api/tools/rpmsignal` | `post_tools_rpmsignal` | Render a bench RPM trigger signal to a WAV file.; answers `error`, `presets` |
| `POST /api/tools/ecu-checksum` | `post_tools_ecu_checksum` | Inspect or opt-in repair the multi-brand ECU image checksum families on a local file; each `marelli_7sm` match carries an `admission` object (jump-table gate, hardware label, program range/sum); answers `error`, `matches`, `path`, `manifest` |
| `POST /api/sessions/compare` | `post_sessions_compare` | answers `error` |
| `POST /api/sim/engine` | `post_sim_engine` | answers `error` |
| `POST /api/sim/faults` | `post_sim_faults` | answers `error` |
| `POST /api/sim/comms` | `post_sim_comms` | answers `error` |
| `POST /api/procedures/start` | `post_procedure_start` | answers `key`, `name`, `run`, `error` |
| `POST /api/procedures/advance` | `post_procedure_advance` | answers `run`, `error`, `key`, `status`, `verdict` |
| `POST /api/procedures/abort` | `post_procedure_abort` | answers `run`, `error` |
| `POST /api/desktop/raise` | `post_desktop_raise` | answers `ok`, `reason` |
| `POST /api/desktop/save` | `post_desktop_save` | — |
| `POST /api/desktop/save-binary` | `post_desktop_save_binary` | — |
| `POST /api/desktop/print` | `post_desktop_print` | — |
| `POST /api/desktop/open-external` | `post_desktop_open_external` | — |
| `POST /api/desktop/open-folder` | `post_desktop_open_folder` | — |
| `POST /api/desktop/quit` | `post_desktop_quit` | — |
| `POST /api/preferences` | `post_preferences` | — |
| `POST /api/preferences/save-file` | `post_preferences_save_file` | — |

Log analysis returns `analysis_contract: "single-visit-v1"`: with timestamps,
`rows_used` counts binned observations, while `rows_used_in_selected_visits`
counts the observations used in per-cell statistics. Cell `samples` and
`time_span_s` refer to the longest single selected visit, and
`total_accepted_samples`, `visit_count`, and `excluded_other_visit_samples`
explain excluded visits. This changes the earlier all-observation/first-to-last
interpretation. See [user workflows](USER_WORKFLOWS.md) for the interpolation
assumptions and limitations. The response remains review-only.

For `POST /api/maps/analyze-log`, `/api/maps/preview` and `/api/maps/build`,
optional `expected_source_sha256` and `expected_xdf_sha256` reject mismatches
against the source and definition read for the operation. Omitting them preserves
existing API behavior. They are not continuous locks. The workstation UI sends
both rendered hashes at analysis, preview and build; the existing preview plan
hash also binds a build to the reviewed plan.

## Not part of the API

`/`, `/index.html`, `/app.js` and the other static assets are served from
`web/`; `/desktop-bridge.js` is injected only into a desktop-served page.
The read-sharing relay (`guzzionboard/validation_service.py`) and the
Cloudflare Worker are separate services with their own two endpoints
(`POST /v1/confirmations`, `GET /protocol-update.json`); they never proxy
this API.


### Source-documented writer authorization

`POST /api/programming/unlock-writer` also accepts `basis: "documented-source"`,
`region: "flash"` and the exact source acknowledgement. It grants only the matching
reviewed ECU/region/wire contract, not programming enable or an ECU write.
`GET /api/memory` returns eligibility, enabled status, source and contract SHA-256
in `capabilities.source_write_authorization`. Lock-writer revokes both grant types.
See [source-backed tuning](SOURCE_BACKED_TUNING.md) for limits and an example.
