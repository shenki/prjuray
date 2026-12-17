# Copyright 2020-2026 F4PGA Authors
# SPDX-License-Identifier: Apache-2.0
"""Tests for the DSP48E2 functional-model track (models/dsp48e2).

Stage 1 of the two-model design (feasibility study: ARCHITECTURE.md).
Four gates, no Vivado:

(a) port-surface consistency: every primitive-view pin of the DSP48E2
    line in build/meta/prims/UltraScalePlus.txt is present in
    models/dsp48e2/dsp48e2_func.v with matching direction/width (the
    `XIL_TIMING`-gated LOC parameter is deliberately dropped —
    placement, not bitstream configuration).
(b) param legality tables: the fixture-embedded legal value sets match
    the prims ``prop DSP48E2`` lines, and the mapping module's
    check_legality() implements the unisim 2020.1 attribute DRCs.
(c) rung-1 golden-diff: models/dsp48e2/tb/run_golden_diff.sh compares
    dsp48e2_func against the AMD XilinxUnisimLibrary DSP48E2.v
    (Apache-2.0, 2020.1 baseline) under Icarus — skipped when no
    simulator or no reference clone is present (repo convention: tests
    skip when the tool is absent).
(d) naming convention: the param2feature family->feature tables
    resolve against the build-tree segbits_dsp.db for the corpus-
    exercised pairs (build/ is read-only here).
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

import pytest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODEL_DIR = os.path.join(REPO_ROOT, 'models', 'dsp48e2')
MODEL_V = os.path.join(MODEL_DIR, 'dsp48e2_func.v')
RUNNER = os.path.join(MODEL_DIR, 'tb', 'run_golden_diff.sh')
PRIMS = os.path.join(REPO_ROOT, 'build', 'meta', 'prims',
                     'UltraScalePlus.txt')
needs_prims = pytest.mark.skipif(
    not os.path.isfile(PRIMS),
    reason='no build-tree prims dump (build/ absent)')
FIXTURES = os.path.join(MODEL_DIR, 'tests', 'fixtures')
MAPPING = os.path.join(MODEL_DIR, 'mapping')

sys.path.insert(0, os.path.join(FIXTURES))
sys.path.insert(0, MAPPING)

import dsp48e2_param_table as fixture  # noqa: E402
import param2feature as p2f  # noqa: E402


# ---------------------------------------------------------------------------
# parsing helpers
# ---------------------------------------------------------------------------

def _model_source():
    with open(MODEL_V) as f:
        return f.read()


def _module_header(src):
    """The parameter+port list of module dsp48e2_func."""
    start = src.index('module dsp48e2_func')
    return src[start:src.index(');', start)]


def _verilog_params(header):
    """Ordered parameter names of the model header."""
    params = header[:header.index(') (')]
    return re.findall(
        r'parameter\s+(?:integer\s+|\[[^\]]+\]\s*)?([A-Z_0-9]+)\s*=',
        params)


def _verilog_ports(header):
    """{name: (direction, width)} of the model header."""
    ports = header[header.index(') (') + 3:]
    out = {}
    for m in re.finditer(
            r'\b(output|input)\s*(\[[^\]]+\])?\s*([A-Z_0-9]+)', ports):
        direction, rng, name = m.group(1), m.group(2), m.group(3)
        width = 1
        if rng:
            hi, lo = rng[1:-1].split(':')
            width = abs(int(hi) - int(lo)) + 1
        out[name] = (direction, width)
    return out


def _prims_dsp48e2_line():
    with open(PRIMS) as f:
        for line in f:
            if line.startswith('prim DSP48E2 '):
                return line
    raise AssertionError('no prim DSP48E2 line in %s' % PRIMS)


def _prims_pins(line):
    """{pin: (direction, width)} from the primitive-view line."""
    pins = {}
    for tok in line.split():
        m = re.match(r'(IN|OUT):([A-Z_0-9]+)(?:\[(\d+)\])?$', tok)
        if not m:
            continue
        direction, pin, bit = m.groups()
        direction = 'input' if direction == 'IN' else 'output'
        width = pins.get(pin, (direction, 1))[1]
        if bit is not None:
            width = max(width, int(bit) + 1)
        pins[pin] = (direction, width)
    return pins


def _prims_props():
    """{param: ('LIST', [values]) | ('RANGE', raw)} for DSP48E2."""
    props = {}
    with open(PRIMS) as f:
        for line in f:
            m = re.match(r'prop DSP48E2 ([A-Z_0-9]+) ', line)
            if not m:
                continue
            name = m.group(1)
            fields = _brace_fields(line[m.end():])
            if len(fields) >= 2:
                props[name] = _encode_domain(fields[1])
    return props


def _prims_defaults():
    """{param: default-value string | None} from the prop lines' FIRST
    brace field (empty field = no prims default: the vector params)."""
    defaults = {}
    with open(PRIMS) as f:
        for line in f:
            m = re.match(r'prop DSP48E2 ([A-Z_0-9]+) ', line)
            if not m:
                continue
            fields = _brace_fields(line[m.end():])
            if fields:
                defaults[m.group(1)] = fields[0].strip() or None
    return defaults


def _brace_fields(text):
    """First two brace-delimited fields of a prop line's tail."""
    fields = []
    i = 0
    while i < len(text) and len(fields) < 2:
        if text[i] != '{':
            i += 1
            continue
        depth = 0
        j = i
        while j < len(text):
            if text[j] == '{':
                depth += 1
            elif text[j] == '}':
                depth -= 1
                if depth == 0:
                    break
            j += 1
        fields.append(text[i + 1:j])
        i = j + 1
    return fields


def _encode_domain(field):
    inner = field.strip()
    if inner.startswith('{') and inner.endswith('}'):
        inner = inner[1:-1].strip()
    if ' to ' in inner:
        return ('RANGE', inner)
    if not inner:
        return ('EMPTY', None)
    return ('LIST', inner.split())


# ---------------------------------------------------------------------------
# (a) port-surface consistency vs the primitive view
# ---------------------------------------------------------------------------

@needs_prims
def test_port_surface_matches_prims():
    pins = _prims_pins(_prims_dsp48e2_line())
    header = _module_header(_model_source())
    ports = _verilog_ports(header)
    # every primitive-view pin present with matching direction/width
    missing = sorted(set(pins) - set(ports))
    assert not missing, 'model is missing primitive pins: %s' % missing
    mismatched = [p for p in sorted(set(pins) & set(ports))
                  if pins[p] != ports[p]]
    assert not mismatched, (
        'direction/width mismatch vs prims: %s' %
        [(p, pins[p], ports[p]) for p in mismatched])
    # and nothing extra (the surface is exactly the primitive view)
    extra = sorted(set(ports) - set(pins))
    assert not extra, 'model has pins outside the primitive view: %s' \
        % extra
    assert len(ports) == 50  # 12 outputs + 38 inputs


def test_loc_parameter_dropped():
    """The unisim XIL_TIMING-gated LOC parameter is placement, not
    bitstream configuration — deliberately absent (skeleton decision)."""
    header = _module_header(_model_source())
    params = _verilog_params(header)
    assert 'LOC' not in params


def test_parameter_surface_is_46():
    """The model carries the full unisim 2020.1 parameter surface.

    The feasibility prose says "39 params"; the true count on disk
    (unisim surface AND corpus nl_cell property dicts) is 46 — pinned
    here so a later surface edit cannot silently shrink it."""
    params = _verilog_params(_module_header(_model_source()))
    assert len(params) == 46, params
    assert set(params) == set(fixture.LEGAL_VALUES)
    # order matches the unisim declaration order (first/last anchor)
    assert params[0] == 'ACASCREG'
    assert params[-1] == 'XORSIMD'


# ---------------------------------------------------------------------------
# (b) param legality tables
# ---------------------------------------------------------------------------

@needs_prims
def test_legality_fixture_matches_prims_props():
    props = _prims_props()
    checked = 0
    for name, domain in fixture.LEGAL_VALUES.items():
        assert name in props, 'no prims prop line for %s' % name
        prims_dom = props[name]
        if prims_dom[0] == 'LIST':
            assert isinstance(domain, list), name
            assert sorted(domain) == sorted(prims_dom[1]), name
        elif prims_dom[0] == 'RANGE':
            assert isinstance(domain, str) \
                and domain.startswith('RANGE:'), name
            assert domain == 'RANGE:' + prims_dom[1], name
        checked += 1
    assert checked == 46


@needs_prims
def test_legality_fixture_defaults():
    """DEFAULT_VALUES carry the actual prims default values (not just
    well-typed placeholders), and the mapping module's UNISIM_DEFAULTS
    table — check_legality's missing-key resolution — agrees with it."""
    prims_defaults = _prims_defaults()
    for name, domain in fixture.DEFAULT_VALUES.items():
        # defaults are scalar enumerations in the prims file
        assert isinstance(domain, list) and len(domain) == 1, name
        assert prims_defaults.get(name) == domain[0], (
            '%s: prims default %r != fixture %r'
            % (name, prims_defaults.get(name), domain[0]))
    # the prims default column is empty exactly for the 15 vector
    # IS_*_INVERTED params (the model's parameter default is the reset
    # value); they are deliberately absent from DEFAULT_VALUES
    undef = sorted(set(fixture.LEGAL_VALUES) - set(fixture.DEFAULT_VALUES))
    assert len(undef) == 15, undef
    assert all(n.startswith('IS_') and n.endswith('_INVERTED')
               for n in undef), undef
    for n in undef:
        assert prims_defaults.get(n) is None, n
    # the mapping module's unisim defaults table (the shared legality
    # oracle's missing-key resolution) matches the fixture exactly
    assert {k: v[0] for k, v in fixture.DEFAULT_VALUES.items()} \
        == p2f.UNISIM_DEFAULTS


def test_check_legality_unisim_drcs():
    """check_legality() mirrors the unisim 2020.1 attribute DRCs."""
    base = dict(AREG='1', ACASCREG='1', BREG='1', BCASCREG='1',
                USE_MULT='MULTIPLY', MREG='1')
    assert p2f.check_legality(base) == []
    # cascade pair rules
    assert p2f.check_legality(dict(base, AREG='1', ACASCREG='2'))
    assert p2f.check_legality(dict(base, AREG='2', ACASCREG='0'))
    assert p2f.check_legality(dict(base, BREG='0', BCASCREG='1'))
    # USE_MULT=NONE requires MREG=0
    errs = p2f.check_legality(dict(base, USE_MULT='NONE', MREG='1'))
    assert any('MREG' in e for e in errs)
    assert p2f.check_legality(
        dict(base, USE_MULT='NONE', MREG='0')) == []
    # value domains
    assert p2f.check_legality(dict(base, AMULTSEL='B'))
    assert p2f.check_legality(dict(base, USE_SIMD='ONE32'))
    assert not p2f.check_legality(dict(base, AMULTSEL='AD'))


def test_check_legality_partial_dicts():
    """Missing keys resolve to their unisim 2020.1 defaults BEFORE the
    DRC rules evaluate (the predicate's docstring contract: every
    missing key takes its `parameter ... = ...` default, as unisim
    elaboration does)."""
    # all-defaults direction: unisim defaults are (AREG,ACASCREG)=
    # (1,1), (BREG,BCASCREG)=(1,1), USE_MULT=MULTIPLY, MREG=1 -> legal
    assert p2f.check_legality({}) == []
    # missing key that completes an illegal combination: AREG=0 given,
    # ACASCREG missing -> default 1 -> pair (0,1) is illegal
    errs = p2f.check_legality({'AREG': '0'})
    assert errs and any('AREG/ACASCREG' in e for e in errs), errs
    # B-side mirror: BCASCREG=2 given, BREG missing -> default 1 ->
    # pair (1,2) is illegal
    errs = p2f.check_legality({'BCASCREG': '2'})
    assert errs and any('BREG/BCASCREG' in e for e in errs), errs
    # the reviewer's case: USE_MULT=NONE with MREG missing -> the
    # unisim default MREG=1 fires the -6 DRC
    errs = p2f.check_legality({'USE_MULT': 'NONE'})
    assert any('MREG' in e for e in errs), errs
    # ... and the same partial dict made legal by the explicit MREG
    assert p2f.check_legality({'USE_MULT': 'NONE', 'MREG': '0'}) == []
    # defaulted keys never produce false positives (MREG=0 is in its
    # domain; USE_MULT keeps its MULTIPLY default)
    assert p2f.check_legality({'MREG': '0'}) == []


def test_table_covers_all_cell_params():
    """Every one of the 46 cell params has a family-table entry."""
    for name in p2f.DSP_PARAMS:
        fams = p2f.PARAM_FAMILY.get(name)
        assert fams, 'no PARAM_FAMILY entry for %s' % name
        found = any(name in p2f.FAMILIES.get(f, {}) for f in fams)
        assert found, 'no FAMILIES entry for %s in %s' % (name, fams)


# ---------------------------------------------------------------------------
# (c) rung-1 golden-diff vs AMD unisim 2020.1 (skipif-guarded)
# ---------------------------------------------------------------------------

UNISIM_DEFAULT = ('/tmp/opencode/priorart/unisimlib/verilog/src/'
                  'unisims')


def _find_iverilog():
    for cand in (os.environ.get('IVERILog'),
                 os.environ.get('ICARUS_BIN'),
                 shutil.which('iverilog')):
        if cand and os.path.exists(cand):
            return cand
    return None


def _unisim_dir():
    d = os.environ.get('UNISIM_DIR', UNISIM_DEFAULT)
    if (os.path.isfile(os.path.join(d, 'DSP48E2.v'))
            and os.path.isfile(os.path.join(d, '..', 'glbl.v'))):
        return d
    return None


def test_golden_diff_vs_unisim():
    """Rung 1: every output port, every cycle, 4-state equality vs the
    Apache-2.0 unisim DSP48E2.v (2020.1 baseline)."""
    iverilog = _find_iverilog()
    unisim = _unisim_dir()
    if iverilog is None or unisim is None:
        pytest.skip('golden-diff needs iverilog (IVERILog/ICARUS_BIN/'
                    'PATH) and the unisim 2020.1 clone (UNISIM_DIR); '
                    'iverilog=%r unisim=%r' % (iverilog, unisim))
    work = tempfile.mkdtemp(prefix='dsp48golden_')
    env = dict(os.environ, IVERILog=iverilog, UNISIM_DIR=unisim,
               GOLDEN_WORK=work)
    proc = subprocess.run(
        ['bash', RUNNER], env=env, capture_output=True, text=True,
        timeout=1800)
    out = proc.stdout + proc.stderr
    if proc.returncode == 2:
        pytest.skip('runner reported tooling gap: %s'
                    % out.strip().splitlines()[-1:])
    assert proc.returncode == 0, out[-4000:]
    m = re.search(r'golden-diff: (\d+) pass, (\d+) fail', proc.stdout)
    assert m, out[-4000:]
    assert m.group(2) == '0', out[-4000:]
    # the per-case GOLDEN_PASS markers live in the runner's work logs;
    # the negative guard cases pass via the model's legality-gate
    # message instead
    npass = sum(1 for f in os.listdir(work)
                if f.startswith('log_')
                and ('GOLDEN_PASS' in open(os.path.join(work, f)
                                           ).read()
                     or 'dsp48e2_func:' in open(os.path.join(work, f)
                                                ).read()))
    assert npass == int(m.group(1)), \
        'GOLDEN_PASS markers (%d) != summary pass count (%s)' \
        % (npass, m.group(1))


# ---------------------------------------------------------------------------
# (d) naming convention: tables resolve against the build-tree DB
# ---------------------------------------------------------------------------

def _db_paths():
    """Every build-tree segbits_dsp.db present (read-only).  The
    resolution gate uses their union — db-small alone under-names the
    inversion vectors (positions only get DB names when a corpus site
    exercised them; db-union is the superset)."""
    out = []
    for sub in ('db-small', 'db-large', 'db-union'):
        p = os.path.join(REPO_ROOT, 'build', sub, 'UltraScalePlus',
                         'segbits_dsp.db')
        if os.path.isfile(p):
            out.append(p)
    return out


def _db_tails():
    tails = set()
    for p in _db_paths():
        with open(p) as f:
            for line in f:
                tok = line.split(' ', 1)[0]
                if not tok:
                    continue
                parts = tok.split('.')
                if len(parts) >= 4:
                    tails.add('.'.join(parts[2:]))
    return tails


def _resolves(tails, family, feature):
    tail = '%s.%s' % (family, feature)
    return any(t == tail or t.startswith(tail + '=')
               or t.startswith(tail + '[') for t in tails)


def test_corpus_pairs_resolve_in_db():
    """Every corpus-exercised (family, feature) pair names a DB
    feature — via the direct family or the documented cfg->DB-family
    remap — except the recorded EN_SCAN gap."""
    if not _db_paths():
        pytest.skip('no build-tree segbits_dsp.db (build/ absent)')
    tails = _db_tails()
    unresolved = []
    for pair in fixture.CORPUS_PAIRS:
        family, feature = pair.split('.', 1)
        if '%s.%s' % (family, feature) in p2f.DB_UNNAMED_PAIRS:
            continue
        fam = p2f.CFG_TO_DB_FAMILY.get((family, feature), family)
        if not _resolves(tails, fam, feature):
            unresolved.append(pair)
    assert not unresolved, (
        'corpus pairs without a DB name: %s' % unresolved)


def test_table_features_resolve_in_db():
    """The reverse direction: no FAMILIES entry claims a feature name
    the DB does not know (EN_SCAN excepted — unexercised beyond its
    NO_SCAN default)."""
    if not _db_paths():
        pytest.skip('no build-tree segbits_dsp.db (build/ absent)')
    tails = _db_tails()
    bogus = []
    for family, table in p2f.FAMILIES.items():
        for feature in table:
            key = '%s.%s' % (family, feature)
            if key in p2f.DB_UNNAMED_PAIRS or key in p2f.TABLE_DB_GAPS:
                continue
            if not _resolves(tails, family, feature):
                bogus.append(key)
    assert not bogus, 'table entries unknown to the DB: %s' % bogus


def test_corpus_pair_coverage_by_table():
    """The tables cover every exercised pair (directly or via the
    cfg->DB remap) — the "happy alignment" gate of ARCHITECTURE.md
    §3.4, minus the recorded EN_SCAN gap."""
    uncovered = []
    for pair in fixture.CORPUS_PAIRS:
        family, feature = pair.split('.', 1)
        if '%s.%s' % (family, feature) in p2f.DB_UNNAMED_PAIRS:
            continue
        fam = p2f.CFG_TO_DB_FAMILY.get((family, feature), family)
        if feature not in p2f.FAMILIES.get(fam, {}):
            uncovered.append(pair)
    assert not uncovered, 'exercised pairs without a table entry: %s' \
        % uncovered


def test_no_isc_contamination():
    """License hygiene: every track file carries the repo's Copyright
    (F4PGA Authors) + Apache-2.0 SPDX headers and no ISC license text
    (repo convention; attributive mentions of ISC prior art are fine,
    license boilerplate is not)."""
    bad = []
    for root, _dirs, files in os.walk(MODEL_DIR):
        for name in files:
            if not name.endswith(('.v', '.py', '.sh')):
                continue
            path = os.path.join(root, name)
            with open(path, errors='replace') as f:
                text = f.read()
            if not re.search(r'Copyright \d{4}-\d{4} F4PGA Authors',
                             text):
                bad.append(path + ' (missing F4PGA Authors header)')
            if 'SPDX-License-Identifier: Apache-2.0' not in text:
                bad.append(path + ' (missing SPDX)')
            if re.search(r'INTERNET SYSTEMS CONSORTIUM|PERMISSION TO '
                         r'USE, COPY', text, re.IGNORECASE):
                bad.append(path + ' (ISC license text)')
    assert not bad, bad