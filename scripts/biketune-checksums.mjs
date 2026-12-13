#!/usr/bin/env node
/**
 * Checksum primitives for the motorcycle diagnostic protocols described in
 * docs/audits/2026-12-12-biketune-app-analysis.md §8.8.
 *
 * Standalone by design: no imports, no build step, so it can be run against an
 * adapter log or a replay tool without dragging in the repository runtime.
 *
 *   node scripts/biketune-checksums.mjs --selftest
 *   node scripts/biketune-checksums.mjs --k-line 81 12 f1 81 05
 *   node scripts/biketune-checksums.mjs --ds2 12 04 00
 *
 * The algorithms are the published standards; the vectors are examples printed
 * in public documentation of BMW's DS2 and ISO 9141/14230 framing. This tool
 * computes checksums. It does not implement Biketune, and knowing a checksum
 * byte does not make a protected BMW unit accept a coding write.
 */

const args = process.argv.slice(2);

/** Sum of the bytes modulo 256, as defined by ISO 9141-2 / ISO 14230-2 §4.3. */
export const kLineChecksum = (bytes) =>
  bytes.reduce((sum, byte) => (sum + byte) & 0xff, 0);

/** XOR of the bytes, as used by BMW DS2 frames. */
export const ds2Checksum = (bytes) =>
  bytes.reduce((xor, byte) => xor ^ byte, 0);

/**
 * Compare a 7-Zip archive's declared end against the bytes that are present.
 * The start header stores the next-header offset and size as little-endian
 * UInt64 values at offsets 12 and 20. The absolute end is 32 + offset + size.
 * Return null for a non-7z, short, or unrepresentably large header rather than
 * making a truncation claim from malformed input.
 */
export const sevenZipTruncation = (buffer) => {
  const signature = [0x37, 0x7a, 0xbc, 0xaf, 0x27, 0x1c];
  if (!Buffer.isBuffer(buffer) || buffer.length < 32) return null;
  if (signature.some((byte, index) => buffer[index] !== byte)) return null;

  const declaredEnd =
    buffer.readBigUInt64LE(12) + 32n + buffer.readBigUInt64LE(20);
  if (declaredEnd > BigInt(Number.MAX_SAFE_INTEGER)) return null;

  const declaredEndBytes = Number(declaredEnd);
  return {
    present: buffer.length,
    declaredEnd: declaredEndBytes,
    missing: Math.max(0, declaredEndBytes - buffer.length),
    truncated: declaredEndBytes > buffer.length,
  };
};

const parse = (values) =>
  values.map((value) => {
    const byte = Number.parseInt(value, 16);
    if (!/^[0-9a-f]{1,2}$/iu.test(value))
      throw new Error(`Not a hex byte: ${value}`);
    return byte;
  });

const hex = (byte) => byte.toString(16).padStart(2, "0");

/**
 * Test vectors transcribed from public protocol documentation. Each one is an
 * independent published example, so a failure here means the primitive is wrong,
 * not that the fixture drifted.
 */
const VECTORS = [
  // ISO 9141-2: header bytes 66/68 + cmdlen, destination, source, data, CS.
  // arashn/obdii-reader wiki: service 1, PID 0 request is 68 6A F1 01 00.
  {
    name: "ISO 9141-2 request header+data",
    kind: "k-line",
    bytes: [0x68, 0x6a, 0xf1, 0x01, 0x00],
    expected: 0xc4,
  },
  // ISO 14230-2 §4.3: CS is the 8-bit sum series of all preceding bytes.
  {
    name: "ISO 14230 sum wraps modulo 256",
    kind: "k-line",
    bytes: [0x81, 0x12, 0xf1, 0x81, 0x05],
    expected: 0x0a,
  },
  // BMW DS2: [12][05][04][01][CS] where CS is the XOR of the preceding bytes.
  {
    name: "DS2 read-fault-codes frame",
    kind: "ds2",
    bytes: [0x12, 0x05, 0x04, 0x01],
    expected: 0x12,
  },
  // BMW DS2: [12][04][00][CS] addresses Motronic 0x12 with command 0x00.
  {
    name: "DS2 short command frame",
    kind: "ds2",
    bytes: [0x12, 0x04, 0x00],
    expected: 0x16,
  },
  // BMW DS2 ECU reply: [12][06][A0][00][00][CS].
  {
    name: "DS2 reply frame",
    kind: "ds2",
    bytes: [0x12, 0x06, 0xa0, 0x00, 0x00],
    expected: 0xb4,
  },
];

const runSelfTest = () => {
  const failures = [];
  for (const vector of VECTORS) {
    const actual =
      vector.kind === "ds2"
        ? ds2Checksum(vector.bytes)
        : kLineChecksum(vector.bytes);
    const ok = actual === vector.expected;
    if (!ok) failures.push({ ...vector, actual });
    const frame = [...vector.bytes, actual].map(hex).join(" ");
    console.log(
      `${ok ? "ok  " : "FAIL"} ${vector.name.padEnd(34)} ${frame}` +
        (ok ? "" : `  (expected ${hex(vector.expected)})`),
    );
  }
  if (failures.length > 0) {
    console.error(`\n${failures.length} of ${VECTORS.length} vectors failed`);
    return 1;
  }
  console.log(`\n${VECTORS.length} vectors passed`);
  return 0;
};

const main = () => {
  if (args.length === 0 || args.includes("--help")) {
    console.log(
      "usage: biketune-checksums.mjs --selftest | --k-line <hex…> | --ds2 <hex…>",
    );
    return args.length === 0 ? 1 : 0;
  }
  if (args[0] === "--selftest") return runSelfTest();

  const flag = args[0];
  const compute =
    flag === "--k-line" ? kLineChecksum : flag === "--ds2" ? ds2Checksum : null;
  if (!compute) {
    console.error(`Unknown option: ${flag}`);
    return 1;
  }
  try {
    if (args.length < 2) throw new Error("Provide at least one hex byte");
    const bytes = parse(args.slice(1));
    const checksum = compute(bytes);
    console.log(
      `${[...bytes, checksum].map(hex).join(" ")}   (checksum ${hex(checksum)})`,
    );
    return 0;
  } catch (error) {
    console.error(error.message);
    return 1;
  }
};

if (import.meta.url === `file://${process.argv[1]}`) process.exitCode = main();
