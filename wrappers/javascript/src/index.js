"use strict";

const fs = require("node:fs");
const path = require("node:path");

const BUNDLED = path.join(__dirname, "data", "iso10383.json");
const BUNDLED_SUCCESSION = path.join(__dirname, "data", "iso10383-succession.json");

const DAY = /^(\d{4})-(\d{2})-(\d{2})$/;

// "YYYY-MM-DD" from a string of that form or a Date (its UTC day);
// RangeError for anything else, including a day that does not exist.
function isoDay(date) {
  if (date instanceof Date) {
    if (Number.isNaN(date.getTime())) throw new RangeError("invalid Date");
    return date.toISOString().slice(0, 10);
  }
  const m = typeof date === "string" ? DAY.exec(date) : null;
  if (m) {
    const d = new Date(Date.UTC(+m[1], +m[2] - 1, +m[3]));
    if (d.getUTCFullYear() === +m[1] && d.getUTCMonth() === +m[2] - 1 && d.getUTCDate() === +m[3]) {
      return date;
    }
  }
  throw new RangeError(`date must be YYYY-MM-DD or a Date, not ${JSON.stringify(date)}`);
}

/**
 * MICRegistry - read-only access to an iso10383 snapshot.
 *
 * Constructed with no argument, loads the bundled snapshot. Passing a
 * path reads that file. Passing an object treats it as a pre-parsed
 * snapshot. The optional second argument does the same for
 * iso10383-succession.json; it is read on the first successors() or
 * predecessors() call, from the bundled copy by default.
 */
class MICRegistry {
  constructor(source, succession) {
    let data;
    if (source === undefined || source === null) {
      data = JSON.parse(fs.readFileSync(BUNDLED, "utf8"));
    } else if (typeof source === "string") {
      data = JSON.parse(fs.readFileSync(source, "utf8"));
    } else if (typeof source === "object") {
      data = source;
    } else {
      throw new TypeError("source must be undefined, a path, or an object");
    }

    if (!data || !data.meta || !Array.isArray(data.mics)) {
      throw new Error("snapshot missing 'meta' or 'mics'");
    }

    this._meta = data.meta;
    this._mics = data.mics;
    this._byMic = new Map();
    for (const m of this._mics) {
      this._byMic.set(m.mic, m);
    }
    this._successionSource = succession;
    this._edges = null;
  }

  // --- metadata ---

  get version()        { return this._meta.version; }
  get updated()        { return this._meta.updated; }
  get sourceSnapshot() { return this._meta.source_snapshot; }
  get sourceHash()     { return this._meta.source_hash; }
  // SWIFT's publication time (the XML's `generated`, as published, no
  // timezone), or null when the snapshot has no meta.source_generated.
  get sourceGenerated() { return this._meta.source_generated ?? null; }
  get counts()         { return { ...this._meta.counts }; }
  get brokenChains()   { return [...(this._meta.broken_chains || [])]; }

  get size()           { return this._mics.length; }

  // --- queries ---

  all() {
    return this._mics.map(m => ({ ...m }));
  }

  byMic(mic) {
    const m = this._byMic.get(String(mic).toUpperCase());
    return m ? { ...m } : null;
  }

  /**
   * Direct children of an operating MIC.
   * A grandchild whose parent is another segment is not listed here.
   * Walk with operatingMic() for multi-level chains.
   */
  segments(mic) {
    const u = String(mic).toUpperCase();
    return this._mics
      .filter(m => m.mic_type === "SEGMENT" && m.operating_mic === u)
      .map(m => ({ ...m }));
  }

  operatingMic(mic) {
    const m = this._byMic.get(String(mic).toUpperCase());
    return m ? m.operating_mic : null;
  }

  expired(since) {
    let rows = this._mics.filter(m => m.status === "EXPIRED");
    if (since) {
      rows = rows.filter(m => (m.expiration_date || "") >= since);
    }
    // Sort by (expiration_date, mic). mic compares by code unit, not
    // locale, so the order matches the other three wrappers.
    rows.sort((a, b) =>
      (a.expiration_date || "").localeCompare(b.expiration_date || "") ||
      (a.mic < b.mic ? -1 : a.mic > b.mic ? 1 : 0));
    return rows.map(m => ({ ...m }));
  }

  byCountry(code) {
    const u = String(code).toUpperCase();
    return this._mics.filter(m => m.country_code === u).map(m => ({ ...m }));
  }

  /**
   * Every MIC whose `acronym` equals `acronym`, sorted by MIC. Exact, not
   * a substring (see search); case-insensitive, with surrounding
   * whitespace ignored on both sides. Several MICs can share an acronym.
   */
  byAcronym(acronym) {
    const key = String(acronym).trim().toUpperCase();
    if (!key) return [];
    return this._mics
      .filter(m => (m.acronym || "").trim().toUpperCase() === key)
      .sort((a, b) => (a.mic < b.mic ? -1 : a.mic > b.mic ? 1 : 0))
      .map(m => ({ ...m }));
  }

  byStatus(status) {
    const u = String(status).toUpperCase();
    return this._mics.filter(m => m.status === u).map(m => ({ ...m }));
  }

  byMicType(micType) {
    const u = String(micType).toUpperCase();
    return this._mics.filter(m => m.mic_type === u).map(m => ({ ...m }));
  }

  byCategory(category) {
    const u = String(category).toUpperCase();
    return this._mics
      .filter(m => m.market_category === u)
      .map(m => ({ ...m }));
  }

  search(query) {
    const q = String(query).toLowerCase();
    return this._mics
      .filter(m =>
        (m.market_name || "").toLowerCase().includes(q) ||
        (m.acronym || "").toLowerCase().includes(q))
      .map(m => ({ ...m }));
  }

  _successionEdges() {
    if (this._edges === null) {
      const src = this._successionSource;
      let doc;
      if (src === undefined || src === null) {
        doc = JSON.parse(fs.readFileSync(BUNDLED_SUCCESSION, "utf8"));
      } else if (typeof src === "string") {
        doc = JSON.parse(fs.readFileSync(src, "utf8"));
      } else {
        doc = src;
      }
      if (!doc || !Array.isArray(doc.edges)) {
        throw new Error("succession file missing 'edges'");
      }
      this._edges = doc.edges;
    }
    return this._edges;
  }

  /**
   * The succession edges whose `old` is this MIC (ADR 0018), in file
   * order, as plain objects { old, new, kind, stated_by, note,
   * source_snapshot }. One step only: XNYF -> ICUS -> IFUS is
   * successors("XNYF") -> ICUS, then successors("ICUS") -> IFUS.
   * Empty for a MIC with no edge, or an unknown one.
   */
  successors(mic) {
    const u = String(mic).toUpperCase();
    return this._successionEdges().filter(e => e.old === u).map(e => ({ ...e }));
  }

  /** The succession edges whose `new` is this MIC, in file order. */
  predecessors(mic) {
    const u = String(mic).toUpperCase();
    return this._successionEdges().filter(e => e.new === u).map(e => ({ ...e }));
  }

  /**
   * Whether the MIC is valid on `date` in the loaded snapshot (ADR 0017):
   * creation_date <= D < expiration_date, half-open; a null
   * expiration_date is open-ended. `date` is "YYYY-MM-DD" or a Date (read
   * as its UTC day). Returns true, false, or null for a MIC not in the
   * registry; throws RangeError for a malformed date. The answer is the
   * snapshot's (sourceSnapshot): a later snapshot can change it.
   */
  validOn(mic, date) {
    const day = isoDay(date);
    const m = this._byMic.get(String(mic).toUpperCase());
    if (!m) return null;
    const end = m.expiration_date;
    return m.creation_date <= day && (end === null || end === undefined || day < end);
  }

  /**
   * Returns { ok: boolean, missing: string[] }.
   * ok is true when every MIC exists.
   */
  validate(mics) {
    const missing = [];
    for (const m of mics) {
      if (!this._byMic.has(String(m).toUpperCase())) {
        missing.push(m);
      }
    }
    return { ok: missing.length === 0, missing };
  }
}

module.exports = { MICRegistry };
