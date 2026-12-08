# Offline snapshot archive: exclusive publication and completion accounting

**Readback continuation:** a [strict read-only decoder](TUNING_BUELL_ARCHIVE_READBACK.md)
now completes the offline archive round trip. It does not restore an ECU or
fabricate fresh capture passes; the publication boundaries below remain in force.

2026-12-07. This closes a bounded **local archive reference** gap left open by the
[snapshot acceptance contract](TUNING_BUELL_COMPLETION_STATUS.md#offline-reference-implementation-executable-acceptance-contract).
It does not patch EcmSpy, change GuzziOnBoard, communicate with an ECU, export raw
programming binaries or integrate a new REA capability. No vendor executable was
run. All file-operation tests used synthetic captures in temporary directories;
no real owner calibration was published.

## 1. Scope and producing boundaries

[`buell_archive.py`](../experiments/tuning-installers/buell_archive.py) is a
standalone Python reference module with **no CLI**. Calling `publish` explicitly
selects an existing local directory and a bounded basename ending
`.snapshot.json`. Importing the module has no filesystem publication side effect.
There is no automatic backup naming, overwrite, retry, rollback, recovery scan,
transport provider or application integration.

The existing `buell_snapshot.validate` remains the sole owner of capture schema,
full expected-version comparison, page geometry/completeness, repeat agreement
and immutable assembled bytes. Publication calls it before any file operation.
The input inventory must come from the existing installer auditor; caller claims
are not authenticated by the archive module.

The archive is a deterministic JSON envelope containing the existing snapshot
summary and complete `data_hex`. All existing false identity/full-firmware/
programming authority flags remain false. It is **not an ECU format or a tuning
admission token**. The encoded archive is capped by the reused exact-reader's
65,536-byte local policy. The module reuses `read_exact_image` for complete stream
reads, rather than implementing another short-read/padding interpretation.
No restoration or raw-image export workflow is implemented.

## 2. Publication sequence

This reference requires POSIX directory/no-follow operations and a cooperative,
caller-owned directory. Unsupported platforms/filesystems have no overwrite/copy
fallback.

1. Validate both captures, construct the bounded immutable archive and check
   explicit cancellation. Invalid input or an invalid basename creates nothing.
2. Open the selected directory using `O_DIRECTORY | O_NOFOLLOW`. Its device/inode
   identity is retained. All child operations are relative to that descriptor.
   Only the final directory component is protected by `O_NOFOLLOW`; this is not
   a global policy prohibiting symlinks in every ancestor path.
3. Create a random pending basename with `O_CREAT | O_EXCL | O_NOFOLLOW`, mode
   `0600`. A pending-name collision never becomes our cleanup responsibility.
4. Accumulate positive short writes; reject zero/invalid progress. Re-read the
   exact archive and compare all bytes, then require successful file `fsync`.
5. Check cancellation before publication. Publish with an exclusive same-directory
   hard link, **never replace or append**. A pre-existing final file or symlink
   remains untouched. Concurrent cooperative publishers have one winner.
6. Reopen the published name without following a symlink, check its device/inode
   against the prepared file, and compare the complete bytes again. This is when
   `content_verified` becomes true for the published name.
7. Remove the owned pending name, then require directory `fsync` before marking
   directory sync confirmed. Close owned descriptors and check cancellation again,
   including cancellation raised during final cleanup.

Keeping the original pending descriptor until completion avoids treating a PID,
filename or byte count alone as inode identity. This is not containment against
an adversary concurrently mutating a same-user directory. The cooperative-directory
assumption remains necessary; no lock, privilege boundary or hostile namespace
race protection is claimed.

## 3. Receipts preserve facts instead of collapsing them into success

The immutable `Publication` receipt separates:

- `published`: true after a completed link call, false before publication or on a
  definite exclusive-name collision, **unknown (`None`) after an ambiguous link
  error**;
- successful published-content comparison, file-sync acknowledgement and
  directory-sync acknowledgement, each separately;
- cancellation, stage/error, pending-name ownership/removal state, cleanup
  errors and descriptors whose close outcome needs attention;
- the opened directory's device/inode identity.

A false sync flag means **not confirmed**, not proof that bytes cannot have
reached storage. A successful `fsync` means the OS acknowledged it; it does not
prove actual power-loss survival on a controller, storage device, network
filesystem or every host filesystem.

| Outcome | Receipt status / retained behavior |
| --- | --- |
| All checks/syncs/cleanup complete | `published_and_directory_synced` |
| Cancellation before link | `cancelled_before_publication`; no final name created by this call |
| Cancellation after link, including during closing | `published_cancelled`; finish verification/sync and retain final name |
| Pre-publication failure or final-name collision | `not_published_with_error`; preserve existing destinations |
| Link creates a name then raises an injected error | `publication_outcome_unknown`, not false absence; final name is never automatically removed |
| Known publication followed by verification/sync/cleanup failure | `published_uncertain`; retain final name and incomplete facts |

Pending creation can also be ambiguous: an injected create-then-error retains the
candidate name with `pending_state=creation_unknown`, not fabricated ownership.
No automatic unlink follows that unknown. Removal errors similarly retain
`removal_unknown`, which is not a claim that a name definitely still exists.
Only successful creation establishes owned pending state. Unrelated collided
pending names are never deleted or reported as owned.

After a close error, descriptors are retained in the receipt instead of silently
forgetting them. **Never blindly retry a numeric descriptor after a real close
error**: OS close semantics can be ambiguous and descriptors may be reused. The
fault test explicitly raises *before* real close, so it can safely release that
known-open test descriptor after restoring the real function. No generic cleanup
retry or recovery authority is implied.

## 4. Completed validation

**160 tests pass**, including **21 new local-publication test methods**. They
exercise actual local file operations where stated and inject failures into those
boundaries where actual failure is not induced:

- Deterministic envelope readback; distinct verification/sync facts and unchanged
  false programming/identity authority flags.
- Existing longer destinations, symlink destinations and two concurrent publishers:
  no overwrite, append, trailing-data reuse or losing publisher replacement.
- Short writes, zero progress, write errors and corrupted pending-byte readback.
- File-sync and directory-sync failure, final verification failure and visible
  archives retained as uncertain rather than rolled back.
- All six checkpoints on the normal single-write path: initial cancellation,
  cancellation during writing, before publication, after publication, at final
  completion and after resource closing. Short-write paths check cancellation
  before each additional write as well.
- Owned pending unlink failure before/after publication, close failure with late
  cancellation, foreign pending collision and ambiguous pending creation.
- Link mutation followed by an injected error, demonstrating why returned errors
  cannot automatically be treated as proof of unchanged state.
- Invalid capture/name/probe and missing or symlinked final directory components.
- Receipt success requires all completion facts; an exception in the cancellation
  probe after publication preserves an uncertain receipt instead of losing facts.
  The cancellation flag records observed cancellation, not proof of its absence
  when the probe fails.

The tests do **not** interrupt real power, crash the kernel, reproduce vendor
behavior, exercise an ECU or prove recovery after host/storage failure. No
raw owner image is used by these publication tests. Failed cleanup remains an
explicit incomplete outcome; a retry protocol is not implemented.

All ten existing saved evidence checks still match. Python compilation, local
report links and whitespace checks pass. The known dnfile warning remains visible
in the full suite. There is no new generated archive checked into the repository.

## 5. Gap disposition

Resolved in this isolated reference: validated snapshot-to-archive handoff,
exclusive non-overwriting names, complete-byte verification, short-write handling,
separate sync acknowledgement, late cancellation and ambiguous completion /
cleanup accounting. This addresses the local semantics absent from the earlier
reference; it is not a patch for vendor minute-resolution name collisions or
stale-object publication.

Still unresolved: actual power-loss durability/recovery, hostile namespace
mutation, a recovery/retry workflow, Windows/other-filesystem conformance,
independent physical capture identity, firmware completeness, exact-version tuning
applicability and controller calibration integrity. Before integration, a maintainer
scope/authority decision and an explicit product lifecycle contract are still
required. This experiment changes no CLI/MCP registration or capability gate.

## Reproduce and cost

```sh
.venv/tuning-installers/bin/python -m unittest discover \
  -s experiments/tuning-installers -p test_buell_archive.py -v
.venv/tuning-installers/bin/python -m unittest discover \
  -s experiments/tuning-installers -q
```

Fresh-wrapper synthetic validation + local publication + temporary-directory
cleanup, using the saved layout inventory on warm inputs: wall **0.159 s**, CPU
**0.157 s**, peak child RSS **42,104 KiB** (`wait4`). This includes imports and
synthetic fixture construction, not a fresh installer audit. No equivalent-work
baseline, cold run or agent token measurement; memory beyond the non-spawning
child is unmeasured. No performance improvement is claimed.
