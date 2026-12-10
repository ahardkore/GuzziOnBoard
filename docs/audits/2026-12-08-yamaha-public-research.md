# Yamaha public-research audit

**Review date:** 2026-12-08
**Scope:** the bounded Yamaha pass after the completed Kawasaki audit. This
review separates pre-2015 YDS/K-Line broadcast material, model-specific CAN
broadcast material, source-reported Yamaha diagnostic claims, and generic
KWP2000 plumbing. It does not treat Yamaha as one ECU, one bus, one baud rate,
or one model family.

**Boundary:** static, public-source, and offline analysis only. No upstream
application or script was launched against a live interface; no Yamaha
motorcycle, ECU, adapter, serial port, K-Line exchange, CAN exchange,
calibration image, security exchange, calibration mutation, flash, power-loss,
or recovery operation was performed. Exact source trees were detached at the
commits below and imported with REA's historical reference-source importer.
Only hashes, inventories, and source observations were produced in scratch
space; no upstream source, capture, calibration, firmware, or vendor content
was copied into REA.

**Disposition:** public research supports several narrowly described offline
and source-reported boundaries. It does not establish a universal Yamaha
profile, an exact target ECU or calibration, a complete image read/backup,
a calibration definition, security access, checksum/signature repair,
programming authorization, write/flash path, or recovery procedure. No Yamaha
write or flash capability is added or enabled by this audit.

## Executive conclusion

The Yamaha evidence must remain in separate lanes:

1. **Pre-2015 Euro-3 MT-03 YDS/K-Line broadcast.**
   `smiddelkoop/yamaha-kline-ubuntu` is an MIT-licensed Python rewrite that
   labels its target as a pre-2015 Yamaha, especially an MT-03 660 (2010).
   It reports passive listening at 16064 baud and a checksum-framed stream
   with candidate RPM, speed-byte, status-byte, and temperature-byte fields.
   This is a source-scoped broadcast observation, not a Yamaha diagnostic
   initialization or ECU memory protocol. The original `terrafirma2021`
   repositories credited by that rewrite are no longer resolvable at this
   review, so their original trees and license terms cannot be independently
   receipted here.
2. **Other K-Line/YDS claims.** A current public K-Line project reports a
   15625-baud Yamaha stream on an M-Slaz V2 and a separate source claims a
   Yamaha Mio GT 2013–2015 Y-DIS/K-Line framework. These are different
   targets, with different claims and different evidence quality. The M-Slaz
   source has no root license and no committed raw capture; the Mio source has
   no license file and its tests are mock-adapter tests. Neither changes the
   MT-03 boundary or enables a physical profile.
3. **MT-07 2014 CAN.** `MT07_CAN_Project` reports 500 kbit/s and candidate
   fields on IDs `0x236`, `0x216`, `0x23E`, and `0x20A` for a Yamaha MT-07
   (2014). The pinned tree contains decoder code and example output, but no
   raw capture and no tester request/response session. Its values remain
   MT-07-source candidates only.
4. **AiM YAMAHA/CAN_2015 and related DBCs.** The unlicensed
   `CAN-DBC-Collection` contains AiM-formatted DBC/XML files for named Yamaha
   variants, including `CAN_2015`, FZ07, and FZ09/MT09. These are broadcast
   layouts and source/provenance leads, not OEM diagnostic definitions. The
   DBC collection itself contains no root license and its named variants
   disagree in IDs, widths, and scales; they must not be merged.
5. **Tracer 9 / CP3.** `yamaha-cp3-can` reports one EU 2022 Yamaha Tracer 9
   (RN70, Euro 5, engine software number `12165003`) at 500 kbit/s 11-bit CAN.
   It contains measured broadcast captures and a read-only OBD-II/UDS study.
   The repository explicitly says no SecurityAccess was attempted and no
   writes are documented. This is the strongest Yamaha diagnostic evidence in
   this pass, but it remains one motorcycle, ECU/software tuple, and connector
   path.
6. **XMAX 250 2023.** `xmax-can` reports one XMAX 250 with 500 kbit/s CAN,
   broadcast IDs `0x401` and `0x750`–`0x774`, and ECU responses observed while
   the author queried OBD-II and KWP2000 local IDs. The repo has real binary
   logs but no root license and no complete diagnostic transcript or ECU
   identity record. Its `0x21`/local-ID observations do not generalize to
   other Yamaha scooters or motorcycles.
7. **R9 2026.** `motocan` reports six standstill sessions on one Yamaha R9
   (2026), 500 kbit/s CAN, with raw captures and a CC BY 4.0 DBC. The project
   says the adapter was used for listening/acknowledgment and that no Yamaha
   content was supplied by Yamaha. It contains no diagnostic write or security
   session. R9 IDs and fields remain R9-specific offline observations.
8. **Generic KWP2000.** `aster94/Keyword-Protocol-2000` describes KWP2000 as
   used by several motorcycle brands, including Yamaha, but its tested-vehicle
   table contains only a 2011 GSX-R600 and a 2012 Versys 650. The source
   explicitly warns that Yamaha and Honda were not ready; the Yamaha request
   is a placeholder. Generic KWP framing, DTC, timing, or programming helpers
   are not Yamaha validation.

A Yamaha model name, DBC arbitration ID, K-Line baud rate, YDS label, KWP
service, local identifier, source formula, ECU part number, or example output
is not an authenticated ECU identity, complete backup geometry, calibration
definition, checksum/signature rule, security authorization, or write
permission. Keep ECU identity, complete image read/backup, calibration
editing, security access, checksum/signature repair, write/flash, and recovery
blocked until exact-target evidence exists.

## Source boundary and receipts

The following exact public revisions were checked out read-only into scratch
space. Full receipts are outside Git. A full receipt is the SHA-256 of the
JSON output from `rea import-reference-source --detail full --format json`;
`root` is the importer's content root. The summary manifest is included as a
compact cross-check. These receipts prove the inspected source tree and its
file hashes, not physical behavior or fitment.

| Source                                                                                                                                                | Pinned commit                              | License boundary                                                                                                                                                      | Receipt, root, and summary manifest                                                                                                                                                                                                                                                     | Selected inspected members                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                            |
| ----------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| [`smiddelkoop/yamaha-kline-ubuntu`](https://github.com/smiddelkoop/yamaha-kline-ubuntu/tree/0f7fef82d1987923198b53ffa001d09ed1ceae4e)                 | `0f7fef82d1987923198b53ffa001d09ed1ceae4e` | MIT in the pinned `LICENSE`; attribution credits the unavailable `terrafirma2021` projects                                                                            | `/tmp/rea-yamaha-kline-ubuntu-reference-full.json`; receipt `081dbaeaf146faa5dcab67657376c7137a4451dba95bdbde29bd5d7cd7af7aeb`; root `5e6d07e5a1662108a37ef29dee93a40cc65663366ead3419a6a3b9bbf7be24fe`; summary `hsm_bb9745ffc9701e6ddcbb6f57e717f9732bb9de5b34e2900170812dd7bbb73375` | `README.md` `6109b53a32433ce70118641344bdc24948508d7a566bf843e7f6eb3ed38c3cb6`; `kline_protocol.py` `a5631b6a9e0a3371c1e4fab20e7f6036ec3af8ac568db7f6bd963c561e510aff`; `mt03_kline.py` `997df5e036fec539d9309eb9cba50d6c08a52858ab3c1b4788461f06dd055b59`; `examples/ECU_Log_sample.txt` `315340c79371103e671414f92710f16cffc53e8df2385ebee9db441cdbcdc3bd`                                                                                                                                                                                          |
| [`JackHat1/MT07_CAN_Project`](https://github.com/JackHat1/MT07_CAN_Project/tree/fec86c3da7a05b099e9259b1142980f339b3fa92)                             | `fec86c3da7a05b099e9259b1142980f339b3fa92` | MIT in `License.txt`                                                                                                                                                  | `/tmp/rea-yamaha-mt07-reference-full.json`; receipt `99869e0938800d6b35925998f0036b4019e272fc6e58335be36b72039df428c0`; root `b3bb0f531cb33992a7c63bf551cc6ba5abc2f54a77474de84e27a1fbaa4c9bc1`; summary `hsm_a50f442b249d1ac0900bace9bc7dac5e4cc50ff8f53e0eb89567d724fb70966b`         | `README.md` `5d71d4ff0df18f3e9ed111ce1c7a8aad9a0f9a7a06a0e8f744ed2ae9a8c7aeca`; `src/MT07_CAN_Library.h` `e15d428036a788c48210030c0bdf4ea7a39216dca9d89a2520cfaa6610de5e8e`; `src/MT07_CANBus.cpp` `ca5c2d18846825ddb502a73109b9a627e8df6a9289a780fa5c818721e01e84b1`; `src/main.ino` `f99a6e02d9a0351dff750c3a11b40f1183d6c4d53309f58439d56cf9387ae859`                                                                                                                                                                                              |
| [`bratukh/yamaha-cp3-can`](https://github.com/bratukh/yamaha-cp3-can/tree/57a36db5119b1ddaf72300afa49fd7d51d3d20e4)                                   | `57a36db5119b1ddaf72300afa49fd7d51d3d20e4` | MIT for source-code paths; `LICENSE-DATA` says `data/`, `dbc/`, `docs/`, `captures/`, and root Markdown are CC BY 4.0                                                 | `/tmp/rea-yamaha-cp3-reference-full.json`; receipt `bdd5cb0dfe32b0963a00643da8f90cc21b94d3ee79814ecd3eee7f4e6ab75c24`; root `d091b172d5bd6423143096030d3b963048a7d98324651b004439411923da67df`; summary `hsm_def34b3ea2a06f41e4b027779d812541ad954bd90910b325c45043744ddec59b`          | `README.md` `b8c971ef4a0a9cb9d7aade20ad7bc6e6f89418a33b77f865eb800bcd81af4f1c`; `docs/bus.md` `51c0c28abd7f1bf5b639c1cd3db861d42229bbb025c49dc745aae83bcb62de89`; `docs/uds.md` `affca151a8e4d7fb37bf4e7bff529b15f88473a322bdc2e27c0b4cc0015c72bb`; `docs/obd2.md` `0955a5c657fb0890f1a6d9033e2761b32f299d87f3768831abaa6b69b9eba80a`                                                                                                                                                                                                                 |
| [`musmete/xmax-can`](https://github.com/musmete/xmax-can/tree/b56f813cb9f62c9b0b5c5d16851b6948a35ed01b)                                               | `b56f813cb9f62c9b0b5c5d16851b6948a35ed01b` | No root `LICENSE`, `COPYING`, or `NOTICE` file was found in the pinned tree; redistribution rights are not assumed                                                    | `/tmp/rea-yamaha-xmax-reference-full.json`; receipt `64d965a3b86f81ae03ad6177c244d092e9d09b2e1f975e08fbe5370d7b3c8b72`; root `7c575fd6860a4f60efbebf48354fbfeb6a25189346f3f9edee260557d87b3719`; summary `hsm_0889521d4af6fe44a2f5e13a67f96f960629027d0fc5630ddb1bcf92c40ec992`         | `README.md` `fa1aad318c3de88f596774c066679e8b3c11dc1b2f1c285f465b0ba56826ab9a`; `tools/canbin.py` `b07b328a07b9bf9a7ff0bdfe5d16efc460d73a819e9c6b8cb9d2d0302cbc9bc5`; `logs/can_20261011_223521.bin` `2e3797e7bc7470b082f87e60de53e95a1189675f3a5f97c587e43d4287e46e9e`                                                                                                                                                                                                                                                                               |
| [`DeziderMesko/motocan`](https://github.com/DeziderMesko/motocan/tree/acdb1464e327363a7be52a53134f34d0ca2d4e62)                                       | `acdb1464e327363a7be52a53134f34d0ca2d4e62` | MIT for code; the pinned `LICENSE` separately states CC BY 4.0 for documentation, captures, and `analysis/r9.dbc`                                                     | `/tmp/rea-yamaha-r9-reference-full.json`; receipt `721d32e87fde4cbfd70e7f8550569dfccccf80aaf746ecdecab935ec026b1950`; root `271659483bd336ea4802147e2c914d10a4f5c2464968188d8084f802dcc7b6bb`; summary `hsm_aea48a0466b9a470ceeab52888b53a9b52fb28588a060b219179749b121b639c`           | `README.md` `1afc7d0aa5c5ca054e4424af94a42c71b421b3400f121b29c2f8cf8992c64031`; `analysis/R9_CANbus.md` `3e17e1c1b597cd9a46c623deaee8fc615b9c908ba8594ec36305f7229b330101`; `analysis/r9-signals.md` `409b63749e5a6e128bf7634645181802e6b9e7fc89826745b45e55d3c9924a36`; `analysis/r9.dbc` `fb5e10b1b9b061e6872c429a241fb0c26ba8eea4a766ec2c3e10dc0ac02ded32`                                                                                                                                                                                         |
| [`billyjack2/CAN-DBC-Collection`](https://github.com/billyjack2/CAN-DBC-Collection/tree/6e2f88fd6cd9c1f47d0db7bd022711b106f27027)                     | `6e2f88fd6cd9c1f47d0db7bd022711b106f27027` | No root license, copying, or notice file was found; DBC redistribution is not assumed                                                                                 | `/tmp/rea-yamaha-dbc-reference-full.json`; receipt `54e852e5573df99880e0e1ca81188a0d69a7c40875547153ffe842a3e99c50d5`; root `2f8a4f7b8f52145dbd056658ebbf759e7ea7fd980857a1398ca3e8e2d6b27373`; summary `hsm_eb5fb276e69eecbc5503e7b5128a3992b573dd8be6e81346e6adb3df158a674c`          | `YAMAHA/CAN_2015/can1v3.dbc` `1da5a274ab5a9a06aa41b8f800cae19bd331aadae5597ca784b964a99029c169`; `YAMAHA/FZ07/can1.dbc` `c9fea1d1793ec6bc417ba7ea7a947d96887a69c77711224677e135ebd4d76ec1`; `YAMAHA/FZ09_MT09/can1.dbc` `1494066a411068e997e10259e95f78440e645f0a7fb2bd3be11cfa80982914c4`                                                                                                                                                                                                                                                            |
| [`aster94/Keyword-Protocol-2000`](https://github.com/aster94/Keyword-Protocol-2000/tree/94c4ff0675cc24d7b21c98da0fca2d14b892d5f3)                     | `94c4ff0675cc24d7b21c98da0fca2d14b892d5f3` | GPL-3.0 root `LICENSE`; no Yamaha-specific license exception was identified                                                                                           | `/tmp/rea-yamaha-kwp2000-reference-full.json`; receipt `3c29441ca4238fdfac8bd478ccaf7431bb95ed29198c824df3e8f5a2ac625a9a`; root `4cf2311eb397c71736ddb409177842e2df63e767bf5c0676060dfb00f87c9eaf`; summary `hsm_2a6ca4356be6230a8d9024c731911f9bd82a32e752c48580b23660e580eb2bb0`      | `README.md` `196f172a747590282cd82cdc0c367c2e699f689e9f7b3766bf9bb57e9f83e77c`; `src/ISO.h` `7c630485f582d80502a206e01398fe170ebd9386c6a4e46bbdb98febb457a70b`; `src/KWP2000.cpp` `1defe8a2eb5bbfc4f5497e19bd543e47f3d5c23a3d7bc78faa1a3ab9f3f65f28`; `protocol.md` `666b880b46efb81af118470d3f24e6675e559421e224ebbd38e40eaca1a4689d`                                                                                                                                                                                                                |
| [`AdrianVallenz/YAMAHA-ECU-SCANNER-MIO-GT`](https://github.com/AdrianVallenz/YAMAHA-ECU-SCANNER-MIO-GT/tree/358478031e9cdf7c6115e333781041f0bb7df3d1) | `358478031e9cdf7c6115e333781041f0bb7df3d1` | No root license, copying, or notice file was found; no reuse permission is assumed                                                                                    | `/tmp/rea-yamaha-mio-reference-full.json`; receipt `1adbd4c8da4d1087bbb9d42d163266fe210df210fd79d34abbc39a6ec9e09db7`; root `0a354b00b062efb96ac2fbea7f214b9dea2eab4a51360968e3654aec103501b`; summary `hsm_75cb8a3ab1d6f56b603019bf1e084e887309ff685e61a84418f7a7d27dc8dffe`           | `README.md` `f36a08828d0a07613f55242c424ac3d11f0aa206774c2e62d3f3f4334d2f24ec`; `yamaha_ecu/protocol/ydis.py` `12dde889497b6143bec3bf96b3602c0ac44dc03f3d7cce51b6e59844a654f1d4`; `yamaha_ecu/services/diagnostic.py` `cf308d2243474adb5317df46478311f4975be808ceddd12b65ee0708ad06e9f0`; `yamaha_ecu/services/mapping.py` `5fdfa1c4b9fa7f0740fc9ef684d09ec2d8342137d2acecd7b3ca3b7a57784635`; `tests/test_framework.py` `ccee46a6af89bb83cec6cbfa501e69df2d5aabbd261ded99f3061d5e6b677117`                                                           |
| [`6711519163-hub/K-Gauge-Duo`](https://github.com/6711519163-hub/K-Gauge-Duo/tree/6b9c384e2ee6623f7e8031063977a76a8c6bbf3e)                           | `6b9c384e2ee6623f7e8031063977a76a8c6bbf3e` | No root license, copying, or notice file was found; no reuse permission is assumed                                                                                    | `/tmp/rea-yamaha-k-gauge-reference-full.json`; receipt `dad6c2c1bef0026ef47f3cbe505326dcb13f7d2e0a9b693a902900eed2d3894e`; root `c757e7c4f860f67df4e5adf22ae2b253f450ecd0b80c3ec6550fdf232b7ebb16`; summary `hsm_c90e23d90d270200b1c652be2d08b2c6c4627445b5655fb1869f130d4a28ae51`      | `README.md` `b0b2f172070e07ae7acdeb078c049aab204638488645689abbfb335efc1df4ae2`; `display_receiver_s3/driver_kline.h` `81a9d574f53ea9854221ac7058b85a156db503f9043b14bd577fcfc250b68b93`; `ecu_reader_c3__1_/ecu_reader_c3__1/ecu_reader_c3__1.ino` `13f14eaf219b80dd007ad4bb05ea069374732b6762cc5d150a12dc28b17e3b8e`                                                                                                                                                                                                                                |
| [`ahardkore/GuzziOnBoard`](https://github.com/ahardkore/GuzziOnBoard/tree/53f02da79801ae377bae0306193c42f1c98aca2b)                                   | `53f02da79801ae377bae0306193c42f1c98aca2b` | AGPL-3.0 repository license; the pinned tree's `LICENSES/` directory records separate upstream terms. This is a secondary REA-family source, not an OEM Yamaha source | `/tmp/rea-yamaha-guzzionboard-reference-full.json`; receipt `a06791c97c92a56aba83fe7902e229e2e8cf35c7d4ea8353db581f8dca00f7ff`; root `4a36ba1a28235745b7f9cbfde4782d3227a4916eb1c6e81080155d41ddc0262c`; summary `hsm_9114ec6b4fbc591093ece2c5df429a55f005b941827a80e01993d87315e3934e` | `docs/CAPTURE_SEARCH_2026-11-03.md` `8eed7e9383c22bf93469422201cb78bb1cbf82e3c56695d5b25d5166c2e12d5e`; `guzzionboard/catalog/ecus/yamaha_kline_research.json` `e4c113aa244ae07e02c73bcd20dcdd9acf86fd09e9e701a02c128f5c2bcccd5f`; `guzzionboard/yamaha_yds_kline.py` `9af84759082b4d052209354b705416da5df7efdbac19794966429e07444744ad`; `guzzionboard/yamaha_can2015_aim.py` `512b41db85a94190f8ad8e4a50aaf9243b29f6da803c59ab38d6131fb33339f5`; `guzzionboard/yamaha_r9_can.py` `3b82fd1af466fbec8892712a41342f33cc42fb3ac3231c924adf33b681020675` |

The `CAN-DBC-Collection` DBC paths were inspected as evidence only; they were
not copied. The same is true of binary logs in the XMAX and R9 trees. No
license without an explicit grant was inferred from public availability.

### Deleted or unavailable original K-Line leads

The historical GuzziOnBoard citation records
`terrafirma2021/Yamaha-DataLogger` at
`d06a80aef95bf97d6e15eef1c1d851fde6cc4975` and attributes to it a 16040-baud
YDS broadcast, a `0x3E` startup/immobilizer burst, and five-byte frames. At
this review, both `git ls-remote` and the GitHub API returned repository-not-
found for that repository and for `Yamaha-K-line-Tool` and
`Yamaha-K-line-sniffer`; the cited commit cannot be fetched. There is therefore
no direct source receipt or verifiable license for that lead. It is retained
only as a second-hand citation, not as independent Yamaha evidence.

## 1. Pre-2015 YDS/K-Line material

### 1.1 MT-03 660 (2010) passive-stream source

The pinned `smiddelkoop/yamaha-kline-ubuntu` README identifies its target as a
pre-2015 Euro-3 Yamaha, especially an **MT-03 660 (2010)**, and says the
instrument cluster polls the ECU while the reader listens passively. The source
sets a non-standard serial rate of **16064 baud**, 8N1, and gives two candidate
wire shapes:

```text
6-byte observed shape: 01 RPM VEL ERR TEMP CHK
5-byte payload shape:     RPM VEL ERR TEMP CHK
CHK = (RPM + VEL + ERR + TEMP) & 0xff
RPM = raw RPM byte × 50
```

The source presents `VEL`, `ERR`, and `TEMP` as raw bytes. Its own code leaves
the temperature offset at zero pending calibration. It explicitly treats the
error byte as a status byte by default, and warns that checksum-valid
immobilizer/non-telemetry bytes can look like data. The compact sample log
contains examples such as `01 29 00 80 2e d7` and corresponding five-byte
payloads; it is an annotated example, not a complete preserved ECU capture.

This is useful evidence for a **source-reported passive broadcast shape on the
named MT-03 target**. It does not prove:

- a Yamaha-wide K-Line rate; the exact source says 16064, while the unavailable
  second-hand DataLogger citation says 16040 and K-Gauge says 15625 on a
  different model;
- a diagnostic initialization, ECU address, request/response service, or YDS
  session;
- that the status byte is a stored DTC encoding;
- a target ECU hardware/software identifier or market;
- an ECU memory read, complete backup, map definition, security exchange,
  checksum/signature scheme, or write path.

The source's live reader opens a serial port and receives bytes, but the
source-scoped REA review did not execute it. A passive stream parser may be
used only for offline analysis of user-supplied bytes under the standing
no-live-operation boundary.

### 1.2 M-Slaz V2 K-Line claim: separate and unlicensed

`K-Gauge-Duo` describes a Yamaha stream said to have been captured on an
**M-Slaz V2**. Its README and firmware claim a fast-init shape, a primary rate
of **15625 baud** with a 10400-baud fallback, an `0xFE`/`0x01` wake/poll path,
and five bytes `[RPM, VSS, ERR, TEMP, CHK]` with an additive checksum. The
same source calls the temperature scale provisional, disables ECU speed by
default in favor of a wheel sensor, and implements Yamaha DTC display from the
error byte. It says Yamaha DTC clearing is not implemented and returns an empty
result for that action.

The source contains no committed raw Yamaha capture, no exact ECU part number,
and no root license. It also targets a different model than the MT-03 source.
The rate, fast-init, byte meanings, and DTC interpretation therefore remain
M-Slaz-source claims and are not merged into the pre-2015 lane or promoted as
Yamaha-wide behavior.

### 1.3 Mio GT 2013–2015 Y-DIS/K-Line claim: code and mock evidence only

`YAMAHA-ECU-SCANNER-MIO-GT` identifies a **Yamaha Mio GT 115cc YMJET-FI,
2013–2015**, with claimed ECU codes `54P-H591A-00` and `2BJ-H591A-00`. Its
README claims Y-DIS over K-Line, diagnostic items, DTC operations, live data,
CO trim, and mapping services. Its source defines a framed request/response
format, a fast-init helper, and commands for reading diagnostics and mapping;
its mapping service also contains a CO-trim setter and its diagnostic service
contains DTC-clear and actuator-test methods.

Those are code and documentation claims, not validated Yamaha evidence in the
pinned tree. The repository has no root license, no raw physical session
transcript, no exact ECU identity response, and no independent capture tying
the command IDs and map payloads to the named ECU. The unit tests construct a
`MockKLineAdapter` and assert synthetic responses, including mock DTC clear and
CO-trim behavior. A passing mock test is not a vehicle test.

Accordingly, the Mio source is retained as a **research lead only**. No DTC
clear, actuator operation, CO-trim mutation, map read, map write, memory read,
or physical session is authorized or enabled.

### 1.4 What the unavailable DataLogger lead does not establish

The GuzziOnBoard secondary source attributes a deleted `Yamaha-DataLogger`
revision to a 16040-baud YDS broadcast with a startup/immobilizer burst and an
ELM327-emulation layer. Because the repository and commit are unavailable, the
claim cannot be checked against the original files, full log, or license in
this pass. It is not combined with the MT-03 rewrite's 16064 setting, and its
ELM327 PID names are not treated as Yamaha diagnostic services.

## 2. Model-specific CAN evidence

### 2.1 MT-07 (2014): decoder code without raw capture

The pinned `MT07_CAN_Project` README names a **Yamaha MT-07 (2014 model)**,
ESP32 plus MCP2515 hardware, and **500 kbit/s** CAN. The header declares these
standard IDs:

| CAN ID  | Source field/candidate                                                         |
| ------- | ------------------------------------------------------------------------------ |
| `0x236` | gear byte, with `0x00`, `0x20`, …, `0xC0` mapped to neutral through sixth gear |
| `0x216` | TPS byte mapped linearly to a percentage                                       |
| `0x23E` | motor and air temperature bytes                                                |
| `0x20A` | RPM from bytes 2–3 and a source-specific speed calculation                     |

The implementation uses MCP2515 normal mode and decodes received frames. It
contains no ECU request builder, diagnostic session, identity exchange, memory
read, calibration path, security access, or write/flash operation. The tree
has no raw CAN log; `examples/output_example.md` is example text. The source
also contains a stale/inconsistent `main.ino` example (`MT07_CANBus` and method
signatures do not match the checked header/implementation), so even the
example application is not a clean reproducible validation artifact.

Disposition: **offline MT-07 source-code candidates only**. The IDs and formulas
must not be applied to an R9, Tracer, XMAX, FZ07, or Yamaha generally.

### 2.2 AiM YAMAHA/CAN_2015 and related DBC paths

The pinned DBC collection contains named Yamaha paths including:

- `YAMAHA/CAN_2015`: IDs `0x205`, `0x209`, `0x215`, `0x226`, `0x23E`,
  `0x250`, `0x254`, and a declared nine-byte `0x260` brake message;
- `YAMAHA/FZ07`: IDs `0x20A`, `0x216`, `0x236`, `0x23A`, and `0x23E`; and
- `YAMAHA/FZ09_MT09`: IDs `0x20A`, `0x216`, `0x236`, `0x23A`, and `0x23E`,
  with scales and byte positions that differ from the FZ07 and CAN_2015
  entries.

The `CAN_2015` file labels itself an AiM logger protocol and names R1/R1M and
R6-oriented signals in source comments; it does not identify a particular ECU
or provide a diagnostic request/response exchange. The declared nine-byte
classic-CAN `0x260` message is itself a caveat: a classic CAN frame cannot
carry nine data bytes, so a decoder must not silently treat that layout as a
validated eight-byte physical frame. The collection has no root license, and
no DBC was copied or redistributed.

These files may be inspected as **unlicensed, source-scoped offline layout
leads**. They do not prove that a target Yamaha has those IDs, that a named
signal is an ECU diagnostic value, or that a CAN frame can read or write ECU
memory. Conflicting FZ07/FZ09/CAN_2015 entries are evidence against a
Yamaha-wide decoder, not evidence for one.

### 2.3 Tracer 9 / CP3 (2021–2024): one measured RN70

The pinned `yamaha-cp3-can` README says all measured data came from one factory
standard **2022 Yamaha Tracer 9 base model, RN70, EU, Euro 5**, with engine ECU
software number `12165003`. It reports 500 kbit/s, standard 11-bit CAN at the
six-pin diagnostic connector, 18 broadcast IDs, and source-backed signals
including engine speed, gear, throttle, wheel speeds, ABS flags, temperatures,
IMU fields, and rider settings. The repository contains raw `candump`
captures, event marks, a signal database, a DBC, and a dependency-free
decoder.

Its diagnostic study is explicitly read-only:

- OBD-II requests on `0x7DF`/`0x7E0` and responses on `0x7E8` were used for
  standard modes 01, 03, and 09;
- UDS `0x22` ReadDataByIdentifier was used after default and extended session
  control, with TesterPresent;
- the engine and ABS units returned source-reported identifiers such as VIN,
  supplier, hardware/software numbers, and system name; and
- the source says **no SecurityAccess was attempted** and the repository will
  not document write services.

The README also reports an unidentified address that returned
`7F 10 33` (security access denied) and says the source swept selected DIDs.
That response is not a Yamaha-wide security rule or a completed security
exchange. The source's `DEN`, `BOSC`, `B5U1`, and software numbers are
source-reported values from the tested units, not an authenticated identity
mechanism for another motorcycle.

Disposition: the CP3 source supports a **read-only, source-reported RN70
broadcast/OBD/UDS research boundary**. It does not establish a CP3 family-wide
profile, a Tracer GT/GT+/other-year/other-market profile, a generic Yamaha UDS
profile, a complete image read, a calibration definition, a seed/key, a
checksum/signature, or any write/recovery path. No live request was made by
REA.

### 2.4 XMAX 250 (2023): capture plus query-derived observations

The pinned `xmax-can` README identifies one **Yamaha XMAX 250 (2023)** and
reports a 500 kbit/s TWAI setup on the diagnostic connector. It names visible
broadcast IDs `0x401` and `0x750`–`0x774`, plus ECU replies on `0x7E8` to the
author's OBD-II Mode 01 and KWP2000 `0x21` local-ID queries. It correlates
candidate RPM, speed, throttle, injection/load, ignition, and O2 fields
against ECU values over the source's logged sessions. It also reports a
local ID `0x48` distance counter and explicitly asks for experience with
flashing tools, which is a research question rather than evidence of a
working flash path.

The tree contains two binary logs and offline analysis scripts, but no root
license, no exact ECU hardware/software identity response in the README, and
no complete request/response transcript sufficient to independently reproduce
the claimed KWP local-ID map from the repository alone. Query-derived values
are not the same as a complete memory read or calibration definition.

Disposition: **XMAX-250-specific offline CAN and source-reported query
observations only**. `0x750`–`0x774`, `0x7E8`, local ID `0x48`, and any
correlation formula remain XMAX-specific. They do not generalize to MT, R, CP3,
Mio, or Yamaha-wide operation. No XMAX query or flash action was performed by
REA.

### 2.5 R9 (2026): passive/acknowledged CAN captures, no diagnostic session

The pinned `motocan` README identifies one **Yamaha R9 (2026)** and says every
row was measured on that bike, not supplied by Yamaha. Its six standstill
sessions contain raw `candump` logs and independently marked references. The
source reports 23 IDs at 500 kbit/s and candidate/confirmed fields such as:

| Area           | Source-specific examples                                           |
| -------------- | ------------------------------------------------------------------ |
| Engine/control | `0x27C` RPM, gear, TCS, starter-related bits; `0x76E` PWR/display  |
| Wheels/brakes  | `0x756` rear speed/pulses, `0x765` front speed, `0x383` brake flag |
| Thermal        | `0x512` coolant and intake temperature                             |
| Throttle       | `0x758` grip and measured valve, `0x759` commanded valve           |

The source describes an initial listen-only session and later normal-mode
logging where the adapter acknowledged frames. It documents the acknowledgment
and termination caveat and says the Bluecan logger was proven on the bench but
not installed on the bike. There is no Yamaha diagnostic read/write exchange,
SecurityAccess, firmware image, map definition, or recovery test in the
pinned tree.

Disposition: **offline R9 broadcast decoding only**. The R9 IDs, scales,
connector observations, and captures must not be reused as an MT-07, Tracer,
XMAX, or Yamaha-wide diagnostic profile. No R9 bus connection was made by REA.

## 3. Generic KWP2000 versus Yamaha-tested evidence

### 3.1 What the generic KWP source actually says

The pinned `aster94/Keyword-Protocol-2000` README says KWP2000/ISO 14230 is
used by Suzuki, Kawasaki, Yamaha, Honda, and more. That is a protocol-family
statement. Its tested-vehicle table contains only:

| Vehicle             | Year | Source status                                                  |
| ------------------- | ---- | -------------------------------------------------------------- |
| Suzuki GSX-R600     | 2011 | tested                                                         |
| Kawasaki Versys 650 | 2012 | tested                                                         |
| Yamaha              | —    | explicitly not tested; author says Yamaha/Honda were not ready |

The source's `KWP2000.cpp` emits a compile-time warning that Yamaha and Honda
are not ready. `src/ISO.h` leaves the Yamaha request as a placeholder and
contains a comment describing an understood YDS flow rather than a validated
Yamaha implementation. The same library includes generic DTC-clear and
write-capable timing helpers for other brand paths. Their existence does not
establish that any Yamaha ECU accepts them.

This is a useful generic KWP framing/reference source, but its Yamaha evidence
is negative. It must not be used to select a Yamaha baud rate, ECU address,
local ID, DTC service, memory service, security service, or write sequence.

### 3.2 Do not collapse different Yamaha transports

The bounded sources include at least these distinct transport shapes:

| Source lane          | Source-reported transport                               | Why it stays separate                                                   |
| -------------------- | ------------------------------------------------------- | ----------------------------------------------------------------------- |
| MT-03 rewrite        | non-standard 16064-baud K-Line passive stream           | no diagnostic session; named 2010 target                                |
| M-Slaz K-Gauge claim | 15625-baud K-Line claim with fast-init/poll             | different model, unlicensed source, no committed raw capture            |
| Mio GT framework     | Y-DIS/K-Line framed request/response claim              | different scooter/ECU claim; mock-only tests and no physical transcript |
| XMAX                 | 500 kbit/s CAN with broadcast and query-derived replies | one 2023 scooter; KWP local IDs are not generic Yamaha IDs              |
| Tracer/CP3           | 500 kbit/s 11-bit CAN with OBD-II/UDS read-only study   | one RN70/2022/EU/Euro-5 target                                          |
| R9                   | 500 kbit/s CAN with source-specific broadcast captures  | one 2026 R9; no diagnostic session                                      |

A generic KWP library, a K-Line checksum, a CAN DBC, or a source's successful
mock response cannot bridge these rows. A bridge would require an exact ECU
identity, raw target transcript, complete read/backup evidence, and
independent safety/recovery validation.

### 3.3 Source-reported write and state-changing code is not capability evidence

The Mio framework contains code named for DTC clear, actuator tests, CO trim,
and mapping. K-Gauge contains UI and packet paths for DTC actions, while the
Yamaha clear operation is documented as not implemented. Generic KWP2000
contains DTC-clear and timing-change routines for non-Yamaha tested paths.
These facts are recorded because they affect safety review; none is treated as
Yamaha authorization. No such state-changing method was executed, adapted, or
made available through REA by this audit.

## 4. Evidence gates

| Gate                                         | Current result                                   | Why it remains blocked                                                                                                                          |
| -------------------------------------------- | ------------------------------------------------ | ----------------------------------------------------------------------------------------------------------------------------------------------- |
| Exact Yamaha vehicle/model/year/market tuple | **Partial and lane-specific**                    | MT-03, MT-07, CP3/RN70, XMAX, R9, M-Slaz, and Mio claims are separate; none is Yamaha-wide                                                      |
| Exact ECU hardware/software identity         | **Partial only for CP3 source report**           | CP3 records source-returned identifiers, but no REA authentication or cross-model mapping exists; other lanes lack an exact identity transcript |
| Transport and addressing                     | **Source-scoped only**                           | K-Line rates conflict across targets; CAN IDs and addresses differ; generic KWP does not fill the gaps                                          |
| Broadcast signal decoding                    | **Offline/source-scoped**                        | MT-07 code, DBCs, CP3 captures, XMAX logs, and R9 captures are not interchangeable and no live REA adapter was used                             |
| Diagnostic session                           | **Source-reported only for CP3/XMAX/Mio claims** | No Yamaha diagnostic exchange was performed by REA; MT-07/R9/MT-03 broadcast evidence contains no tester session                                |
| Complete firmware image read                 | **Blocked**                                      | No exact-target image, memory geometry, address coverage, double-read agreement, or readback receipt exists                                     |
| Calibration definition                       | **Blocked**                                      | DBC signals and Mio JSON maps are not matched to an authenticated ECU image/software revision                                                   |
| Security access                              | **Blocked**                                      | No Yamaha seed/key, accepted level, or exact target authorization exists; a CP3 NRC is not a security exchange                                  |
| Checksum/signature repair                    | **Blocked** - amended 2026-12-09, see below       | Additive CAN/K-Line frame checksums and generic image-checksum code do not establish Yamaha image integrity or signature coverage               |
| Calibration mutation                         | **Blocked**                                      | No exact image/definition and no target acceptance/recovery evidence                                                                            |
| ECU write/flash                              | **Blocked and absent**                           | No Yamaha programming session, complete backup, write admission, or recovery path                                                               |
| Power-loss/recovery                          | **Unknown and blocked**                          | No sacrificial ECU, interruption test, recovery entry, or post-recovery image comparison                                                        |
| Physical validation                          | **Not performed**                                | No live motorcycle, ECU, adapter, serial port, or CAN interface was used                                                                        |

## Capability disposition

| Operation                                        | Disposition after this pass                                                                                        |
| ------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------ |
| Offline parsing of supplied Yamaha K-Line bytes  | Allowed only as source-scoped research analysis; retain raw bytes and target provenance                            |
| Offline parsing of supplied Yamaha CAN text/logs | Allowed only with an explicit model/source lane; no automatic Yamaha-wide decoder                                  |
| Pre-2015 MT-03 YDS/K-Line live observation       | Not enabled by this audit; source code is a passive-source lead only and current scope authorizes no live exchange |
| Yamaha ECU identification                        | Not established by model labels, CAN IDs, DBC names, or checksum-valid frames                                      |
| CP3 source-reported read-only OBD/UDS facts      | Documented as source-reported RN70 evidence; not an REA physical capability                                        |
| XMAX KWP local-ID observations                   | Documented as one-source XMAX evidence; not a generic Yamaha KWP profile                                           |
| Calibration/map editing                          | Blocked pending exact target, image, definition, and integrity evidence                                            |
| ECU read/complete backup                         | Blocked                                                                                                            |
| Security access                                  | Blocked                                                                                                            |
| Checksum/signature repair                        | **Amended 2026-12-09:** offline verification and repair of a local MT image only, per the addendum below         |
| ECU write/flash                                  | Blocked and absent                                                                                                 |
| Recovery                                         | Unsupported                                                                                                        |

## Required next evidence for an exact Yamaha target

For one lawfully owned target, preserve the original evidence privately and
record only stable, non-sensitive references. The next promotion gate requires
all items to refer to the same model/year/market/ECU/software tuple:

1. Exact motorcycle model/year/market, ECU label/part number, and software or
   calibration identifier, with a provenance-preserving photo or hash.
2. The bus/connector identity and wiring provenance, without assuming that a
   Yamaha connector or color scheme matches another model.
3. A raw, timestamped diagnostic transcript or capture showing initialization,
   request/response direction, framing, address/ID, checksum, and negative
   responses for the exact target. A passive broadcast capture alone is not
   sufficient.
4. If memory is claimed, a complete read with explicit address/length
   coverage, two independent reads that hash identically, and a private
   preservation record for the original image. A partial dump is not a backup.
5. A definition tied to the exact image/software identity, with field bounds,
   units, axis semantics, region coverage, provenance, and a distinction
   between telemetry signals and calibration bytes.
6. For security-gated services, a documented target-specific authorization
   result obtained without bypassing security and without treating a generic
   KWP/UDS helper or NRC as a key.
7. Independent checksum and, if applicable, signature coverage with known-good
   fixtures. A transport-frame additive checksum is not an image checksum.
8. Only after the preceding gates: a reversible, sacrificial-target write
   experiment with pre/post images, verification, power-loss containment,
   recovery entry, and a documented refusal path. No such experiment is
   authorized by the current scope.

## Audit record

- No Yamaha upstream source was executed.
- No live K-Line or CAN exchange occurred.
- No Yamaha ECU, motorcycle, adapter, image, calibration, credential, or
  vendor file was copied into REA.
- No REA Yamaha file or capability profile was changed by this audit.
- The only new deliverable from this pass is this source-scoped audit; scratch
  checkouts and receipts remain outside Git.

## Addendum 2026-12-09: the MT image checksum, and why the gate still reads blocked

This audit's checksum row said no Yamaha image integrity was established. That is
now partly superseded, and it matters that the supersession is narrow.

A public source - [NetworkDir/moto-ecu-checksum](https://github.com/NetworkDir/moto-ecu-checksum),
`algorithms/yamaha-mt.js` - registers a Yamaha MT whole-image checksum as
**`status: "confirmed"`** on five named images (MT-25 2019 `BS81_128C8000`,
MT-07 2014-16 `MT07A04E`, MT-07 2020 896 KiB `B342_120C4580`, MT-07 2021
`BAT1_12464001`, MT-09 SP 2019 `MT09045A`). This project ports it as
`verify_yamaha_mt` / `repair_yamaha_mt`, tested synthetically in
`tests/test_yamaha_mt_checksum.py`.

What that does **not** do:

- The source repository contains no images. Zero Yamaha images were scanned here,
  so `guzzionboard/catalog/in_image_checksum.json` records `images_checked: 0` and
  the evidence is explicitly upstream's, not this project's.
- The 896 KiB target is confirmed on the MT-07 2020 image only; a different
  896 KiB calibration is not covered.
- It is an arithmetic checksum, not a signature. Nothing here establishes that a
  Yamaha ECU accepts a repaired image, that the bootloader checks it, or that any
  security gate exists or can be passed.
- It covers MT-layout images with a `'Y'`-suffixed ID and a `64 02` trailer. It
  says nothing about the CAN-era ECUs this audit examined separately.

So the gate stays **blocked**, for the reason that was always the real one: there
is no Yamaha calibration definition, no memory-read geometry, no security
authorization and no write path. The checksum was never the only missing gate -
and it is now the only one that has moved.
