# NLK host protocol research (offline only)

`guzzionboard.nlk_offline_research` offers bounded, standalone tools based on
static CIL of `ECU Pro 9.2.exe` version 9.2.1.1, SHA-256
`912b89c030af050ff793ec43fe943462312a6442f861d029baa86e3b71e0e295`.
The target executable and ECU hardware have not been run.

- `inspect_candidate_checks` reports two receive-check results for an immutable
  9- or 53-byte candidate. The host performs these checks on parsed hex text;
  this helper accepts already-decoded bytes. A passing result is **not**
  acceptance, authentication, protocol compatibility, or device identity.
- `decode_a1_candidate` requires a 53-byte `0xa1` candidate, both observed
  common checks and byte 50 bit 2 clear. It extracts host-labeled raw RPM from
  bytes 6–7 big-endian, ECU ID from byte 49 and flags from byte 50. The
  application branch performs additional UI and device-state operations;
  this function does not model those operations. The host's field labels do
  not prove physical units, accuracy, compatibility or an authenticated ECU
  identity. Rejecting the recording path does not validate other paths.
- `build_simple_command_candidate` constructs the five synthetic shapes
  observed for arguments `0x48`, `0x5a`, `0x77`, `0x8b`, and `0xab`. It
  rejects all others. It does not model command state or I/O. **Do not
  transmit these candidates**: device effects and authorization are unknown.
- `build_write_envelope_candidate` frames caller-provided bytes for selected
  page values `0x10`, `0x51` through `0x59`, and `0x70`. The CIL trace used **stubbed** grid
  serialization, so this does not encode a calibration table, validate its
  length or values, or provide a safe write. No frame should be transmitted
  without independent verification of page layout, ECU and protocol state.
- `serialize_ect_raw_rows_candidate` arranges already-encoded byte integers in
  a bottom-to-top row traversal, omitting the UI's column zero. This order was
  traced for a single synthetic ECT grid with grid-reading and unit conversions
  stubbed. `encode_raw_u16_be_candidate` returns normalized high/low bytes for
  bounded 16-bit inputs; it does not reproduce the target's text formatting or
  running accumulator. `format_to1hex_fragment_candidate` and
  `format_to2hex_fragment_candidate` model only bounded nonnegative integer
  inputs and a byte-sized accumulator, producing the CIL-observed space-prefixed
  fragments (`" HH"` and `" HH LL"`) and modulo-256 `txOneEven` update. The
  selected helper bodies in V9.2.1.1 and V11.1.6 contain the same visible
  formatting sequence and user strings (`" "` and `"00"`); these models are
  not a runtime CLR reproduction or validated protocol/checksum contract.
  None performs color-dependent logic, engineering-unit conversion, or a full
  calibration serialization. Real grid dimensions, valid ranges, UI state and
  applicability are unknown.
- No `proEct_TempToVoltage` conversion helper is provided. Its selected CIL path
  reads `Dgv_vECT` and calls other target helpers; V9 and V11 visibly place a
  divide-by-four differently around the selected voltage conversion. The
  helper dependencies, grid contents, numeric units and runtime results are
  unresolved, so this patch does not turn that source observation into a
  conversion model or V11 writer.
- `ect_inj_integer_to_raw_candidate` covers the synthetic ECT_INJ unit path
  for integer multiples of 25 from 0 through 175. The actual unit conversion
  CIL and grid traversal were traced together, but cell reads and UI/name
  resolution were stubbed. The `build_ect_inj_page_candidate` helper combines
  that subset with the traced row order and page envelope. Its synthetic
  example was traced through the cell reader as well, using stubbed framework
  getters. These helpers reject out-of-subset values instead of copying the
  target's clamping, and do not establish ECU applicability or safe writes.
- `build_af_grid1_v90_page_candidate` covers one synthetic AF grid-1 path
  using old-version 9.0 behavior. It accepts integer display values 0..25 and
  an explicit boolean mask indicating whether each cell equals the target's
  reference color. The selected CIL path uses zero for non-reference cells
  and multiplies reference values by ten. `build_af_grid1_v92_page_candidate`
  covers a synthetic version-9.2 grid-1 subset on pages 0x52 and 0x53. All
  integer values 0..25, both color states and both pages were traced using
  modeled framework and floating-point/string conversions. It does not infer
  colors or establish real grid dimensions, full float semantics, other
  versions or device applicability. `build_af_grid_v92_page_candidate` also
  allows synthetic grid numbers 1..4 and two subpages each. Each grid's page
  selection and selected non-reference values were traced; exhaustive 0..25
  CIL traces were performed for grid 1 only.
- `decode_ect_inj_fragment_candidate` maps isolated synthetic ECT_INJ bytes
  0,32,...,224 to host values 0,25,...,175. Only 1x1 and 3x2 shapes were
  traced; a synthetic 3x2 fragment matches the selected offline write-side
  traversal. It is not a complete response parser or hardware compatibility
  check. Frame identification, calibration, UI state and physical units remain
  unresolved.
- `decode_map_motor_fragment_candidate` maps an isolated synthetic `Map_Motor`
  byte fragment to host row order. Only 1x1 and 3x2 synthetic shapes are
  modeled, with exhaustive one-cell byte inputs and selected multirow data
  traced for host versions 9.0 and 9.2. It cannot find the fragment in a frame,
  verify table dimensions or identify a compatible ECU.
- `decode_a1_motor_fields_candidate` extracts four host-labeled integer
  expressions from bytes 38..41 of the bounded 53-byte A1 candidate after
  the same checks as `decode_a1_candidate`. A selected isolated CIL slice was
  traced with synthetic values; it bypassed surrounding application state.
  These labels and values are not verified physical motor data and must not
  be used to operate hardware.
- `decode_online_brand_label_candidate` reproduces only the host display
  switch applied to the low nibble of online byte 27. It preserves the raw
  byte and nibble, including values the host labels `Other`. This is not a
  frame parser, identity verification, model compatibility list, or permission
  for any device operation. All 256 inputs were tested with an isolated CIL
  slice; preceding frame checks and subsequent host actions were bypassed.
- `serialize_idle_option_two_row_v92_candidate` covers a synthetic two-row,
  six-position idle option-grid fragment, not an entire page. The first five
  positions accept only selected traced unsigned integers; position five
  accepts only 0, 25, 50, 75 or 100. Host order is column groups 1, 4, 7,
  each top to bottom; the final value uses the traced percent transform.
  The host group also serializes other grids, which are not modeled here.
  UI, numeric conversions, real grid sizes, device mapping and hardware remain
  unverified.
- `oil_tab_integer_to_raw_candidate` covers only the tested `OilTab_PcToEcu`
  branch with host `B_True=1` and integer inputs 0 through 16: multiply by 500.
  Unlike the source's clamping outside this range, it rejects those inputs.
  Fractional float32 behavior, `B_True=0`, and real calibration fitment are not
  modeled. It must not be generalized to other grids or ECU versions.
- `trace_bulk_writer_dispatch_candidate` records a bounded model of the selected
  `proKeyWriterAll` caller gates: three caller-supplied preflight results, the
  host prompt at language resource 108 when `BLogin != 3`, the numeric
  `ECU_MODE < 4` check and the first page argument selected around version 9.1.
  It records a `proDgvEnter` call only for modes 0..3 and records the host's
  refusal branch for modes 4..15. Mode 0 passes the literal comparison despite
  having no `EcuName` display-label case; it is not a supported device category.
  `trace_single_grid_writer_caller_candidate` records only the toolbar caller's
  same comparison and a caller-supplied synthetic `RetPageNumber` value. Neither
  helper executes `proDgvEnter`, its remaining gates, a serializer, transport or
  any ECU operation. The target's resource-108 prompt is not GuzziOnBoard's
  physical-write risk acknowledgement, user consent or protocol authorization.
  Host mode values and page arguments do not identify a motorcycle, ECU,
  firmware or fitment.
- `match_write_suffix_candidate` reports only whether the last two bytes of an
  immutable, already-decoded candidate are `0xcd` and the caller-supplied page.
  This reduces the selected host text-parser predicate for well-formed
  three-characters-per-byte strings; it does not reproduce parsing, checksum,
  request correlation, timing or other receive checks. A match is **not** an
  ECU acknowledgement, successful write or persistence evidence.
- `advance_write_scheduler_candidate` reproduces only the traced `0xbc` page
  arithmetic over input pages `0x10..0xaa`, versions 9.0/9.2 and modes 0/1.
  It returns a candidate `proDgvEnter` page or records the selected host `BOK`
  branch after group 10. It does not serialize or send a page, model async or
  timeout behavior, or prove that an ECU received or stored anything.
- `trace_write_response_dispatch_candidate` combines that suffix predicate
  with the selected `0xcd` single-grid and `0xbc` scheduler branches. Calls are
  recorded as fields only; the callee is not invoked. The `BOK` field is a host
  flag, not success or verification. The suffix is intentionally weak: the
  interpreter's synthetic prefix variations show matching tails even when no
  complete response contract is established.
- `trace_host_tx_timer_candidate` records the selected `B_READY_TX` and
  `SwitchMode` ordering around `proTx100ms`, using a caller-supplied synthetic
  `ComTxString` result. The timer discards that Boolean and clears its ready
  flag; neither action proves that bytes reached a device. The helper does not
  open a port, send bytes, implement a retry policy or model timer concurrency.
- `trace_host_no_data_timeout_candidate` records one synthetic `ComNoDat`
  counter increment and the strict comparison against a caller-supplied
  threshold for `tNoRx > 250 / tmrRxCom.Interval`. It reports both the value
  after increment and the final counter after the selected path; a due timeout
  calls `proResetNoUart`, leaving the host counter zero. It records the first
  `0x69` retry argument, the subsequent `proIntoOnline` path, the selected
  online states 0, 1 and `0x5a`, and the no-retry branch for other states.
  Callees are not executed, no command/frame is built or sent, and the
  synthetic threshold does not establish timer units, a live timeout, ECU
  acknowledgement, recovery behavior or physical communication. Counter
  inputs are bounded to the checked `Int32` increment domain observed in CIL.

`proKeyWriterAll` (`0x060001d2`, CIL SHA-256
`b2de7edfe812d972714307f14a3039e65676e7a7976fff525676bd5202fe00a6`)
contains the selected bulk-dispatch branch. `tspBtnWriter_Click` (`0x06000304`,
CIL SHA-256 `fde23ce98add08a9fdef61060373a264fd0b71ddea2c5b97f974a40654fff3aa`)
contains the single-grid caller gate. The existing hash-guarded REA trace
records these caller gates with preflight, confirmation, `RetPageNumber`,
`proDgvEnter` and refusal UI calls stubbed. Its synthetic mode/version cases
are the source for these offline tests; the helpers do not run or revalidate
that interpreter, and no target application or hardware is executed here.

`RxWrOkOrErr` (`0x06000587`, CIL SHA-256
`88fd3e5884a34eb80455d96329661b775410b8647e174c9c9dcf4bfa8ca7b67a`) is the
selected suffix predicate; `RxShuDat` (`0x06000588`, CIL SHA-256
`b8c1162841d0a1fe772e2793384a3b947f8e19240636243da03ca9444cfeb8f9`) contains
the selected state dispatch. The prior hash-guarded trace reported a synthetic
620-case `0xbc` page sweep for the bounded page/version/mode domain, with
`proDgvEnter` stubbed. This patch's Python tests do not execute that CIL trace
or the application.

`proTx100ms` (`0x06000553`, CIL SHA-256
`724cc54ef18826c48c30127a7a255acbe4f0456376a5e2b69c216292fd577718`) contains
the selected timer ordering. `ComTxString` (`0x0600056e`, CIL SHA-256
`b400b45caeae09f907aa6460262e4582d3d445908f9e1ccac8507ad8a2d6b58e`) writes
its selected buffer and returns a Boolean that the timer discards. `ComNoDat`
(`0x06000589`, CIL SHA-256
`9e7f020cde9b1bb53f2c8a1395d3474a582a776d488987fea8bb565bb2a1bc89`) calls
`proResetNoUart` (`0x0600058c`, CIL SHA-256
`1fee58930819a02131be72f87e2f49f14a5064ec9fc4b89e6bdfc1bac525e483`) before
its timeout-state branch; `proIntoOnline` (`0x0600058a`, CIL SHA-256
`66d1a29d4fe4b82c8f0fe035831c8cdb1d693ae2a397c1c5302de6f27e45a80d`) is the
recorded online transition callee. These findings and helpers do not establish
actual scheduling, serial delivery, response arrival or a retry/recovery path.

`proRxOnLine` (`0x06000564`, CIL SHA-256
`7427dc096bf886379027c8b4b99befa936b540cd06053e38abfca2a2ab4c4229`)
and `proRTuart` (`0x06000562`, CIL SHA-256
`8c53de4508259d4fceff6af51fb6c38266915527b5dfd21158fec417fa7aef98`)
compare first plus last bytes with 255 and compare the modulo-256 sum of all
but the last two bytes with the penultimate byte. `proRT_Dat` (`0x06000560`,
CIL SHA-256 `b940a21d59e7cfbe455a4bcdbe3c4d976ceeff7acca6e66ed3e9186370064175`)
reads an RPM-named field through `Rd2Byte`. `proTxCommand` (`0x06000554`, CIL
SHA-256 `35d42666223f73518cc5f8e7464fc61495a8237fe7d3ceee45157a57a4d12748`)
builds the selected command buffers. None of these routines alone is a complete
specification. Each identifier is specific to the exact build above.

The module has no transport, CLI registration, writes, flashing, live-data
service, authentication, or tuning support. Never use the receive checks as
an ECU image checksum. The tests use constructed bytes, not independent vendor
vectors or device captures. Independent authorized captures, exact firmware and
ECU identification, protocol and failure-path analysis, recovery planning and
hardware verification remain necessary before any device-facing integration.

```sh
python -m unittest discover -s tests -p 'test_nlk_offline_research.py' -v
```
