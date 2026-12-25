# iso10383-registry (JavaScript)

JavaScript wrapper for the [ISO 10383 MIC registry](https://github.com/slimissa/iso10383).

```javascript
const { MICRegistry } = require("iso10383-registry");

const reg = new MICRegistry();               // bundled snapshot
const xnys = reg.byMic("XNYS");
console.log(xnys.mic_type, xnys.country_code);  // OPERATING US

for (const seg of reg.segments("XJPX")) {
  console.log(seg.mic);
}

console.log(reg.operatingMic("XTKS"));       // XJPX
console.log(reg.expired("2024-01-01").length);
console.log(reg.byCategory("RMKT").length);   // number of regulated markets
```

No dependencies. No network. The bundled snapshot ships with the package.

## Succession and validity

```javascript
reg.successors("XWCE").map(e => e.new);    // [ 'IFCA' ]
reg.predecessors("IFCA").map(e => e.old);  // [ 'XWCE' ]
reg.validOn("XWCE", "2011-10-23");         // true; the expiry day 2011-10-24 is false
reg.validOn("ZZZZ", "2020-01-01");         // null: not in the registry
```

`successors` follows one step: for `XNYF → ICUS → IFUS`, call
`successors("XNYF")`, then `successors("ICUS")`. Edges come from the
bundled `iso10383-succession.json`, each with SWIFT's note
(ADR 0018); `validOn` is `creation_date <= D < expiration_date` on the
bundled snapshot (ADR 0017), accepts a `Date` (its UTC day), and throws
`RangeError` for a malformed date.

## Acronyms and SWIFT's publication time

```javascript
reg.byAcronym("nasdaq").map(m => m.mic);  // [ 'XNAS' ]: exact, case-insensitive
reg.byAcronym("SIX").length;              // 14: several MICs share an acronym
reg.sourceGenerated;                      // null until a refresh writes meta.source_generated
```

## Requirements

Node.js 22 or newer (`engines.node`). Each declared minimum is the oldest release of its language still supported upstream on the release date (ADR 0016, amendment of 2026-12-25); CI tests it and the current release.
