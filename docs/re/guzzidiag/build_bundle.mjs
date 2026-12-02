// Fold per-artifact REA Evidence records into one canonical Evidence bundle.
//
// Each evidence/*.sections.json is a single rea.reverse-engineering
// command-observation record produced by `rea inspect-with-objdump`. REA's own
// importer only accepts a full bundle, so this reproduces the projection in
// src/domain/evidenceBundle.ts createEvidenceBundle(): unique artifact,
// provider and environment manifests plus the sorted record list.
import { readFileSync, writeFileSync, readdirSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const evidenceDir = join(here, "evidence");

// Unicode code point order, not UTF-16 order (src/domain/unicodeCodePointOrder.ts).
const codePoints = (s) => Array.from(s, (c) => c.codePointAt(0));
const compareCodePoints = (a, b) => {
  const left = codePoints(a);
  const right = codePoints(b);
  for (let i = 0; i < Math.min(left.length, right.length); i += 1)
    if (left[i] !== right[i]) return left[i] - right[i];
  return left.length - right.length;
};

const uniqueSorted = (values) => {
  const unique = new Map();
  for (const value of values) unique.set(JSON.stringify(value), value);
  return [...unique.entries()]
    .sort(([a], [b]) => compareCodePoints(a, b))
    .map(([, value]) => value);
};

const records = readdirSync(evidenceDir)
  .filter((f) => f.endsWith(".sections.json"))
  .sort()
  .map((f) => JSON.parse(readFileSync(join(evidenceDir, f), "utf8")))
  .sort((a, b) => compareCodePoints(a.evidence_id, b.evidence_id));

const ids = records.map((r) => r.evidence_id);
if (new Set(ids).size !== ids.length) throw new Error("duplicate evidence ids");

const manifestField = ({ digest, format, architecture }) => ({
  digest,
  format,
  architecture,
});

const bundle = {
  artifacts: uniqueSorted(
    records
      .filter((r) => r.subject !== null)
      .map((r) => manifestField(r.subject)),
  ),
  providers: uniqueSorted(records.map((r) => r.provider)),
  environments: uniqueSorted(
    records.filter((r) => r.environment !== null).map((r) => r.environment),
  ),
  scenarios: records
    .filter((r) => r.authority === "controlled-replay")
    .map((r) => ({
      evidence_id: r.evidence_id,
      operation: r.operation,
      authority: r.authority,
    })),
  captures: records
    .filter((r) => r.predicate_type === "rea.process-capture")
    .map((r) => ({
      evidence_id: r.evidence_id,
      predicate_type: r.predicate_type,
    })),
  unknowns: [],
  records,
};

const out = join(here, "guzzidiag-evidence-bundle.json");
writeFileSync(out, JSON.stringify(bundle, null, 2));
console.log(
  `wrote ${out}: ${records.length} records, ${bundle.artifacts.length} artifacts, ${bundle.providers.length} providers`,
);
