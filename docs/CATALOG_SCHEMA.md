# Catalog schema

The catalog is what turns a motorcycle into a diagnostic session: which ECU is
fitted, which transport reaches it, which parameters answer, and how much of
that is actually evidenced. It is plain JSON on disk, loaded by
`guzzionboard/catalog/__init__.py`, and it is the file a contributor edits to
add a motorcycle.

```
guzzionboard/catalog/
├── ecus/<id>.json        one file per ECU family (60 today)
├── vehicles.json         make/model/year -> ECU mappings (schema_version 2)
├── protocol_keys.json    shared identifier tables
├── dtc_sae.json          the SAE J2012 dictionary
└── dtc_manufacturer.json manufacturer-specific codes, keyed MAKE:code
```

`load_catalog()` caches the parsed result; `Workstation.reload_catalog()`
re-reads it so an applied protocol-update overlay takes effect without a
restart.

## `ecus/<id>.json`

| Field | Meaning |
| --- | --- |
| `id` | The file stem, and the identifier used everywhere else (`"5am"`) |
| `family`, `display_name` | What the UI shows |
| `transport` | `kline` or `can` (or another string the transport factory knows) |
| `confidence` | One of the levels below; gates what the app will offer |
| `years` | Human-readable coverage string, e.g. `"2005-2016"` |
| `kline` / `can` | Bus settings: baud, init (`fast`/`slow`), addresses, timing |
| `session` | Diagnostic session: which one, tester-present interval, whether physical access is supported **and the note that says why** |
| `identification` | Identify request/response layout |
| `parameters` | The live-data table (see below) |
| `actuators`, `routines` | Control operations, each gated by capability + confidence |
| `memory` | Read/write regions and their sizes |
| `capabilities` | What this family can do at all: `identify`, `live`, `dtc_read`, `dtc_clear`, `memory_read`, `actuators`, … |
| `sources` | Where each claim came from |

A capability listed without a matching confidenced `parameters`/`memory` entry
does not make an operation available: the catalog describes what is *possible*,
`safety.py` decides what runs.

### Parameters

```json
{"key": "rpm", "name": "Engine speed", "local_id": 48, "unit": "rpm",
 "digits": 0, "default": true, "group": "engine",
 "min": 0, "max": 9000, "confidence": "verified-capture"}
```

`local_id` is the identifier on the wire, not an index. Two parameters may share
one (a selector byte picks which answer arrives); the decoder handles that.
`min`/`max` bound the display and are used by the plausibility analysis — they
are not a safety limit.

## `vehicles.json`

One entry per make/model/year/ECU mapping:

```json
{"make": "Moto Guzzi", "model": "Griso 1200 8V",
 "year_from": 2012, "year_to": 2016, "ecu": "5am",
 "displacement": "1151", "tps": "PF1C", "confidence": "inferred",
 "notes": "…"}
```

Rules that matter:

* `year_to: null` means **open-ended** ("from `year_from` onward"). The garage
  year list and `summary()["year_range"]` both enumerate open-ended entries up
  to the current calendar year, so nothing goes stale in January. Do not write a
  literal year for a model that is still on sale.
* Fitment may overlap within a model year. `find()` returns every match and the
  API reports `ambiguous` rather than picking one; `select()` refuses to guess
  when a model-year exists under more than one make.
* `confidence` is per mapping, independently of the ECU's own confidence. A
  verified ECU on an inferred fitment is still an inferred fitment - and a
  documented fitment on an inferred family keeps its own level rather than
  being capped by it.
* **The make is not a confidence level.** Rows are graded on the evidence for
  *that mapping*: a calibration named by part number in a bundled definition or
  a service source is `documented` whoever builds the bike, and a fitment taken
  from a compatibility table is `inferred` even on a Moto Guzzi. A row on a
  family shared with another make still has to say how far its own evidence
  goes, because that is where a Guzzi-derived reading could be mistaken for a
  Ducati one.

## Confidence levels

Ordered, most to least trustworthy (`CONFIDENCE_LEVELS`):

| Level | Means |
| --- | --- |
| `verified-bench` | Exercised against this ECU on a bench or a bike |
| `verified-capture` | Decoded from a real capture |
| `documented` | Service manual or mature open-source tool |
| `inferred` | Pattern-matched from a sibling family, unproven |
| `unknown` | Placeholder: no operation unless separately evidenced |

`MIN_CONFIDENCE_FOR_CONTROL` is `documented`; below that, reading may be offered
and control is not.

## Validation

There is no separate schema file for the catalog: the loader validates on read
(required fields, capability names, duplicate ids, parameter shape) and raises
`CatalogError` with the offending path. The tests that keep it honest are
`tests/test_catalog.py` (structure and coverage), `tests/test_api_reference.py`
(the routes generated from it) and `tests/test_end_to_end.py` (a real session
against a simulator built from it).

Before committing a catalog change:

```sh
pytest -q tests/test_catalog.py tests/test_end_to_end.py
python -c "from guzzionboard.catalog import load_catalog; print(load_catalog().summary()['ecu_count'])"
python3 scripts/build_demo_data.py --check     # the hosted demo mirrors the catalog
```

## Field updates

A signed protocol-update pack can promote a mapping (see
[Protocol updates](PROTOCOL_UPDATES.md)). Applied changes appear in
`summary()["protocol_updates"]` and in `Catalog.field_updates`; a stock install
reports `{"applied": false}` and never pretends otherwise.

## Related

* [Architecture](ARCHITECTURE.md) — where the catalog sits.
* [Protocol notes](PROTOCOL_NOTES.md) — the wire behaviour each field describes.
* [XDF library](XDF_LIBRARY.md) — the calibration side of the same motorcycles.
