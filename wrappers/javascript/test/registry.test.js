"use strict";

const test = require("node:test");
const fs = require("node:fs");
const assert = require("node:assert/strict");
const path = require("node:path");

const { MICRegistry } = require("../src");
const { CASES } = require("./fixture");

// --- Sanity assertions on the bundled snapshot ---

const VERSION = fs.readFileSync(
  path.resolve(__dirname, "..", "..", "..", "VERSION"),
  "utf8"
).trim();

const REG = new MICRegistry();
assert.ok(REG.size > 0, "bundled registry is empty");
assert.equal(REG.version, VERSION,
  `version ${REG.version} != VERSION ${VERSION}`);
assert.deepEqual(REG.brokenChains, [], "bundled snapshot has broken chains");

// --- Shape of the bundled snapshot ---

test("loads bundled snapshot", () => {
  const r = new MICRegistry();
  assert.ok(r.size > 0);
  assert.equal(r.version, REG.version);
  assert.equal(r.sourceSnapshot, REG.sourceSnapshot);
  assert.ok(r.sourceHash.startsWith("sha256:"));
});

test("loads from explicit path", () => {
  const p = path.resolve(__dirname, "..", "..", "..", "iso10383.json");
  const r = new MICRegistry(p);
  assert.equal(r.size, REG.size);
});

test("rejects invalid source", () => {
  assert.throws(() => new MICRegistry(42), TypeError);
});

test("counts add up", () => {
  const c = REG.counts;
  assert.equal(c.operating + c.segment, c.total);
  assert.equal(c.active + c.updated + c.expired, c.total);
});

// --- Contract fixture cases ---

test("contract: lookup XNYS", () => {
  const c = CASES.lookup_xnys;
  const m = REG.byMic(c.args[0]);
  assert.ok(m);
  for (const [k, v] of Object.entries(c.expect)) {
    assert.equal(m[k], v, `${k}: ${m[k]} != ${v}`);
  }
});

test("contract: lookup XTKS", () => {
  const c = CASES.lookup_xtks;
  const m = REG.byMic(c.args[0]);
  assert.ok(m);
  for (const [k, v] of Object.entries(c.expect)) {
    assert.equal(m[k], v, `${k}: ${m[k]} != ${v}`);
  }
});

test("contract: lookup missing returns null", () => {
  const c = CASES.lookup_missing;
  assert.equal(REG.byMic(c.args[0]), null);
});

test("contract: segments XJPX contains XTKS", () => {
  const c = CASES.segments_xjpx_contains_xtks;
  const segs = REG.segments(c.args[0]);
  const want = c.expect_contains;
  assert.ok(segs.some(s => Object.entries(want).every(([k, v]) => s[k] === v)));
});

test("contract: segments XJPX not empty", () => {
  assert.ok(REG.segments("XJPX").length > 0);
});

test("contract: parent XTKS is XJPX", () => {
  const c = CASES.parent_xtks;
  assert.equal(REG.operatingMic(c.args[0]), c.expect);
});

test("contract: parent of operating is self", () => {
  const c = CASES.parent_of_operating_is_self;
  assert.equal(REG.operatingMic(c.args[0]), c.expect);
});

test("contract: expired since 2024", () => {
  const c = CASES.expired_since_2024;
  const rows = REG.expired(c.args[0]);
  assert.ok(rows.length >= c.expect_count_min);
  for (const r of rows) {
    assert.equal(r.status, c.expect_all_status);
    assert.ok((r.expiration_date || "") >= c.expect_all_expiration_ge);
  }
});

test("contract: search nasdaq count", () => {
  const c = CASES.search_nasdaq_count;
  assert.ok(REG.search(c.args[0]).length >= c.expect_count_min);
});

test("contract: by country US", () => {
  const c = CASES.list_by_country_us;
  const rows = REG.byCountry(c.args[0]);
  assert.ok(rows.length >= c.expect_count_min);
  for (const r of rows) {
    for (const [k, v] of Object.entries(c.expect_all_field)) {
      assert.equal(r[k], v);
    }
  }
});

test("contract: by status ACTIVE", () => {
  const c = CASES.list_by_status_active;
  const rows = REG.byStatus(c.args[0]);
  assert.ok(rows.length >= c.expect_count_min);
  for (const r of rows) {
    for (const [k, v] of Object.entries(c.expect_all_field)) {
      assert.equal(r[k], v);
    }
  }
});

test("contract: by mic_type SEGMENT", () => {
  const c = CASES.list_by_mic_type_segment;
  const rows = REG.byMicType(c.args[0]);
  assert.ok(rows.length >= c.expect_count_min);
  for (const r of rows) {
    for (const [k, v] of Object.entries(c.expect_all_field)) {
      assert.equal(r[k], v);
    }
  }
});

test("contract: expired tie order is stable", () => {
  const c = CASES.expired_tie_order_stable;
  const fields = c.expect_order_by;
  const key = m => fields.map(f => m[f] || "");
  const before = (ka, kb) => {
    for (let j = 0; j < ka.length; j++) {
      if (ka[j] !== kb[j]) return ka[j] < kb[j];
    }
    return false;
  };
  const rows = REG.expired(c.args[0]);
  for (let i = 1; i < rows.length; i++) {
    assert.ok(
      before(key(rows[i - 1]), key(rows[i])),
      `${rows[i - 1].mic} must precede ${rows[i].mic}`,
    );
  }
});

test("contract: expired ties break by mic", () => {
  const c = CASES.expired_tie_break_mic_synthetic;
  const rows = new MICRegistry(c.registry).expired(c.args[0]);
  assert.deepEqual(rows.map(m => m.mic), c.expect_mic_order);
});

test("contract: lookup lowercase", () => {
  const c = CASES.lookup_lowercase;
  const m = REG.byMic(c.args[0]);
  assert.ok(m);
  for (const [k, v] of Object.entries(c.expect)) {
    assert.equal(m[k], v, `${k}: ${m[k]} != ${v}`);
  }
});

test("contract: segments lowercase", () => {
  const c = CASES.segments_lowercase;
  const segs = REG.segments(c.args[0]);
  const want = c.expect_contains;
  assert.ok(segs.some(s => Object.entries(want).every(([k, v]) => s[k] === v)));
});

test("contract: by status lowercase", () => {
  const c = CASES.by_status_lowercase;
  const rows = REG.byStatus(c.args[0]);
  assert.ok(rows.length >= c.expect_count_min);
  for (const r of rows) {
    for (const [k, v] of Object.entries(c.expect_all_field)) {
      assert.equal(r[k], v);
    }
  }
});

test("contract: by category RMKT", () => {
  const c = CASES.by_category_rmkt;
  const rows = REG.byCategory(c.args[0]);
  assert.ok(rows.length >= c.expect_count_min);
  for (const r of rows) {
    for (const [k, v] of Object.entries(c.expect_all_field)) {
      assert.equal(r[k], v);
    }
  }
});

test("contract: by category lowercase", () => {
  const c = CASES.by_category_lowercase;
  const rows = REG.byCategory(c.args[0]);
  assert.ok(rows.length >= c.expect_count_min);
  for (const r of rows) {
    for (const [k, v] of Object.entries(c.expect_all_field)) {
      assert.equal(r[k], v);
    }
  }
});

test("contract: validate lowercase input", () => {
  const c = CASES.validate_lowercase_input;
  const { ok, missing } = REG.validate(c.args[0]);
  assert.equal(ok, c.expect_ok);
  assert.deepEqual(missing, []);
});

test("contract: validate all present", () => {
  const c = CASES.validate_all_present;
  const { ok, missing } = REG.validate(c.args[0]);
  assert.equal(ok, c.expect_ok);
  assert.deepEqual(missing, []);
});

test("contract: validate missing", () => {
  const c = CASES.validate_missing_returns_false;
  const { ok, missing } = REG.validate(c.args[0]);
  assert.equal(ok, c.expect_ok);
  assert.deepEqual(missing.sort(), c.expect_missing.slice().sort());
});

// --- Copy semantics ---

test("lookup returns a fresh object", () => {
  const a = REG.byMic("XNYS");
  const b = REG.byMic("XNYS");
  assert.ok(a && b);
  assert.notStrictEqual(a, b);
  assert.deepEqual(a, b);
});

test("all() is a defensive copy", () => {
  const rows = REG.all();
  const n = rows.length;
  rows.push(rows[0]);
  assert.equal(REG.all().length, n);
});

// --- Succession (ADR 0018): every "successors" / "predecessors" case ---

const { contract } = require("./fixture");
const EDGE_FIELDS = ["old", "new", "kind", "stated_by"];

for (const c of contract.cases.filter(c => c.op === "successors" || c.op === "predecessors")) {
  test(`contract: ${c.id}`, () => {
    const got = REG[c.op](c.args[0]).map(e => Object.fromEntries(EDGE_FIELDS.map(f => [f, e[f]])));
    assert.deepEqual(got, c.expect_edges);
  });
}

test("succession records carry the note and the snapshot", () => {
  const [e] = REG.successors(CASES.successors_xwce.args[0]);
  assert.equal(e.note, REG.byMic(e.stated_by).note);
  assert.equal(e.source_snapshot, REG.sourceSnapshot);
  e.new = "ZZZZ";
  assert.notEqual(REG.successors(CASES.successors_xwce.args[0])[0].new, "ZZZZ");
});

test("succession source is read lazily and can be given", () => {
  const doc = { meta: {}, edges: [{ old: "AAAA", new: "BBBB", kind: "replaced_by", stated_by: "AAAA",
                                    note: "REPLACED BY BBBB.", source_snapshot: "2026-12-15" }] };
  const r = new MICRegistry(undefined, doc);
  assert.equal(r._edges, null);
  assert.deepEqual(r.successors("aaaa").map(e => e.new), ["BBBB"]);
  assert.deepEqual(r.predecessors("BBBB").map(e => e.old), ["AAAA"]);
  assert.deepEqual(r.successors("BBBB"), []);
});

// --- validOn (ADR 0017): every "valid_on" case ---

// The fixture's op is "valid_on"; the JavaScript method is validOn.
for (const c of contract.cases.filter(c => c.op === "valid_on")) {
  test(`contract: ${c.id}`, () => {
    assert.equal(REG.validOn(c.args[0], c.args[1]), c.expect);
  });
}

test("validOn accepts a Date, read as its UTC day", () => {
  const [mic, day] = CASES.valid_on_creation_day.args;
  assert.equal(REG.validOn(mic, new Date(`${day}T23:59:00Z`)), true);
});

test("validOn throws on a malformed date", () => {
  const mic = CASES.valid_on_creation_day.args[0];
  for (const bad of ["2026-02-30", "2026-1-01", "20260101", "", "2026-01-01T00:00", 20260101, null, new Date("x")]) {
    assert.throws(() => REG.validOn(mic, bad), RangeError, String(bad));
  }
});

test("validOn: creation equal to expiration is never valid", () => {
  const r = new MICRegistry({ meta: { version: "0.0.0" }, mics: [
    { mic: "AAAA", mic_type: "OPERATING", status: "EXPIRED", operating_mic: "AAAA",
      creation_date: "2026-11-09", expiration_date: "2026-11-09" }] });
  assert.deepEqual(["2026-11-08", "2026-11-09", "2026-11-10"].map(d => r.validOn("AAAA", d)), [false, false, false]);
});

// --- byAcronym: every "by_acronym" case (the JavaScript method is byAcronym) ---

for (const c of contract.cases.filter(c => c.op === "by_acronym")) {
  test(`contract: ${c.id}`, () => {
    const mics = REG.byAcronym(c.args[0]).map(m => m.mic);
    assert.deepEqual(mics, [...mics].sort());
    assert.deepEqual([mics.length, mics[0] ?? null, mics[mics.length - 1] ?? null],
                     [c.expect_count, c.expect_first_mic, c.expect_last_mic]);
  });
}

test("byAcronym matches a value with surrounding spaces, never an empty key", () => {
  const r = new MICRegistry({ meta: { version: "0.0.0" }, mics: [
    { mic: "BBBB", mic_type: "OPERATING", status: "ACTIVE", operating_mic: "BBBB", acronym: " ABC\t" },
    { mic: "AAAA", mic_type: "OPERATING", status: "ACTIVE", operating_mic: "AAAA", acronym: "abc" },
    { mic: "CCCC", mic_type: "OPERATING", status: "ACTIVE", operating_mic: "CCCC", acronym: null }] });
  assert.deepEqual(r.byAcronym("ABC").map(m => m.mic), ["AAAA", "BBBB"]);
  assert.deepEqual(r.byAcronym("AB"), []);
  assert.deepEqual(r.byAcronym("  "), []);
});

// --- sourceGenerated (schema 1.1.0): every "source_generated" case ---

for (const c of contract.cases.filter(c => c.op === "source_generated")) {
  test(`contract: ${c.id}`, () => {
    const r = c.registry ? new MICRegistry(c.registry) : REG;
    assert.equal(r.sourceGenerated, c.expect);
  });
}
