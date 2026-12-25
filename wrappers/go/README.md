# iso10383-registry (Go)

Go wrapper for the [ISO 10383 MIC registry](https://github.com/slimissa/iso10383).

```go
package main

import (
    "fmt"
    iso10383 "github.com/slimissa/iso10383/wrappers/go"
)

func main() {
    reg, err := iso10383.LoadRegistry()   // bundled snapshot
    if err != nil { panic(err) }

    xnys := reg.ByMIC("XNYS")
    fmt.Println(xnys.MICType, *xnys.CountryCode)  // OPERATING US

    for _, seg := range reg.Segments("XJPX") {
        fmt.Println(seg.MIC)
    }

    fmt.Println(reg.OperatingMIC("XTKS"))          // XJPX
    fmt.Println(len(reg.Expired("2024-01-01")))
    fmt.Println(len(reg.ByCategory("RMKT")))
}
```

No dependencies outside the standard library. No network. The
bundled snapshot is embedded via //go:embed.

## Succession and validity

```go
for _, e := range reg.Successors("XWCE") {     // []Succession
    fmt.Println(e.New, e.Kind, e.StatedBy)     // IFCA replaced_by IFCA
}
valid, found, err := reg.ValidOnString("XWCE", "2011-10-23")  // true true <nil>
valid, found = reg.ValidOn("XWCE", time.Date(2011, 10, 24, 0, 0, 0, 0, time.UTC))  // false true
```

`Successors` follows one step: for `XNYF → ICUS → IFUS`, call
`Successors("XNYF")`, then `Successors("ICUS")`. Edges come from the
embedded `iso10383-succession.json`, each with SWIFT's note
(ADR 0018); `ValidOn` is `creation_date <= D < expiration_date` on the
bundled snapshot (ADR 0017); `found` is false for an unknown MIC, and
`ValidOnString` returns an error for a malformed date.

## Acronyms and SWIFT's publication time

```go
rows := reg.ByAcronym("nasdaq")          // one MIC, XNAS: exact, case-insensitive
n := len(reg.ByAcronym("SIX"))           // 14: several MICs share an acronym
generated, ok := reg.SourceGenerated()   // ok is false until a refresh writes meta.source_generated
```

## Requirements

Go 1.26 or newer (`go 1.26` in `go.mod`). Each declared minimum is the oldest release of its language still supported upstream on the release date (ADR 0016, amendment of 2026-12-25); CI tests it and the current release.
