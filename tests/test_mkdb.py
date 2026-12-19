# Copyright 2020-2026 F4PGA Authors
# SPDX-License-Identifier: Apache-2.0
"""Tests for the mkdb greedy cover's naming (generic/python/mkdb.py).

Hermetic: synthetic corpora only -- no real DB, no design tree, no
Vivado.  Covers the corpus-composition naming stabilization:

* conjunction operand order is canonical (lexicographic), so the same
  operand set keeps one name across corpus compositions (the union run
  renamed BMULTSEL=B&AMULTSEL=A to AMULTSEL=A&BMULTSEL=B because the
  pair-candidate order follows within-target counts),
* cover selection is presentation-order (shuffle) independent and
  PYTHONHASHSEED independent,
* gain ties break by feature_order, the documented preference rule
  (value-less ``CFG[i]`` before ``CFG[i]=0``, ``=0`` before ``=1``),
* the segbits/defaults/counts/unexplained line grammar is unchanged.
"""
import os
import random
import subprocess
import sys

import mkdb

BIT = '00_001'


def _write(tmp_path, res, tt='T'):
    """write_db() into tmp_path; returns the four output files."""
    out = str(tmp_path)
    mkdb.write_db(out, tt, 0, res)
    suffix = tt.lower()
    texts = {}
    for name in (f'segbits_{suffix}.db', f'defaults_{suffix}.db',
                 f'counts_{suffix}.txt', f'unexplained_{suffix}.txt'):
        with open(os.path.join(out, name)) as f:
            texts[name] = f.read()
    return texts


# ------------------------------------------------- conjunction order

# A pair-cover corpus (mirrors the DSP AMULTSEL/BMULTSEL case):
#   b is set in 36 of 48 samples (p = 0.75, so named features need
#   nf >= 25 to pass the chance filter); R implies b and is the single
#   cover; the residual {s34, s35} is covered by the conjunction Z&M
#   (25 samples, no violations, chance ok: 25*ln(0.75) < ln(1e-3)).
#   The candidate order puts Z (the lexicographically LATER operand)
#   first -- its within-residual score is higher (nf 26 vs 29) -- so
#   the unfixed code named the pair Z&M; the canonical name is M&Z.
_Z = 'T.X0Y0.BEL.ZMULTSEL=Z'
_M = 'T.X0Y0.BEL.MMULTSEL=M'
_R = 'T.X0Y0.BEL.RR=1'


def _conj_corpus():
    samples = [({_R, _Z, _M}, [BIT])] * 23   # s0..s22
    samples += [({_R}, [BIT])] * 11          # s23..s33
    samples += [({_Z, _M}, [BIT])] * 2       # s34, s35
    samples += [({_Z}, [])]                  # s36: Z violates b
    samples += [({_M}, [])] * 4              # s37..s40: M violates b
    samples += [({}, [])] * 7                # s41..s47: empty
    return samples


def test_conjunction_operand_order_canonical(tmp_path):
    res = mkdb.correlate(_conj_corpus())
    conj = [f for f in res['feat_bits'] if '&' in f]
    assert conj == [f'{_M}&{_Z}'], (
        'the pair must be named with its operands in lexicographic '
        f'order; got {conj} (unfixed order: {_Z}&{_M})')
    a, b = conj[0].split('&')
    assert a < b
    # the pair completes the cover: nothing left unexplained
    assert not res['unexplained']
    # and the segbits line grammar is unchanged
    texts = _write(tmp_path, res)
    line = [l for l in texts['segbits_t.db'].splitlines()
            if '&' in l][0]
    assert line == f'T.{_M}&{_Z} {BIT}'


def test_conjunction_order_presentation_independent():
    """The same corpus presented with the features in different orders
    (seeded shuffles of the feature lists) correlates identically: the
    candidate order follows the corpus counts, not the input order."""
    base = _conj_corpus()
    expected = mkdb.correlate(base)
    for seed in (0, 7, 42):
        rng = random.Random(seed)
        presented = []
        for fs, bs in base:
            fl = sorted(fs)
            rng.shuffle(fl)
            presented.append((fl, bs))
        res = mkdb.correlate(presented)
        assert {k: sorted(v) for k, v in res['feat_bits'].items()} == \
            {k: sorted(v) for k, v in expected['feat_bits'].items()}


# ------------------------------------------------- gain-tie preference

# Three features with identical gain (2) on the bit: feature_order
# picks T.X0Y0.BEL.X[0] (value-less) first, then T.X0Y0.BEL.X[0]=0
# (a prefix sorts before its =0 extension); T.X0Y0.BEL.X[1] must not
# be named.  Under a reversed tie-break the cover would name X[1].
_P = 'T.X0Y0.BEL.X[0]'
_Q = 'T.X0Y0.BEL.X[0]=0'
_R2 = 'T.X0Y0.BEL.X[1]'


def _tie_corpus():
    return [({_P}, [BIT]), ({_P}, [BIT]),
            ({_Q, _R2}, [BIT]), ({_Q, _R2}, [BIT])]


def test_gain_tie_prefers_value_less_form():
    res = mkdb.correlate(_tie_corpus())
    assert set(res['feat_bits']) == {_P, _Q}, (
        'the gain tie must break by feature_order (value-less [0] '
        'before [0]=0 before [1]); named: '
        f'{sorted(res["feat_bits"])}')


def test_gain_tie_break_is_observable():
    """A tie whose candidates cover different samples: the
    feature_order-first one is chosen and the other is left out of
    the cover entirely (the named-feature SET differs)."""
    a = 'T.X0Y0.BEL.AA=1'
    c = 'T.X0Y0.BEL.B[0]=0'
    d = 'T.X0Y0.BEL.B[1]'
    f = 'T.X0Y0.BEL.FILL=1'
    samples = [({a}, [BIT])] * 3
    samples += [({c}, [BIT]), ({c, d}, [BIT]), ({d}, [BIT]),
                ({f}, [BIT]), ({f}, [BIT])]
    res = mkdb.correlate(samples)
    # after AA (gain 3), B[0]=0 / B[1] / FILL tie at 2: feature_order
    # takes B[0]=0, then FILL (gain 2) beats B[1] (gain 1).
    assert set(res['feat_bits']) == {a, c, f}
    # one sample stays unexplained (the cover stopped at gain < 2)
    assert res['unexplained'][BIT][0] == 1


def test_feature_order_preference_rules():
    """The documented tie-break order: site/BEL features by name
    before PIPs (the 'AAA->PIP' pip sorts after the BEL names only
    because of the class order, not by name); within the vector-bit
    family the value-less form sorts before its =0 form and =0 before
    =1."""
    names = ['AAA->PIP', 'T.B.X=1', 'T.B.X[1]', 'T.B.X[0]=0',
             'T.B.X=0', 'AAA', 'T.B.X[0]']
    assert sorted(names, key=mkdb.feature_order) == [
        'AAA',
        'T.B.X=0',
        'T.B.X=1',
        'T.B.X[0]',
        'T.B.X[0]=0',
        'T.B.X[1]',
        'AAA->PIP',
    ]


def test_correlate_names_are_in_feature_order():
    """correlate() orders the feature vocabulary by feature_order (the
    canonical tie-break order), never by set/hash iteration order: the
    counts dict of the result comes out in fnames order.  With the
    vocabulary presented as a set (as correlate() builds it), an
    unsorted fnames would leak the hash order into the tie-breaks."""
    samples = _conj_corpus()
    # noise features on the empty samples widen the vocabulary (they
    # violate the bit, so they stay out of every cover)
    noise = [f'T.X0Y0.BEL.N{i}=1' for i in range(6)]
    for s, f in zip(range(41, 47), noise):
        samples[s] = ({f}, [])
    res = mkdb.correlate(samples)
    allf = sorted({_R, _Z, _M} | set(noise), key=mkdb.feature_order)
    assert list(res['counts']) == allf
    # and the cover is unaffected by the wider vocabulary
    conj = [f for f in res['feat_bits'] if '&' in f]
    assert conj == [f'{_M}&{_Z}']


# ------------------------------------------------- determinism

_SEED_DRIVER = (
    'import hashlib, os, sys\n'
    'sys.path.insert(0, os.path.join('
    f'{os.path.dirname(os.path.dirname(os.path.abspath(__file__)))!r},'
    " 'generic', 'python'))\n"
    'import mkdb\n'
    'BIT = "00_001"\n'
    'P, Q, R = ("T.X0Y0.BEL.X[0]", "T.X0Y0.BEL.X[0]=0",\n'
    '           "T.X0Y0.BEL.X[1]")\n'
    'samples = [({P}, [BIT]), ({P}, [BIT]),\n'
    '           ({Q, R}, [BIT]), ({Q, R}, [BIT])]\n'
    'res = mkdb.correlate(samples)\n'
    'print(hashlib.sha256(repr(sorted(\n'
    '    (k, sorted(v)) for k, v in res["feat_bits"].items()))\n'
    '    .encode()).hexdigest())\n'
)


def test_output_independent_of_hash_seed():
    """correlate() must not depend on set iteration order: the same
    corpus under different PYTHONHASHSEEDs gives the same names."""
    outs = set()
    for seed in ('0', '12345'):
        env = dict(os.environ, PYTHONHASHSEED=seed)
        r = subprocess.run([sys.executable, '-c', _SEED_DRIVER],
                           env=env, capture_output=True, text=True,
                           check=True)
        outs.add(r.stdout.strip())
    assert len(outs) == 1, f'output depends on PYTHONHASHSEED: {outs}'


# ------------------------------------------------- output grammar


def test_segbits_defaults_grammar_unchanged(tmp_path):
    """A default bit (set in every unused tile) cleared by a feature
    keeps the '!' negation grammar and the four-file output shape.

    S=26: s0..s19 unused tiles (no features) with y set in all of them
    (empty_set 20 >= 0.97 * 20 -> default); s20..s25 carry the clearing
    feature CLR and no y (chance ok: (6/26)^6 < 1e-3).  CLR's sample
    pattern equals the bit's complement, so it is named via the exact
    match; the '!' prefix and the file formats are what is pinned."""
    y = '00_002'
    clr = 'BELCLR.CLR=1'
    samples = [({}, [y])] * 20
    samples += [({clr}, [])] * 6
    res = mkdb.correlate(samples)
    assert res['defaults'] == {y: 20}
    texts = _write(tmp_path, res)
    assert texts['segbits_t.db'] == f'T.{clr} !{y}\n'
    assert texts['defaults_t.db'] == f'{y}\n'
    assert texts['counts_t.txt'] == f'T.{clr} 6\n'
    assert texts['unexplained_t.txt'] == ''


# ------------------------------------------------- atomic write_db

def test_write_db_does_not_propagate_through_hardlinks(tmp_path):
    """write_db replaces its outputs by temp+rename, so a hardlinked
    sibling keeps the old content and the destination gets a fresh
    inode (INCIDENT-2026-12-19 containment: an in-place rewrite used
    to propagate through every link -- the published checkout shares
    inodes with hardlink-staged build trees, and one mkdb run rewrote
    a tracked segbits file through the chain).  Mutant: restoring the
    plain open(path, 'w') writes rewrites the shared inode and fails
    both content assertions here."""
    y = '00_002'
    clr = 'BELCLR.CLR=1'
    out = str(tmp_path)
    res = mkdb.correlate([({}, [y])] * 20 + [({clr}, [])] * 6)
    mkdb.write_db(out, 'T', 0, res)

    counts = os.path.join(out, 'counts_t.txt')
    sib = os.path.join(out, 'sibling.txt')
    os.link(counts, sib)
    old_ino = os.stat(counts).st_ino
    old_content = open(sib).read()
    assert old_content == 'T.%s 6\n' % clr

    # Second write with a different corpus -> different content.
    res2 = mkdb.correlate([({}, [y])] * 19 + [({clr}, [])] * 7)
    mkdb.write_db(out, 'T', 0, res2)

    assert open(sib).read() == old_content, "link got the rewrite"
    new = open(counts).read()
    assert new == 'T.%s 7\n' % clr, new
    assert new != old_content
    assert os.stat(counts).st_ino != old_ino, "rename did not refresh"
    assert not os.path.exists(counts + '.%d.tmp' % os.getpid())


# ------------------------------------------- per-type thinning seeds

def _thin_stream(seed, tt, n=4):
    r = mkdb.thin_rng(seed, tt)
    return [r.random() for _ in range(n)]


def test_thin_rng_is_per_type_and_stable():
    """The thinning rng is a pure function of (design seed, type):
    stable across calls, distinct across types, None disables
    thinning."""
    assert _thin_stream(777, 'TYPE_A') == _thin_stream(777, 'TYPE_A')
    assert _thin_stream(777, 'TYPE_A') != _thin_stream(777, 'TYPE_B')
    assert mkdb.thin_rng(None, 'TYPE_A') is None


def _stub_collector(monkeypatch, order):
    """A Collector over a synthetic two-type world with stubbed frame
    data (no build/, no baseline files)."""
    import types
    import numpy as np
    import designdata as DD

    class FakeDF:
        def __init__(self, die):
            self.wpf = 93
            self.frames = [0x1000 + i * 0x100 for i in range(12)]
            self.index = {f: i for i, f in enumerate(self.frames)}
            self.base = np.array([], dtype=np.int64)

        def bit_ids(self, far, word, bit):
            return np.array([], dtype=np.int64)

    monkeypatch.setattr(DD, 'DieFrames', FakeDF)
    monkeypatch.setattr(DD, 'load_bits',
                        lambda df, d: np.array([], dtype=np.int64))
    monkeypatch.setattr(DD, 'load_features', lambda d, sk: {})
    monkeypatch.setattr(mkdb.featlib, 'SiteKeys', lambda t: None)

    tiles = [('T1', 'TYPE_A'), ('T2', 'TYPE_B')]
    if order == 'BA':
        tiles = tiles[::-1]
    tg = {}
    for n, (tile, tt) in enumerate(tiles):
        bits = []
        for r in range(10):
            bits.append({
                'base': '0x%08x' % (0x1000 + ((r * 2) % 12) * 0x100),
                'frames': 2, 'offset': 64 + r * 64, 'nbits': 32})
        tg[f'{tile}_X0Y{40 + n}'] = {'type': tt, 'bits': bits}
    die = types.SimpleNamespace(tiles_tsv='unused')
    return mkdb.Collector(die, tg)


def _kept(col, method):
    out = {}
    for tt, k, fs, _x in getattr(col, method)('d', seed_base=777):
        out.setdefault(tt, set()).add(k)
    return out


def test_samples_thinning_is_order_independent(monkeypatch):
    """The kept-sample set of a type depends only on (design seed,
    type) -- reordering the tilegrid's tiles must not shift it (the
    position-dependence the Wave-B review recorded: RCLK_HPIO_L
    kept-samples 24->13 when new tiles sorted before it).  Mutant: a
    single shared rng per design re-couples the streams and the two
    orders diverge."""
    c_ab = _stub_collector(monkeypatch, 'AB')
    kept_ab = _kept(c_ab, 'samples')
    c_ba = _stub_collector(monkeypatch, 'BA')
    kept_ba = _kept(c_ba, 'samples')
    assert kept_ab == kept_ba
    total = sum(len(v) for v in kept_ab.values())
    assert 0 < total < 20, total          # thinning really happened
    assert _kept(c_ab, 'sample_codes') == kept_ab


# ------------------------------------------------- merge mode (3b)

_RES0 = {'samples': 3, 'empty': 1, 'nfeat': 2,
         'feat_bits': {'X0Y0.BEL.A=1': ['01_001', '!01_002'],
                       'X0Y0.BEL.B=0': ['02_010']},
         'defaults': {'03_001'},
         'counts': {'X0Y0.BEL.A=1': 2, 'X0Y0.BEL.B=0': 3},
         'unexplained': {'04_001': (1, 4, 'False', None)}}


def test_merge_identity_bytes(tmp_path):
    """Merging an EMPTY corpus result leaves every file byte-identical
    -- the plan's identity gate at unit level (round trip through
    write_db -> load_existing -> merge -> write_db)."""
    mkdb.write_db(str(tmp_path), 'T', 0, _RES0)
    files = sorted(os.listdir(tmp_path))
    before = {n: open(os.path.join(str(tmp_path), n), 'rb').read()
              for n in files}
    existing = mkdb.load_existing(str(tmp_path), 'T', 0)
    assert existing is not None
    assert existing['feat_bits'] == _RES0['feat_bits']
    assert existing['defaults'] == _RES0['defaults']
    assert existing['counts'] == _RES0['counts']
    assert existing['unexplained'] == _RES0['unexplained']
    empty_res = {'samples': 0, 'empty': 0, 'nfeat': 0,
                 'feat_bits': {}, 'defaults': set(), 'counts': {},
                 'unexplained': {}}
    out, conflicts = mkdb.merge_results(existing, empty_res)
    assert conflicts == []
    mkdb.write_db(str(tmp_path), 'T', 0, out)
    after = {n: open(os.path.join(str(tmp_path), n), 'rb').read()
             for n in files}
    assert before == after


def test_load_existing_absent_or_empty(tmp_path):
    assert mkdb.load_existing(str(tmp_path), 'T', 0) is None
    open(os.path.join(str(tmp_path), 'segbits_t.db'), 'w').close()
    assert mkdb.load_existing(str(tmp_path), 'T', 0) is None


def test_merge_results_rule_table():
    """The approved rule table: carry published (monotonicity), append
    new-only, identical carries, DIFFERENT bit sets conflict and keep
    published (never union); companions per MERGE-DESIGN."""
    existing = {
        'feat_bits': {'A.BEL.F=1': ['01_001', '01_002'],
                      'A.BEL.G=0': ['02_010']},
        'defaults': {'03_001'},
        'counts': {'A.BEL.F=1': 5, 'A.BEL.G=0': 3},
        'unexplained': {'04_001': (2, 9, 'False', None)},
    }
    res = {
        'samples': 10, 'empty': 4, 'nfeat': 3,
        'feat_bits': {'A.BEL.F=1': ['01_002', '01_003'],   # conflict
                      'A.BEL.G=0': ['02_010'],              # identical
                      'A.BEL.H=2': ['03_001', '05_001']},  # new + collides
        'defaults': {'03_002'},
        'counts': {'A.BEL.H=2': 7, 'A.BEL.F=1': 99},
        'unexplained': {'04_002': (1, 5, 'True', None),
                        '04_001': (7, 7, 'True', None)},
    }
    out, conflicts = mkdb.merge_results(existing, res)
    # feature rules
    assert out['feat_bits']['A.BEL.F=1'] == ['01_001', '01_002']
    assert out['feat_bits']['A.BEL.G=0'] == ['02_010']
    assert out['feat_bits']['A.BEL.H=2'] == ['03_001', '05_001']
    assert len(conflicts) == 2
    assert any('A.BEL.F=1' in c and 'published' in c for c in conflicts)
    assert any('defaults-vs-features' in c for c in conflicts)
    # companions: counts carry/append, shared keep published;
    # defaults union; unexplained carry + append, shared keep published
    assert out['counts'] == {'A.BEL.F=1': 5, 'A.BEL.G=0': 3,
                             'A.BEL.H=2': 7}
    assert out['defaults'] == {'03_001', '03_002'}
    assert out['unexplained']['04_001'] == (2, 9, 'False', None)
    assert out['unexplained']['04_002'] == (1, 5, 'True', None)
    # inputs are not mutated
    assert existing['feat_bits']['A.BEL.F=1'] == ['01_001', '01_002']
    assert res['feat_bits']['A.BEL.F=1'] == ['01_002', '01_003']


def test_cache_stamp_includes_code_digest(monkeypatch, tmp_path):
    """The sample cache stores THINNED samples: _cache_stamp must
    include the mkdb code digest, or a sampling-code change (the
    per-type thinning seeds) reuses stale kept-sample patterns."""
    import types
    tsv = tmp_path / 'tiles.tsv'
    tsv.write_text('')
    monkeypatch.setattr(mkdb.dieslib, 'DB', str(tmp_path))
    monkeypatch.setattr(
        mkdb.dieslib, 'load',
        lambda: {'stampdie': types.SimpleNamespace(tiles_tsv=str(tsv))})
    monkeypatch.setattr(mkdb.DD, 'feature_inputs_stamp', lambda t: 'S')
    d = tmp_path / 's1'
    d.mkdir()
    (d / 'bits.npz').write_text('x')
    (d / 'design.features.gz').write_text('x')
    tgd = tmp_path / 'UltraScalePlus' / 'stampdie'
    tgd.mkdir(parents=True)
    (tgd / 'tilegrid.json').write_text('{}')
    monkeypatch.setattr(mkdb, '_code_digest', lambda: 'CODE_A')
    st_a = mkdb._cache_stamp('UltraScalePlus', 'stampdie', str(d))
    monkeypatch.setattr(mkdb, '_code_digest', lambda: 'CODE_B')
    st_b = mkdb._cache_stamp('UltraScalePlus', 'stampdie', str(d))
    assert st_a != st_b
    # same code -> same stamp (aside from the file stats)
    monkeypatch.setattr(mkdb, '_code_digest', lambda: 'CODE_A')
    st_a2 = mkdb._cache_stamp('UltraScalePlus', 'stampdie', str(d))
    assert st_a == st_a2


def test_load_existing_absent_companions(tmp_path):
    """The tree convention carries counts_/unexplained_ only for some
    types -- load_existing tolerates their absence (the staged merge
    run against the published tree hit exactly this: segbits +
    defaults present, companions absent)."""
    res = dict(_RES0)
    res['counts'] = {}
    res['unexplained'] = {}
    mkdb.write_db(str(tmp_path), 'T', 0, res)
    os.remove(os.path.join(str(tmp_path), 'counts_t.txt'))
    os.remove(os.path.join(str(tmp_path), 'unexplained_t.txt'))
    existing = mkdb.load_existing(str(tmp_path), 'T', 0)
    assert existing is not None
    assert existing['counts'] == {}
    assert existing['unexplained'] == {}
    assert existing['feat_bits'] == _RES0['feat_bits']
    assert existing['defaults'] == _RES0['defaults']


def test_task_record_keeps_merge_conflicts(tmp_path):
    """A reused task does not run, so its merge conflicts must come
    back from its record: otherwise a re-run with unchanged inputs
    reports 0 conflicts and removes merge_conflicts.txt."""
    out = str(tmp_path)
    mkdb.write_db(out, 'T', 0, _RES0)
    conf = ['CONFLICT X0Y0.BEL.A=1: kept published 2 bits, ...']
    mkdb._save_task_record(out, ('T', 0), 'd1', {'conflicts': 1},
                           'T.0: line', conf)
    rec = mkdb._task_record(out, ('T', 0), 'd1')
    assert rec is not None and rec['conflicts'] == conf
    assert mkdb._task_record(out, ('T', 0), 'other') is None
