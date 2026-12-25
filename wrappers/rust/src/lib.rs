//! iso10383-registry - Rust wrapper for the ISO 10383 MIC registry.
//!
//! Load the bundled snapshot with [`Registry::load`], or read a
//! snapshot from disk with [`Registry::load_from_file`].
//!
//! The registry is read-only and cheap to construct. Lookups return
//! borrowed references, so the snapshot is loaded once and shared.

use serde::Deserialize;
use std::collections::HashMap;
use std::sync::OnceLock;

const BUNDLED: &str = include_str!("../data/iso10383.json");
const BUNDLED_SUCCESSION: &str = include_str!("../data/iso10383-succession.json");

/// One edge of `iso10383-succession.json` (ADR 0018), old -> new.
///
/// `note` is SWIFT's note, verbatim, from the MIC `stated_by`. An edge
/// says SWIFT states that `new` replaced `old`; it does not say `new`
/// is valid on any date.
#[derive(Debug, Clone, Deserialize, PartialEq, Eq)]
pub struct Succession {
    pub old: String,
    pub new: String,
    pub kind: String,
    pub stated_by: String,
    pub note: String,
    pub source_snapshot: String,
}

#[derive(Debug, Deserialize)]
struct SuccessionFile {
    edges: Vec<Succession>,
}

/// A date passed to [`Registry::valid_on`] that is not `YYYY-MM-DD`, or
/// a day that does not exist.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct InvalidDate(pub String);

impl std::fmt::Display for InvalidDate {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(f, "date must be YYYY-MM-DD: {:?}", self.0)
    }
}

impl std::error::Error for InvalidDate {}

fn check_day(s: &str) -> Result<(), InvalidDate> {
    let b = s.as_bytes();
    let digits = |r: std::ops::Range<usize>| b[r].iter().all(u8::is_ascii_digit);
    if b.len() != 10 || b[4] != b'-' || b[7] != b'-' || !digits(0..4) || !digits(5..7) || !digits(8..10) {
        return Err(InvalidDate(s.to_string()));
    }
    let y: u32 = s[0..4].parse().unwrap();
    let m: u32 = s[5..7].parse().unwrap();
    let d: u32 = s[8..10].parse().unwrap();
    let leap = (y % 4 == 0 && y % 100 != 0) || y % 400 == 0;
    let last = match m {
        1 | 3 | 5 | 7 | 8 | 10 | 12 => 31,
        4 | 6 | 9 | 11 => 30,
        2 if leap => 29,
        2 => 28,
        _ => 0,
    };
    if d == 0 || d > last {
        return Err(InvalidDate(s.to_string()));
    }
    Ok(())
}

/// One entry of the registry.
///
/// Every JSON key that can be `null` in the source is an `Option`.
/// `#[serde(default)]` keeps deserialization tolerant when a key is
/// missing entirely.
#[derive(Debug, Clone, Deserialize, PartialEq, Eq)]
pub struct MIC {
    pub mic: String,
    pub mic_type: String,
    pub status: String,
    pub operating_mic: String,

    #[serde(default)] pub market_name: Option<String>,
    #[serde(default)] pub legal_entity_name: Option<String>,
    #[serde(default)] pub lei: Option<String>,
    #[serde(default)] pub market_category: Option<String>,
    #[serde(default)] pub acronym: Option<String>,
    #[serde(default)] pub country_code: Option<String>,
    #[serde(default)] pub city: Option<String>,
    #[serde(default)] pub website: Option<String>,
    #[serde(default)] pub creation_date: Option<String>,
    #[serde(default)] pub last_update_date: Option<String>,
    #[serde(default)] pub last_validation_date: Option<String>,
    #[serde(default)] pub expiration_date: Option<String>,
    #[serde(default)] pub note: Option<String>,
}

/// A segment whose parent chain does not terminate at an operating MIC.
/// The bundled snapshot has zero of these.
#[derive(Debug, Clone, Deserialize, Default, PartialEq, Eq)]
pub struct BrokenChain {
    pub mic: String,
    pub operating_mic: String,
    pub reason: String,
    #[serde(default)] pub chain: Vec<String>,
}

/// Counts from `meta.counts`.
#[derive(Debug, Clone, Deserialize, Default, PartialEq, Eq)]
pub struct Counts {
    pub operating: u32,
    pub segment: u32,
    pub active: u32,
    pub updated: u32,
    pub expired: u32,
    pub total: u32,
}

/// Registry metadata.
#[derive(Debug, Clone, Deserialize, Default, PartialEq, Eq)]
pub struct Meta {
    pub version: String,
    pub updated: String,
    pub source_snapshot: String,
    /// SWIFT's publication time, the XML's `generated` attribute as
    /// published (no timezone); `None` when the snapshot does not carry
    /// it (schema 1.1.0, written by the refresh).
    #[serde(default)] pub source_generated: Option<String>,
    pub source_url: String,
    pub source_hash: String,
    pub counts: Counts,
    #[serde(default)] pub broken_chains: Vec<BrokenChain>,
}

#[derive(Debug, Deserialize)]
struct Raw {
    meta: Meta,
    mics: Vec<MIC>,
}

/// Read-only view over a MIC snapshot.
#[derive(Debug)]
pub struct Registry {
    meta: Meta,
    mics: Vec<MIC>,
    by_mic: HashMap<String, usize>,
    // The succession companion, parsed on the first `successors` or
    // `predecessors` call (from the bundled copy unless
    // `with_succession_str` set it).
    edges: OnceLock<Vec<Succession>>,
}

impl Registry {
    /// Load the bundled snapshot.
    pub fn load() -> Result<Self, serde_json::Error> {
        Self::from_str(BUNDLED)
    }

    /// Load a snapshot from a file on disk.
    pub fn load_from_file<P: AsRef<std::path::Path>>(
        path: P,
    ) -> Result<Self, Box<dyn std::error::Error>> {
        let s = std::fs::read_to_string(path)?;
        Ok(Self::from_str(&s)?)
    }

    /// Parse a snapshot from a JSON string.
    // `from_str` is public API (tests/registry.rs uses it); renaming it, or
    // replacing it with `impl FromStr`, would change the crate's interface.
    #[allow(clippy::should_implement_trait)]
    pub fn from_str(s: &str) -> Result<Self, serde_json::Error> {
        let raw: Raw = serde_json::from_str(s)?;
        if raw.meta.version.is_empty() {
            return Err(serde::de::Error::custom("missing meta.version"));
        }
        let mut by_mic = HashMap::with_capacity(raw.mics.len());
        for (i, m) in raw.mics.iter().enumerate() {
            by_mic.insert(m.mic.clone(), i);
        }
        Ok(Self { meta: raw.meta, mics: raw.mics, by_mic, edges: OnceLock::new() })
    }

    /// Use `s` as the succession companion instead of the bundled copy,
    /// parsed now.
    pub fn with_succession_str(self, s: &str) -> Result<Self, serde_json::Error> {
        let f: SuccessionFile = serde_json::from_str(s)?;
        let edges = OnceLock::new();
        let _ = edges.set(f.edges);
        Ok(Self { edges, ..self })
    }

    fn succession_edges(&self) -> &[Succession] {
        self.edges.get_or_init(|| {
            // The bundled copy is checked byte for byte by sync_wrappers.py
            // --check and parsed by the tests; a parse error leaves no edges.
            serde_json::from_str::<SuccessionFile>(BUNDLED_SUCCESSION)
                .map(|f| f.edges)
                .unwrap_or_default()
        })
    }

    /// Whether `mic` is valid on `date` (`YYYY-MM-DD`) in the loaded
    /// snapshot (ADR 0017): `creation_date <= D < expiration_date`,
    /// half-open; a null `expiration_date` is open-ended. `Ok(None)` for
    /// a MIC not in the registry; `Err` for a malformed date. The answer
    /// is the snapshot's (`meta().source_snapshot`): a later snapshot can
    /// change it.
    pub fn valid_on(&self, mic: &str, date: &str) -> Result<Option<bool>, InvalidDate> {
        check_day(date)?;
        Ok(self.by_mic(mic).map(|m| {
            m.creation_date.as_deref().is_some_and(|c| c <= date)
                && m.expiration_date.as_deref().map_or(true, |e| date < e)
        }))
    }

    /// The succession edges whose `old` is `mic`, in file order.
    /// Case-insensitive. One step only: XNYF -> ICUS -> IFUS is
    /// `successors("XNYF")` -> ICUS, then `successors("ICUS")` -> IFUS.
    /// Empty for a MIC with no edge, or an unknown one.
    pub fn successors(&self, mic: &str) -> Vec<Succession> {
        let u = mic.to_uppercase();
        self.succession_edges().iter().filter(|e| e.old == u).cloned().collect()
    }

    /// The succession edges whose `new` is `mic`, in file order.
    /// Case-insensitive.
    pub fn predecessors(&self, mic: &str) -> Vec<Succession> {
        let u = mic.to_uppercase();
        self.succession_edges().iter().filter(|e| e.new == u).cloned().collect()
    }

    /// Snapshot metadata.
    pub fn meta(&self) -> &Meta { &self.meta }

    /// `meta.source_generated`, or `None` when the snapshot does not carry it.
    pub fn source_generated(&self) -> Option<&str> { self.meta.source_generated.as_deref() }

    /// Number of entries.
    pub fn len(&self) -> usize { self.mics.len() }

    /// Whether the registry is empty.
    pub fn is_empty(&self) -> bool { self.mics.is_empty() }

    /// Every entry, in the source order.
    pub fn all(&self) -> &[MIC] { &self.mics }

    /// Look up a MIC. Case-insensitive.
    pub fn by_mic(&self, mic: &str) -> Option<&MIC> {
        self.by_mic
            .get(&mic.to_ascii_uppercase())
            .map(|i| &self.mics[*i])
    }

    /// Direct children of an operating MIC.
    ///
    /// A grandchild whose parent is another segment is not listed here.
    /// Walk with [`Self::operating_mic`] for multi-level chains.
    pub fn segments(&self, mic: &str) -> Vec<&MIC> {
        let u = mic.to_ascii_uppercase();
        self.mics
            .iter()
            .filter(|m| m.mic_type == "SEGMENT" && m.operating_mic == u)
            .collect()
    }

    /// The `operating_mic` field of a MIC.
    ///
    /// Operating MICs self-reference (D3).
    pub fn operating_mic(&self, mic: &str) -> Option<&str> {
        self.by_mic(mic).map(|m| m.operating_mic.as_str())
    }

    /// Expired entries, sorted by (`expiration_date`, `mic`) ascending.
    ///
    /// Pass `None` for every expired entry.
    pub fn expired(&self, since: Option<&str>) -> Vec<&MIC> {
        let mut rows: Vec<&MIC> = self
            .mics
            .iter()
            .filter(|m| m.status == "EXPIRED")
            .filter(|m| match since {
                None => true,
                Some(s) => m.expiration_date.as_deref().unwrap_or("") >= s,
            })
            .collect();
        rows.sort_by(|a, b| {
            a.expiration_date
                .as_deref()
                .unwrap_or("")
                .cmp(b.expiration_date.as_deref().unwrap_or(""))
                .then_with(|| a.mic.cmp(&b.mic))
        });
        rows
    }

    /// Entries whose ISO 3166 alpha-2 country matches `code`.
    pub fn by_country(&self, code: &str) -> Vec<&MIC> {
        let u = code.to_ascii_uppercase();
        self.mics
            .iter()
            .filter(|m| m.country_code.as_deref() == Some(u.as_str()))
            .collect()
    }

    /// Every MIC whose `acronym` equals `acronym`, sorted by MIC. Exact,
    /// not a substring (see `search`); case-insensitive, with surrounding
    /// whitespace ignored on both sides. Several MICs can share an
    /// acronym. Empty for no match.
    pub fn by_acronym(&self, acronym: &str) -> Vec<&MIC> {
        let key = acronym.trim().to_uppercase();
        if key.is_empty() {
            return Vec::new();
        }
        let mut out: Vec<&MIC> = self
            .mics
            .iter()
            .filter(|m| m.acronym.as_deref().map(|a| a.trim().to_uppercase()) == Some(key.clone()))
            .collect();
        out.sort_by(|a, b| a.mic.cmp(&b.mic));
        out
    }

    /// Entries whose status matches `status`.
    pub fn by_status(&self, status: &str) -> Vec<&MIC> {
        let u = status.to_ascii_uppercase();
        self.mics.iter().filter(|m| m.status == u).collect()
    }

    /// Entries whose `mic_type` matches `mic_type`.
    pub fn by_mic_type(&self, mic_type: &str) -> Vec<&MIC> {
        let u = mic_type.to_ascii_uppercase();
        self.mics.iter().filter(|m| m.mic_type == u).collect()
    }

    /// Entries whose `market_category` matches `category`
    /// (case-insensitive, like the other lookups).
    pub fn by_category(&self, category: &str) -> Vec<&MIC> {
        let u = category.to_ascii_uppercase();
        self.mics
            .iter()
            .filter(|m| m.market_category.as_deref() == Some(u.as_str()))
            .collect()
    }

    /// Case-insensitive substring search on `market_name` and `acronym`.
    pub fn search(&self, q: &str) -> Vec<&MIC> {
        let q = q.to_lowercase();
        self.mics
            .iter()
            .filter(|m| {
                m.market_name
                    .as_deref()
                    .unwrap_or("")
                    .to_lowercase()
                    .contains(&q)
                    || m.acronym
                        .as_deref()
                        .unwrap_or("")
                        .to_lowercase()
                        .contains(&q)
            })
            .collect()
    }

    /// Check that every MIC exists.
    ///
    /// Returns `(ok, missing)` where `missing` preserves the input
    /// order.
    pub fn validate<'a, I>(&self, mics: I) -> (bool, Vec<&'a str>)
    where
        I: IntoIterator<Item = &'a str>,
    {
        let mut missing = Vec::new();
        for m in mics {
            if !self.by_mic.contains_key(&m.to_ascii_uppercase()) {
                missing.push(m);
            }
        }
        (missing.is_empty(), missing)
    }
}
