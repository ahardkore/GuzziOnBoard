# MIU candidate: pre-security setup and timing helper contracts

[V] Original-code bounded synthetic execution; not accepted ECU behavior.
Artifact `IAWMIUWriter_V0.01.exe`, SHA256
`c7e37a07bc447b00be993a8471272e6b23bf62b47bd9e7c1be263696bbe4fe36`.
Archive identity and section map: `expanded-provenance.json`. Exact VAs are
preserved in `IAWMIUWriter_V0.01-setup-excerpts.txt`.

## Session gate 405bac..405c34

[V] The caller reaches **404dc5** after the earlier identity/mode decisions
(or directly via **404921**, when helper 402eba returns zero). It calls
**405bac at 404dc9**. A zero helper result branches **404dd0 -> 4050b3**,
skipping reopen, timing and the previously tested security slice.

The helper constructs **10 85 03** at **405bbe..405bca**, calls send helper
**40282c at 405bef**, then unconditionally calls parser **4067b4 at 405c15**
with response buffer **42d8c0**, service **10**, target **f1**, timeout **1000**
(decimal). Send result is not tested. At **405c1c..405c28** only parser result
**exactly 1** sets the initialized local to 1; all other tested values leave
it zero. It returns with **405c34 ret 4**. There is no retry or explicit delay
inside this helper. Parser semantics themselves remain outside this test.

## Reopen and timing order in caller

[V/static] After session helper success: log **404ddc**, Sleep(100) at
**404de6**, handle cleanup **404def**, then reopen **40a75b at 404e23**.
The reopen call receives nine stack arguments; one is immediate **9600 hex**
(**38400 decimal**) at **404e12**. This is an argument observation, not an
independently verified baud configuration: the reopen helper is not emulated
here. A zero reopened handle branches **404e31 -> 4050b3**.

After reopen/UI calls, **404e7e..404e9b** invokes timing helper **403bae** with
five decimal values **30, 2, 10, 20, 0**. Then **404ea0..404ea4** calls security
helper 40340c. **The timing helper return is not tested by this caller.**
These instructions connect the pre-security setup ordering to the prior
orchestration report, but the whole caller is not executed from connection.

## Timing helper 403bae..403c85

[V] Five DWORD input values are masked to low eight bits at
**403bca..403c1c**, producing payload **83 03 1e 02 0a 14 00** for the
observed caller inputs. No extra endian transformation is applied to these
single-byte values. Original send call **403c40** is followed unconditionally
by parser call **403c66** (buffer **42d8c0**, service **83**, target **f1**,
timeout **1000 decimal**). Again only parser result exactly 1 produces helper
result 1 (**403c6d..403c79**), and send result is ignored. Return is
**403c85 ret 18** (six DWORD arguments including handle).

These payload bytes do not establish the units/ECU interpretation of each
parameter, nor any required physical delay. No hardware actions are advised.

## Reproducible synthetic tests and limits

`verify_miu_setup.py /path/to/GuzziOnBoard` executes each original helper to
its actual return, stubbing only runtime prologue **426d90**, send **40282c**
and parser **4067b4**. It checks send arguments, payload, parser arguments,
call ordering, result and exact final stack cleanup. `miu-setup-results.json`
contains **24 cases**:

- 2 send results (0/1) x 4 parser results (-2/0/1/2) for the session helper;
- same eight combinations for timing with caller values;
- same eight for timing values 123/ffffffff/100/abc/180 hex, checking byte
  truncation to 23/ff/00/bc/80.

All 24 show one send and one parser call regardless of stub send result.
These are local helper tests, not serial captures, parser-integration tests,
accepted security/session evidence or a programming sequence confirmation.
The read-only analysis never executes a real send/parser/OS/ECU operation.

Still open: full initial identification and branching, the field conversion
wrappers, original MIU parser integration, accepted firmware applicability,
independent seed/key pairs, physical geometry and a verified transaction.
The direct **404921 -> 404dc5** bypass also means the previous identity guard
must not be presented as a universal path prerequisite.
