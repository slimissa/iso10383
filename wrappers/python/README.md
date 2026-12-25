# iso10383-registry (Python)

Python wrapper for the [ISO 10383 MIC registry](https://github.com/slimissa/iso10383).

```python
from iso10383 import MICRegistry

reg = MICRegistry()                        # bundled snapshot
xnys = reg.by_mic("XNYS")
print(xnys.mic_type, xnys.country_code)    # OPERATING US

for seg in reg.segments("XJPX"):
    print(seg.mic)

print(reg.operating_mic("XTKS"))           # XJPX
print(len(reg.expired(since="2024-01-01")))
print(len(reg.by_category("RMKT")))          # number of regulated markets
```

No network. The bundled snapshot ships with the package.

## Succession and validity

```python
[e.new for e in reg.successors("XWCE")]    # ['IFCA'] (Succession records)
[e.old for e in reg.predecessors("IFCA")]  # ['XWCE']
reg.valid_on("XWCE", "2011-10-23")         # True; the expiry day 2011-10-24 is False
reg.valid_on("ZZZZ", "2020-01-01")         # None: not in the registry
```

`successors` follows one step: for `XNYF → ICUS → IFUS`, call
`successors("XNYF")`, then `successors("ICUS")`. Edges come from the
bundled `iso10383-succession.json`, each with SWIFT's note
(ADR 0018); `valid_on` is `creation_date <= D < expiration_date` on the
bundled snapshot (ADR 0017), and accepts a `datetime.date`; a malformed
date raises `ValueError`.

## Acronyms and SWIFT's publication time

```python
[m.mic for m in reg.by_acronym("nasdaq")]   # ['XNAS']: exact, case-insensitive
len(reg.by_acronym("SIX"))                  # 14: several MICs share an acronym
reg.source_generated                        # None until a refresh writes meta.source_generated
```

## Requirements

Python 3.11 or newer (`requires-python = ">=3.11"`). Each declared minimum is the oldest release of its language still supported upstream on the release date (ADR 0016, amendment of 2026-12-25); CI tests it and the current release.
