# Harley Delphi target-evidence intake

**Purpose:** collect enough provenance to evaluate one exact Harley ECU target
without treating a generic model, `Delphi`, `MT05`, `J1850`, or a file size as a
universal profile.

**Scope:** static and passive research only. This form does not authorize ECU
connection, diagnostic requests, security access, read/backup, write/flash,
checksum repair, or recovery actions.

## Handling rules

- Use only a motorcycle, ECU, image, and log that the contributor lawfully owns
  or is explicitly authorized to analyze.
- Do not commit a full VIN, customer name, address, registration, security PIN,
  seed/key material, credentials, license files, or an unredacted customer
  capture. Keep sensitive originals outside Git and record only a stable digest
  and a local evidence reference.
- Preserve the original bytes. Make analysis copies read-only where practical.
  Never overwrite the source image or capture.
- Mark every field as **observed**, **source-reported**, **derived**, or
  **unknown**. A source-reported value is not target validation.
- A J1850 CRC validates frame integrity; it does not validate an ECM
  calibration, checksum, authorization, or flash operation.

## 1. Intake identity

| Field                                      | Value                                                     | Evidence class         | Evidence reference |
| ------------------------------------------ | --------------------------------------------------------- | ---------------------- | ------------------ |
| Intake ID                                  |                                                           | observed/derived       |                    |
| Contributor authorization confirmed        | yes/no                                                    | observed               |                    |
| Evidence owner / private contact reference |                                                           | private, do not commit |                    |
| Date collected (UTC)                       |                                                           | observed               |                    |
| Research status                            | unknown / triage / sufficient for static review / blocked | derived                |                    |

## 2. Motorcycle and connector

| Field                               | Value                                    | Evidence class           | Evidence reference         |
| ----------------------------------- | ---------------------------------------- | ------------------------ | -------------------------- |
| Manufacturer/model/trim             |                                          | observed                 |                            |
| Model year                          |                                          | observed                 |                            |
| Market/region                       |                                          | observed                 |                            |
| Engine family/displacement          |                                          | observed                 |                            |
| Motorcycle VIN                      | redacted; retain only private            | sensitive                | private evidence reference |
| Diagnostic connector pin count/type |                                          | observed                 |                            |
| Bus claim                           | J1850 VPW / CAN-HD LAN / other / unknown | observed/source-reported |                            |
| Ground/wiring notes                 |                                          | observed                 |                            |
| Fitment source                      |                                          | source-reported          | URL or private reference   |

Do not infer that a four-pin connector, a model year, or a J1850 label identifies
an ECM calibration family. Record contradictory year/connector claims rather
than resolving them by assumption.

## 3. ECU identity

Record the complete label privately, then transcribe only the fields needed for
identity. Keep a photograph or scan outside the repository unless it is cleared
for publication.

| Field                                  | Value                 | Evidence class           | Evidence reference         |
| -------------------------------------- | --------------------- | ------------------------ | -------------------------- |
| ECU manufacturer                       |                       | observed                 |                            |
| ECU family/model marking               |                       | observed                 |                            |
| Hardware/part number                   |                       | observed                 |                            |
| Software/calibration number            |                       | observed                 |                            |
| Serial number                          | redacted if sensitive | observed                 | private evidence reference |
| Connector/hardware revision            |                       | observed                 |                            |
| Board MCU/PCB/package markings         |                       | observed                 |                            |
| ECM identity obtained from passive log |                       | source-reported/observed | log reference              |
| Identity response selectors seen       |                       | observed                 | line/frame references      |
| Exact target tuple                     | complete/incomplete   | derived                  |                            |

The target tuple is not complete until hardware, software/calibration identity,
vehicle fitment, and image/log provenance agree. `MT05` by itself is not a
target tuple.

## 4. Image or dump provenance

Leave the value blank rather than guessing. A hash proves byte identity of the
artifact that was hashed; it does not prove ECU fitment or checksum validity.

| Field                              | Value                                  | Evidence class           | Evidence reference |
| ---------------------------------- | -------------------------------------- | ------------------------ | ------------------ |
| Local evidence path                |                                        | private/local            |                    |
| Artifact type                      | raw image / dump / tune file / unknown | observed                 |                    |
| Byte length                        |                                        | observed                 | command output     |
| SHA-256                            |                                        | derived                  | command output     |
| Acquisition date/time (UTC)        |                                        | observed                 |                    |
| Acquisition method/tool version    |                                        | source-reported          |                    |
| ECU state during acquisition       | unknown / normal / documented          | source-reported          |                    |
| Address space and read geometry    |                                        | source-reported/observed |                    |
| Image completeness                 | complete / partial / unknown           | derived                  |                    |
| Independent second image available | yes/no                                 | observed                 |                    |
| Original bytes preserved           | yes/no                                 | observed                 |                    |

Static-only command examples:

```sh
python3 scripts/inspect_harley_delphi.py --json /private/path/image.ori
sha256sum /private/path/image.ori
```

Do not pad, crop, merge, or relabel an image to fit a public candidate geometry.
Report candidate regions as hypotheses and preserve the original length.

## 5. Passive capture provenance

Use this section for receive-only logs or logs produced by a documented tool.
Do not place a live command sequence, security credential, or authorization
payload in this template.

| Field                                               | Value                                                                              | Evidence class           | Evidence reference |
| --------------------------------------------------- | ---------------------------------------------------------------------------------- | ------------------------ | ------------------ |
| Capture path                                        |                                                                                    | private/local            |                    |
| Capture SHA-256                                     |                                                                                    | derived                  |                    |
| Capture format                                      | raw bytes / J-prefixed / RTT text / HarleyDroid CSV / gzip-compressed text / other | observed                 |                    |
| Capture start/end (UTC)                             |                                                                                    | observed                 |                    |
| Interface/transceiver                               |                                                                                    | observed/source-reported |                    |
| Bus speed/mode claim                                |                                                                                    | observed/source-reported |                    |
| Wiring/common-ground notes                          |                                                                                    | observed                 |                    |
| Motorcycle state                                    | key/run/engine state, privately if needed                                          | observed                 |                    |
| Raw frames available                                | yes/no/partial                                                                     | observed                 |                    |
| CRC-valid/invalid counts                            |                                                                                    | derived                  | analyzer report    |
| Identity/DTC annotations                            |                                                                                    | source-reported/observed | analyzer report    |
| Human-readable annotations separated from raw bytes | yes/no                                                                             | derived                  | analyzer report    |

Static log triage:

```sh
python3 scripts/analyze_harley_j1850.py --json /private/path/capture.log
python3 scripts/build_harley_evidence_manifest.py \
  --image /private/path/image.ori \
  --capture /private/path/capture.log \
  --output /private/path/harley-evidence.json
```

The manifest builder hashes and combines local image/capture observations,
omits local paths by default, and leaves all target, map, checksum, and device
readiness gates as `unknown`. Use `--include-paths` only for a manifest kept
with the private evidence. It refuses to overwrite an existing output file.
The analyzer also accepts legacy HarleyDroid CSV and bounded gzip-compressed
`.log.gz` captures; VIN, ECM part-number, and calibration-ID fields are hashed
unless the explicit sensitive opt-in is used.

The analyzer's CRC result is frame-level evidence only. It may classify a
DTC-clear request seen in a log, but marks that request as mutating and never
replays it. Do not convert a successful diagnostic exchange into a calibration
read/write claim.

## 6. Calibration-map evidence gate

| Requirement                                                        | Result            | Evidence reference |
| ------------------------------------------------------------------ | ----------------- | ------------------ |
| Exact ECU/software tuple matches the image                         | pass/fail/unknown |                    |
| Map definition explicitly fits this tuple                          | pass/fail/unknown |                    |
| Offsets, dimensions, endianness, scaling, axes, and limits checked | pass/fail/unknown |                    |
| Multiple independent images or controlled pairs available          | pass/fail/unknown |                    |
| Reserved/metadata/signature regions identified                     | pass/fail/unknown |                    |
| Offline edits can be bounded and manifested                        | pass/fail/unknown |                    |
| Checksum/signature coverage is documented                          | pass/fail/unknown |                    |
| Positive and negative checksum fixtures exist                      | pass/fail/unknown |                    |

A map is not ready for offline editing while any identity, fitment, definition,
or integrity row is unknown. Public coordinates, a plausible table, or a
matching file slice do not clear this gate.

## 7. Device-capability gate

This section records why live functionality remains blocked or what independent
maintainer decision would still be required. It is not a procedure for using a
device.

| Requirement                                               | Result            | Evidence reference |
| --------------------------------------------------------- | ----------------- | ------------------ |
| Exact target and authorized hardware identified           | pass/fail/unknown |                    |
| Passive transport behavior understood first               | pass/fail/unknown |                    |
| Read/backup behavior independently verified               | pass/fail/unknown |                    |
| Readback comparison and backup integrity verified         | pass/fail/unknown |                    |
| Authorization behavior documented without bypass          | pass/fail/unknown |                    |
| Stable-power and timeout/retry requirements known         | pass/fail/unknown |                    |
| Cancellation and cleanup behavior reviewed                | pass/fail/unknown |                    |
| Power-loss/recovery path verified on sacrificial hardware | pass/fail/unknown |                    |
| Maintainer scope decision recorded                        | pass/fail/unknown |                    |

Until every applicable row is independently supported, keep read/backup and
write/flash capability disabled.

## 8. Disposition

- **Static image inspection:** allowed / blocked / not applicable
- **Passive log analysis:** allowed / blocked / not applicable
- **Offline map editing:** blocked / candidate for review / approved by maintainer
- **Read/backup:** blocked
- **Write/flash:** blocked and absent
- **Open questions:** 1. 2. 3.

## Evidence manifest

Keep this short manifest next to private evidence, not in Git when it contains
sensitive paths or identifiers:

```text
intake_id:
image_sha256:
image_bytes:
capture_sha256:
capture_bytes:
target_tuple:
map_definition_reference:
checksum_reference:
recovery_reference:
status:
unknowns:
```
