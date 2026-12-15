# Source-backed hardware tuning authorization

A reviewed, documented implementation from another tool/vendor can authorize
GuzziOnBoard's matching hardware tuning path **without requiring a GuzziOnBoard
bench test first**. Source authorization and physical test results are separate:
we can authorize an operation while reporting `gob_hardware_tested: false`.

This policy does not turn offline/synthetic approvals into hardware approval,
and a reference tool's stopped-engine writer does not authorize engine-running
map changes. No model label, commercial compatibility list, checksum result or
shared service number alone establishes an equivalent end-to-end path.

The [local physical-write policy](PHYSICAL_WRITE_POLICY.md) authorizes gated
physical-write development and use. Owner authorization does not replace the
end user’s session acknowledgements or any runtime safeguard.

## Implemented authority

### IAW 5AM flash

The reviewed runtime flash path follows [5am_util main.c at
73ba179513bf750004e9e06e6262d94d6c300260](https://github.com/denandz/5am_util/blob/73ba179513bf750004e9e06e6262d94d6c300260/main.c):
write session/timing and baud transition, security exchange, writer/date records,
erase, RequestDownload, encoded transfer, transfer exit and checksum/program
routines. Existing source-parity tests exercise these PDUs and response checks.
This is specifically the reviewed **5am_util** path; it is not a claim that every
GuzziDiag binary or every Marelli family has identical sequencing.

The `source_tuning` registry pins a normalized digest of the catalog wire
configuration (ECU, transport, K-Line/session settings, image/read policy,
flash geometry and programming contract). Commentary, confidence labels and
writable flags are not wire data. Any meaningful contract drift invalidates the
source grant. Updating the digest requires a new source review and parity tests;
it must not be recalculated automatically during normal operation.

In **Memory → Write → Implemented hardware writer gate**, matching physical
sessions offer **Authorize documented source path**. Accept:

> I accept the documented source path, stopped-engine operation and recovery risk

This authorizes **flash only**, for the current session/contract. It raises the
effective session capability without changing catalog-wide hardware write flags.
It does not enable programming or transmit a frame. Programming still requires
its separate acknowledgement, ECU identification, observed engine stopped,
stable power/checklist, compatible image/hardware, intact backup/base map and a
single-use per-write token. The existing key-provider risk choice is separate.
No physical-validation manifest is checked as a prerequisite for source authority.

The existing API route accepts:

```json
{
  "basis": "documented-source",
  "region": "flash",
  "acknowledgement": "I accept the documented source path, stopped-engine operation and recovery risk"
}
```

Send this to `POST /api/programming/unlock-writer` in the authenticated local
workstation session. `GET /api/memory` reports `source_write_authorization` with
eligibility, enabled state, source URL, contract hash, scope and hardware-test
status. Source authority is recorded in write checkpoints/results. The existing
`POST /api/programming/lock-writer` revokes both source and legacy experimental
authority and invalidates tokens. Reconnecting creates a new session gate.

**Completion limitation:** the default physical 5AM reader omits four blocks.
A partial readback still raises `VerificationFailed` with `verify_incomplete`;
authorization is not permission to report unread bytes as verified. Thus this
change permits source-backed transfer/programming, but it does not claim a
proven, fully verified physical restore loop. Obtain and preserve a full backup,
and plan an independent complete readback/recovery path. No automatic retries,
rollback or source-unsupported full-read sequence were added.

The legacy explicitly unverified unlock remains separate. Even that unlock no
longer applies a flash writer to an unrelated EEPROM region merely because it
has a size. Writer implementation checks now respect the declared writer region.

### Buell DDFI normal-page map/axis SET

The existing Tools writer was already source-authorized under explicit review
and write confirmations. Its plan and result now state this authority explicitly:
`basis: documented-source`, `engine_running_allowed: false`, and
`gob_hardware_tested: false`. The current [XBTune burn implementation at
dee79084c93b2a310df9e82d44df42a93983c5a9](https://github.com/kz6fittycent/XBTune/blob/dee79084c93b2a310df9e82d44df42a93983c5a9/crates/xbtune-core/src/burn.rs)
is the inspected reference; its README reports BUEIB on a 2005 XB9SX while other
families are simulator-labelled. Runtime checks remain unchanged: exact version,
source-defined map/axis ranges, fresh stopped-engine RPM checks, current chunk
comparison, preserved neighboring bytes and readback. No page-zero or full
firmware write is authorized by this path. An upstream reported bike test is
not a claim that this particular owner's ECM was tested.

## Not promoted

No new source authorization is added for Honda flash, 7SM, 15x, MIUG3, MIU G4,
11MP or stock Harley Delphi by family-name analogy. rusEFI and Harley Tools
retain their existing independent experimental confirmations. `.cdat` remains
an offline file workflow; burning stays in R-Tune V4. No engine-running write
mode is introduced by any of these changes.

## Finding eligibility before connecting

`GET /api/tune/readiness`, the workflow summary and
`python scripts/tune_bench.py readiness` report the reviewed
`source_authorizable_profiles` separately from `flash_open`. Each profile's
flash stage includes `source_write_authorization` and
`session_authorization_available`. These are static eligibility, **not** the
connected session's enabled state. Only the memory capability response reports
the latter. This avoids describing an implemented opt-in writer as absent, or
counting an available acknowledgement as an already-open write gate.

## Fresh 5AM engine-state preflight

The writer no longer relies only on the dashboard's cached stopped state. After
image/encoding preflight, while holding the diagnostic session lock, it sends
the existing captured `21 30` RPM diagnostic **before** any programming-session
transition. It requires exactly two big-endian value bytes and exactly zero RPM.
Nonzero RPM (including 1–200 RPM cranking), malformed data, negative responses
and transport failure refuse the operation before writer records or erase.
Failed reads clear cached engine state and invalidate confirmations. A refused
attempt needs a new one-use token; there is no automatic write retry.

The observation is audit-logged and included in the starting checkpoint and
successful result. This adds a read-only preflight to the reviewed write path,
not a new programming command or engine-running mode. It does not continuously
monitor RPM during programming, prove persistent flash or establish that the
engine cannot be started after the observation. If the existing diagnostic is
unavailable in the current session, the operator must return to a working
diagnostic session; the writer does not bypass the check or guess a restart.

## Fresh 5AM power preflight

After the fresh RPM query and still under the exclusive diagnostic lock, the
writer reads the existing captured battery-voltage channel (`21 3C`, unsigned
raw value divided by ten). It accepts a one- or two-byte value, matching the
existing raw channel decoder's byte/word representations, and applies the
current `SafetyGate.min_battery_v` policy rather than inventing a new vendor
voltage window. A missing, failed, malformed or below-minimum reply refuses
before the programming-session transition, writer records or erase. A failed
read clears cached voltage evidence, and refusal invalidates confirmation
tokens. Audit logs, the starting checkpoint and successful results retain the
observation and the minimum applied.

This closes the cached-voltage admission gap, not the future power-stability
gap: a passing reading cannot guarantee charger operation, eliminate voltage
drop during erase, or prove an upper-voltage limit. No continuous monitoring,
new voltage threshold, recovery sequence or automatic retry is introduced.

## Fresh 5AM identity preflight

After local image/backup validation and encoding, the writer re-reads the
existing `1A 80` identification block under the exclusive diagnostic lock,
before its RPM/power checks and before entering programming. The 55-byte
response must match the session's captured **Drawing, Hardware, Omologation
and Software** fields byte-for-byte. The final 11-byte Tester field is excluded
because it is mutable writer bookkeeping. A matching observation is hash-logged
and included in the starting checkpoint and successful write result.

A failed, missing, truncated, extended or changed identity response refuses
before programming/erase, clears cached identity/engine/power and backup/base-map
authorization, revokes source/experimental writer grants and invalidates tokens.
The operator must re-identify and establish a backup for the newly observed
identity before authorizing again. Saved backup files are not deleted; they
must not silently remain authorized for a changed or unobserved ECU.

These fields are **not a unique physical-unit identifier**. Two ECUs can report
identical labels; the operator must still establish that a backup belongs to
the connected ECU. This adds a read-only identity check, not new family coverage,
engine-running permission or a claim of physical validation.

## Verification and checkpoint evidence

A matching hash is not sufficient when a reader marks its acquisition as
research-only, experimental or explicitly not verified. This includes the
extra-block experiment even when its unread-block list is empty. The same
restriction applies to external backup attestation of those labelled artifacts.

Post-write readbacks are retained with unique filenames and sidecars. The
checkpoint/result includes a `verification` record with artifact path/hash,
target hash, byte equality, acquisition limits and an independently false
power-cycle persistence claim. The UI distinguishes write readback from the
backup workflow's two-read comparison. Command-sequence completion, unavailable
readback and incomplete verification are distinct checkpoint phases. Checkpoint
publication is atomic; corrupt records surface unknown recovery state rather
than silently disappearing. See the [5AM completion ledger](5AM_COMPLETION.md)
for the specific remaining source-evidence blockers.
