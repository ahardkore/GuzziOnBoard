# Kawasaki public-research audit

**Review date:** 2026-12-08
**Scope:** the next motorcycle brand after the bounded Ducati pass. This
review separates Kawasaki KDS K-Line, KDS3-era passive CAN, the
Concours 14 KDS3/CAN source candidate, Ninja 7 Hybrid KWP-on-CAN, modern
Ninja 650 OBD/CAN evidence, and model-listing evidence rather than treating
the brand as one ECU or one protocol.

**Boundary:** static, public-source, and offline analysis only. No upstream
application or script, source binary, adapter, serial port, CAN interface,
Kawasaki motorcycle, Kawasaki ECU, calibration image, security exchange,
service routine, calibration mutation, flash, power-loss test, or recovery
operation was executed. Historical source imports only produced hash and
inventory receipts in `/tmp`; no upstream source, capture, calibration, or
vendor content was copied into REA.

**Disposition:** public evidence supports several narrowly described,
source-scoped read-only or passive research boundaries. It does not establish
a universal Kawasaki profile, an exact ECU/model/year/market tuple, a complete
backup, a calibration definition, checksum or signature admission, security
access, programming authorization, or recovery. No Kawasaki write or flash
capability is added or enabled by this audit.

## Executive conclusion

Kawasaki evidence must remain in eight source/model/transport lanes plus
separate catalog-only leads. The Concours 14 entry below is a new,
lower-confidence source candidate and does not merge with the passive KDS3
forum lane:

1. **2006 ER-6n KDS K-Line.** Gabriele Randazzo's MIT-licensed `iKawa` README
   reports physical testing on one 2006 ER-6n. Its source uses a Kawasaki
   K-Line/KDS startup and a closed set of local-identifier reads. The model,
   market, ECU part number, software revision, and raw capture are not
   established beyond that source report. Its local IDs and formulas are
   candidates for that source target, not Kawasaki-wide PIDs.
2. **2012 Versys 650 and general KDS K-Line research.** Aster94's
   `Keyword-Protocol-2000` README lists a tested 2012 Versys 650 and its
   source contains Kawasaki request IDs and conversions. The REA adaptation is
   synthetic-tested only. `KDS2Bluetooth` supplies a separate GPL source with
   broad KDS/SDS claims and read/DTC/control surfaces; those claims do not
   identify a particular ECU or authorize any operation.
3. **2013 Z1000SX / Ninja 1000 KDS source candidate.** `tomnz/kawaduino`
   identifies its project as a 2013 Z1000SX and documents a `0x11` ECU,
   `0xF2` tester, 10400 baud, `0x21` register reads, and candidate RPM,
   speed, and coolant conversions. The pinned tree has no committed raw
   transcript and no license file; REA therefore labels this lane
   `source-reported candidate` and does not treat it as independent fitment
   proof. Its `0xF2` address overlaps the W230 source while its formulas do
   not, which is a reason to keep the lanes separate.
4. **2024–2026 W230 ISO-14230 K-Line.** `digitwolf/w230` documents a
   ride-verified 2024 W230 and concrete fast-init, session, framing, and
   register observations. They are specific to that source's W230 ECU and
   must not replace ER-6n, Versys, Z1000SX, or other Kawasaki maps. Its own
   firmware is intentionally read-only on the ECU side.
5. **Ninja 7 Hybrid KWP-on-CAN.** `kawasaki-can-hack` reports a 500 kbit/s CAN
   request/response path, source-reported identity/live-data/DTC reads, a
   source-reported routine probe, and unresolved six-byte SecurityAccess. This
   is a different transport and controller family from every K-Line lane.
6. **KDS3-era passive CAN candidates.** One Arduino forum observation set
   proposes broadcast IDs and candidate fields for RPM, speed, temperature,
   gear, buttons/status, and TPMS. It is passive-broadcast evidence only; the
   diagnostic range is not decoded and no diagnostic session is validated.
7. **2011 Concours 14 / GTR1400 KDS3/CAN source candidate.**
   `Maxkazoo/Kawasaki-CAN-Torque-Adapter` names a 2011 Concours 14 and
   reports source-level candidates for a 500 kbit/s CAN bus, broadcast IDs
   `0x100`, `0x110`, `0x120`, `0x121`, and `0x32F`, plus a `0x7E4` to `0x746`
   KWP-like request/response path. The inspected head contains implementation
   and maintenance notes, not a committed raw capture; the analyzer therefore
   keeps this as a low-confidence exact source lane and never treats it as the
   forum's passive table or as general KDS3 fitment.
8. **Modern Ninja 650 / EX650 OBD-CAN source lane.**
   `flexhack/kawasaki-can-tools` is a separate source-reported 2025 Ninja 650
   read-only OBD/CAN lane; its `0x7DF`/`0x7E0`/`0x7E8` and 500 kbit/s claims do
   not merge with the Concours or Ninja 7 CAN candidates.
9. **Modern Z650 and ZX-6R research-only profiles.** Commercial model pages
   provide candidate model/year/ECU information only. They do not provide a
   validated transport, ECU identity exchange, image, definition, checksum,
   or programming/recovery path.

A local identifier, CAN arbitration ID, source formula, ECU label, or model
listing is not an SAE PID, authenticated ECU identity, model authorization,
calibration definition, checksum, or write permission. Keep ECU identity,
memory read/backup, calibration editing, security access, checksum repair,
write/flash, and recovery blocked until exact independently validated evidence
exists.

## Source boundary and receipts

The following exact public heads were checked out into scratch directories and
inventoried with REA's historical reference-source importer. The full receipts
are outside Git. The receipt hash is the SHA-256 of the JSON full-inventory
output; the root is the importer content root. An inventory proves source
identity and file hashes, not runtime behavior or physical fitment.

| Source                                                                                                                            | Pinned commit                              | License boundary                                                                                                                                                                                           | Receipt and root                                                                                                                                                                                                                                                                             | Relevant inspected members                                                                                                                                                                                                                                                                   |
| --------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| [`gabrielerandazzo/iKawa`](https://github.com/gabrielerandazzo/iKawa/tree/79eb9049d13037be6fd91b8a1d1acd164ca70104)               | `79eb9049d13037be6fd91b8a1d1acd164ca70104` | MIT; the pinned `LICENSE` is retained in the scratch checkout                                                                                                                                              | `/tmp/rea-kawasaki-ikawa-reference-full.json`; receipt SHA-256 `5bcb7cbcd96baa0d4e2f1cfbdc5013e48b12192e65633ea82e2ead2823ea106c`; root `14ec0b1e59e9d630f58b0d7ce4087980d685ac238df54c85a5ac6bf1b5982ab3`; manifest `hsm_a13311d049a4d63ac736e5c1bd61e25c409d238888c26cccaa68a9a927b142d4`  | `README.md` SHA-256 `13e5559dbe9114cfdf74b4ef9920f11f7728340b4a42069f5f47b8845631e692`; `ikawa/Kline.cpp` `0f2ebc5cc60e4320636d735e873f61fbbefd422a6013f39bf2d84270893f32b4`; `ikawa/Kline.h` `962b1914eff3abad19d1f9343793a237f18f04a15bd2513bca1fd6301e27b1fa`                             |
| [`digitwolf/w230`](https://github.com/digitwolf/w230/tree/c4e11d7dc54bf76470512da18361faab00e72dcf)                               | `c4e11d7dc54bf76470512da18361faab00e72dcf` | MIT; the pinned `LICENSE` is retained in the scratch checkout                                                                                                                                              | `/tmp/rea-kawasaki-w230-reference-full.json`; receipt SHA-256 `dd1f93470480389edab5d5cbe5cd3cedc4735e667efa7a85806aac8125765b43`; root `28ce91fb4daf0c836267bfc9eb87296e2ac49e72eb83e823e18d7b02b044aa7f`; manifest `hsm_2a424837b0ecd88d341b1c26734b7b3b1eab57e7dc394d3bd74728d4862c8d51`   | `README.md` `c79dc7f6ede063d667a59c035a27c61a17b78eaf4daa5cb18674abfa3513dcac`; `docs/kds-protocol.md` `be4b87fe10040602d3547d749add6bb4247360ffa46434725c1596bd1becf0ec`; `firmware/core/src/kds_proto.rs` `b59e55258a8c773c382b3660914e33b098ca9ba3190c73de6feb9aab21618794`               |
| [`mgithens1/kawasaki-can-hack`](https://github.com/mgithens1/kawasaki-can-hack/tree/26820ddf88d682c7071b0825252c7fa0b82c709a)     | `26820ddf88d682c7071b0825252c7fa0b82c709a` | MIT; the pinned `LICENSE` is retained in the scratch checkout                                                                                                                                              | `/tmp/rea-kawasaki-ninja7-reference-full.json`; receipt SHA-256 `7d7b024d8b0e9e6c4940cd2fd9246581290a07e6d9efd49a702e6ceec9192c41`; root `413fa845e66692bf7465973c77d9145ee123709bad7231a62ee441331ad673e9`; manifest `hsm_85545f70363335db725725b1a1fce410653074f9af6b5db09f8d96179db86b3a` | `README.md` `8928138ab397078175ac536779941503df19b0fad93278cff409259a15a32d81`; `CAN_DECODE.md` `0b0c4a17bd72dfb8352b677a6e773eea965c937cd67edca73d8aed31ae06406f`; `scripts/kawasaki_clutch_relearn.py` `98582e875fadb54fe9673f80af86c0883300c6b21b4219646525fc9c31a15234`                  |
| [`HerrRiebmann/KDS2Bluetooth`](https://github.com/HerrRiebmann/KDS2Bluetooth/tree/bb8be32a6ed54d995c838bb58af528731fc8fae1)       | `bb8be32a6ed54d995c838bb58af528731fc8fae1` | GPL-3.0 root license; no KDS-specific source was copied                                                                                                                                                    | `/tmp/rea-kawasaki-kds2-reference-full.json`; receipt SHA-256 `7fba27dc8cc897a30c004036a60a43b7960cad860cc817f86c8dfe66ebd1d5a5`; root `c0bbc86cadcf0861a780ec25fbf7014e837e2ab168230daf33b16ed7add84f4d`; manifest `hsm_89866f641e42eb9c96e7eed05e7495eebff1a460f354df0054b969710d48f4d0`   | `README.md` `e0067fa7576844048285c78d238d335176ecfa3abc9d0766b42a3c46d069f48d`; `Bike_Diagnostic_System/KLine.ino` `3a448cc85a1dff39cccfe932eb376481b5ed95e148593c05ba5c8a5ecb442e0d`; `Bike_Diagnostic_System/TKawa.ino` `6c6f822e6483b521163a3769433c941267ed03b4b8f0fc8aa34ea912757a13ad` |
| [`aster94/Keyword-Protocol-2000`](https://github.com/aster94/Keyword-Protocol-2000/tree/94c4ff0675cc24d7b21c98da0fca2d14b892d5f3) | `94c4ff0675cc24d7b21c98da0fca2d14b892d5f3` | GPL-3.0 root `LICENSE`; `src/ISO.h`, `src/KWP2000.cpp`, and `src/KWP2000.h` carry Aster94 MIT notices. These notices are not a blanket license for the whole repository or for unrelated bundled documents | `/tmp/rea-kawasaki-aster-reference-full.json`; receipt SHA-256 `3c29441ca4238fdfac8bd478ccaf7431bb95ed29198c824df3e8f5a2ac625a9a`; root `4cf2311eb397c71736ddb409177842e2df63e767bf5c0676060dfb00f87c9eaf`; manifest `hsm_2a6ca4356be6230a8d9024c731911f9bd82a32e752c48580b23660e580eb2bb0`  | `README.md` `196f172a747590282cd82cdc0c367c2e699f689e9f7b3766bf9bb57e9f83e77c`; `src/ISO.h` `7c630485f582d80502a206e01398fe170ebd9386c6a4e46bbdb98febb457a70b`; `src/KWP2000.cpp` `1defe8a2eb5bbfc4f5497e19bd543e47f3d5c23a3d7bc78faa1a3ab9f3f65f28`                                         |
| [`ahardkore/GuzziOnBoard`](https://github.com/ahardkore/GuzziOnBoard/tree/53f02da79801ae377bae0306193c42f1c98aca2b)               | `53f02da79801ae377bae0306193c42f1c98aca2b` | Existing pinned REA research source; Kawasaki source licenses are preserved in that scratch tree, not copied by this audit                                                                                 | Existing `/tmp/rea-guzzionboard-reference-full.json`; root `4a36ba1a28235745b7f9cbfde4782d3227a4916eb1c6e81080155d41ddc0262c`; existing manifest `hsm_9114ec6b4fbc591093ece2c5df429a55f005b941827a80e01993d87315e3934e`                                                                      | Kawasaki notes, catalogs, protocol modules, and synthetic tests listed below; selected Kawasaki note/module hashes are retained in the source inventory                                                                                                                                      |

| [`flexhack/kawasaki-can-tools`](https://github.com/flexhack/kawasaki-can-tools/tree/e25f25e0dd3f0eece87fa5c34576e9a3fcd897db) | `e25f25e0dd3f0eece87fa5c34576e9a3fcd897db` | No root license metadata was detected in the pinned inventory; source observations are cited, not copied | `/tmp/rea-kawasaki-can-tools-reference-full.json`; root `c20983d34cd7948087db109799ae2af9c02b4e5a6a4980979fd07da124a125be`; full receipt remains outside Git | `README.md` `6a1be84fdf0fd12c53d2fea7a09da90a2f8ede6275de4229a9ca25a074c2b03ed`; `kawasaki_obd_logger.py` `e8de59017f07119adfd961cc9afdaaa28fbaeba2f9e103360de5582e43ea431e`; `ecu_safe_dump.py` `d04a1ac9b7f2445f6e829a943c999183efd35c5a5f53d4ca99eb65628136c3e6` |
| [`Eztys/KDS`](https://github.com/Eztys/KDS/tree/0aeec1bd6fb9028035b1df91429e21428a8a45ce) | `0aeec1bd6fb9028035b1df91429e21428a8a45ce` | GPL-3.0 root license; no source was copied | Triage-only scratch checkout; no full inventory receipt was generated | `README.md` `090e14a4e404d64d275b153bd5e9f3e67bc58cf4ccafc5bb318608a71d0a90ac`; `src/KDS.cpp` `66d6586b7a56dcc94604401b7916e03c3d3a11c91f1efefe43c692b637b5522f`; `src/KDS.h` `1b2496ecc89958364075940d3ea7738a4f15e92623949174bb78a000e2ff05a3` |
| [`tomnz/kawaduino`](https://github.com/tomnz/kawaduino/tree/02d1278806635b166deaaf3b6f9edfbf58e7ca02) | `02d1278806635b166deaaf3b6f9edfbf58e7ca02` | No license file was found in the pinned tree; source claims are cited, not copied | Triage-only scratch checkout; no full inventory receipt was generated | `README.md` `85a4e055ede2c07473ff2ae9b138e6181de0b21e4fc71dd30420d0b6155281b0`; `kawaduino.ino` `93fdeb304cdcd3e0dad7da66d53da6fd1726c6278708503bf0687a8cc27a6243`; `kawaduino.h` `8b3acf69af3efe6f1c0dd45e913c9efebf62b79e8937c8d8d9db890690816825` |
| [`uronour/suzuki-Kawasaki-ecu-tool`](https://github.com/uronour/suzuki-Kawasaki-ecu-tool/tree/4f92cc2adab254595b08c21e2c90b4c57d2e9cc6) | `4f92cc2adab254595b08c21e2c90b4c57d2e9cc6` | No root license metadata was found in the pinned tree; source claims are cited, not copied | Triage-only scratch checkout; no full inventory receipt was generated | `KAWASAKI.md` `851e6873ef9646bb0c4995e76253127da1c3f1dd7b610f76ef6d4e7142c8b420`; `firmware/esp32_kline/src/main.cpp` `2fbc6a111ad0cd7a7a43ff1dab991da4c39c87e94235f2dc25567c8b717d1041`; `OPCODE_CONTEXT.md` `62fc232aefd408cb8299244a182a37fffe7464e1c7f4858ff2739a5f9b5bc321` |
| [`pingywon/Ninja650Tune`](https://github.com/pingywon/Ninja650Tune/tree/f91898cde8cc6b0e743c8d4666dd0b2d0f40c112) | `f91898cde8cc6b0e743c8d4666dd0b2d0f40c112` | MIT covers original code/docs; recovered PCV maps and third-party materials retain separate rights | `/tmp/rea-kawasaki-Ninja650Tune-reference-full.json`; root `265b762fe2fd0988fdfc5aafb14e23af626db273a273dd48c77093618fedcb7b`; full receipt remains outside Git | `README.md` and `docs/BINARY_AUDIT.md`; Power Commander V container/map evidence only, not OEM ECU protocol or calibration-image proof |
| [`tientuk3/DensoToXDF`](https://github.com/tientuk3/DensoToXDF/tree/15fdf85a8c1042c928a9e65ab5a68e354887226a) | `15fdf85a8c1042c928a9e65ab5a68e354887226a` | Pinned source license/redistribution terms remain separate; no Kawasaki transport is inferred | `/tmp/rea-kawasaki-DensoToXDF-reference-full.json`; root `3485d3928d3b21d24538911eae8358ea6d8eeb479204d57e365481c7d54ecee4`; full receipt remains outside Git | `README.md`, `src/xdfgenerator.py`, and `test/32920-41G00.xdf`; offline Denso/XDF parsing only |
| [`Maxkazoo/Kawasaki-CAN-Torque-Adapter`](https://github.com/Maxkazoo/Kawasaki-CAN-Torque-Adapter/tree/ce06cf7ab28a81abfcb830a75669240e078e01a6) | `ce06cf7ab28a81abfcb830a75669240e078e01a6` | No root `LICENSE` was found at the pinned head; README claims GPL-3.0, but the binary wiring workbook and source terms were not copied | Triage-only scratch checkout; no full inventory receipt was generated | `README.md` SHA-256 `ed21360fd49be7338d55b646297bc472e1b8e898a280a63300224db852797d4b`; `CAN_Diag_Via_OBD2/Acquisition_Notes.txt` `a69d6ca60008e8a9d3ca7a3072e0527a826cf7e3e12238a2abb81233026f063c`; `CAN_Diag_Via_OBD2/CANBus.cpp` `56cbcb031d40dbd2844a988840a72675800d917e1c55d0a80ea34cdf47d08de8`; `DataConversion.cpp` `8a1e1001bc4f99136fe5163509091eecdc95783b87b99efc53cc50e76fa80169`; `Version.h` `05cdeddd9fca0843342ef46859126f140bdf10d1dfa13ca141acb2d138930489` |
| [`drowland341/pwc-scan-desktop`](https://github.com/drowland341/pwc-scan-desktop/tree/a39260e9ef5dd201267fd37e434982995a15dee5) | `a39260e9ef5dd201267fd37e434982995a15dee5` | MIT; the pinned `LICENSE` is retained in the scratch checkout; no PWC source was copied | Triage-only scratch checkout; no full inventory receipt was generated | `README.md` `d5aee42a07021989f30bbba3fe147378a0f5a7df19182b0c622f6c79455bfc30`; `kline.py` `13dd955fdd452c130fb3d6bd84803679ce998a9cf19634aa353bde0665f140eb`; `channels/kawasaki.json` `7732303692c2a966f995796c664cc0d069c7ee0511a294431311f7a7fb5d146e`; `selftest.py` `a2191c1aeb47cb944c124d77220bfb9346625b6bc6b1fb5d06dd56bb6ff4778a` |
| [`fpoussin/OBDGate`](https://github.com/fpoussin/OBDGate/tree/eb47dc14ff3885148c849c427cddcc480ea81245) | `eb47dc14ff3885148c849c427cddcc480ea81245` | GPL-2.0 text in the pinned `LICENSE`; no firmware or Kawasaki protocol source was present | Triage-only scratch checkout; no full inventory receipt was generated | `README.md` `6234b7db84b4761feeef25e3eac38e69b072ab6d0f4b9ee00d2f6c7982d88cdd`; `board/board.ioc` `ca45cbfbb467400b95fdca9d512c1aa79baf07b7a41f4ca5acd4afae8a36c0a8`; `board/board_revA.sch` `72a35d8185ece439cc505d54fc588905fa44d40371bdaffc0da118e5ac0ccc80` |

The forum table, the empty thermometer repository, and commercial pages below
were not treated as source-code receipts:

- [Arduino Forum KDS3 CAN thread](https://forum.arduino.cc/t/kawasaki-kds3-can-protocol-looking-for-request-response-ids-and-frame-format/1455097), one user's observation table; no code license or raw capture bundle was identified.
- [phophollety/KDS_Thermometer_test](https://github.com/phophollety/KDS_Thermometer_test) was cloned for inspection but contained no commit/tree (`git clone` reported an empty repository). It therefore has no pinned source, license, protocol evidence, or REA lane.
- [Woolich Racing Ninja 650 / EX650 2026 listing](https://www.woolichracing.com/products/kawasaki/ninja-650-ex650/2026/2026-kawasaki-ninja-650-ex650-ecu-flashing.aspx), [Z650 listing](https://www.woolichracing.com/products/kawasaki/z650/kawasaki-z650-ecu-flashing.aspx), and [ZX-6R 636 2026 listing](https://www.woolichracing.com/products/kawasaki/zx6r-636/2026/2026-kawasaki-zx6r-636-ecu-flashing.aspx) are commercial model/feature pages, not open source or exact-target evidence. The ZX-6R URL is retained as a research lead only; no vendor content was copied.

No source code, calibration file, raw capture, proprietary definition, commercial
payload, or license text from these sources was added to REA by this audit.

## Supplemental KDS/CAN source triage

The follow-up pass compared pinned KDS/CAN repositories and newly inspected
public leads with the existing ER-6n, Versys, W230, and CAN lanes. Their claims
do not collapse into one Kawasaki protocol profile.

### Eztys/KDS: useful transport mechanics, no fitment admission

The pinned GPL-3.0 `Eztys/KDS` library is explicitly a low-level ISO-14230
K-Line library. Its `KDS.h`/`KDS.cpp` provide useful parser-mechanics evidence:

- 10400 baud, ECU `0x11`, tester `0xF1`, and 8-bit additive frame sums;
- a `0x81` single-byte start-communication frame and `0x80` separate-length
  addressed frames;
- fast-init timing, request-byte echo checks, ISO P2/P3/P4 timing windows,
  addressed response checks, and the source-reported `0x10 0x80` diagnostic
  session; and
- positive-response checking as request service plus `0x40`.

This is corroboration for bounded K-Line framing and timing mechanics only.
The README says higher-level features are still under development; it does not
name a tested model, ECU part number, market, raw transcript, local-ID map,
calibration image, or write contract. REA uses the mechanics only in its
offline frame validator and does not treat `0x11`/`0xF1`, `0x81`, or `0x10`
as universal Kawasaki fitment.

### tomnz/kawaduino: a separate, lower-confidence Z1000SX candidate

The pinned `tomnz/kawaduino` README and source comments identify a **2013
Z1000SX (Ninja 1000)** context. The code uses ECU `0x11`, tester `0xF2`, 10400
baud, fast init, `0x21` local-register requests, and `0x61` responses. It
lists `0x09` RPM as `A × 100 + B`, `0x0C` speed as a two-byte value divided by
two, and `0x06` coolant as `(A - 48) / 1.6`. It also lists other register
widths, but many are explicitly unknown or unverified.

The pinned tree contains no committed raw transcript, ECU label, software
identity, or license file. REA therefore adds only the explicit
`z1000sx-2013-kline` offline analysis lane, labels every decoded value as a
source-reported candidate, and records the missing transcript in the lane
metadata. This lane is not a synthetic Kawasaki context and is not physical
support. Its `0xF2` tester address overlaps the W230 source while its `0x09`
and `0x0C` arithmetic differs; identical headers cannot establish shared
fitment or a shared map.

### Maxkazoo/Kawasaki-CAN-Torque-Adapter: Concours 14 source candidate

The pinned head identifies a **2011 Kawasaki Concours 14 / GTR1400** target and
contains an Arduino Nano/MCP2515/Bluetooth adapter. Its source comments and
maintenance notes report a 500 kbit/s CAN bus, broadcast cache candidates
`0x100` RPM, `0x110` speed, `0x120` coolant, `0x121` gear/neutral, and `0x32F`
fuel-flow, plus diagnostic CAN IDs `0x7E4` (request) and `0x746` (FI response).
The adapter sends padded eight-byte candidates beginning `02 10 80` and
`02 21 PID`, and recognizes `02 50 80` and `04 61 PID DATA_H DATA_L` replies.

The source's conversion code labels the broadcast and fuel fields as working
or provisional assumptions. In particular, `0x32F` is a big-endian raw
candidate and `FuelFlowConversionKnown()` remains false even though
`Version.h` records a provisional coefficient derived from a reported
motorcycle-meter comparison. The source notes also state that the coefficient
was calibrated against Torque and the motorcycle display, but the pinned
repository contains no committed raw CAN capture, exact ECU label, software
identity, or independent reproduction of the comparison. The README claims
GPL-3.0 while no root `LICENSE` was present; the binary Japanese wiring
workbook was inspected only as a filename/format and was not copied.

REA therefore adds `concours14-2011-kds3-can` as a low-confidence,
source-scoped offline lane. It keeps the source's direct padded CAN/KWP-like
frames separate from ISO-TP and standard OBD lanes, permits only candidate
broadcast decoding and the listed read/session observations, hashes raw bytes
by default, and blocks SecurityAccess, control, memory, programming, and
mutation services. This is not a physical fitment claim and does not enable
transmission.

### drowland341/pwc-scan-desktop: separate personal-watercraft K-Line lane

The pinned MIT repository is a Windows **Kawasaki personal-watercraft**
scanner, not a motorcycle ECU project. Its README describes KDS over a
K-Line-capable USB OBD2 cable, a configurable local-ID scanner, logging, and a
read-only fault-code page. The code's default settings use 10400 baud, tester
`0xF1`, auto ECU addresses `0x11` and `0x28`, optional session `0x80`, and
local-ID requests of the `21 <pid>` form. The built-in `kawasaki.json` is
explicitly for a 2007 Ultra LX, with unverified source/user measurements for
RPM, throttle, pressure, temperature, oil temperature, and battery; the README
also mentions a 2024 SXR160 comparison.

This is useful corroboration that Kawasaki-branded K-Line tools can expose
source-editable local-ID channels and bounded read/DTC workflows, but it is a
PWC/Ultra-LX source boundary. It does not establish motorcycle Concours,
Z1000SX, W230, ER-6n, or Versys fitment, and no PWC capture or app was run.
No REA lane or shared PID formula is added from this repository.

### fpoussin/OBDGate and phophollety/KDS_Thermometer_test: no protocol admission

The pinned `OBDGate` head contains a short README claiming an ELM327-compatible
Honda/Kawasaki motorcycle interface and a WIP board with CAN and K-Line nets,
but no firmware, transport settings, request/response bytes, model, or raw
capture. Its GPL-2.0 license applies to the repository; the board alone is not
Kawasaki protocol evidence. The thermometer repository cloned empty, so no
commit or inspectable source exists. Neither source justifies a lane, fitment
claim, or analyzer decoder.

### uronour/suzuki-Kawasaki-ecu-tool: documentation claim not independently
validated

The pinned `KAWASAKI.md` claims KDS support for a 2004 ZX-10R and lists
`0x11`/`0xF1`, 10400 baud, fast init, and local IDs `0x04`, `0x06`, `0x09`,
`0x0B`, and `0x0C`. The surrounding repository is primarily a Suzuki SDS
project. Its generic protocol reference contains memory, download, transfer,
and SecurityAccess tables, but those tables are not Kawasaki evidence.

The inspected `firmware/esp32_kline/src/main.cpp` does not supply a captured
ZX-10R transcript or an independently attributable Kawasaki service exchange;
its live-data path is a generic/emulator-shaped bridge with different SDS-like
IDs and `0x62` responses. The README and project context also retain Suzuki
GSX-R assumptions. This source is retained as a negative evidence result: no
`zx10r-2004` lane, PID table, memory operation, SecurityAccess behavior, or
programming capability is added to REA. The project is cited, not copied, and
its broad tables remain blocked.

### CAN comparison outcome

The pinned `flexhack/kawasaki-can-tools` source remains the strongest public
read-only lead for the 2025 Ninja 650 / EX650 OBD lane: it reports functional
`0x7DF`, physical `0x7E0`, response `0x7E8`, 500 kbit/s, and standard OBD
read/DTC/identity reads while explicitly excluding clear, security, memory,
and programming operations. The pinned `mgithens1/kawasaki-can-hack` source
remains a separate Ninja 7 Hybrid KWP-on-CAN and passive-broadcast lane. Its
source contains active SecurityAccess-attempt tooling, but that tooling was
not executed and no algorithm or authorization is admitted. No additional
CAN lane is justified by this comparison.

## 1. 2006 ER-6n: iKawa-derived KDS K-Line

### 1.1 What the pinned source claims

The iKawa README says that the device was physically tested and fully
functional on a **Kawasaki ER-6n (2006)** for live ECU parameters. It also says
that compatibility with most mid-2000s to early-2010s Kawasaki models using a
similar 12 V K-Line/KDS protocol is theoretical. The first statement is a
source-reported single-bike result; the second is not a fitment matrix.

The inspected source sets:

- ECU address `0x11`, tester address `0xF1`;
- `ECUBAUD 10250`, 8N1, a 300 ms high / 25 ms low / 25 ms high startup pulse;
- a source-reported `0x81` response containing `C1 EA 8F`, followed by
  `0x10 0x80` and a `0x50 0x80` positive response;
- addressed KWP-like frames with a separate length byte and an 8-bit sum over
  the preceding bytes; and
- a listed local-identifier read set, with no ECU identification service,
  memory read, calibration image, or programming path in `Kline.cpp`.

The source's `sendRequest` implementation is a transport/parser, not a proof
that the named formulas are correct on every ER-6n ECU. The pinned tree has no
committed raw session transcript or calibration image that joins the source
claim to an ECU part number, market, or software revision.

### 1.2 Source-derived local IDs, kept target-scoped

| Local ID | Source label or operation | Source formula / shape                                                             | Audit status                                                               |
| -------- | ------------------------- | ---------------------------------------------------------------------------------- | -------------------------------------------------------------------------- |
| `0x02`   | starter-switch candidate  | non-zero one-byte value presented as true                                          | ER-6n source candidate; not a general Kawasaki switch                      |
| `0x04`   | throttle candidate        | `((raw16 - 226) × 100 / 635) + 2` percent, with source integer/truncation behavior | source calibration candidate; no controlled throttle capture in this audit |
| `0x05`   | air-pressure candidate    | `(a × 100 + b) / 2`                                                                | source candidate; meaning and units not independently validated            |
| `0x06`   | coolant candidate         | `(a - 48) / 1.6` °C                                                                | source-reported conversion only                                            |
| `0x07`   | intake-air candidate      | `(a - 48) / 1.6` °C                                                                | source-reported conversion only                                            |
| `0x09`   | engine-speed candidate    | `a × 100 + b` rpm, decimal weighting rather than a 16-bit big-endian value         | ER-6n source formula only                                                  |
| `0x0A`   | battery candidate         | `a / 12.75` V, rounded by the source                                               | source-reported conversion only                                            |
| `0x0B`   | gear/status candidate     | raw one-byte response                                                              | interpretation unverified                                                  |
| `0x0C`   | speed candidate           | `(a × 100 + b) / 2` km/h                                                           | ER-6n source formula only                                                  |
| `0x44`   | elapsed-counter candidate | source treats four bytes as seconds and displays hours/minutes                     | semantics unconfirmed                                                      |

These identifiers are Kawasaki KDS local IDs, not SAE OBD-II PIDs. Even within
the Kawasaki material reviewed here, the same numeric ID has different widths,
labels, or arithmetic on other targets. No ER-6n ECU identity, complete read,
DTC map, checksum coverage, security exchange, calibration definition, or write
admission is established.

### 1.3 REA boundary

The pinned GuzziOnBoard `kawasaki_er6n.py` implementation deliberately accepts
only `0x10 0x80` and the listed `0x21` local-ID reads, validates response
addresses, response lengths, identifier echoes, and frame checksums, and has
synthetic tests only. It is a bounded source-scoped parser/session shape, not
an independently hardware-tested ER-6n capability. It refuses arbitrary
requests and exposes no memory, write, actuator, security, checksum-repair, or
recovery operation.

## 2. Versys/general KDS K-Line research

### 2.1 2012 Versys source boundary

Aster94's README lists **Versys 650, 2012** as successfully tested and says the
same library also targets Suzuki. Its Kawasaki branch uses 10400 baud, ECU
address `0x11`, tester address `0xF1`, fast initialization, `startCommunication`
`0x81`, and `startDiagnosticSession` `0x10 0x80`. Its Kawasaki request table
includes local IDs `0x0B`, `0x09`, `0x0C`, `0x04`, `0x07`, `0x05`, and `0x06`.

The source's Kawasaki arithmetic is not the ER-6n arithmetic:

- RPM is calculated as `((A × 255 + B) / 255.0) × 100`;
- speed is read from a source-specific response position as a one-byte value;
- intake pressure is a source-specific scaled value;
- intake and coolant temperature use the source's `(raw - 48) / 1.6`
  conversion; and
- the source exposes generic DTC reads and a DTC-clear operation in addition
  to live reads.

The repository README is a source report, not a raw capture package. It does
not establish a Versys ECU part number, full software/calibration identity,
market, image geometry, checksum/signature, or a general fitment rule for
other Kawasaki models. A formula from this source must not be applied to the
ER-6n, W230, Ninja 7, or KDS3 lanes.

The REA `kawasaki_versys650_2012` and separate `kawasaki_kds_research` profiles
are synthetic-tested raw KDS research adaptations. They expose no verified
ECU identity, memory, programming, or simulator. The broad KDS profile remains
an ECU/model-selection lead, not a permission to scan arbitrary motorcycles.

### 2.2 KDS2Bluetooth as a supporting lead, not a universal decoder

The GPL-3.0 `KDS2Bluetooth` source describes an Arduino/L9637D K-Line reader
and says its newer project supports many KDS/SDS bikes. Its Kawasaki path
corroborates common 14230 framing ideas, fast-init timing, addressed frames,
`0x81`/`0x10 0x80` startup, `0x21` live reads, DTC reads, and source-level
DTC-clear/control mappings. It also contains raw passthrough and emulator
material.

Those broad claims and generic service handlers do not prove that a named
Kawasaki model, ECU, market, address, or local-ID formula is supported. The
source includes state-changing operations such as clear-DTC and control/timing
paths; none is promoted, executed, or treated as safe by this audit. No KDS2
capture, model-specific ECU label, calibration image, or recovery demonstration
was found in the inspected source boundary.

### 2.3 License separation

Aster94's repository has a GPL-3.0 root license while the inspected source
headers carry Aster94 MIT notices. KDS2Bluetooth has a GPL-3.0 root license.
This audit copies neither implementation. If source is ever redistributed or
adapted, the applicable per-file notice, repository license, and bundled
third-party-document terms must be reviewed separately.

## 3. W230: source-reported ISO-14230 K-Line evidence

### 3.1 What is unusually concrete, and what it still does not prove

The W230 README and protocol notes say the firmware was ride-verified on a
**2024 W230** and describe the 2024–2026 W230 ECU as follows:

- single-wire K-Line at 10400 baud, 8N1;
- a 25 ms fast-init low pulse produced by transmitting `0x00` at 360 baud,
  after at least 300 ms idle and followed by the startup request immediately;
- W230 source address/target framing using ECU `0x11` and tester `0xF2`;
- `startCommunication` `81 11 F2 81 05` with source-reported positive payload
  `C1 EA 8F`, followed by `startDiagnosticSession` `10 80` and positive `50 80`;
- separate-length-byte response framing, 8-bit sum checksums, K-Line echo
  handling, and a source-measured approximately 55 ms post-response quiet
  interval; and
- read-only polling of selected local IDs.

The repository says every listed wire sequence is a capture from that bike and
records bench/ride verification. That is strong W230-specific source evidence,
not independent REA hardware validation and not proof for another Kawasaki ECU.
The source repository contains no committed capture file or full calibration
image. The W230's own ESP32 firmware may be flashed or updated as a device;
that is separate from writing the motorcycle ECU and must not be read as ECU
programming evidence.

### 3.2 W230 register boundary

| Register/service          | Source-reported result                                                                             | Boundary                                                             |
| ------------------------- | -------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------- |
| `0x09` via service `0x21` | two-byte big-endian quarter-RPM: `(hi << 8 \| lo) / 4`                                             | W230-specific source evidence; not the ER-6n or Versys formula       |
| `0x0C` via service `0x21` | one-byte integer km/h                                                                              | W230-specific width; other Kawasaki sources use other widths         |
| `0x03` via service `0x21` | two-byte interlock chain; `00 00` is associated with neutral plus clutch in the source truth table | not a general gear or neutral register                               |
| `0x0A` via service `0x21` | approximately `raw × 0.01` V                                                                       | source measurement/approximation, not a calibration definition       |
| `0x0B` via service `0x21` | `7F 12` request-out-of-range in the source scan                                                    | the source says no direct gear-number register was found             |
| service `0x1A`            | source-reported ECU ID records, including `80` and `81` strings                                    | an ECU response is not authenticated identity or cross-model fitment |
| service `0x22`            | no positive result in the source's 4096 low-ID scan                                                | negative result is W230-specific                                     |

The source also reports 59 positive local identifiers in a full `0x00`–`0xFF`
scan, but only the listed W230 values are carried as stable candidates here.
The GuzziOnBoard `kawasaki_w230.py` module is an offline decoder for register
`0x09` and `0x0C`; it is explicitly not a validated physical profile. The
W230 source's documented read-only design includes no ECU write or actuator
service.

## 4. Ninja 7 Hybrid: KWP-on-CAN and passive broadcasts

### 4.1 Diagnostic transport and read-only evidence

The pinned `kawasaki-can-hack` README and scripts describe one Ninja 7 Hybrid
research target using:

| Field        | Source-reported value                                           | Boundary                                                                   |
| ------------ | --------------------------------------------------------------- | -------------------------------------------------------------------------- |
| Bus          | CAN, 500 kbit/s                                                 | one source target; no general Kawasaki CAN default                         |
| Tester → ECU | standard 11-bit ID `0x764`                                      | source-scoped                                                              |
| ECU → tester | standard 11-bit ID `0x746`                                      | source-scoped                                                              |
| Protocol     | KWP2000 over ISO-TP/CAN                                         | different from all K-Line lanes                                            |
| Session      | `0x10 0x80` accepted; `0x81` reportedly causes lockout          | source-reported behavior; key cycle requirement is not a recovery contract |
| Reads        | `0x1A`, `0x18 0x01`, `0x21`, and `0x3E` are described as usable | source-reported, not independently reproduced here                         |

Representative source-reported service-`0x21` candidates include load `0x04`,
MAP `0x05`, coolant `0x06`, IAT `0x07`, RPM `0x09`, gear/status `0x0B`, speed
`0x0C`, two-byte speed `0x0D`, and battery `0x76`. The README reports RPM as
`(A << 8 | B) / 4`, speed `0x0C` as one-byte km/h, and battery `0x76` as raw
value divided by eight. Those formulas must not be reused for W230, ER-6n, or
Versys.

The source also describes service `0x13` routine `0x01` as starting
successfully and includes a clutch-relearn tool. That is a source-reported
maintenance/routine claim, not a calibration-write proof, and this audit did
not run or enable it. The source's own script comments say VIN, software
version, drive-mode configuration, and ALPF access remain behind
SecurityAccess.

### 4.2 SecurityAccess remains unresolved

The source reports a six-byte seed at `0x27 0x07`, a key request at `0x27 0x06`,
lockout behavior after a wrong key, and 70 failed key attempts returning NRC
`0x33` (`securityAccessDenied`). It describes the seed as five changing bytes
plus a fixed `0x34` suffix and concludes that the key algorithm is proprietary.
The research scripts include active key-attempt code; they were inspected but
not executed in this audit. No Kawasaki security algorithm, authorization
credential, programming session, or accepted key exchange is established.

A source's NRC result or a generic KWP service number does not authorize an
unlock attempt on another Kawasaki ECU. Security access remains blocked.

### 4.3 Passive CAN broadcast lane

The same repository's monitor says it is passive and sends no messages to the
ECU. Its `CAN_DECODE.md` lists more than 20 source-observed broadcast IDs,
including candidates for:

- ride mode and EV/hybrid state (`0x0050`, `0x0054`, `0x0280`);
- gear/status (`0x0121` and related status IDs);
- battery voltage (`0x0282`);
- temperatures (`0x0720`, `0x0284`, `0x0285`);
- ECU identity/configuration broadcasts (`0x0271`–`0x0273`, `0x070C`,
  `0x0710`); and
- motor/electrical and heartbeat messages.

Several source notes explicitly label fields as static, changing, possible, or
still unclear. For example, the source distinguishes the `0x0280` EV bit from
its constant byte and says live fields in the `0x070C` broadcast are not static
calibration. A recognized broadcast ID therefore remains a passive observation,
not ECU identity, a diagnostic address, a calibration checksum, or a write
path. No committed raw CAN capture was found in the pinned repository.

The REA `kawasaki_ninja7.py` session is closed to the source-described
read-only services and has synthetic tests only. It does not expose memory
read/backup, calibration, programming, checksum repair, or recovery.

## 5. KDS3-era passive CAN candidates

The Arduino forum thread supplies one observation table for a different,
KDS3-era Kawasaki CAN context. The GuzziOnBoard offline module keeps it
passive and candidate-labelled. Representative entries are:

| Candidate CAN ID                           | Candidate content                                  | Evidence boundary                                           |
| ------------------------------------------ | -------------------------------------------------- | ----------------------------------------------------------- |
| `0x100`                                    | RPM from two big-endian bytes                      | one forum observation set; candidate only                   |
| `0x110`                                    | vehicle-speed raw field                            | width/units need exact-target captures                      |
| `0x120`                                    | water temperature, raw minus 40 °C                 | not interchangeable with W230 or Ninja 7 temperature fields |
| `0x121`                                    | gear byte and neutral flag                         | passive status candidate, not a diagnostic read             |
| `0x130`                                    | front/rear TPMS and warning bytes                  | candidate field layout                                      |
| `0x050`, `0x058`, `0x060`                  | KTRC/KACT/mode buttons                             | candidate status/button fields                              |
| `0x220`–`0x227`, `0x321`, `0x695`, `0x696` | ignition/status, engine state, and TPMS candidates | observation-specific                                        |
| `0x700`–`0x7FF`                            | described as a diagnostic range                    | not decoded, no request/response session validated          |

The forum post has no source-code license and was used as a citation-only
observation lead. No forum code or capture is bundled. The corresponding REA
module rejects extended or wrong-length frames, decodes only the listed
candidate broadcasts, ignores transmitted frames when direction is known, and
has synthetic tests only. It cannot identify a motorcycle or transmit a
request.

This lane must remain separate from Ninja 7's active `0x764`/`0x746` KWP-on-CAN
session. A shared CAN bus or a nearby diagnostic ID range does not prove a
shared ECU, model, year, market, or service map.

## 6. Modern Ninja 650, Z650, and ZX-6R research-only profiles

The pinned catalog records commercial pages as candidate evidence for:

- Ninja 650 / EX650, 2023–2026;
- Z650, 2023–2026, with a source-title versus feature-range discrepancy that
  requires confirmation; and
- Ninja ZX-6R 636, 2024–2026.

These pages may suggest that a vendor has model-specific ECU offerings, but
they do not publish an exact target label, market-specific ECU/software tuple,
transport transcript, complete image, map definition, checksum/signature
algorithm, or recovery procedure. The REA profiles are therefore physical and
simulator disabled with no parameters or operations. No modern-model result is
inferred from ER-6n, Versys, W230, Ninja 7, or KDS3 evidence.

The pinned `kawasaki-can-tools` source is a separate, source-reported 2025
Ninja 650/EX650 OBD/CAN observation: 500 kbit/s, functional request `0x7DF`,
physical request `0x7E0`, and response `0x7E8`. Its helper names and README
bound the work to read-only logging and explicitly exclude clearing, flashing,
security access, and memory operations. This supports the analyzer's explicit
Ninja 650 OBD lane, not a general Kawasaki or vendor compatibility claim.
`Ninja650Tune` is a Power Commander V/piggyback map archive, not OEM ECU
protocol or calibration-image evidence. `DensoToXDF` is an offline Denso/XDF
parser/generator with a test fixture; it does not supply an exact Kawasaki
image, definition, checksum, or programming authorization.

### 6.1 Ninja 650 / EX650 family follow-up

The pinned `kawasaki-can-tools` checkout at `e25f25e0dd3f0eece87fa5c34576e9a3fcd897db`
reports a 2025 Ninja 650 / EX650 generation, 500 kbit/s CAN, functional request
`0x7DF`, physical request `0x7E0`, and response `0x7E8`. Its read-only tool
covers OBD Modes 01, 03, 07, and 09, with an optional common-DID UDS `0x22`
probe. The README and code explicitly exclude Mode 04, SecurityAccess,
RequestDownload, TransferData, erase/write/programming, full firmware dumps,
and proprietary D-CAN or boot-mode work.

The same source reports a calibration ID, CVN, a masked live-bike VIN, and a
donor ECU with matching reported identity fields. Those are source-reported
diagnostic observations, not authenticated ECU identity or an OEM calibration
image: there is no exact-target binary, geometry, map definition, checksum or
signature contract, programming admission proof, or recovery procedure. The
optional UDS DIDs likewise provide read-only identity candidates, not memory
or calibration support. The 2020 `Ninja650Tune` PVM archive is a separate
piggyback controller family and cannot fill those gaps for the 2025 lane.

The synthetic lab can now be labelled for this research context with:

```text
python3 scripts/synthetic_kawasaki_lab.py \\
  --family-context ninja650-ex650 \\
  --output-dir /tmp/rea-synthetic-ninja650
python3 scripts/synthetic_kawasaki_lab.py \\
  --verify-dir /tmp/rea-synthetic-ninja650
python3 scripts/analyze_kawasaki_capture.py \\
  /tmp/rea-synthetic-ninja650/capture.txt \\
  --lane synthetic-ninja650-obd \\
  --source-ref 'REA synthetic-ninja650-ex650 context fixture'
```

That label is metadata only. The generated profile becomes the separately
named `synthetic-ninja650-obd-lab`, retains an empty vehicle mapping and
`physical_supported: false`, and uses the same invented image, maps, checksum,
security bytes, private services, and in-memory write path. It does not claim
that the synthetic image or private CAN frames match a Ninja 650 / EX650 ECU
and does not change the real `ninja650-2025-obd-can` analyzer lane or any
Kawasaki capability.

### 6.2 Z650 / Z650RS separate synthetic context

The modern Z650 listing lead is weaker than the source-reported Ninja 650 OBD
lane: it supplies no validated bus, request/response pair, ECU identity,
complete image, definition, checksum/signature behavior, SecurityAccess result,
or programming/recovery contract. Z650 and Z650RS therefore do not inherit the
Ninja 650 context merely because they are nearby model names or share a broad
research family. They remain research-only profile leads.

The offline lab provides a separate, visibly private context for a Z650-shaped
demonstration:

```text
python3 scripts/synthetic_kawasaki_lab.py \\
  --family-context z650-zr650 \\
  --output-dir /tmp/rea-synthetic-z650
python3 scripts/synthetic_kawasaki_lab.py \\
  --verify-dir /tmp/rea-synthetic-z650
python3 scripts/analyze_kawasaki_capture.py \\
  /tmp/rea-synthetic-z650/capture.txt \\
  --lane synthetic-z650-can \\
  --source-ref 'REA synthetic-z650-zr650 context fixture'
```

The generated profile is `synthetic-z650-can-lab` with an empty
`vehicle_mapping`, `physical_supported: false`, and `simulator_supported: true`.
Its adapter emits only invented private ISO-TP/CAN services on invented `0x6A0`
/`0x6A8` arbitration IDs; it does not use the source lane's functional `0x7DF`,
physical `0x7E0`, or response `0x7E8` values and it never invokes an OBD decoder.
The image, checksum, seed/key, bounded full-dump, invented D-CAN, invented
boot-mode, readback, and interruption/recovery behavior are the existing
in-memory fixture contract, not Z650/Z650RS ECU behavior. The synthetic analyzer
accepts this capture only in `synthetic-z650-can`; the Ninja 650 source lane
ignores those private IDs rather than promoting them.

This demonstrates selection and simulator operation for a distinct synthetic
context without creating Z650/Z650RS physical fitment, ECU identity, OBD
validation, SecurityAccess, memory authorization, flashing, D-CAN programming,
boot-mode access, or OEM calibration support. Bundle admission is fail-closed:
it rejects a physical capability flag or a protocol rewrite that substitutes the
Ninja/source IDs for the Z650 private IDs. Analyzer tests also feed private
mutation/security requests (blocked) and source-shaped OBD bytes (ignored),
while cross-lane tests prove that Z650 frames do not become Ninja observations.

### 6.3 ZX-6R / 636 separate synthetic context

The modern ZX-6R / 636 listing lead is another model-listing-only boundary. It
does not establish an exact ECU hardware/software tuple, market fitment, bus or
K-Line transport, request/response transcript, complete image, definition,
checksum/signature behavior, SecurityAccess result, or programming/recovery
contract. It therefore does not inherit the EX650-family or Ninja 650 context.

The offline lab provides a separate synthetic context:

```text
python3 scripts/synthetic_kawasaki_lab.py \\
  --family-context zx6r-636 \\
  --output-dir /tmp/rea-synthetic-zx6r
python3 scripts/synthetic_kawasaki_lab.py \\
  --verify-dir /tmp/rea-synthetic-zx6r
python3 scripts/analyze_kawasaki_capture.py \\
  /tmp/rea-synthetic-zx6r/capture.txt \\
  --lane synthetic-zx6r-can \\
  --source-ref 'REA synthetic-zx6r-636 context fixture'
```

The generated profile is `synthetic-zx6r-can-lab` with an empty
`vehicle_mapping`, `physical_supported: false`, and `simulator_supported: true`.
Its adapter uses only invented private ISO-TP/CAN services on invented `0x6B0`
/`0x6B8` arbitration IDs. It does not use the source-reported Ninja 650
`0x7DF`, `0x7E0`, or `0x7E8` values, the Z650 private IDs, or any OBD service.
The image, checksum, seed/key, bounded dump, invented D-CAN, invented boot mode,
readback, and recovery surfaces are shared offline fixture mechanics, not
ZX-6R/636 ECU behavior. Cross-lane tests prove that these private frames are
ignored by the Z650 lane and never become source observations.

This demonstrates a selectable ZX-6R/636-shaped simulator fixture without
creating physical fitment, ECU identity, OBD validation, SecurityAccess,
memory authorization, flashing, D-CAN programming, boot-mode access, or OEM
calibration support.

### 6.4 Ninja 7 Hybrid separate synthetic context

The real Ninja 7 research lane is distinct from the modern Ninja 650/Z650/ZX-6R
model-listing leads. The pinned source reports one 500 kbit/s KWP-on-CAN target
with tester/ECU IDs `0x764`/`0x746`, read-oriented services, and an unresolved
SecurityAccess exchange. Those source observations remain read-only and do not
provide a general Kawasaki CAN profile, exact fitment, calibration image,
programming authorization, or recovery path.

The offline lab provides a separate private context that does not implement
KWP or reuse the source IDs:

```text
python3 scripts/synthetic_kawasaki_lab.py \\
  --family-context ninja7-hybrid \\
  --output-dir /tmp/rea-synthetic-ninja7
python3 scripts/synthetic_kawasaki_lab.py \\
  --verify-dir /tmp/rea-synthetic-ninja7
python3 scripts/analyze_kawasaki_capture.py \\
  /tmp/rea-synthetic-ninja7/capture.txt \\
  --lane synthetic-ninja7-kwp \\
  --source-ref 'REA synthetic-ninja7-hybrid context fixture'
```

The generated profile is `synthetic-ninja7-kwp-lab` with an empty
`vehicle_mapping`, `physical_supported: false`, and `simulator_supported: true`.
Its adapter emits only invented private ISO-TP/CAN services on invented `0x6C0`
/`0x6C8` IDs. The private services are accepted only by
`synthetic-ninja7-kwp`; the real `ninja7-2024-hybrid-can` analyzer lane ignores
them rather than interpreting them as KWP, live data, SecurityAccess, or
programming evidence. The shared image/editor and in-memory D-CAN/boot-mode
mechanics are fixture behavior only.

This demonstrates a distinct Ninja 7-shaped simulator selection without
promoting the source lane's KWP, routine, SecurityAccess, memory, calibration,
flashing, D-CAN, boot-mode, or recovery claims.

### 6.5 Z1000SX and Concours 14 separate synthetic contexts

The real Z1000SX and Concours lanes remain independent source candidates. The
Z1000SX source reports a 2013 K-Line-shaped context at ECU/tester `0x11`/`0xF2`
with unverified local-ID candidates and no committed raw transcript. The
Concours source reports a 2011 500 kbit/s CAN context with diagnostic IDs
`0x7E4`/`0x746` and passive candidate broadcasts, but likewise has no committed
raw CAN transcript or authenticated ECU identity. Neither source provides a
REA image, calibration definition, write contract, or physical fitment gate.

The lab now supplies two additional reusable, synthetic-only contexts rather
than leaving those source lanes without a matching fixture boundary:

```text
python3 scripts/synthetic_kawasaki_lab.py \\
  --family-context z1000sx-2013 \\
  --output-dir /tmp/rea-synthetic-z1000sx
python3 scripts/synthetic_kawasaki_lab.py \\
  --family-context concours14-2011 \\
  --output-dir /tmp/rea-synthetic-concours14
python3 scripts/synthetic_kawasaki_lab.py \\
  --verify-dir /tmp/rea-synthetic-z1000sx
python3 scripts/synthetic_kawasaki_lab.py \\
  --verify-dir /tmp/rea-synthetic-concours14
```

`synthetic-z1000sx-kline-lab` uses only invented addressed K-Line bytes and
`0x15`/`0xF6` ECU/tester addresses. `synthetic-concours14-can-lab` uses only
invented private ISO-TP/CAN services and `0x6D0`/`0x6D8` arbitration IDs. The
source lanes reject or ignore those frames on their exact lane contracts; the
synthetic lanes report `synthetic_only: true` and no physical capability. Both
contexts reuse only the offline image/editor, bounded in-memory simulator,
manifest hashes, and fail-closed admission tests. Their research context carries
the pinned source URL/commit and audited file SHA-256 receipts; bundle admission
rejects receipt mutation even when the manifest artifact hash is rewritten. The
Concours-shaped fixture's
D-CAN/boot-mode labels remain invented simulator state transitions, not KDS3,
CAN, ECU, SecurityAccess, or programming behavior.

This closes the fixture/integration gap for the two existing source
lanes without promoting either source candidate into fitment, authenticated
identity, calibration, write/flash, or recovery support.

### 6.6 W230 separate synthetic context

The real W230 lane is source-reported ISO-14230 K-Line evidence for a 2024 W230
source target: 10400 baud, ECU address `0x11`, tester address `0xF2`, and
read-only local-ID observations. It remains target-scoped and does not establish
an exact REA fitment, image, calibration definition, checksum/signature,
SecurityAccess, programming, or recovery contract.

The offline lab provides a separate addressed-K-Line context:

```text
python3 scripts/synthetic_kawasaki_lab.py \\
  --family-context w230-2024-26 \\
  --output-dir /tmp/rea-synthetic-w230
python3 scripts/synthetic_kawasaki_lab.py \\
  --verify-dir /tmp/rea-synthetic-w230
python3 scripts/analyze_kawasaki_capture.py \\
  /tmp/rea-synthetic-w230/capture.txt \\
  --lane synthetic-w230-kline \\
  --source-ref 'REA synthetic-w230-2024-26 context fixture'
```

The generated profile is `synthetic-w230-kline-lab` with an empty
`vehicle_mapping`, `physical_supported: false`, and `simulator_supported: true`.
Its private addressed-frame adapter uses invented ECU/tester addresses `0x12`/
`0xF3` and private `0xF0`/`0xF1` services. It does not use the source W230
`0x11`/`0xF2` addresses or decode W230 local IDs. The source W230 lane rejects
the private frames on address mismatch, and the synthetic lane never presents
them as W230 evidence. The context exposes only the generic in-memory image,
readback, and recovery workflow; no W230 D-CAN or boot-mode surface is added.

This demonstrates a selectable W230-shaped simulator fixture without creating
W230 physical fitment, ECU identity, local-ID validation, SecurityAccess,
memory authorization, flashing, or OEM calibration support.

### 6.7 ER-6n / Versys 650 separate synthetic contexts

The older K-Line sources are two separate research lanes, not one 650-family
protocol. The ER-6n source is scoped to one 2006 target and the Versys source to
a tested 2012 target; their local-ID sets and formulas differ. Neither source
provides a general fitment rule, REA ECU image, calibration definition,
checksum/signature contract, SecurityAccess, programming, or recovery path.

The offline lab keeps both contexts separate and uses invented addressed
frames:

```text
python3 scripts/synthetic_kawasaki_lab.py \\
  --family-context er6n-2006 \\
  --output-dir /tmp/rea-synthetic-er6n-2006
python3 scripts/synthetic_kawasaki_lab.py \\
  --family-context versys-650-2012 \\
  --output-dir /tmp/rea-synthetic-versys-650-2012
python3 scripts/synthetic_kawasaki_lab.py \\
  --verify-dir /tmp/rea-synthetic-er6n-2006
python3 scripts/synthetic_kawasaki_lab.py \\
  --verify-dir /tmp/rea-synthetic-versys-650-2012
```

The profiles are `synthetic-er6n-kline-lab` and
`synthetic-versys-kline-lab`, each with an empty `vehicle_mapping`,
`physical_supported: false`, and `simulator_supported: true`. Their private
K-Line addresses are `0x13`/`0xF4` and `0x14`/`0xF5`, respectively, with private
`0xF0`/`0xF1` services. Neither context reuses the source `0x11`/`0xF1`
addresses, decodes source local IDs, or transfers an RPM/temperature/speed
formula to the other family. Source-lane tests reject the private frames on
address mismatch; both synthetic contexts expose only generic in-memory image,
readback, and recovery behavior.

This demonstrates separate legacy-family simulator fixtures without creating
ER-6n or Versys physical fitment, ECU identity, local-ID validation, SecurityAccess,
memory authorization, flashing, or OEM calibration support.

### 6.8 GuzziOnBoard acceptance boundary

The pinned GuzziOnBoard target was inspected read-only at
`53f02da79801ae377bae0306193c42f1c98aca2b` and remains clean. Its existing
`kawasaki_ninja650_2023_2026` catalog profile is correctly still blocked:
`physical_supported: false`, `simulator_supported: false`,
`memory.read_supported: false`, `memory.write_supported: false`, and no
capabilities. It is a research-only vehicle profile, not a place to attach the
synthetic image.

GuzziOnBoard does have a reusable simulator boundary in
`guzzionboard/transports/cansim.py` and `workstation.py`, but that path drives
the catalog's `SimulatedEcu`/KWP application contract. The REA lab's private
image editor and private Ninja 650-shaped ISO-TP services are intentionally a
different contract, so they are not silently copied into or promoted through
the real Ninja profile.

A safe target-side handoff, if a separate GuzziOnBoard change is authorized,
would require all of the following:

1. A new synthetic-only catalog profile, with no `vehicles.json` fitment entry,
   `physical_supported: false`, `simulator_supported: true`, and an explicit
   `synthetic_only`/provenance marker. The existing real Ninja profile must
   remain unchanged and disabled.
2. A target-native adapter for the private synthetic services and ISO-TP
   transcript, or a target-native bridge to the REA lab, using only an
   in-memory/virtual CAN transport. The source-reported `0x7E0`/`0x7E8` lane
   must not be reused as an OEM service contract.
3. A target-native map/image boundary that imports the invented definition,
   renders the invented fuel-like/ignition-like/limiter surfaces, applies the
   invented checksum, and preserves source/output hashes.
4. Simulator-only admission tests for bounded reads, invented seed/key,
   erase/write/readback, interruption/recovery, private D-CAN and boot-mode
   state transitions, plus an explicit physical-transport rejection test.
5. Catalog/API/browser tests proving that selecting the real Ninja 650 profile
   cannot enable the synthetic simulator and that the synthetic profile cannot
   create a physical transport or a Kawasaki vehicle fitment.

This REA branch can supply the synthetic image, definition, manifest, private
CAN fixture, and test contract. It cannot change the separate pinned
GuzziOnBoard checkout while remaining on the current REA branch. No
GuzziOnBoard files were modified by this audit.

## 7. Why the formulas and transports cannot be generalized

The most important contradiction is not an error to average away; it is target
identity evidence:

| Target/source lane | Local ID or field   | Source arithmetic/shape                                                       |
| ------------------ | ------------------- | ----------------------------------------------------------------------------- |
| ER-6n / iKawa      | KDS `0x09`          | `A × 100 + B` RPM                                                             |
| Versys / Aster     | KDS `0x09`          | `((A × 255 + B) / 255) × 100` RPM                                             |
| W230               | KDS `0x09`          | big-endian value divided by four RPM                                          |
| Z1000SX / kawaduino | KDS `0x09`        | `A × 100 + B` RPM, source-comment candidate                                   |
| Ninja 7            | KWP `0x09`          | big-endian value divided by four RPM, source-reported for a different CAN ECU |
| ER-6n / iKawa      | KDS `0x0C`          | two-byte decimal-weighted value divided by two                                |
| Versys / Aster     | KDS `0x0C`          | source-specific one-byte speed position                                       |
| W230               | KDS `0x0C`          | one-byte integer km/h                                                         |
| Z1000SX / kawaduino | KDS `0x0C`        | two-byte big-endian candidate divided by two                                  |
| Concours 14 / Maxkazoo | CAN `0x100`    | big-endian first two data bytes as RPM candidate                              |
| Concours 14 / Maxkazoo | CAN `0x110`    | big-endian first two data bytes divided by ten as km/h candidate              |
| Concours 14 / Maxkazoo | CAN `0x120`    | Data1 minus 60 as coolant °C candidate                                        |
| Ninja 7            | KWP `0x0C` / `0x0D` | one-byte km/h and separate two-byte candidate divided by two                  |
| Versys / Aster     | KDS `0x07`          | intake-pressure candidate                                                     |
| W230               | KDS `0x04`–`0x08`   | several source-unidentified sensor candidates                                 |
| Ninja 7            | KWP `0x07`          | IAT candidate, raw minus 40 °C                                                |

Likewise, the tester address differs (`0xF1` in the ER-6n and Aster source,
`0xF2` in the W230 and Z1000SX source candidates), while the Concours source
uses CAN IDs `0x7E4`/`0x746` rather than K-Line addresses, and Ninja 7 uses a
different CAN pair. K-Line sum checksums validate a transport frame; they do
not prove an ECU calibration checksum. CAN ISO-TP framing, a source-padded
KWP-like frame, or a source-reported broadcast field do not supply
calibration-image integrity or authorization.

## 8. Evidence gates

| Gate                                    | Current result                             | Why it remains blocked                                                                                                                                                                                       |
| --------------------------------------- | ------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Exact Kawasaki vehicle and ECU identity | **Partial source claims / blocked**        | ER-6n, Versys, W230, Z1000SX, Ninja 7, and Concours names are source-scoped reports; no exact target tuple joins model, market, ECU hardware, software, and calibration. KDS3 and modern listing lanes have no target identity. |
| Transport fitment                       | **Source-scoped only**                     | ER-6n `10250`/`F1`, Versys `10400`/`F1`, W230 `10400`/`F2`, Z1000SX candidate `10400`/`F2`, Concours candidate `500 kbit/s`/`0x7E4`–`0x746`, Ninja 7 `500 kbit/s`/`0x764`–`0x746`, Ninja 650 OBD `500 kbit/s`/`0x7DF`/`0x7E0`–`0x7E8`, and KDS3 passive candidates are distinct evidence. |
| Raw capture provenance                  | **Insufficient for independent promotion** | The W230 source describes real captures, but the Z1000SX and Concours sources have no committed raw transcript; other projects report physical tests without an exact-target raw capture being added or reproduced here.                  |
| ECU identification                      | **Not established**                        | A source-reported `0x1A` response or passive ASCII broadcast is not authenticated identity, and ER-6n/Versys/KDS3/Concours paths do not provide a validated identity exchange.                                        |
| Complete image/read backup              | **Blocked**                                | No Kawasaki source supplies an independently attributable complete calibration/firmware read with geometry, length, stable hash, and double-read agreement.                                                  |
| Map/definition fitment                  | **Blocked**                                | No exact Kawasaki image/definition pair, controlled calibration delta, map semantics, or software-specific applicability was established.                                                                    |
| Checksum/signature behavior             | **Unknown / blocked**                      | K-Line byte sums and CAN framing are transport facts. No exact Kawasaki calibration coverage, keyed signature, accepted-image fixture, or repair proof was found.                                            |
| Security access                         | **Unknown / blocked**                      | Ninja 7 source attempts remain denied and proprietary; no exact target authorization or key exchange exists for the other lanes.                                                                             |
| Diagnostic DTC/service routines         | **Source-reported only**                   | Versys/KDS2 generic DTC/clear handlers and Ninja 7 routine/read claims are not independently validated for an exact selected ECU; no state-changing operation was run.                                       |
| Calibration editing                     | **Blocked**                                | No identity, image, definition, integrity, authorization, or readback chain.                                                                                                                                 |
| Write/flash                             | **Blocked and absent**                     | No Kawasaki ECU programming sequence, complete image, admission behavior, stable-power contract, or rollback path was established.                                                                           |
| Power-loss/recovery                     | **Unknown / blocked**                      | No interruption test, sacrificial ECU, recovery entry, or post-failure readback was performed.                                                                                                               |
| Physical validation                     | **Not performed**                          | No Kawasaki adapter, bus, ECU, or motorcycle was connected.                                                                                                                                                  |

## Capability disposition

| Operation                                             | Disposition after this pass                                                                                                                                    |
| ----------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Offline analysis of supplied Kawasaki K-Line/CAN text | Allowed only as source-scoped research analysis with raw bytes, direction, target lane, and provenance retained                                                |
| ER-6n KDS K-Line                                      | Source-reported single-2006-ER-6n read-only evidence; REA implementation is synthetic-tested and closed to the source read set, not a Kawasaki-wide capability |
| Versys/general KDS K-Line                             | Raw source-scoped research only; local IDs and formulas remain unverified outside the 2012 Versys source boundary                                              |
| Z1000SX/Ninja 1000 K-Line                             | Lower-confidence README/comment/code candidates only; no committed raw transcript, fitment, identity, or physical support                                |
| W230 K-Line                                           | Concrete source-reported read-only register evidence for the W230 source target; no cross-model promotion                                                      |
| Ninja 7 KWP-on-CAN                                    | Source-reported read-only session and passive observations; no memory, security, calibration, or programming capability                                        |
| KDS3 CAN                                              | Passive candidate broadcast decoder only; no diagnostic session or transmit path                                                                               |
| Concours 14 KDS3/CAN                                  | Low-confidence source-scoped candidate broadcasts and padded read/session observations; offline-only, no transmit or fitment capability                       |
| Ninja 650/EX650 OBD-CAN                               | Source-reported read-only standard OBD lane; no identity authentication, memory, security, calibration, programming, or recovery capability                    |
| Ninja 650/Z650/ZX-6R profiles                         | Research-only catalog leads; no physical or simulator operations                                                                                               |
| ECU identification                                    | Not cleared by a model name, local ID, CAN ID, or source-reported identifier                                                                                   |
| Memory read/backup                                    | **Blocked**                                                                                                                                                    |
| Calibration definition/editing                        | **Blocked**                                                                                                                                                    |
| Security access                                       | **Blocked**                                                                                                                                                    |
| Checksum/signature repair                             | **Blocked**                                                                                                                                                    |
| ECU write/flash                                       | **Blocked and absent**                                                                                                                                         |
| Recovery                                              | **Unsupported**                                                                                                                                                |

## Offline capture analyzer

This branch includes `scripts/analyze_kawasaki_capture.py` and its
`unittest` coverage in `scripts/test_kawasaki_capture.py`. The analyzer is an
independent standard-library tool for saved text captures; it does not import
or adapt code from the inspected upstream repositories. Every invocation must
select one exact source/model/transport lane and provide a provenance
reference. The eight source lanes are ER-6n K-Line, Versys K-Line, the
lower-confidence Z1000SX/Ninja 1000 K-Line candidate, W230 K-Line, the
Concours 14 KDS3/CAN candidate, Ninja 7 KWP-on-CAN, source-reported Ninja 650
OBD-CAN, and passive KDS3 CAN. The separate `synthetic-kds-lab`,
`synthetic-ninja650-obd`,
`synthetic-z650-can`, `synthetic-zx6r-can`, `synthetic-ninja7-kwp`,
`synthetic-z1000sx-kline`, `synthetic-concours14-can`, `synthetic-w230-kline`,
`synthetic-er6n-kline`, and `synthetic-versys-kline` lanes accept only REA's
invented fixture frames and never turn them into Kawasaki evidence.

It performs bounded parsing of addressed K-Line frames, standard 11-bit CAN
and ISO-TP frames, the Concours source's padded CAN/KWP-like candidates,
source-scoped local-ID/PID candidates, and passive KDS3 candidate broadcasts.
It retains input and frame hashes, rejects bad framing,
keeps identity-like values hashed by default, and requires explicit opt-ins for
raw bytes or printable sensitive values. Security, memory, control,
programming, and other state-changing services are reported as blocked; no
transport is opened and no frame is transmitted or replayed. It does not
establish fitment, authenticated ECU identity, calibration geometry, checksum
or signature behavior, or hardware validation.

Validation run for this pass:

```text
python3 -m py_compile scripts/analyze_kawasaki_capture.py scripts/test_kawasaki_capture.py scripts/synthetic_kawasaki_lab.py scripts/test_synthetic_kawasaki_lab.py
python3 -m unittest scripts/test_kawasaki_capture.py scripts/test_synthetic_kawasaki_lab.py -v
```

The source-lane suite passed 22 tests. This is offline/unit evidence only;
no REA root test suite or Kawasaki hardware test was run. The pinned
GuzziOnBoard target remained unchanged; its selected Kawasaki/protocol tests
were run separately with 132 passed and 1 skipped. A full target-suite run
produced 2,212 passed and 9 skipped, with one unrelated optional-dependency
failure because `pyserial` was not installed.

## Synthetic-only end-to-end lab

The minimum end-to-end workflow is implemented as an isolated demonstration in
`scripts/synthetic_kawasaki_lab.py`, with standard-library coverage in
`scripts/test_synthetic_kawasaki_lab.py`. It is not a Kawasaki profile and is
not registered in the Kawasaki catalog. The word “Kawasaki” in the fixture name
only records the shape of the research question; it does not assert that the
fixture matches any Kawasaki ECU.

The fixture contract is intentionally explicit:

| Artifact     | Synthetic contract                                                                                                                                                                                                                          | Physical/OEM status                                    |
| ------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------ |
| Profile      | `synthetic-kds-lab`, empty `vehicle_mapping`, `physical_supported: false`, `simulator_supported: true`                                                                                                                                      | No fitment or physical support                         |
| Image        | Deterministic 0x400-byte `KWSYNTH1` image with invented header, RPM/load-like axes, 4×4 fuel-like and ignition-like tables, limiter-like value, and `synthetic-sum16` field                                                                 | Not an ECU image; all geometry and values are invented |
| Definition   | JSON equivalent of an XDF with invented addresses, labels, scales, axes, checksum, and warnings/provenance                                                                                                                                  | Not a Kawasaki XDF or map definition                   |
| Editor/build | Source SHA-256 lock, typed/signed value quantization, deterministic checksum repair, rendered raw/engineering values                                                                                                                        | Offline fixture editing only                           |
| Security     | Four-byte challenge and truncated SHA-256 response under a fixture-only domain                                                                                                                                                              | Not a Kawasaki algorithm or authorization              |
| Emulator     | In-memory bounded reads/full synthetic dump, staging erase/chunk writes, checksum/digest admission, readback, interruption/recovery, and private D-CAN/boot-mode state transitions                                                          | `device_write: false` and no physical transport        |
| Capture      | Generic six-frame addressed fixture, or private ISO-TP/CAN/K-Line frames for `ninja650-ex650`/`z650-zr650`/`zx6r-636`/`ninja7-hybrid`/`z1000sx-2013`/`concours14-2011`/`w230-2024-26`/`er6n-2006`/`versys-650-2012`, accepted only by their matching synthetic analyzer lane | Not a captured ECU transcript or protocol evidence     |

The emulator's state machine is `disconnected → default → unlocked →
programming`, with `interrupted → default` through recovery. The Ninja 650-,
Z650-, ZX-6R-, Ninja 7-, and Concours-shaped simulators additionally expose
`read_synthetic_full_firmware_dump`, invented D-CAN programming, and invented
boot-mode entry/read/program/leave operations; all operate on the same
in-memory image and carry explicit synthetic labels. The Z1000SX-, W230-,
ER-6n-, and Versys-shaped contexts use the generic in-memory
image/readback/recovery path and intentionally add no D-CAN or boot-mode label.
They are not Kawasaki SecurityAccess, memory, flash, D-CAN, or boot protocols.
It leaves the committed image unchanged while a candidate is staged. Physical transport names
such as `serial` and `can` are rejected before any I/O boundary. The synthetic
capture analyzer reports `synthetic_only: true`, labels observations as
invented fixture observations, blocks invented mutating/security requests, and
still advertises no transport, security, memory, or ECU-write capability. The
family context uses private service bytes even when its frame shape is
ISO-TP/CAN; it never invokes the source lane's OBD decoder. The
`validate_bundle`/`--verify-dir` admission step cross-checks the generated
image, definition, manifest, plan hash, capture hash, simulated write result,
and readback before accepting the bundle.

Generate temporary fixture artifacts and exercise the complete workflow with the
following commands. They refuse to overwrite existing files and emit `stock.bin`,
`tuned.bin`, `capture.txt`, `definition.json`, and `manifest.json`; these are
fixtures for a temporary directory, not Kawasaki payloads to add to REA.

```text
python3 scripts/synthetic_kawasaki_lab.py --output-dir /tmp/rea-synthetic-lab
python3 scripts/synthetic_kawasaki_lab.py --verify-dir /tmp/rea-synthetic-lab
python3 scripts/analyze_kawasaki_capture.py \
  /tmp/rea-synthetic-lab/capture.txt \
  --lane synthetic-kds-lab \
  --source-ref 'REA synthetic-kawasaki-lab/v1'
python3 -m unittest scripts/test_kawasaki_capture.py scripts/test_synthetic_kawasaki_lab.py -v
```

The synthetic lab suite passed 28 tests and the combined two suites passed 50
in the validation above. This proves only the offline fixture's own rendering,
source lock, invented checksum/security behavior, simulator state machine,
readback, interruption/recovery, and physical-transport rejection. It does
not promote any Kawasaki capability, and no image, XDF, capture, or vendor
payload was copied into REA.

## Required next evidence for an exact Kawasaki target

For one lawfully owned target, preserve the original evidence privately and
record only stable, non-sensitive references:

1. Exact model/year/market, ECU label and part number, hardware/software
   identifiers, connector/pinout, and calibration identity. Do not substitute a
   nearby Kawasaki model or a vendor model page.
2. Adapter model/firmware, wiring, power state, bus type, bitrate/baud,
   addressing, direction, timestamps, and a passive baseline. Keep a passive
   broadcast capture separate from a tester-transmitted diagnostic session.
3. For K-Line, a complete init and session transcript with echo handling,
   addressed request/response pairs, lengths, checksums, and at least two
   agreeing captures on the exact ECU. For CAN, retain arbitration IDs, ISO-TP
   PCI bytes, flow-control frames, and direction.
4. For each candidate field, controlled changes on the exact target: engine
   speed, wheel speed, temperature, gear/interlock, and voltage independently.
   Keep the original bytes beside every conversion and reject unavailable or
   state-dependent responses rather than caching a value.
5. For memory work, an unmodified exact-target image with acquisition method,
   length, geometry, SHA-256, two agreeing reads, and a matching software- and
   hardware-specific definition. A source local ID or ECU ID is not an image.
6. For integrity and programming, target-specific checksum/signature coverage,
   negative and positive admission fixtures, authorized read/write/readback
   evidence, stable-power/cancellation behavior, and recovery demonstrated on
   sacrificial hardware.

No Kawasaki source formula, frame checksum, DTC acknowledgment, routine
positive response, security denial, passive broadcast, or commercial model
listing clears these gates by itself.

## Search boundary and stopping rule

This pass inspected the pinned iKawa, W230, Ninja 7, Aster KWP2000,
KDS2Bluetooth, Eztys/KDS, tomnz/kawaduino, and
`Maxkazoo/Kawasaki-CAN-Torque-Adapter` trees; the pinned
`kawasaki-can-tools`, `Ninja650Tune`, `DensoToXDF`, and uronour
`suzuki-Kawasaki-ecu-tool` trees; the pinned GuzziOnBoard Kawasaki notes,
catalogs, modules, and synthetic tests; the `drowland341/pwc-scan-desktop`
and `fpoussin/OBDGate` triage heads; the empty thermometer repository; the
cited KDS3 forum table; and the three modern model listing leads. It also
reviewed the independent offline analyzer in `scripts/analyze_kawasaki_capture.py`
and its synthetic tests. It did not
search private or proprietary dealer payloads, query an update service, collect
a new capture, attempt a live session, brute-force a security exchange, or
seek an authorization bypass.

The stopping rule is to keep the eight Kawasaki source/model/transport
lanes separate until an exact vehicle/ECU/market/software tuple is joined to
attributable raw traffic and, for any memory operation, an independently
validated image,
integrity, write, and recovery chain. The synthetic lab is a separate test
lane and does not relax any of those gates. Kawasaki remains **offline/source-
scoped read research and passive candidate analysis only**.

## Reproduction references

- [iKawa source](https://github.com/gabrielerandazzo/iKawa/tree/79eb9049d13037be6fd91b8a1d1acd164ca70104)
- [Eztys/KDS low-level library](https://github.com/Eztys/KDS/tree/0aeec1bd6fb9028035b1df91429e21428a8a45ce)
- [kawaduino Z1000SX source context](https://github.com/tomnz/kawaduino/tree/02d1278806635b166deaaf3b6f9edfbf58e7ca02)
- [W230 source](https://github.com/digitwolf/w230/tree/c4e11d7dc54bf76470512da18361faab00e72dcf)
- [Ninja 7 Hybrid CAN research](https://github.com/mgithens1/kawasaki-can-hack/tree/26820ddf88d682c7071b0825252c7fa0b82c709a)
- [Aster Keyword Protocol 2000](https://github.com/aster94/Keyword-Protocol-2000/tree/94c4ff0675cc24d7b21c98da0fca2d14b892d5f3)
- [KDS2Bluetooth](https://github.com/HerrRiebmann/KDS2Bluetooth/tree/bb8be32a6ed54d995c838bb58af528731fc8fae1)
- [KDS3 CAN forum observation](https://forum.arduino.cc/t/kawasaki-kds3-can-protocol-looking-for-request-response-ids-and-frame-format/1455097)
- [Concours 14 CAN/Torque adapter](https://github.com/Maxkazoo/Kawasaki-CAN-Torque-Adapter/tree/ce06cf7ab28a81abfcb830a75669240e078e01a6)
- [PWC Scan desktop](https://github.com/drowland341/pwc-scan-desktop/tree/a39260e9ef5dd201267fd37e434982995a15dee5)
- [OBDGate board lead](https://github.com/fpoussin/OBDGate/tree/eb47dc14ff3885148c849c427cddcc480ea81245)
- [KDS thermometer repository](https://github.com/phophollety/KDS_Thermometer_test)
- [kawasaki-can-tools](https://github.com/flexhack/kawasaki-can-tools/tree/e25f25e0dd3f0eece87fa5c34576e9a3fcd897db)
- [uronour Suzuki/Kawasaki ECU Tool](https://github.com/uronour/suzuki-Kawasaki-ecu-tool/tree/4f92cc2adab254595b08c21e2c90b4c57d2e9cc6)
- [Ninja650Tune](https://github.com/pingywon/Ninja650Tune/tree/f91898cde8cc6b0e743c8d4666dd0b2d0f40c112)
- [DensoToXDF](https://github.com/tientuk3/DensoToXDF/tree/15fdf85a8c1042c928a9e65ab5a68e354887226a)
- [GuzziOnBoard Kawasaki source boundary](https://github.com/ahardkore/GuzziOnBoard/tree/53f02da79801ae377bae0306193c42f1c98aca2b)
- [Ninja 650 / EX650 research listing](https://www.woolichracing.com/products/kawasaki/ninja-650-ex650/2026/2026-kawasaki-ninja-650-ex650-ecu-flashing.aspx)
- [Z650 research listing](https://www.woolichracing.com/products/kawasaki/z650/kawasaki-z650-ecu-flashing.aspx)
- [ZX-6R 636 research listing](https://www.woolichracing.com/products/kawasaki/zx6r-636/2026/2026-kawasaki-zx6r-636-ecu-flashing.aspx)

No product capability, Kawasaki transport default, ECU profile, or programming
permission was changed by this audit.
