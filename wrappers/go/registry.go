// Package iso10383 is the Go wrapper for the ISO 10383 MIC registry.
//
// Construct with LoadRegistry() for the bundled snapshot, or
// LoadRegistryFromFile(path) to read a snapshot from disk.
package iso10383

import (
	_ "embed"
	"encoding/json"
	"fmt"
	"os"
	"sort"
	"strings"
	"sync"
	"time"
)

//go:embed data/iso10383.json
var bundled []byte

//go:embed data/iso10383-succession.json
var bundledSuccession []byte

// Succession is one edge of iso10383-succession.json (ADR 0018), old ->
// new. Note is SWIFT's note, verbatim, from the MIC StatedBy. An edge
// says SWIFT states that New replaced Old; it does not say New is valid
// on any date.
type Succession struct {
	Old            string `json:"old"`
	New            string `json:"new"`
	Kind           string `json:"kind"`
	StatedBy       string `json:"stated_by"`
	Note           string `json:"note"`
	SourceSnapshot string `json:"source_snapshot"`
}

// MIC is one entry of the registry. Fields that the source file may
// leave empty are pointers so that JSON null maps to a nil pointer
// rather than the zero value.
type MIC struct {
	MIC                string  `json:"mic"`
	MICType            string  `json:"mic_type"`
	Status             string  `json:"status"`
	OperatingMIC       string  `json:"operating_mic"`
	MarketName         *string `json:"market_name"`
	LegalEntityName    *string `json:"legal_entity_name"`
	LEI                *string `json:"lei"`
	MarketCategory     *string `json:"market_category"`
	Acronym            *string `json:"acronym"`
	CountryCode        *string `json:"country_code"`
	City               *string `json:"city"`
	Website            *string `json:"website"`
	CreationDate       *string `json:"creation_date"`
	LastUpdateDate     *string `json:"last_update_date"`
	LastValidationDate *string `json:"last_validation_date"`
	ExpirationDate     *string `json:"expiration_date"`
	Note               *string `json:"note"`
}

// cloneMIC returns a deep copy of m: every *string field points at a
// fresh string, so a caller who writes through a returned pointer cannot
// reach the registry's own data.
func cloneMIC(m MIC) MIC {
	c := m
	for _, f := range []struct{ src, dst **string }{
		{&m.MarketName, &c.MarketName},
		{&m.LegalEntityName, &c.LegalEntityName},
		{&m.LEI, &c.LEI},
		{&m.MarketCategory, &c.MarketCategory},
		{&m.Acronym, &c.Acronym},
		{&m.CountryCode, &c.CountryCode},
		{&m.City, &c.City},
		{&m.Website, &c.Website},
		{&m.CreationDate, &c.CreationDate},
		{&m.LastUpdateDate, &c.LastUpdateDate},
		{&m.LastValidationDate, &c.LastValidationDate},
		{&m.ExpirationDate, &c.ExpirationDate},
		{&m.Note, &c.Note},
	} {
		if *f.src != nil {
			s := **f.src
			*f.dst = &s
		}
	}
	return c
}

// BrokenChain records a segment whose parent chain does not terminate
// at an operating MIC. The bundled snapshot has zero of these.
type BrokenChain struct {
	MIC          string   `json:"mic"`
	OperatingMIC string   `json:"operating_mic"`
	Reason       string   `json:"reason"`
	Chain        []string `json:"chain"`
}

// Counts mirrors meta.counts.
type Counts struct {
	Operating int `json:"operating"`
	Segment   int `json:"segment"`
	Active    int `json:"active"`
	Updated   int `json:"updated"`
	Expired   int `json:"expired"`
	Total     int `json:"total"`
}

// Meta mirrors the top-level meta object.
type Meta struct {
	Version        string `json:"version"`
	Updated        string `json:"updated"`
	SourceSnapshot string `json:"source_snapshot"`
	// SourceGenerated is SWIFT's publication time, the XML's generated
	// attribute as published (no timezone); nil when the snapshot does
	// not carry it (schema 1.1.0, written by the refresh).
	SourceGenerated *string       `json:"source_generated,omitempty"`
	SourceURL       string        `json:"source_url"`
	SourceHash      string        `json:"source_hash"`
	Counts          Counts        `json:"counts"`
	BrokenChains    []BrokenChain `json:"broken_chains"`
}

type raw struct {
	Meta Meta  `json:"meta"`
	MICs []MIC `json:"mics"`
}

// Registry is a read-only view over a MIC snapshot.
type Registry struct {
	meta  Meta
	mics  []MIC
	byMIC map[string]int

	// The succession companion, parsed on the first Successors or
	// Predecessors call from successionSrc (the bundled copy unless
	// SetSuccessionBytes replaced it).
	successionSrc  []byte
	successionOnce sync.Once
	edges          []Succession
}

// LoadRegistry loads the bundled snapshot.
func LoadRegistry() (*Registry, error) {
	return LoadRegistryFromBytes(bundled)
}

// LoadRegistryFromFile loads a snapshot from disk.
func LoadRegistryFromFile(path string) (*Registry, error) {
	b, err := os.ReadFile(path)
	if err != nil {
		return nil, err
	}
	return LoadRegistryFromBytes(b)
}

// LoadRegistryFromBytes parses a snapshot from a byte slice.
func LoadRegistryFromBytes(b []byte) (*Registry, error) {
	var r raw
	if err := json.Unmarshal(b, &r); err != nil {
		return nil, fmt.Errorf("parse registry: %w", err)
	}
	if r.Meta.Version == "" {
		return nil, fmt.Errorf("snapshot missing meta.version")
	}
	by := make(map[string]int, len(r.MICs))
	for i, m := range r.MICs {
		by[m.MIC] = i
	}
	return &Registry{meta: r.Meta, mics: r.MICs, byMIC: by, successionSrc: bundledSuccession}, nil
}

type successionFile struct {
	Edges []Succession `json:"edges"`
}

// SetSuccessionBytes replaces the bundled succession companion with b,
// parsed now. Call it before the first Successors or Predecessors call.
func (r *Registry) SetSuccessionBytes(b []byte) error {
	var f successionFile
	if err := json.Unmarshal(b, &f); err != nil {
		return fmt.Errorf("parse succession: %w", err)
	}
	r.successionOnce.Do(func() {})
	r.edges = f.Edges
	return nil
}

func (r *Registry) successionEdges() []Succession {
	r.successionOnce.Do(func() {
		var f successionFile
		// The bundled copy is checked byte for byte by sync_wrappers.py
		// --check and parsed by the tests; a parse error leaves no edges.
		if err := json.Unmarshal(r.successionSrc, &f); err == nil {
			r.edges = f.Edges
		}
	})
	return r.edges
}

// SourceGenerated returns meta.source_generated and whether the snapshot
// carries it.
func (r *Registry) SourceGenerated() (string, bool) {
	if r.meta.SourceGenerated == nil {
		return "", false
	}
	return *r.meta.SourceGenerated, true
}

// ValidOn reports whether mic is valid on day d in the loaded snapshot
// (ADR 0017): creation_date <= D < expiration_date, half-open; a nil
// expiration_date is open-ended. d is read as its calendar date in its
// own location. found is false for a MIC not in the registry. The answer
// is the snapshot's (Meta().SourceSnapshot): a later snapshot can change
// it.
func (r *Registry) ValidOn(mic string, d time.Time) (valid bool, found bool) {
	return r.validOnDay(mic, d.Format("2006-01-02"))
}

// ValidOnString is ValidOn for a "YYYY-MM-DD" string. A malformed date,
// or one that does not exist, is an error.
func (r *Registry) ValidOnString(mic string, date string) (valid bool, found bool, err error) {
	t, err := time.Parse("2006-01-02", date)
	if err != nil || t.Format("2006-01-02") != date {
		return false, false, fmt.Errorf("date must be YYYY-MM-DD: %q", date)
	}
	valid, found = r.validOnDay(mic, date)
	return valid, found, nil
}

func (r *Registry) validOnDay(mic, day string) (bool, bool) {
	i, ok := r.byMIC[strings.ToUpper(mic)]
	if !ok {
		return false, false
	}
	m := r.mics[i]
	if m.CreationDate == nil || *m.CreationDate > day {
		return false, true
	}
	return m.ExpirationDate == nil || day < *m.ExpirationDate, true
}

// Successors returns the succession edges whose Old is mic, in file
// order, case-insensitive. One step only: XNYF -> ICUS -> IFUS is
// Successors("XNYF") -> ICUS, then Successors("ICUS") -> IFUS. Empty
// for a MIC with no edge, or an unknown one.
func (r *Registry) Successors(mic string) []Succession {
	u := strings.ToUpper(mic)
	out := []Succession{}
	for _, e := range r.successionEdges() {
		if e.Old == u {
			out = append(out, e)
		}
	}
	return out
}

// Predecessors returns the succession edges whose New is mic, in file
// order, case-insensitive.
func (r *Registry) Predecessors(mic string) []Succession {
	u := strings.ToUpper(mic)
	out := []Succession{}
	for _, e := range r.successionEdges() {
		if e.New == u {
			out = append(out, e)
		}
	}
	return out
}

// Meta returns the snapshot metadata.
func (r *Registry) Meta() Meta { return r.meta }

// Len is the number of entries.
func (r *Registry) Len() int { return len(r.mics) }

// IsEmpty reports whether the registry has no entries.
func (r *Registry) IsEmpty() bool { return len(r.mics) == 0 }

// All returns a deep copy of the entries. Neither the slice nor any
// entry's pointer fields (*string) share memory with the registry.
func (r *Registry) All() []MIC {
	out := make([]MIC, len(r.mics))
	for i, m := range r.mics {
		out[i] = cloneMIC(m)
	}
	return out
}

// ByMIC returns a deep copy of the entry for mic, or nil. Pointer
// fields (*string) do not share memory with the registry, so writing
// through them cannot change later lookups. The lookup is
// case-insensitive.
func (r *Registry) ByMIC(mic string) *MIC {
	i, ok := r.byMIC[strings.ToUpper(mic)]
	if !ok {
		return nil
	}
	m := cloneMIC(r.mics[i])
	return &m
}

// Segments returns the direct children of an operating MIC.
//
// A grandchild whose parent is another segment is not listed here.
// Walk with OperatingMIC for multi-level chains.
func (r *Registry) Segments(mic string) []MIC {
	u := strings.ToUpper(mic)
	var out []MIC
	for _, m := range r.mics {
		if m.MICType == "SEGMENT" && m.OperatingMIC == u {
			out = append(out, cloneMIC(m))
		}
	}
	return out
}

// OperatingMIC returns the operating_mic field of mic, or "" if the
// MIC is unknown. Operating MICs self-reference (D3).
func (r *Registry) OperatingMIC(mic string) string {
	if m := r.ByMIC(mic); m != nil {
		return m.OperatingMIC
	}
	return ""
}

// Expired returns expired entries, sorted by (expiration_date, mic)
// ascending, as in the other three wrappers. An entry with no
// expiration_date sorts first.
// Pass "" for since to return every expired entry.
func (r *Registry) Expired(since string) []MIC {
	var out []MIC
	for _, m := range r.mics {
		if m.Status != "EXPIRED" {
			continue
		}
		if since != "" {
			d := ""
			if m.ExpirationDate != nil {
				d = *m.ExpirationDate
			}
			if d < since {
				continue
			}
		}
		out = append(out, cloneMIC(m))
	}
	sort.SliceStable(out, func(i, j int) bool {
		di, dj := "", ""
		if out[i].ExpirationDate != nil {
			di = *out[i].ExpirationDate
		}
		if out[j].ExpirationDate != nil {
			dj = *out[j].ExpirationDate
		}
		if di != dj {
			return di < dj
		}
		return out[i].MIC < out[j].MIC
	})
	return out
}

// ByCountry returns entries whose ISO 3166 alpha-2 country matches code.
func (r *Registry) ByCountry(code string) []MIC {
	u := strings.ToUpper(code)
	var out []MIC
	for _, m := range r.mics {
		if m.CountryCode != nil && *m.CountryCode == u {
			out = append(out, cloneMIC(m))
		}
	}
	return out
}

// ByAcronym returns every MIC whose acronym equals acronym, sorted by
// MIC. Exact, not a substring (see Search); case-insensitive, with
// surrounding whitespace ignored on both sides. Several MICs can share
// an acronym. Empty for no match.
func (r *Registry) ByAcronym(acronym string) []MIC {
	key := strings.ToUpper(strings.TrimSpace(acronym))
	out := []MIC{}
	if key == "" {
		return out
	}
	for _, m := range r.mics {
		if m.Acronym != nil && strings.ToUpper(strings.TrimSpace(*m.Acronym)) == key {
			out = append(out, cloneMIC(m))
		}
	}
	sort.SliceStable(out, func(i, j int) bool { return out[i].MIC < out[j].MIC })
	return out
}

// ByStatus returns entries whose status matches.
func (r *Registry) ByStatus(status string) []MIC {
	u := strings.ToUpper(status)
	var out []MIC
	for _, m := range r.mics {
		if m.Status == u {
			out = append(out, cloneMIC(m))
		}
	}
	return out
}

// ByMICType returns entries whose mic_type matches.
func (r *Registry) ByMICType(micType string) []MIC {
	u := strings.ToUpper(micType)
	var out []MIC
	for _, m := range r.mics {
		if m.MICType == u {
			out = append(out, cloneMIC(m))
		}
	}
	return out
}

// ByCategory returns entries whose market_category matches,
// case-insensitively.
func (r *Registry) ByCategory(category string) []MIC {
	u := strings.ToUpper(category)
	var out []MIC
	for _, m := range r.mics {
		if m.MarketCategory != nil && *m.MarketCategory == u {
			out = append(out, cloneMIC(m))
		}
	}
	return out
}

// Search does a case-insensitive substring match on market_name and
// acronym.
func (r *Registry) Search(q string) []MIC {
	q = strings.ToLower(q)
	var out []MIC
	for _, m := range r.mics {
		name := ""
		if m.MarketName != nil {
			name = strings.ToLower(*m.MarketName)
		}
		acr := ""
		if m.Acronym != nil {
			acr = strings.ToLower(*m.Acronym)
		}
		if strings.Contains(name, q) || strings.Contains(acr, q) {
			out = append(out, cloneMIC(m))
		}
	}
	return out
}

// Validate returns ok=true and an empty slice when every MIC exists.
// The second return value lists the MICs that were not found, in the
// order they were given.
func (r *Registry) Validate(mics []string) (bool, []string) {
	var missing []string
	for _, m := range mics {
		if _, ok := r.byMIC[strings.ToUpper(m)]; !ok {
			missing = append(missing, m)
		}
	}
	return len(missing) == 0, missing
}
