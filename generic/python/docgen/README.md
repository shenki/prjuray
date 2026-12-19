# docgen — generated primitive documentation

`generic/python/docgen/` renders the `docs/primitives/` Sphinx chapter
from the prjuray databases.  The generated RST is a **committed
artifact** (repo culture: published artifacts are committed and
reviewed): RTD and `build-docs.sh` never run the generator — they
build the committed tree.

Design: `/tmp`-side design doc (Phase 2, approved APPROVE-WITH-NITS);
the landing deviations are recorded in the landing report.  This
README is the operational contract.

## Regeneration recipe

```console
$ python3 generic/python/docgen/run_docgen.py          # all changed pages
$ python3 generic/python/docgen/run_docgen.py --page primitive:dsp48e2
$ python3 generic/python/docgen/run_docgen.py --force  # ignore the manifest
```

Defaults: `--repo` = this checkout, `--arch UltraScalePlus`,
`--die xcku3p`, `--out <repo>/docs/primitives`, manifest at
`<repo>/build/docgen-manifest.json` (build state, gitignored — the
page itself records DB inputs by content hash, not tree path).

**DB resolution (the G6-4 contract).**  The segbits DB and the
tilegrid resolve *published-first*
(`database/prjuray-db-ultrascaleplus`), falling back to the build
trees (`build/db-union`, `build/db-staged-large`,
`build/db-staged-small`); a candidate counts only when its file
exists and is non-empty.  The tree consumed is printed by the CLI and
recorded in the manifest.  Because the page records resolved inputs
by content hash, byte-identical trees render byte-identical pages —
`tests/test_docgen.py` pins the published↔db-union equivalence.

**Incremental regeneration.**  Every input (plus the generator's own
sources) is sha256-hashed into the manifest; a page is skipped when
nothing changed (`--force` overrides).  A DB refresh of one type
regenerates one page.

## The G6-docs gate

`generic/python/docgen/gates.py` is the gate core (no Vivado):

| Check | Rule |
| --- | --- |
| G6-1 name resolution | every DB name appears on its page as a canonical FASM line and round-trips `fasmnames.parse_line`/`emit_line` |
| G6-2 param coverage | every `param2feature.DSP_PARAMS` entry has a table row |
| G6-3 value-domain agreement | every valued DB conjunct lies in the oracle's domain (union across families); unknown-under-known-family = drift |
| G6-4 drift | regenerate → `git diff --exit-code` semantics; **consume** the published tree when present, **fallback** to build trees, **skip-with-record** when no tree can render (fresh checkout: `build/` is gitignored) — never a crash |
| G6-6 prose budget | `TODO(prose)` count ≤ recorded budget (`PROSE_BUDGET` in gates.py) |
| G6-7 link check | page URLs resolve (HEAD); `TODO(link)` placeholders and network/bot-block errors are tolerated records |
| G6-8 census | tilegrid == tiles-TSV type-exact == `docgen/census.py` reconciled counts; sites = tiles × sites-per-tile |

G6-5 (`sphinx-build -W`) is not in the gate: the docs build lives in
`Containerfile.docs` / `build-docs.sh`.  `generic/ci.sh` runs the gate
before the die loop (the drift hook).

## Content discipline

* **Generated sections never contain invented prose.**  Explanatory
  paragraphs are either generated from data with a cited source or a
  `.. TODO(prose):` slot.  The pilot carries 6 slots (the S6 prose
  burn-down backlog); the budget test pins the count — a *new* slot
  requires a reviewed spec change, a shrunk page must re-record its
  budget in the same commit.
* **Golden file.**  `tests/golden/dsp48e2.rst` pins the fixture render
  byte-for-byte.  After an intentional renderer change, regenerate it
  with `DOCGEN_UPDATE=1 py.test tests/test_docgen.py` — the golden
  diff is then the reviewed change.
* **Census numbers** live in `docgen/census.py` (reconciled against
  tilegrid/TSV/DS890 Table 7); if a re-dump changes a count, update
  that module in the same reviewed commit as the tree change.
* The param→feature and option tables **import
  `models/dsp48e2/mapping/param2feature.py` live** — docs and oracle
  cannot drift.  Never fork the tables into this package.

## Adding a primitive page

Add a renderer module (`<prim>.py` with `render(ctx)`), a `PAGES`
entry in `run_docgen.py` (out file, tiletype, prim name), the census
reference in `census.py` if the page carries a census, a
`PROSE_BUDGET` entry in `gates.py`, and a golden + tests.  The CLI,
manifest and gate pick the page up automatically.