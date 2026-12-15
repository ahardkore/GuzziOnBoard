# Local physical-write authorization policy

Effective 2026-12-15, at the project owner's direction.

## Authorization

GuzziOnBoard may implement physical ECU write code and end-user liability
acknowledgement gates. Physical writes are permitted only after the end user
explicitly acknowledges the applicable risks in the local application and all
applicable runtime checks pass. Owner authorization to develop the feature is
not the end user's acknowledgement and must never pre-accept it for them.
Read-only remains the default; this policy does not automatically enable any
writer, change catalog capabilities, or transmit anything.

Prior GuzziOnBoard bench validation is not a blanket prerequisite for implementing
or explicitly authorizing a source-documented or implemented-but-unverified
writer. Such paths must retain their accurate unverified/experimental status and
require their applicable source-path or unverified-writer acknowledgement.
Unsupported or unimplemented paths remain unavailable; acknowledgement alone
cannot establish protocol compatibility or invent a working writer.

## Required acknowledgement and enforcement

Before arming physical programming, show the end user that an incorrect image,
interrupted operation, wrong protocol or unstable supply can brick an ECU,
damage a vehicle or engine, and create injury risk. Explain backup, independent
recovery and readback limitations. The user must explicitly accept responsibility
for choosing to proceed; this is a risk acknowledgement, not a guarantee of legal
waiver enforceability or a substitute for safe engineering.

The existing workstation gates remain mandatory:

- Programming is opt-in for the current session. The operator repeats
  `I have a verified backup and accept the risk` to enable programming.
- A documented-source path requires its separate source acknowledgement and
  exact reviewed ECU/region/wire contract. An implemented-but-unverified writer
  requires `I have an external recovery plan and accept unverified ECU write risk`.
  These acknowledgements are not interchangeable; see
  [source-backed authorization](SOURCE_BACKED_TUNING.md).
- Identification, compatible hardware/image, backup/base-map integrity, observed
  stopped engine, battery/checklist, checksum and other path-specific checks
  continue to apply. Each write needs its operation-bound, expiring, single-use
  confirmation token. Revocation and reconnect behavior must remain enforced.
- Independent Tools writers must enforce their own explicit confirmations and
  path-specific safeguards; they do not inherit the workstation safety gate.
- Missing, declined or incorrect acknowledgement must fail closed before physical
  write traffic. Do not auto-fill acceptance, persist blanket consent, or treat
  this policy document, an offline build acknowledgement or this development
  authorization as runtime consent.

“Live write” here means writing to attached physical hardware, **not** permission
for engine-running map changes. No new engine-running write mode is authorized.

## Evidence and reporting

Keep sources and synthetic tests for new protocol paths. Record consent and
write outcomes through the applicable audit/checkpoint flow. Never relabel
synthetic tests, upstream success, operator assertions or accepted liability as
GuzziOnBoard hardware validation. Failed or incomplete readback must remain
failed or incomplete, not reported as verified success.

[Physical validation](PHYSICAL_VALIDATION.md) defines the evidence needed to
claim local physical or dyno validation; it is not a universal ban on gated
physical writes. [Programming](PROGRAMMING.md) describes the current runtime
checks and limitations. This policy does not waive those checks.
