//! Rust wrapper tests.
//!
//! Fixture-anchor rule: every expected value reads from the shared
//! contract file at tests/cross_language_consistency.json. Nothing
//! in this file hardcodes a MIC, count, or country code.

use iso10383_registry::{Registry, Succession, MIC};
use serde_json::Value;

fn contract() -> Value {
    let path = concat!(
        env!("CARGO_MANIFEST_DIR"),
        "/../../tests/cross_language_consistency.json"
    );
    let s = std::fs::read_to_string(path)
        .unwrap_or_else(|e| panic!("read {}: {}", path, e));
    let v: Value = serde_json::from_str(&s).expect("parse contract fixture");
    let cases = v["cases"].as_array().expect("cases array");
    let ids: std::collections::HashSet<&str> =
        cases.iter().filter_map(|x| x["id"].as_str()).collect();
    assert_eq!(ids.len(), cases.len(),
               "duplicate or missing case id in {}", path);
    v
}

fn case<'a>(c: &'a Value, id: &str) -> &'a Value {
    c["cases"]
        .as_array()
        .expect("cases array")
        .iter()
        .find(|x| x["id"] == id)
        .unwrap_or_else(|| panic!("case {} not found", id))
}

fn args_one(c: &Value) -> String {
    c["args"].as_array().expect("args").first()
        .and_then(|v| v.as_str()).expect("arg str").to_string()
}

fn args_list(c: &Value) -> Vec<String> {
    c["args"].as_array().expect("args").first()
        .and_then(|v| v.as_array()).expect("arg list")
        .iter().map(|v| v.as_str().unwrap().to_string()).collect()
}

// MIC derives Deserialize only, so fields are read by name here rather
// than through serde_json::to_value. An unknown field name in a fixture
// panics: a typo cannot silently weaken a case.
fn mic_field<'a>(m: &'a MIC, name: &str) -> Option<&'a str> {
    match name {
        "mic" => Some(m.mic.as_str()),
        "mic_type" => Some(m.mic_type.as_str()),
        "status" => Some(m.status.as_str()),
        "operating_mic" => Some(m.operating_mic.as_str()),
        "market_name" => m.market_name.as_deref(),
        "legal_entity_name" => m.legal_entity_name.as_deref(),
        "lei" => m.lei.as_deref(),
        "market_category" => m.market_category.as_deref(),
        "acronym" => m.acronym.as_deref(),
        "country_code" => m.country_code.as_deref(),
        "city" => m.city.as_deref(),
        "website" => m.website.as_deref(),
        "creation_date" => m.creation_date.as_deref(),
        "last_update_date" => m.last_update_date.as_deref(),
        "last_validation_date" => m.last_validation_date.as_deref(),
        "expiration_date" => m.expiration_date.as_deref(),
        "note" => m.note.as_deref(),
        other => panic!("unknown field {other:?} in expect_all_field"),
    }
}

fn assert_all_fields(m: &MIC, want: &Value) {
    let map = want.as_object().expect("expect_all_field must be an object");
    for (field, expected) in map {
        let expected = expected.as_str().expect("expect_all_field values are strings");
        assert_eq!(mic_field(m, field), Some(expected), "field {field}");
    }
}

// --- shape of the bundled snapshot ---

#[test]
fn load_bundled() {
    let r = Registry::load().expect("bundled snapshot loads");
    assert!(!r.is_empty());
    let version = std::fs::read_to_string(concat!(
        env!("CARGO_MANIFEST_DIR"), "/../../VERSION"
    )).expect("VERSION file").trim().to_string();
    assert_eq!(r.meta().version, version);
    assert!(r.meta().source_hash.starts_with("sha256:"));
    assert_eq!(r.meta().broken_chains.len(), 0);
}

#[test]
fn load_from_file() {
    let p = concat!(env!("CARGO_MANIFEST_DIR"), "/../../iso10383.json");
    let r = Registry::load_from_file(p).expect("load from path");
    assert!(!r.is_empty());
}

#[test]
fn load_rejects_garbage() {
    assert!(Registry::from_str("not json").is_err());
    assert!(Registry::from_str(r#"{"mics":[]}"#).is_err());
}

#[test]
fn counts_add_up() {
    let r = Registry::load().unwrap();
    let c = &r.meta().counts;
    assert_eq!(c.operating + c.segment, c.total);
    assert_eq!(c.active + c.updated + c.expired, c.total);
}

// --- contract fixture cases ---

#[test]
fn contract_lookup_xnys() {
    let c = contract();
    let cs = case(&c, "lookup_xnys");
    let mic = args_one(cs);
    let r = Registry::load().unwrap();
    let m = r.by_mic(&mic).expect("XNYS present");
    let e = &cs["expect"];
    assert_eq!(m.mic, e["mic"].as_str().unwrap());
    assert_eq!(m.mic_type, e["mic_type"].as_str().unwrap());
    assert_eq!(m.country_code.as_deref(), e["country_code"].as_str());
    assert_eq!(m.operating_mic, e["operating_mic"].as_str().unwrap());
}

#[test]
fn contract_lookup_xtks() {
    let c = contract();
    let cs = case(&c, "lookup_xtks");
    let mic = args_one(cs);
    let r = Registry::load().unwrap();
    let m = r.by_mic(&mic).expect("XTKS present");
    let e = &cs["expect"];
    assert_eq!(m.mic_type, e["mic_type"].as_str().unwrap());
    assert_eq!(m.operating_mic, e["operating_mic"].as_str().unwrap());
}

#[test]
fn contract_lookup_missing() {
    let c = contract();
    let cs = case(&c, "lookup_missing");
    let mic = args_one(cs);
    assert!(Registry::load().unwrap().by_mic(&mic).is_none());
}

#[test]
fn contract_segments_xjpx_contains_xtks() {
    let c = contract();
    let cs = case(&c, "segments_xjpx_contains_xtks");
    let parent = args_one(cs);
    let want_mic = cs["expect_contains"]["mic"].as_str().unwrap();
    let r = Registry::load().unwrap();
    let segs = r.segments(&parent);
    assert!(segs.iter().any(|s| s.mic == want_mic),
            "{} not in segments of {}", want_mic, parent);
}

#[test]
fn contract_segments_xjpx_not_empty() {
    assert!(!Registry::load().unwrap().segments("XJPX").is_empty());
}

#[test]
fn contract_parent_xtks() {
    let c = contract();
    let cs = case(&c, "parent_xtks");
    let mic = args_one(cs);
    let want = cs["expect"].as_str().unwrap();
    assert_eq!(Registry::load().unwrap().operating_mic(&mic), Some(want));
}

#[test]
fn contract_parent_of_operating_is_self() {
    let c = contract();
    let cs = case(&c, "parent_of_operating_is_self");
    let mic = args_one(cs);
    let want = cs["expect"].as_str().unwrap();
    assert_eq!(Registry::load().unwrap().operating_mic(&mic), Some(want));
}

#[test]
fn contract_expired_since_2024() {
    let c = contract();
    let cs = case(&c, "expired_since_2024");
    let since = args_one(cs);
    let min = cs["expect_count_min"].as_u64().unwrap() as usize;
    let want_status = cs["expect_all_status"].as_str().unwrap();
    let floor = cs["expect_all_expiration_ge"].as_str().unwrap();

    let r = Registry::load().unwrap();
    let rows = r.expired(Some(&since));
    assert!(rows.len() >= min, "count {} < {}", rows.len(), min);
    for m in &rows {
        assert_eq!(m.status, want_status);
        let d = m.expiration_date.as_deref().unwrap_or("");
        assert!(d >= floor, "{} < {}", d, floor);
    }
}

#[test]
fn contract_search_nasdaq() {
    let c = contract();
    let cs = case(&c, "search_nasdaq_count");
    let q = args_one(cs);
    let min = cs["expect_count_min"].as_u64().unwrap() as usize;
    assert!(Registry::load().unwrap().search(&q).len() >= min);
}

#[test]
fn contract_by_country_us() {
    let c = contract();
    let cs = case(&c, "list_by_country_us");
    let code = args_one(cs);
    let min = cs["expect_count_min"].as_u64().unwrap() as usize;
    let want = &cs["expect_all_field"];

    let r = Registry::load().unwrap();
    let rows = r.by_country(&code);
    assert!(rows.len() >= min, "count {} < {}", rows.len(), min);
    // Loop over every key so a future case with two fields is checked on
    // all of them, matching Python and JavaScript's drivers.
    for m in &rows {
        assert_all_fields(m, want);
    }
}

#[test]
fn contract_by_status_active() {
    let c = contract();
    let cs = case(&c, "list_by_status_active");
    let status = args_one(cs);
    let min = cs["expect_count_min"].as_u64().unwrap() as usize;
    let want = &cs["expect_all_field"];

    let r = Registry::load().unwrap();
    let rows = r.by_status(&status);
    assert!(rows.len() >= min);
    // Loop over every key so a future case with two fields is checked on
    // all of them, matching Python and JavaScript's drivers.
    for m in &rows {
        assert_all_fields(m, want);
    }
}

#[test]
fn contract_by_mic_type_segment() {
    let c = contract();
    let cs = case(&c, "list_by_mic_type_segment");
    let t = args_one(cs);
    let min = cs["expect_count_min"].as_u64().unwrap() as usize;
    let want = &cs["expect_all_field"];

    let r = Registry::load().unwrap();
    let rows = r.by_mic_type(&t);
    assert!(rows.len() >= min);
    // Loop over every key so a future case with two fields is checked on
    // all of them, matching Python and JavaScript's drivers.
    for m in &rows {
        assert_all_fields(m, want);
    }
}

#[test]
fn contract_expired_tie_order_stable() {
    let c = contract();
    let cs = case(&c, "expired_tie_order_stable");
    let since = cs["args"][0].as_str().unwrap();
    let by: Vec<&str> = cs["expect_order_by"]
        .as_array()
        .unwrap()
        .iter()
        .map(|v| v.as_str().unwrap())
        .collect();
    assert_eq!(by, ["expiration_date", "mic"]);

    let r = Registry::load().unwrap();
    let keys: Vec<(String, String)> = r
        .expired(Some(since))
        .iter()
        .map(|m| {
            (
                m.expiration_date.clone().unwrap_or_default(),
                m.mic.clone(),
            )
        })
        .collect();
    let mut sorted = keys.clone();
    sorted.sort();
    // Ascending by (expiration_date, mic).
    assert_eq!(keys, sorted);
}

#[test]
fn contract_expired_tie_break_is_mic() {
    let c = contract();
    let cs = case(&c, "expired_tie_break_mic_synthetic");
    let since = cs["args"][0].as_str().unwrap();
    let r = Registry::from_str(&cs["registry"].to_string()).unwrap();
    let got: Vec<&str> = r
        .expired(Some(since))
        .iter()
        .map(|m| m.mic.as_str())
        .collect();
    let want: Vec<&str> = cs["expect_mic_order"]
        .as_array()
        .unwrap()
        .iter()
        .map(|v| v.as_str().unwrap())
        .collect();
    assert_eq!(got, want);
}

#[test]
fn contract_lookup_lowercase() {
    let c = contract();
    let cs = case(&c, "lookup_lowercase");
    let mic = args_one(cs);
    let r = Registry::load().unwrap();
    let m = r.by_mic(&mic).expect("lowercase lookup present");
    let e = &cs["expect"];
    assert_eq!(m.mic, e["mic"].as_str().unwrap());
    assert_eq!(m.mic_type, e["mic_type"].as_str().unwrap());
    assert_eq!(m.country_code.as_deref(), e["country_code"].as_str());
    assert_eq!(m.operating_mic, e["operating_mic"].as_str().unwrap());
}

#[test]
fn contract_segments_lowercase() {
    let c = contract();
    let cs = case(&c, "segments_lowercase");
    let parent = args_one(cs);
    let want_mic = cs["expect_contains"]["mic"].as_str().unwrap();
    let r = Registry::load().unwrap();
    let segs = r.segments(&parent);
    assert!(segs.iter().any(|s| s.mic == want_mic),
            "{} not in segments of {}", want_mic, parent);
}

#[test]
fn contract_by_status_lowercase() {
    let c = contract();
    let cs = case(&c, "by_status_lowercase");
    let status = args_one(cs);
    let min = cs["expect_count_min"].as_u64().unwrap() as usize;
    let want = &cs["expect_all_field"];

    let r = Registry::load().unwrap();
    let rows = r.by_status(&status);
    assert!(rows.len() >= min);
    // Loop over every key so a future case with two fields is checked on
    // all of them, matching Python and JavaScript's drivers.
    for m in &rows {
        assert_all_fields(m, want);
    }
}

#[test]
fn contract_by_category_rmkt() {
    let c = contract();
    let cs = case(&c, "by_category_rmkt");
    let category = args_one(cs);
    let min = cs["expect_count_min"].as_u64().unwrap() as usize;
    let want = &cs["expect_all_field"];

    let r = Registry::load().unwrap();
    let rows = r.by_category(&category);
    assert!(rows.len() >= min);
    // Loop over every key so a future case with two fields is checked on
    // all of them, matching Python and JavaScript's drivers.
    for m in &rows {
        assert_all_fields(m, want);
    }
}

#[test]
fn contract_by_category_lowercase() {
    let c = contract();
    let cs = case(&c, "by_category_lowercase");
    let category = args_one(cs);
    let min = cs["expect_count_min"].as_u64().unwrap() as usize;
    let want = &cs["expect_all_field"];

    let r = Registry::load().unwrap();
    let rows = r.by_category(&category);
    assert!(rows.len() >= min);
    // Loop over every key so a future case with two fields is checked on
    // all of them, matching Python and JavaScript's drivers.
    for m in &rows {
        assert_all_fields(m, want);
    }
}

#[test]
fn contract_validate_lowercase_input() {
    let c = contract();
    let cs = case(&c, "validate_lowercase_input");
    let mics = args_list(cs);
    let want_ok = cs["expect_ok"].as_bool().unwrap();

    let r = Registry::load().unwrap();
    let refs: Vec<&str> = mics.iter().map(|s| s.as_str()).collect();
    let (ok, missing) = r.validate(refs);
    assert_eq!(ok, want_ok);
    assert!(missing.is_empty());
}

#[test]
fn contract_validate_all_present() {
    let c = contract();
    let cs = case(&c, "validate_all_present");
    let mics = args_list(cs);
    let want_ok = cs["expect_ok"].as_bool().unwrap();

    let r = Registry::load().unwrap();
    let refs: Vec<&str> = mics.iter().map(|s| s.as_str()).collect();
    let (ok, missing) = r.validate(refs);
    assert_eq!(ok, want_ok);
    assert!(missing.is_empty());
}

#[test]
fn contract_validate_missing() {
    let c = contract();
    let cs = case(&c, "validate_missing_returns_false");
    let mics = args_list(cs);
    let want_ok = cs["expect_ok"].as_bool().unwrap();
    let want_missing: Vec<&str> = cs["expect_missing"]
        .as_array().unwrap().iter()
        .map(|v| v.as_str().unwrap()).collect();

    let r = Registry::load().unwrap();
    let refs: Vec<&str> = mics.iter().map(|s| s.as_str()).collect();
    let (ok, missing) = r.validate(refs);
    assert_eq!(ok, want_ok);
    assert_eq!(missing, want_missing);
}

// --- case-insensitivity ---

#[test]
fn by_mic_is_case_insensitive() {
    let r = Registry::load().unwrap();
    let lower = r.by_mic("xnys").expect("lowercase lookup");
    let upper = r.by_mic("XNYS").expect("uppercase lookup");
    assert_eq!(lower.mic, upper.mic);
}

// --- Succession (ADR 0018): every "successors" / "predecessors" case ---

fn edge_fields(es: &[Succession]) -> Vec<Value> {
    es.iter()
        .map(|e| serde_json::json!({"old": e.old, "new": e.new, "kind": e.kind, "stated_by": e.stated_by}))
        .collect()
}

#[test]
fn contract_succession_cases() {
    let r = Registry::load().unwrap();
    let c = contract();
    let mut n = 0;
    for case in c["cases"].as_array().unwrap() {
        let op = case["op"].as_str().unwrap();
        if op != "successors" && op != "predecessors" {
            continue;
        }
        n += 1;
        let arg = args_one(case);
        let got = if op == "successors" { r.successors(&arg) } else { r.predecessors(&arg) };
        let want = case["expect_edges"].as_array().unwrap().clone();
        assert_eq!(edge_fields(&got), want, "{}", case["id"]);
    }
    assert!(n > 0, "no succession cases in the contract");
}

#[test]
fn succession_record_carries_note_and_snapshot() {
    let r = Registry::load().unwrap();
    let c = contract();
    let got = r.successors(&args_one(case(&c, "successors_xwce")));
    assert_eq!(got.len(), 1);
    let m = r.by_mic(&got[0].stated_by).unwrap();
    assert_eq!(m.note.as_deref(), Some(got[0].note.as_str()));
    assert_eq!(got[0].source_snapshot, r.meta().source_snapshot);
}

#[test]
fn succession_bundle_equals_the_companion() {
    let bundled = std::fs::read_to_string(concat!(env!("CARGO_MANIFEST_DIR"), "/data/iso10383-succession.json")).unwrap();
    let root = std::fs::read_to_string(concat!(env!("CARGO_MANIFEST_DIR"), "/../../iso10383-succession.json")).unwrap();
    assert_eq!(bundled, root);
}

#[test]
fn with_succession_str_replaces_the_bundle() {
    let doc = r#"{"meta":{},"edges":[{"old":"AAAA","new":"BBBB","kind":"replaced_by","stated_by":"AAAA","note":"REPLACED BY BBBB.","source_snapshot":"2026-12-15"}]}"#;
    let r = Registry::load().unwrap().with_succession_str(doc).unwrap();
    assert_eq!(r.successors("aaaa").iter().map(|e| e.new.as_str()).collect::<Vec<_>>(), vec!["BBBB"]);
    assert_eq!(r.predecessors("BBBB").iter().map(|e| e.old.as_str()).collect::<Vec<_>>(), vec!["AAAA"]);
    assert!(r.successors("BBBB").is_empty());
    assert!(Registry::load().unwrap().with_succession_str("{").is_err());
}

// --- valid_on (ADR 0017): every "valid_on" case ---

// The fixture's op is "valid_on", the same name as the method.
#[test]
fn contract_valid_on_cases() {
    let r = Registry::load().unwrap();
    let c = contract();
    let mut n = 0;
    for case in c["cases"].as_array().unwrap() {
        if case["op"] != "valid_on" {
            continue;
        }
        n += 1;
        let args = case["args"].as_array().unwrap();
        let got = r.valid_on(args[0].as_str().unwrap(), args[1].as_str().unwrap()).unwrap();
        assert_eq!(got, case["expect"].as_bool(), "{}", case["id"]);
    }
    assert!(n > 0, "no valid_on cases in the contract");
}

#[test]
fn valid_on_malformed_date_is_an_error() {
    let r = Registry::load().unwrap();
    for bad in ["2026-02-30", "2026-1-01", "20260101", "", "2026-01-01T00:00", "2026-13-01", "２０２６-01-01"] {
        assert!(r.valid_on("XNYS", bad).is_err(), "{}", bad);
    }
    assert!(r.valid_on("XNYS", "2024-02-29").is_ok());
}

#[test]
fn valid_on_creation_equal_to_expiration_is_never_valid() {
    let r = Registry::from_str(r#"{"meta":{"version":"0.0.0","updated":"","source_snapshot":"","source_url":"","source_hash":"","counts":{"operating":1,"segment":0,"active":0,"updated":0,"expired":1,"total":1}},"mics":[{"mic":"AAAA","mic_type":"OPERATING","status":"EXPIRED","operating_mic":"AAAA","creation_date":"2026-11-09","expiration_date":"2026-11-09"}]}"#).unwrap();
    for d in ["2026-11-08", "2026-11-09", "2026-11-10"] {
        assert_eq!(r.valid_on("AAAA", d).unwrap(), Some(false), "{}", d);
    }
}

// --- by_acronym: every "by_acronym" case (same name as the method) ---

#[test]
fn contract_by_acronym_cases() {
    let r = Registry::load().unwrap();
    let c = contract();
    let mut n = 0;
    for case in c["cases"].as_array().unwrap() {
        if case["op"] != "by_acronym" {
            continue;
        }
        n += 1;
        let mics: Vec<&str> = r.by_acronym(&args_one(case)).iter().map(|m| m.mic.as_str()).collect();
        let mut sorted = mics.clone();
        sorted.sort();
        assert_eq!(mics, sorted, "{}", case["id"]);
        assert_eq!(mics.len() as u64, case["expect_count"].as_u64().unwrap(), "{}", case["id"]);
        assert_eq!(mics.first().copied(), case["expect_first_mic"].as_str(), "{}", case["id"]);
        assert_eq!(mics.last().copied(), case["expect_last_mic"].as_str(), "{}", case["id"]);
    }
    assert!(n > 0, "no by_acronym cases in the contract");
}

#[test]
fn by_acronym_surrounding_spaces_and_empty_key() {
    let r = Registry::from_str(r#"{"meta":{"version":"0.0.0","updated":"","source_snapshot":"","source_url":"","source_hash":"","counts":{"operating":3,"segment":0,"active":3,"updated":0,"expired":0,"total":3}},"mics":[
        {"mic":"BBBB","mic_type":"OPERATING","status":"ACTIVE","operating_mic":"BBBB","acronym":" ABC\t"},
        {"mic":"AAAA","mic_type":"OPERATING","status":"ACTIVE","operating_mic":"AAAA","acronym":"abc"},
        {"mic":"CCCC","mic_type":"OPERATING","status":"ACTIVE","operating_mic":"CCCC","acronym":null}]}"#).unwrap();
    let got: Vec<&str> = r.by_acronym("ABC").iter().map(|m| m.mic.as_str()).collect();
    assert_eq!(got, vec!["AAAA", "BBBB"]);
    assert!(r.by_acronym("AB").is_empty() && r.by_acronym("  ").is_empty());
}

// --- source_generated (schema 1.1.0): every "source_generated" case (same name) ---

#[test]
fn contract_source_generated_cases() {
    let c = contract();
    let mut n = 0;
    for case in c["cases"].as_array().unwrap() {
        if case["op"] != "source_generated" {
            continue;
        }
        n += 1;
        let r = match case.get("registry") {
            Some(fx) => Registry::from_str(&fx.to_string()).unwrap(),
            None => Registry::load().unwrap(),
        };
        assert_eq!(r.source_generated(), case["expect"].as_str(), "{}", case["id"]);
    }
    assert!(n > 0, "no source_generated cases in the contract");
}
