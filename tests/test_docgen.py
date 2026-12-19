# Copyright 2020-2026 F4PGA Authors
# SPDX-License-Identifier: Apache-2.0
"""Hermetic docgen tests — synthetic DB fixtures -> expected RST.

No Vivado, no network: every input is a fixture built under
``tmp_path`` (the one exception is the published↔db-union equivalence
test, which is ``skipif``-gated on the real trees being present).

Golden discipline: ``tests/golden/dsp48e2.rst`` pins the fixture
render byte-for-byte; after an intentional renderer change regenerate
it with ``DOCGEN_UPDATE=1 py.test tests/test_docgen.py`` so the diff
is a reviewed change (the prose-budget test pins the slot count).
"""
import importlib.util
import json
import os
import shutil

import pytest

from docgen import census as census_mod
from docgen import dsp48e2, gates
from docgen.inputs import (load_segbits, load_tile_census,
                           load_tile_sites, resolve_segbits)
from docgen.run_docgen import build_context, main as run_main

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# The drift gate shells out to `git diff --no-index`; every CI
# checkout has git, bare containers may not.
needs_git = pytest.mark.skipif(shutil.which("git") is None,
                                reason="git binary required for the "
                                       "drift gate")

# --- fixture contents (synthetic; the real tree is never read) -------

SEGBITS = """\
DSP.DSP48E2_X0Y0.CLK.IS_CLK_INVERTED[0]=0 04_040
DSP.DSP48E2_X0Y0.DSP_ALU.AREG=2 04_017 04_018 !04_019
DSP.DSP48E2_X0Y0.DSP_ALU.AREG=0 05_001
DSP.DSP48E2_X0Y0.DSP_ALU.IS_OPMODE_INVERTED[7]=1 01_117
DSP.DSP48E2_X0Y0.DSP_MULTIPLIER.AMULTSEL=A&\
DSP48E2_X0Y0.DSP_MULTIPLIER.BMULTSEL=B 04_083
DSP.DSP48E2_X0Y0.DSP_OUTPUT.PREG=1 06_033
DSP.DSP48E2_X0Y0.RSTA.RSTA_LEVEL=1 04_087
DSP.DSP48E2_X0Y0.RSTA.IS_RSTA_INVERTED[0]=0 04_087
DSP.DSP48E2_X0Y1.PIN.CEP=VCC 04_100
DSP.DSP48E2_X0Y0.ALUMODE0INV.SP.D.O 01_021 01_069
"""

# The tiles TSV deliberately mixes instance names and types (name !=
# type column) — the F2 regression: a census keyed on the name column
# would return 0 for every type lookup.
TILES_TSV = """\
part testdie-ffva676-1-e testdie testgroup
tile DSP_X0Y94 DSP 68 5 X0Y3 DSP48E2_X0Y0:DSP48E2,DSP48E2_X0Y1:DSP48E2 3 4
tile DSP_X0Y95 DSP 70 5 X0Y3 DSP48E2_X0Y0:DSP48E2,DSP48E2_X0Y1:DSP48E2 3 4
tile CLEL_R_X17Y100 CLEL_R 10 0 - - -1 -1
"""

PRIMS = """\
prim DSP48E2 ARITHMETIC DSP OUT:PCOUT[47] OUT:P[47] OUT:OVERFLOW \
IN:A[29] IN:B[17] IN:CLK IN:RSTA IN:CEA1 IN:OPMODE[8]
prop DSP48E2 AREG {1} {0 1 2}
prop DSP48E2 IS_CLK_INVERTED {} {1 0}
prop DSP48E2 PREG {1} {0 1}
prop DSP48E2 BLOCK_SYNTH.STRATEGY {DEFAULT} {DEFAULT AREA_OPTIMIZED}
"""

TILEGRID = {
    "DSP_X0Y94": {"site": "DSP48E2"},
    "DSP_X0Y95": {"site": "DSP48E2"},
    "CLEL_R_X17Y100": {"site": "SLICE"},
}

# Miniature param2feature stand-in — same interface the renderer
# imports (FAMILIES / PARAM_FAMILY / DSP_PARAMS / UNISIM_DEFAULTS /
# OPTION_ALIASES / option_name / LOW_OPTIONS), tiny data.
P2F = '''\
"""Synthetic oracle stand-in (test fixture)."""
FAMILIES = {
    "CLK": {"IS_CLK_INVERTED": ("IS_CLK_INVERTED", (0, 1))},
    "DSP_ALU": {
        "AREG": ("AREG", (0, 1, 2)),
        "IS_OPMODE_INVERTED": ("IS_OPMODE_INVERTED", "VECTOR9"),
        # the real oracle names IS_CLK_INVERTED under BOTH CLK and
        # DSP_ALU (two spellings of one site-pip inversion); the
        # fixture mirrors that so OPTION_ALIASES has a real collapse
        "IS_CLK_INVERTED": ("IS_CLK_INVERTED", (0, 1)),
    },
    "DSP_MULTIPLIER": {
        "AMULTSEL": ("AMULTSEL", ("A", "AD")),
        "BMULTSEL": ("BMULTSEL", ("B", "AD")),
    },
    "DSP_OUTPUT": {"PREG": ("PREG", (0, 1))},
    "RSTA": {"IS_RSTA_INVERTED": ("IS_RSTA_INVERTED", (0, 1)),
             "RSTA_LEVEL": ("RSTA_LEVEL", (0, 1))},
}
PARAM_FAMILY = {
    "AREG": ("DSP_ALU",),
    "IS_CLK_INVERTED": ("CLK", "DSP_ALU"),
    "PREG": ("DSP_OUTPUT",),
    "IS_OPMODE_INVERTED": ("DSP_ALU",),
    "IS_RSTA_INVERTED": ("RSTA",),
    "AMULTSEL": ("DSP_MULTIPLIER",),
    "BMULTSEL": ("DSP_MULTIPLIER",),
}
DSP_PARAMS = ("AREG", "IS_CLK_INVERTED", "PREG", "IS_OPMODE_INVERTED",
              "IS_RSTA_INVERTED", "AMULTSEL", "BMULTSEL")
UNISIM_DEFAULTS = {"AREG": "1", "PREG": "1"}
OPTION_ALIASES = {
    ("DSP_ALU", "IS_CLK_INVERTED"): ("CLK", "IS_CLK_INVERTED"),
}


def option_name(family, feature):
    fam, feat = OPTION_ALIASES.get((family, feature), (family, feature))
    return "%s_%s" % (fam, feat)


LOW_OPTIONS = {}
for _fam, _table in FAMILIES.items():
    for _feat in _table:
        if (_fam, _feat) in OPTION_ALIASES:
            continue
        LOW_OPTIONS[option_name(_fam, _feat)] = (_fam, _feat)
'''

GOLDEN = os.path.join(REPO_ROOT, "tests", "golden", "dsp48e2.rst")


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)


def _write_json(path, obj):
    _write(path, json.dumps(obj, indent=1, sort_keys=True))


@pytest.fixture
def make_repo(tmp_path):
    """Factory: build a synthetic prjuray tree under tmp_path.  The
    published tree carries the (non-empty) DSP fill so the resolver
    exercises consume-when-published; ``segbits``/``tsv`` are
    overridable for the gate fixtures."""
    def _make(die="testdie", segbits=SEGBITS, tsv=TILES_TSV,
              published=True):
        repo = str(tmp_path / ("repo-%d" % len(os.listdir(str(tmp_path)))))
        pub = os.path.join(repo, "database",
                           "prjuray-db-ultrascaleplus")
        if published:
            _write(os.path.join(pub, "segbits_dsp.db"), segbits)
            _write(os.path.join(pub, "unexplained_dsp.txt"), "01_200\n")
        _write_json(os.path.join(pub, die, "tilegrid.json"), TILEGRID)
        _write(os.path.join(repo, "build", "meta", "prims",
                            "UltraScalePlus.txt"), PRIMS)
        _write(os.path.join(repo, "build", "meta", "tiles",
                            "%s.tsv" % die), tsv)
        _write(os.path.join(repo, "models", "dsp48e2", "mapping",
                            "param2feature.py"), P2F)
        return repo
    return _make


def _load_p2f(repo):
    path = os.path.join(repo, "models", "dsp48e2", "mapping",
                        "param2feature.py")
    spec = importlib.util.spec_from_file_location("p2f_fixture", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def render_repo(repo, die="testdie"):
    """Render the fixture page through the real pipeline (resolver +
    build_context + renderer)."""
    db = resolve_segbits(repo, "UltraScalePlus", "dsp")
    assert db is not None, "fixture repo must resolve a DB"
    db_path, db_label = db
    records = load_segbits(db_path, "DSP")
    ctx = build_context(repo, "UltraScalePlus", die, "dsp", "DSP48E2",
                        db_path, db_label, records)
    return "".join(l + "\n" for l in dsp48e2.render(ctx)), ctx


# ---------------------------------------------------------------- page


def test_deterministic(make_repo):
    repo = make_repo()
    a, _ = render_repo(repo)
    b, _ = render_repo(repo)
    assert a == b


def test_golden(make_repo):
    if os.environ.get("DOCGEN_UPDATE"):
        text, _ = render_repo(make_repo())
        _write(GOLDEN, text)
        pytest.skip("golden updated — review the diff, then re-run")
    if not os.path.exists(GOLDEN):
        pytest.skip("golden not generated yet (DOCGEN_UPDATE=1)")
    text, _ = render_repo(make_repo())
    with open(GOLDEN) as f:
        assert text == f.read()


def test_every_db_name_in_fasm_inventory(make_repo):
    # G6-1 core assertion, computed WITHOUT the renderer's own
    # db_fasm_line (a misspelling there must not pass this test —
    # review F10; the golden is the backstop for the rest).
    repo = make_repo()
    text, ctx = render_repo(repo)
    for rec in ctx["records"]:
        name = rec["name"]
        line = name.partition(".")[2]  # strip "<TYPE>." independently
        assert line in text, "missing FASM line for %s" % name


def test_fasm_round_trip(make_repo):
    # F6: the inventory must be valid 5A, not just string-equal to
    # the DB — every canonical line round-trips through the repo's
    # fasmnames parser/emitter (conftest puts generic/python on the
    # path).  Covers bracket, value and conjunction shapes.
    import fasmnames
    repo = make_repo()
    _, ctx = render_repo(repo)
    lines = fasmnames.canonical_lines(
        [dsp48e2.db_fasm_line(r["name"]) for r in ctx["records"]])
    assert lines, "fixture DB produced no canonical lines"
    for ln in lines:
        parsed = fasmnames.parse_line(ln)
        assert parsed is not None, "parse_line rejected %r" % ln
        assert fasmnames.emit_line(parsed) == ln, \
            "round-trip changed %r" % ln


def test_every_param_gets_a_table_row(make_repo):
    repo = make_repo()
    text, ctx = render_repo(repo)
    for p in ctx["param2feature"].DSP_PARAMS:
        assert "``%s``" % p in text, "param %s has no row" % p


def test_prose_slots_marked(make_repo):
    # The renderer must leave exactly the designed number of
    # TODO(prose) slots; a slot disappearing silently would mean
    # generated prose crept in (or a section was dropped).
    text, _ = render_repo(make_repo())
    assert text.count(".. TODO(prose):") == 6


def test_config_bit_row_for_fixture_values(make_repo):
    text, _ = render_repo(make_repo())
    assert "``AREG``" in text
    assert "``0`` / ``2``" in text   # both values seen
    assert "04_017" in text          # a real bit sample


def test_unexplained_reported(make_repo):
    text, _ = render_repo(make_repo())
    assert "1 (``unexplained_dsp.txt``)" in text


def test_sitepip_family_key(make_repo):
    # F7: a 5-part site-pip name keys the family on the inverter and
    # keeps the whole pip path as the feature (not family
    # ALUMODE0INV.SP.D / feature O).
    repo = make_repo()
    db = resolve_segbits(repo, "UltraScalePlus", "dsp")[0]
    recs = {r["name"]: r for r in load_segbits(db, "DSP")}
    pip = "DSP.DSP48E2_X0Y0.ALUMODE0INV.SP.D.O"
    assert recs[pip]["path"] == "ALUMODE0INV"
    assert recs[pip]["feature"] == "SP.D.O"


def test_conjunctive_is_atomic_and_grouped(make_repo):
    # ``&``-conjunction names are atomic: verbatim in the FASM
    # inventory, grouped under the FIRST conjunct's family.
    repo = make_repo()
    text, ctx = render_repo(repo)
    conj = [r for r in ctx["records"] if "&" in r["name"]]
    assert len(conj) == 1
    rec = conj[0]
    assert rec["path"] == "DSP_MULTIPLIER"
    full = dsp48e2.db_fasm_line(rec["name"])
    assert full in text


def test_option_surface_section(make_repo):
    # The Stage-2 option table renders LOW_OPTIONS via option_name:
    # every option present, alias spellings collapsed.
    repo = make_repo()
    text, ctx = render_repo(repo)
    p2f = ctx["param2feature"]
    assert "Low-model option surface (Stage 2)" in text
    for opt in p2f.LOW_OPTIONS:
        assert "``%s``" % opt in text
    # the aliased spelling collapses to its canonical option
    assert "``CLK_IS_CLK_INVERTED``" in text
    assert "``DSP_ALU_IS_CLK_INVERTED``" not in text


# ---------------------------------------------------------------- census


def test_census_loader_keys_on_type(make_repo):
    # F2 regression: the census keys on the TSV *type* column, never
    # the instance name (name != type in the fixture).
    repo = make_repo()
    cen = load_tile_census(repo, "testdie")
    assert cen == {"DSP": 2, "CLEL_R": 1}
    assert "DSP_X0Y94" not in cen
    assert cen["DSP"] == 2


def test_census_sites(make_repo):
    repo = make_repo()
    assert load_tile_sites(repo, "testdie", "DSP48E2") == 4


def test_census_rows_reconciled(make_repo):
    # The page prints the reconciled single-count discipline: one
    # tile row attributed to BOTH agreeing sources, live site count,
    # and — for a die without reconciled reference data — no
    # enablement rows and no footnote.
    text, _ = render_repo(make_repo())
    assert ("DSP tiles in die ``testdie`` (tilegrid = tiles TSV, "
            "type-exact)\n     - 2") in text
    assert ("DSP48E2 sites in die (TSV site column; 2 per DSP tile)"
            "\n     - 4") in text
    assert "sites enabled" not in text
    assert "1,007" not in text


def test_enablement_rows_render_for_reconciled_die(make_repo):
    # With the reconciled die, the DS890 enablement rows and the
    # prefix-trap footnote render (fixture counts stay synthetic —
    # this pins the row format, the constants test pins the data).
    text, _ = render_repo(make_repo(die="xcku3p"), die="xcku3p")
    assert "``xcku5p`` (all parts)\n     - 1,824 (100%)" in text
    assert "``xcku3p`` (all parts)\n     - 1,368 (75%)" in text
    assert "1,007" in text  # the prefix-trap footnote


def test_reconciled_constants_pin_ds890():
    # The reconciled census numbers (tilegrid == TSV type-exact;
    # DS890 v4.1.1 Table 7 == Vivado DSP part property; slice ==
    # DSP48E2 site).  A change here is a reviewed census change.
    ref = census_mod.RECONCILED["xcku3p"]
    assert ref["tiles"] == 912
    assert ref["sites_per_tile"] == 2
    assert ref["sites"] == 1824 == ref["tiles"] * ref["sites_per_tile"]
    assert ref["enabled"] == (("xcku5p", 1824), ("xcku3p", 1368))
    assert max(n for _, n in ref["enabled"]) == ref["sites"]
    note = census_mod.DIE_NOTE["xcku3p"]
    for needle in ("912", "1,824", "1,007", "1,368", "75%",
                   "DSP_RBRK", "prefix grep"):
        assert needle in note


def test_census_cross_check_gate(make_repo, tmp_path):
    # G6-8 on a 912-tile synthetic die: the reconciled counts pass,
    # and a one-tile TSV disagreement fails the gate.
    n = 912
    grid = {"DSP_X%dY%d" % (i, i): {"bits": []} for i in range(n)}
    rows = ["part xcku3p-ffva676-1-e xcku3p kintexuplus"]
    rows += ["tile DSP_X%dY%d DSP 0 0 X0Y0 "
             "DSP48E2_X0Y0:DSP48E2,DSP48E2_X0Y1:DSP48E2 0 0"
             % (i, i) for i in range(n)]
    repo = str(tmp_path / "bigdie")
    pub = os.path.join(repo, "database", "prjuray-db-ultrascaleplus")
    _write_json(os.path.join(pub, "xcku3p", "tilegrid.json"), grid)
    _write(os.path.join(repo, "build", "meta", "tiles",
                        "xcku3p.tsv"), "\n".join(rows) + "\n")
    status, detail = gates.g6_8_census(repo, "xcku3p")
    assert status == gates.PASS, detail
    # drop one TSV tile -> sources disagree -> gate fires
    _write(os.path.join(repo, "build", "meta", "tiles",
                        "xcku3p.tsv"),
           "\n".join(rows[:-1]) + "\n")
    status, detail = gates.g6_8_census(repo, "xcku3p")
    assert status == gates.FAIL
    assert "type-exact" in detail


def test_published_dbunion_equivalence():
    # LIVE (skipif-gated): the published tree and the db-union mirror
    # are byte-identical, and because the page records resolved
    # inputs by content hash, regeneration produces the SAME
    # committed RST from either input path (the G6-4 equivalence
    # premise the caller asked to pin).
    pub = os.path.join(REPO_ROOT, "database",
                       "prjuray-db-ultrascaleplus", "segbits_dsp.db")
    uni = os.path.join(REPO_ROOT, "build", "db-union", "UltraScalePlus",
                       "segbits_dsp.db")
    need = [pub, uni,
            os.path.join(REPO_ROOT, "build", "meta", "prims",
                         "UltraScalePlus.txt"),
            os.path.join(REPO_ROOT, "build", "meta", "tiles",
                         "xcku3p.tsv")]
    if not all(os.path.exists(p) and os.path.getsize(p) > 0
               for p in need):
        pytest.skip("live trees absent (published DB or build trees)")
    from docgen import inputs
    with open(pub, "rb") as f1, open(uni, "rb") as f2:
        assert f1.read() == f2.read(), \
            "published and db-union DSP fills diverged — the " \
            "equivalence premise no longer holds"
    saved_db = inputs.DB_CANDIDATES
    saved_tg = inputs.TILEGRID_CANDIDATES
    try:
        a, _ = render_repo(REPO_ROOT, die="xcku3p")
        inputs.DB_CANDIDATES = [
            ("build/db-union/{arch}/segbits_{tile}.db", "db-union")]
        inputs.TILEGRID_CANDIDATES = [
            "build/db-union/{arch}/{die}/tilegrid.json"]
        b, _ = render_repo(REPO_ROOT, die="xcku3p")
    finally:
        inputs.DB_CANDIDATES = saved_db
        inputs.TILEGRID_CANDIDATES = saved_tg
    assert a == b, "equivalent trees rendered different pages"


def test_resolver_prefers_published_over_build_trees(make_repo):
    # Precedence pin for the published-first contract (G6-4 consume
    # mode): when both trees can render, the published tree must win
    # even though a build tree would resolve identically today.  The
    # build-tree copy carries an extra line, so a swapped candidate
    # order fails on the label and the path, not just the label.
    repo = make_repo()
    _write(os.path.join(repo, "build", "db-union", "UltraScalePlus",
                        "segbits_dsp.db"),
           SEGBITS + "DSP.DSP48E2_X0Y0.DSP_OUTPUT.PREG=0 06_099\n")
    path, label = resolve_segbits(repo, "UltraScalePlus", "dsp")
    assert label == "published database"
    assert os.path.normpath(path).startswith(
        os.path.join(repo, "database"))


# ---------------------------------------------------------------- gates


def _fixture_records(make_repo):
    repo = make_repo()
    db = resolve_segbits(repo, "UltraScalePlus", "dsp")[0]
    return repo, load_segbits(db, "DSP")


def test_gate_value_domains(make_repo):
    repo, records = _fixture_records(make_repo)
    p2f = _load_p2f(repo)
    text, _ = render_repo(repo)
    # fixture page + fixture DB agree; the PIN tie is a recorded
    # domain extension (outside the param oracle), not a failure
    status, detail = gates.g6_3_value_domains(records, p2f)
    assert status == gates.PASS, detail
    assert "domain-extension" in detail
    # a value outside the oracle domain fails the gate
    bad = records + load_segbits_str(SEGBITS +
                                     "DSP.DSP48E2_X0Y0.DSP_ALU."
                                     "AREG=7 05_002\n")
    status, detail = gates.g6_3_value_domains(bad, p2f)
    assert status == gates.FAIL and "AREG=7" in detail
    # a valued feature unknown under a KNOWN family is drift
    weird = load_segbits_str(SEGBITS +
                             "DSP.DSP48E2_X0Y0.DSP_ALU.FOO=1 05_003\n")
    status, detail = gates.g6_3_value_domains(weird, p2f)
    assert status == gates.FAIL and "FOO" in detail


def load_segbits_str(text):
    """Parse segbits text without a file (gate fixtures)."""
    import tempfile
    with tempfile.NamedTemporaryFile("w", suffix=".db",
                                     delete=False) as f:
        f.write(text)
        path = f.name
    try:
        return load_segbits(path, "DSP")
    finally:
        os.unlink(path)


def test_gate_name_resolution(make_repo):
    repo, records = _fixture_records(make_repo)
    import fasmnames
    text, _ = render_repo(repo)
    status, detail = gates.g6_1_name_resolution(text, records,
                                                fasmnames)
    assert status == gates.PASS, detail
    status, _ = gates.g6_1_name_resolution(text + "\n", records[:1],
                                           fasmnames)
    assert status == gates.PASS  # single record still resolves
    broken = text.replace("DSP48E2_X0Y0.DSP_ALU.AREG=2", "XX")
    status, detail = gates.g6_1_name_resolution(broken, records,
                                                fasmnames)
    assert status == gates.FAIL and "missing" in detail
    # no DB -> explicit skip record, never a vacuous pass
    status, detail = gates.g6_1_name_resolution(text, [], fasmnames)
    assert status == gates.SKIP


def test_gate_prose_budget(make_repo):
    text, _ = render_repo(make_repo())
    key = "primitives/dsp48e2.rst"
    status, _ = gates.g6_6_prose_budget(text, key)
    assert status == gates.PASS
    status, _ = gates.g6_6_prose_budget(text + "\n.. TODO(prose): x",
                                        key)
    assert status == gates.FAIL  # 7 > budget 6
    shrunk = text.replace(".. TODO(prose): per-row citation audit: "
                          "confirm each table/figure number ", "")
    status, detail = gates.g6_6_prose_budget(shrunk, key)
    assert status == gates.PASS and "shrunk" in detail


@needs_git
def test_gate_drift_contract(make_repo, tmp_path):
    # G6-4 hermetic: consume the published tree when it renders
    # (PASS on a clean tree, FAIL on tampered committed RST); SKIP
    # with a record when no tree can render; SKIP when the tree is
    # incomplete.  Never SystemExit.
    repo = make_repo()
    docs = os.path.join(repo, "docs", "primitives")
    os.makedirs(docs, exist_ok=True)
    text, _ = render_repo(repo)
    _write(os.path.join(docs, "dsp48e2.rst"), text)
    status, detail = gates.g6_4_drift(repo, "UltraScalePlus", "testdie")
    assert status == gates.PASS, detail
    assert "consume" in detail
    with open(os.path.join(docs, "dsp48e2.rst"), "a") as f:
        f.write("hand edit\n")
    status, detail = gates.g6_4_drift(repo, "UltraScalePlus", "testdie")
    assert status == gates.FAIL, detail
    # no DB anywhere -> skip record
    empty = make_repo(published=False)
    status, detail = gates.g6_4_drift(empty, "UltraScalePlus",
                                      "testdie")
    assert status == gates.SKIP and "publish PR" in detail
    # DB present but inputs incomplete -> skip record
    partial = make_repo()
    os.unlink(os.path.join(partial, "build", "meta", "prims",
                           "UltraScalePlus.txt"))
    status, detail = gates.g6_4_drift(partial, "UltraScalePlus",
                                      "testdie")
    assert status == gates.SKIP and "incomplete" in detail


def test_cli_manifest_lifecycle(make_repo, tmp_path, capsys):
    # write -> skip -> input-hash-change -> regen -> --force
    repo = make_repo()
    out = str(tmp_path / "out")
    manifest = str(tmp_path / "manifest.json")
    argv = ["--repo", repo, "--out", out, "--manifest", manifest,
            "--die", "testdie"]
    assert run_main(argv) == 0
    page = os.path.join(out, "dsp48e2.rst")
    assert os.path.exists(page) and os.path.exists(manifest)
    # second run: up-to-date skip (proven by deleting the page)
    os.unlink(page)
    assert run_main(argv) == 0
    capsys.readouterr()
    assert not os.path.exists(page), "skip must not rewrite"
    with open(manifest) as f:
        man = json.load(f)
    assert man["pages"]["primitives/dsp48e2.rst"]["inputs"]
    assert man["trees"]["primitives/dsp48e2.rst"]["label"] == \
        "published database"
    # --force regenerates even when up-to-date
    assert run_main(argv + ["--force"]) == 0
    assert os.path.exists(page)
    # an input hash change triggers regeneration
    os.unlink(page)
    db = resolve_segbits(repo, "UltraScalePlus", "dsp")[0]
    with open(db, "a") as f:
        f.write("DSP.DSP48E2_X0Y0.DSP_OUTPUT.PREG=0 06_034\n")
    assert run_main(argv) == 0
    assert os.path.exists(page), "hash change must regenerate"
    with open(page) as f:
        assert "PREG=0" in f.read()
    capsys.readouterr()


def test_cli_no_db_errors(make_repo, tmp_path):
    repo = make_repo(published=False)
    argv = ["--repo", repo, "--out", str(tmp_path / "out2"),
            "--manifest", str(tmp_path / "m2.json"),
            "--die", "testdie"]
    assert run_main(argv) == 2


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-v"]))