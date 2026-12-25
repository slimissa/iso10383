# iso10383-registry (Rust)

Rust wrapper for the [ISO 10383 MIC registry](https://github.com/slimissa/iso10383).

```rust
use iso10383_registry::Registry;

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let reg = Registry::load()?;                  // bundled snapshot

    let xnys = reg.by_mic("XNYS").unwrap();
    println!("{} {}", xnys.mic_type, xnys.country_code.as_deref().unwrap_or(""));
    // OPERATING US

    for seg in reg.segments("XJPX") {
        println!("{}", seg.mic);
    }

    println!("{:?}", reg.operating_mic("XTKS"));  // Some("XJPX")
    println!("{}", reg.expired(Some("2024-01-01")).len());
    println!("{}", reg.by_category("RMKT").len());

    Ok(())
}
```

No runtime file dependency. The snapshot is embedded via include_str!.

## Succession and validity

```rust
let next: Vec<String> = reg.successors("XWCE").into_iter().map(|e| e.new).collect();  // ["IFCA"]
assert_eq!(reg.valid_on("XWCE", "2011-10-23")?, Some(true));   // the expiry day is Some(false)
assert_eq!(reg.valid_on("ZZZZ", "2020-01-01")?, None);         // not in the registry
```

`successors` follows one step: for `XNYF → ICUS → IFUS`, call
`successors("XNYF")`, then `successors("ICUS")`. Edges come from the
embedded `iso10383-succession.json`, each with SWIFT's note
(ADR 0018); `valid_on` is `creation_date <= D < expiration_date` on the
bundled snapshot (ADR 0017), and returns `Err(InvalidDate)` for a
malformed date.

## Acronyms and SWIFT's publication time

```rust
let mics: Vec<&str> = reg.by_acronym("nasdaq").iter().map(|m| m.mic.as_str()).collect();  // ["XNAS"]
let n = reg.by_acronym("SIX").len();     // 14: several MICs share an acronym
let generated = reg.source_generated();  // None until a refresh writes meta.source_generated
```

## Requirements

Rust 1.71 or newer (`rust-version`). Rust's minimum is set by the crates in `Cargo.lock`, not by an upstream support window (ADR 0016); CI tests it and the current release.
