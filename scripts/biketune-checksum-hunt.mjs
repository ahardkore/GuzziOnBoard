#!/usr/bin/env node
/**
 * Locate checksum code in a Biketune app package.
 *
 * This is a static, read-only search. It answers "where in this package would a
 * checksum live?" and prints path:line context for each hit. It does not run
 * the app, does not modify the package, and does not establish that any hit is
 * the gateway for a specific bike.
 *
 *   node scripts/biketune-checksum-hunt.mjs /abs/path/to/app.xapk
 *   node scripts/biketune-checksum-hunt.mjs /abs/path/to/app.apk --json
 *   node scripts/biketune-checksum-hunt.mjs /abs/path/to/extracted/app
 *
 * An XAPK (APKPure/APKMirror bundle) is an outer zip whose members are APKs.
 * The search reaches those APKs and their jar/dex members without extracting to
 * disk, and reports package identity, native ABIs and the asset inventory. A
 * plain .apk, .ipa or directory is scanned directly. Encrypted library assets
 * will not match plain text by design; see §11 of the Biketune analysis.
 */

import { readFile, readdir, stat } from "node:fs/promises";
import { basename, extname, join, relative } from "node:path";
import { inflateRawSync } from "node:zlib";

const TEXT_EXTENSIONS = new Set([
  ".js",
  ".mjs",
  ".bundle",
  ".cjs",
  ".ts",
  ".json",
  ".plist",
  ".strings",
  ".txt",
  ".xml",
  ".kt",
  ".java",
  ".swift",
  ".m",
  ".mm",
  ".h",
]);

/** Exact-extracted binary members worth turning into strings. */
const STRING_MEMBER = /\.(dex|so|arsc)$/u;
const STRING_MEMBER_NAME = /(^|\/)(AndroidManifest\.xml)$/u;

/** Signals worth ranking, in rough order of how directly they answer the question. */
const SIGNALS = [
  {
    id: "secure-coding",
    weight: 6,
    pattern:
      /(secure[-_ ]?coding\s*2|signature[-_ ]?required|authenticat(?:e|ion)[-_ ]?coding|protected[-_ ]?coding)/iu,
    note: "BMW Secure Coding path: the check that refuses writes (gate C)",
  },
  {
    id: "coding-checksum",
    weight: 5,
    pattern: /(checksum|check_sum|chkSum|crc16|crc32|crc8|adler32)/iu,
    note: "checksum/CRC math, likely the coding or frame integrity layer",
  },
  {
    id: "coding-block",
    weight: 4,
    pattern:
      /(coding|secu(?:re)?coding|co(?=di)(?:dier|ding)|SG_CODIEREN|CAFD|NCD|CODIERDATEN)/iu,
    note: "coding pipeline or BMW coding-data terminology",
  },
  {
    id: "ds2-xor",
    weight: 4,
    pattern: /(\bds2\b|\bxor\b|xorChecksum|xor_checksum)/iu,
    note: "DS2-era K-line framing (XOR over the frame)",
  },
  {
    id: "k-line",
    weight: 3,
    pattern: /(k[-_ ]?line|kwp|iso[-_ ]?14230|iso[-_ ]?9141|bmw[-_ ]?fast)/iu,
    note: "K-line / KWP / legacy protocol profile",
  },
  {
    id: "adapter-framing",
    weight: 2,
    pattern:
      /(elm327|\bat\s?(sp|cea|cfc|fcs|sh)|extended[-_ ]?address|isotp|iso[-_ ]?15765)/iu,
    note: "adapter command and framing layer",
  },
];

const MAX_MEMBER_BYTES = 256 * 1024 * 1024;
const MAX_NESTING = 4;

const u16 = (buffer, offset) => buffer.readUInt16LE(offset);
const u32 = (buffer, offset) => buffer.readUInt32LE(offset);

/** Minimal central-directory reader: enough for APK/XAPK inspection, no deps. */
const readZipEntries = (buffer) => {
  let endOfCentralDirectory = -1;
  for (let offset = buffer.length - 22; offset >= 0; offset -= 1) {
    if (u32(buffer, offset) === 0x06054b50) {
      endOfCentralDirectory = offset;
      break;
    }
    if (buffer.length - offset > 65_557) break;
  }
  if (endOfCentralDirectory === -1) throw new Error("not a zip archive");
  const count = u16(buffer, endOfCentralDirectory + 10);
  let cursor = u32(buffer, endOfCentralDirectory + 16);
  const entries = [];
  for (let index = 0; index < count; index += 1) {
    if (cursor + 46 > buffer.length) break;
    if (u32(buffer, cursor) !== 0x02014b50) break;
    const method = u16(buffer, cursor + 10);
    const compressedSize = u32(buffer, cursor + 20);
    const uncompressedSize = u32(buffer, cursor + 24);
    const nameLength = u16(buffer, cursor + 28);
    const extraLength = u16(buffer, cursor + 30);
    const commentLength = u16(buffer, cursor + 32);
    const localOffset = u32(buffer, cursor + 42);
    entries.push({
      name: buffer.toString("utf8", cursor + 46, cursor + 46 + nameLength),
      method,
      compressedSize,
      uncompressedSize,
      localOffset,
    });
    cursor += 46 + nameLength + extraLength + commentLength;
  }
  return entries;
};

const readZipMember = (buffer, entry) => {
  if (entry.compressedSize > MAX_MEMBER_BYTES || entry.uncompressedSize > MAX_MEMBER_BYTES) return null;
  if (entry.localOffset + 30 > buffer.length || u32(buffer, entry.localOffset) !== 0x04034b50) return null;
  const nameLength = u16(buffer, entry.localOffset + 26);
  const extraLength = u16(buffer, entry.localOffset + 28);
  const start = entry.localOffset + 30 + nameLength + extraLength;
  // The slice length is the stored byte count: equal to uncompressedSize for
  // "stored" entries and to compressedSize for deflated ones.
  const storedSize =
    entry.method === 0 ? entry.uncompressedSize : entry.compressedSize;
  if (start + storedSize > buffer.length) return null;
  const raw = buffer.subarray(start, start + storedSize);
  try {
    if (entry.method === 0) return raw;
    if (entry.method === 8) {
      const result = inflateRawSync(raw, { maxOutputLength: MAX_MEMBER_BYTES });
      return result.length === entry.uncompressedSize ? result : null;
    }
  } catch {
    return null;
  }
  return null;
};

/**
 * Printable-ASCII string runs. Written as a scan rather than a regex so the
 * source contains no literal control characters (an escaped range inside a
 * regex literal is easy to write as real control bytes by accident).
 */
const ASCII_MIN = 0x20;
const ASCII_MAX = 0x7e;
const MIN_RUN = 6;

const printableRuns = (text) => {
  const runs = [];
  let current = "";
  for (const character of text) {
    const code = character.codePointAt(0);
    if (code >= ASCII_MIN && code <= ASCII_MAX) {
      current += character;
      continue;
    }
    if (current.length >= MIN_RUN) runs.push(current);
    current = "";
  }
  if (current.length >= MIN_RUN) runs.push(current);
  return runs;
};

/** Pull printable runs out of a binary member (dex, .so, arsc, AXML pool). */
const extractStrings = (buffer) => printableRuns(buffer.toString("utf8"));

/** Tokenize text that already looks printable (plain-text manifest, XML). */
const extractManifestStrings = (text) =>
  Array.isArray(text) ? text : printableRuns(text);

const isStringMember = (name) =>
  STRING_MEMBER.test(name) || STRING_MEMBER_NAME.test(name);

const isTextMember = (name) =>
  TEXT_EXTENSIONS.has(extname(name).toLowerCase()) ||
  /(^|\/)(AndroidManifest\.xml|resources\.arsc)$/u.test(name);

/**
 * Report package identity without a full AXML parser: the string pool carries
 * the package name and the declared permissions.
 */
const describePackage = (files) => {
  const manifestKey = [...files.keys()].find((key) =>
    key.endsWith("AndroidManifest.xml"),
  );
  const manifest = manifestKey ? files.get(manifestKey) : null;
  if (!manifest) return null;

  // AXML pools hold bare tokens, but hand-written or partially decoded
  // manifests may carry prefixes, so consider every whitespace-delimited token.
  const runs = extractManifestStrings(manifest);
  const tokens = [
    ...new Set(runs.flatMap((run) => run.split(/\s+/u)).filter(Boolean)),
  ];
  return {
    manifest: manifestKey,
    packageName:
      tokens.find(
        (value) =>
          /^[a-z][a-z0-9_]*\.[a-z0-9_.]+$/u.test(value) && !value.includes("/"),
      ) ?? null,
    permissions: tokens
      .filter((value) => /^android\.permission\./u.test(value))
      .slice(0, 40),
  };
};

/** Recursively scan one zip buffer (xapk → apk → jar), collecting text members. */
const scanArchive = (buffer, prefix, archives, files, depth = 0) => {
  let entries;
  try {
    entries = readZipEntries(buffer);
  } catch {
    return;
  }
  const names = entries.map((entry) => entry.name);
  archives.push({
    path: prefix || "(root)",
    members: entries.length,
    apks: names.filter((name) => name.endsWith(".apk")),
    jars: names.filter((name) => name.endsWith(".jar")).length,
    dex: names.filter((name) => name.endsWith(".dex")),
    abis: [...new Set(names.filter((name) => name.startsWith("lib/")))].slice(
      0,
      24,
    ),
    assets: names.filter((name) => name.startsWith("assets/")).slice(0, 60),
    so: names.filter((name) => name.endsWith(".so")).slice(0, 40),
  });

  for (const entry of entries) {
    if (entry.name.endsWith("/")) continue;
    const label = prefix ? `${prefix}!/${entry.name}` : entry.name;
    const nestedArchive = /\.(apk|jar|zip)$/u.test(entry.name);
    if (nestedArchive && depth < MAX_NESTING) {
      const nested = readZipMember(buffer, entry);
      if (nested) scanArchive(nested, label, archives, files, depth + 1);
      continue;
    }
    const isManifest = entry.name.endsWith("AndroidManifest.xml");
    if (!isTextMember(entry.name) && !isStringMember(entry.name) && !isManifest)
      continue;
    const bytes = readZipMember(buffer, entry);
    if (!bytes) continue;
    // AXML is a binary chunk format that embeds a UTF-8 string pool, so it is
    // tokenized as strings even when a hand-written fixture makes it look like
    // plain text. Plain code/text members are split into lines instead.
    files.set(
      label,
      isManifest || isStringMember(entry.name)
        ? extractStrings(bytes)
        : bytes.toString("utf8").split("\n"),
    );
  }
};

const walk = async (directory, files = []) => {
  for (const entry of await readdir(directory, { withFileTypes: true })) {
    const path = join(directory, entry.name);
    if (entry.isDirectory()) {
      if (entry.name === "node_modules" || entry.name.startsWith(".")) continue;
      await walk(path, files);
    } else files.push(path);
  }
  return files;
};

const scanDirectory = async (root) => {
  const files = new Map();
  for (const path of (await walk(root)).filter((file) =>
    TEXT_EXTENSIONS.has(extname(file).toLowerCase()),
  )) {
    const size = (await stat(path)).size;
    if (size > MAX_MEMBER_BYTES) continue;
    const text = await readFile(path, "utf8").catch(() => null);
    if (text === null) continue;
    files.set(
      relative(root, path),
      path.endsWith("AndroidManifest.xml")
        ? extractManifestStrings(text)
        : text.split("\n"),
    );
  }
  return files;
};

const collectHits = (files) => {
  const hits = [];
  for (const [file, lines] of files) {
    for (const signal of SIGNALS) {
      for (const [index, line] of lines.entries()) {
        const match = signal.pattern.exec(line);
        if (!match) continue;
        const start = Math.max(0, match.index - 80);
        hits.push({
          signal: signal.id,
          weight: signal.weight,
          note: signal.note,
          file,
          line: index + 1,
          excerpt: line.slice(start, start + 200).trim(),
        });
      }
    }
  }
  return hits.sort(
    (a, b) =>
      b.weight - a.weight || a.file.localeCompare(b.file) || a.line - b.line,
  );
};

const REPORT_LIMITATIONS = [
  "Static text search; minified identifiers and bytecode may hide checksum logic.",
  "Encrypted library assets will not match plain text by design.",
  "A hit is a lead, not proof that the code gates a specific bike.",
  "Binary members are scanned as printable strings, not decompiled.",
  "Members over 256 MiB and archives nested more than four levels are skipped; results may be incomplete.",
  "Minified lines yield at most one hit per signal; line numbers may not locate individual occurrences.",
];

const main = async () => {
  const args = process.argv.slice(2);
  const json = args.includes("--json");
  const target = args.find((arg) => !arg.startsWith("--"));
  if (!target) {
    console.error(
      "usage: biketune-checksum-hunt.mjs <app.xapk|app.apk|dir> [--json]",
    );
    return 1;
  }

  const archives = [];
  const files = new Map();
  let mode = "directory";

  const info = await stat(target).catch(() => null);
  if (!info) {
    console.error(`Not found: ${target}`);
    return 1;
  }
  if (info.isDirectory()) {
    for (const [path, lines] of await scanDirectory(target))
      files.set(path, lines);
  } else {
    mode = extname(target).toLowerCase().replace(".", "") || "file";
    scanArchive(await readFile(target), "", archives, files);
    if (files.size === 0) {
      console.error(
        `${target} is not a readable zip package. Expected an .xapk, .apk, .ipa or a directory.`,
      );
      return 1;
    }
  }

  if (args.includes("--debug"))
    console.error(
      `debug: ${files.size} members\n` +
        [...files.keys()]
          .map((key) => `  ${key} (${files.get(key).length} lines)`)
          .join("\n"),
    );
  const pkg = describePackage(files);
  if (args.includes("--debug"))
    console.error(`debug: package = ${JSON.stringify(pkg, null, 2)}`);
  const hits = collectHits(files);
  const payload = {
    target: basename(target),
    mode,
    package: pkg,
    archives,
    files_scanned: files.size,
    hit_count: hits.length,
    by_signal: hits.reduce((totals, hit) => {
      totals[hit.signal] = (totals[hit.signal] ?? 0) + 1;
      return totals;
    }, {}),
    hits,
    limitations: REPORT_LIMITATIONS,
  };

  if (json) {
    console.log(JSON.stringify(payload, null, 2));
    return hits.length === 0 ? 1 : 0;
  }

  console.log(`target: ${payload.target}  (${mode})`);
  if (pkg?.packageName) console.log(`package: ${pkg.packageName}`);
  if (pkg?.permissions?.length)
    console.log(`permissions: ${pkg.permissions.slice(0, 8).join(", ")}`);
  for (const archive of archives) {
    console.log(
      `\n## archive ${archive.path} — ${archive.members} members, ` +
        `${archive.apks.length} apk, ${archive.dex.length} dex, ${archive.jars} jar`,
    );
    if (archive.abis.length) console.log(`   abis: ${archive.abis.join(" ")}`);
    if (archive.so.length)
      console.log(`   .so: ${archive.so.slice(0, 8).join(" ")}`);
    if (archive.assets.length)
      console.log(`   assets: ${archive.assets.slice(0, 10).join(" ")}`);
  }
  console.log(`\nScanned ${files.size} text/string members.`);

  if (hits.length === 0) {
    console.log(
      "No signals found. Try --json, or decompile the dex with jadx.",
    );
    return 1;
  }

  const bySignal = new Map();
  for (const hit of hits) {
    if (!bySignal.has(hit.signal)) bySignal.set(hit.signal, []);
    bySignal.get(hit.signal).push(hit);
  }
  for (const [signal, signalHits] of bySignal) {
    console.log(
      `\n## ${signal} (${signalHits.length}) — ${signalHits[0].note}`,
    );
    for (const hit of signalHits.slice(0, 8))
      console.log(`  ${hit.file}:${hit.line}  ${hit.excerpt}`);
    if (signalHits.length > 8)
      console.log(`  … ${signalHits.length - 8} more (use --json)`);
  }
  console.log(
    "\nNext: open the secure-coding and coding-checksum hits, find the transform that\n" +
      "precedes a write, then read §8.8 of docs/audits/2026-12-12-biketune-app-analysis.md.",
  );
  return 0;
};

main().then((code) => {
  if (code !== undefined) process.exitCode = code;
});
