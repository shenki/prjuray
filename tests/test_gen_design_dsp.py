# Copyright 2020-2026 F4PGA Authors
# SPDX-License-Identifier: Apache-2.0
"""Tests for the DSP48E2 / CMACE4 generator support (generic/python/
gen_design.py), without Vivado.

Synthetic primitives mirror the dump_prims.tcl output (``Prim`` objects
with ``(default, values)`` params and per-bit pins from the UNISIM
headers), and a fake die provides the few site attributes the recipes
touch.  The legality checker below is an independent re-implementation of
the rule table (UG579 v1.11 Table 3-3 / UNISIM assertions for DSP48E2,
UG479 Table 2-3 / UNISIM for DSP48E1) — it does not import the fixups,
so the fixups cannot make it pass by construction.
"""
import random
import re

import gen_design
import prims as primlib


# ---------------------------------------------------------------------------
# Legality checker (independent of gen_design._fix_dsp48*)
# ---------------------------------------------------------------------------

_REG_PAIRS = {('0', '0'), ('1', '1'), ('2', '1'), ('2', '2')}
_SIMD_MULT = {('ONE48', 'MULTIPLY'), ('ONE48', 'DYNAMIC'),
              ('ONE48', 'NONE'), ('TWO24', 'NONE'), ('FOUR12', 'NONE')}


def _legal_dsp(params, simd_mult):
    """True when a DSP48E2/E1 property dict (missing keys = primitive
    defaults) satisfies the constrained rules: register/cascade pairs,
    USE_SIMD vs USE_MULT, MREG with USE_MULT=NONE, OPMODEREG ==
    CARRYINSELREG.  Values may be str or int (the prims dump does not
    fix the type), so they are compared as strings."""
    def g(name, default):
        v = params.get(name, default)
        return str(v)

    p = params
    for port in 'AB':
        reg = g(port + 'REG', '1')
        casc = g(port + 'CASCREG', '1')
        if (reg, casc) not in _REG_PAIRS:
            return False
    simd = g('USE_SIMD', 'ONE48')
    mult = g('USE_MULT', 'MULTIPLY')
    if (simd, mult) not in simd_mult:
        return False
    if mult == 'NONE' and g('MREG', '1') != '0':
        return False
    if g('OPMODEREG', '1') != g('CARRYINSELREG', '1'):
        return False
    return True


def _legal_e2(p):
    return _legal_dsp(p, _SIMD_MULT)


def _legal_e1(p):
    # DSP48E1 has the same legal SIMD/multiplier set: UG479 Table 2-3
    # and UNISIM DSP48E1.v list NONE, MULTIPLY and DYNAMIC (only
    # TWO24 / FOUR12 force USE_MULT=NONE).
    return _legal_dsp(p, _SIMD_MULT)


# ---------------------------------------------------------------------------
# Synthetic primitives (UNISIM DSP48E2.v / DSP48E1.v / CMACE4.v headers)
# ---------------------------------------------------------------------------

_E2_IN = [('IN', p) for p in
          (['A[%d]' % i for i in range(30)] +
           ['ACIN[%d]' % i for i in range(30)] +
           ['ALUMODE[%d]' % i for i in range(4)] +
           ['B[%d]' % i for i in range(18)] +
           ['BCIN[%d]' % i for i in range(18)] +
           ['C[%d]' % i for i in range(48)] +
           ['CARRYCASCIN', 'CARRYIN'] +
           ['CARRYINSEL[%d]' % i for i in range(3)] +
           ['CEA1', 'CEA2', 'CEAD', 'CEALUMODE', 'CEB1', 'CEB2', 'CEC',
            'CECARRYIN', 'CECTRL', 'CED', 'CEINMODE', 'CEM', 'CEP'] +
           ['CLK'] +
           ['D[%d]' % i for i in range(27)] +
           ['INMODE[%d]' % i for i in range(5)] +
           ['MULTSIGNIN'] +
           ['OPMODE[%d]' % i for i in range(9)] +
           ['PCIN[%d]' % i for i in range(48)] +
           ['RSTA', 'RSTALLCARRYIN', 'RSTALUMODE', 'RSTB', 'RSTC',
            'RSTCTRL', 'RSTD', 'RSTINMODE', 'RSTM', 'RSTP'])]
_E2_OUT = [('OUT', p) for p in
           (['ACOUT[%d]' % i for i in range(30)] +
            ['BCOUT[%d]' % i for i in range(18)] +
            ['CARRYCASCOUT'] +
            ['CARRYOUT[%d]' % i for i in range(4)] +
            ['MULTSIGNOUT', 'OVERFLOW'] +
            ['P[%d]' % i for i in range(48)] +
            ['PATTERNBDETECT', 'PATTERNDETECT'] +
            ['PCOUT[%d]' % i for i in range(48)] +
            ['UNDERFLOW'] +
            ['XOROUT[%d]' % i for i in range(8)])]

_E1_IN = [('IN', p) for p in
          (['A[%d]' % i for i in range(30)] +
           ['ACIN[%d]' % i for i in range(30)] +
           ['ALUMODE[%d]' % i for i in range(4)] +
           ['B[%d]' % i for i in range(18)] +
           ['BCIN[%d]' % i for i in range(18)] +
           ['C[%d]' % i for i in range(48)] +
           ['CARRYCASCIN', 'CARRYIN'] +
           ['CARRYINSEL[%d]' % i for i in range(3)] +
           ['CEA1', 'CEA2', 'CEAD', 'CEALUMODE', 'CEB1', 'CEB2', 'CEC',
            'CECARRYIN', 'CECTRL', 'CED', 'CEINMODE', 'CEM', 'CEP'] +
           ['CLK'] +
           ['D[%d]' % i for i in range(25)] +
           ['INMODE[%d]' % i for i in range(5)] +
           ['MULTSIGNIN'] +
           ['OPMODE[%d]' % i for i in range(7)] +
           ['PCIN[%d]' % i for i in range(48)] +
           ['RSTA', 'RSTALLCARRYIN', 'RSTALUMODE', 'RSTB', 'RSTC',
            'RSTCTRL', 'RSTD', 'RSTINMODE', 'RSTM', 'RSTP'])]
_E1_OUT = [('OUT', p) for p in
           (['ACOUT[%d]' % i for i in range(30)] +
            ['BCOUT[%d]' % i for i in range(18)] +
            ['CARRYCASCOUT'] +
            ['CARRYOUT[%d]' % i for i in range(4)] +
            ['MULTSIGNOUT', 'OVERFLOW'] +
            ['P[%d]' % i for i in range(48)] +
            ['PATTERNBDETECT', 'PATTERNDETECT'] +
            ['PCOUT[%d]' % i for i in range(48)] +
            ['UNDERFLOW'])]

_CMACE4_IN = [('IN', p) for p in
              ['TX_CLK', 'RX_CLK', 'DRP_CLK'] +
              ['RX_SERDES_CLK[%d]' % i for i in range(10)] +
              ['TX_RESET', 'RX_RESET'] +
              ['RX_SERDES_RESET[%d]' % i for i in range(10)] +
              ['RX_SERDES_DATA0[%d]' % i for i in range(64)] +
              ['TX_SERDES_DATA0[%d]' % i for i in range(64)] +
              ['CTL_CAUI4_MODE', 'CTL_RX_RSFEC_ENABLE',
               'CTL_RX_PAUSE_ENABLE[0]', 'CTL_TX_PAUSE_ENABLE[0]',
               'CTL_RX_SYSTEMTIMERIN[0]']]
_CMACE4_OUT = [('OUT', p) for p in
               ['RX_SERDES_DATA1[%d]' % i for i in range(64)] +
               ['TX_SERDES_DATA1[%d]' % i for i in range(64)] +
               ['RX_DATAOUT0[%d]' % i for i in range(8)] +
               ['STAT_TX_PAUSE'] +
               ['DRP_DO[%d]' % i for i in range(8)]]


def _dsp_params(ref):
    """Parameter dicts mirroring dump_prims.tcl for a DSP48E2/E1: the
    constrained parameters with their value lists, the rest with the
    UNISIM defaults (vector defaults get randomised by random_value)."""
    common = {
        'ADREG': ('1', ['0', '1']),
        'ALUMODEREG': ('1', ['0', '1']),
        'CARRYINREG': ('1', ['0', '1']),
        'CARRYINSELREG': ('1', ['0', '1']),
        'CREG': ('1', ['0', '1']),
        'DREG': ('1', ['0', '1']),
        'INMODEREG': ('1', ['0', '1']),
        'MREG': ('1', ['0', '1']),
        'OPMODEREG': ('1', ['0', '1']),
        'PREG': ('1', ['0', '1']),
        'A_INPUT': ('DIRECT', ['DIRECT', 'CASCADE']),
        'B_INPUT': ('DIRECT', ['DIRECT', 'CASCADE']),
        'USE_MULT': ('MULTIPLY', ['NONE', 'MULTIPLY', 'DYNAMIC']),
        'USE_SIMD': ('ONE48', ['ONE48', 'TWO24', 'FOUR12']),
        'USE_PATTERN_DETECT': ('NO_PATDET', ['NO_PATDET', 'PATDET']),
        'SEL_MASK': ('MASK', ['MASK', 'C', 'ROUNDING_MODE1',
                              'ROUNDING_MODE2']),
        'SEL_PATTERN': ('PATTERN', ['PATTERN', 'C']),
        'AUTORESET_PATDET': ('NO_RESET', ['NO_RESET', 'RESET_MATCH',
                                          'RESET_NOT_MATCH']),
        'MASK': ("48'h3ffffffffffF", []),
        'PATTERN': ("48'h000000000000", []),
    }
    params = dict(common)
    if ref == 'DSP48E2':
        params.update({
            'ACASCREG': ('1', ['0', '1', '2']),
            'AREG': ('1', ['0', '1', '2']),
            'BCASCREG': ('1', ['0', '1', '2']),
            'BREG': ('1', ['0', '1', '2']),
            'AMULTSEL': ('A', ['A', 'AD']),
            'BMULTSEL': ('B', ['B', 'AD']),
            'PREADDINSEL': ('A', ['A', 'B']),
            'USE_WIDEXOR': ('FALSE', ['FALSE', 'TRUE']),
            'XORSIMD': ('XOR24_48_96', ['XOR12', 'XOR24_48_96']),
            'AUTORESET_PRIORITY': ('RESET', ['RESET', 'CEP']),
            'RND': ("48'h000000000000", []),
            # UNISIM DSP48E2 inversion parameters (not pins), free per
            # the rule table; random_value randomises the vector
            # defaults.
            'IS_ALUMODE_INVERTED': ("4'b0000", []),
            'IS_INMODE_INVERTED': ("5'b00000", []),
            'IS_OPMODE_INVERTED': ("9'b000000000", []),
            'IS_CLK_INVERTED': ("1'b0", []),
            'IS_CARRYIN_INVERTED': ("1'b0", []),
        })
        params.update({k: ("1'b0", []) for k in
                       ('IS_RSTA_INVERTED', 'IS_RSTB_INVERTED',
                        'IS_RSTC_INVERTED', 'IS_RSTCTRL_INVERTED',
                        'IS_RSTD_INVERTED', 'IS_RSTINMODE_INVERTED',
                        'IS_RSTM_INVERTED', 'IS_RSTP_INVERTED',
                        'IS_RSTALLCARRYIN_INVERTED',
                        'IS_RSTALUMODE_INVERTED')})
    else:
        params.update({
            'ACASCREG': ('1', ['0', '1', '2']),
            'AREG': ('1', ['0', '1', '2']),
            'BCASCREG': ('1', ['0', '1', '2']),
            'BREG': ('1', ['0', '1', '2']),
            'USE_DPORT': ('FALSE', ['FALSE', 'TRUE']),
            # UNISIM DSP48E1 inversion parameters (DSP48E1.v:57-61):
            # 5, not E2's 15 (no reset inversions on E1), and
            # IS_OPMODE_INVERTED is 7-bit here vs 9-bit on E2.
            'IS_ALUMODE_INVERTED': ("4'b0000", []),
            'IS_CARRYIN_INVERTED': ("1'b0", []),
            'IS_CLK_INVERTED': ("1'b0", []),
            'IS_INMODE_INVERTED': ("5'b00000", []),
            'IS_OPMODE_INVERTED': ("7'b0000000", []),
        })
    return params


def _prim(ref):
    p = primlib.Prim(ref, ref, ref,
                     _E2_IN + _E2_OUT if ref == 'DSP48E2' else
                     _E1_IN + _E1_OUT if ref == 'DSP48E1' else
                     _CMACE4_IN + _CMACE4_OUT)
    p.params = _dsp_params(ref) if ref.startswith('DSP48') else {
        'CTL_RX_MAX_PACKET_LEN': ("15'h00f7f", []),
        'CTL_TX_IPG_VALUE': ("4'h6", []),
        # Sim-only test-mode generics: recipe_cmac skips them.
        'TEST_MODE_PIN_CHAR': ('FALSE', ['FALSE', 'TRUE']),
        'CTL_TEST_MODE_PIN_CHAR': ('FALSE', ['FALSE', 'TRUE']),
        'SIM_DEVICE': ('ULTRASCALE_PLUS', ['ULTRASCALE_PLUS']),
    }
    return p


class _FakeDie:
    """The site attributes Design / the recipes touch: sites (type, tile,
    tile_type, gx, gy), by_type, part, arch."""

    def __init__(self, sites):
        self.sites = {}
        self.by_type = {}
        for site, stype in sites:
            m = re.match(r'^(.*)_X(\d+)Y(\d+)$', site)
            x, y = int(m.group(2)), int(m.group(3))
            self.sites[site] = (stype, 'T_%s' % site, stype, x, y)
            self.by_type.setdefault(stype, []).append(site)
        self.tile_cr = {v[1]: 'X%dY%d' % (v[3], v[4])
                        for v in self.sites.values()}
        self.tile_pos = {}
        self.part = 'xcku5p-sfvb784-1-i'
        self.device = 'xcku5p'
        self.arch = 'kintexuplus'


def _design(seed, refs, sites):
    prims = {r: _prim(r) for r in refs}
    die = _FakeDie(sites)
    return gen_design.Design(die, prims, random.Random(seed))


def _parse_cell(text, ref):
    """(site, props) of the single <ref> nl_cell in an emitted Tcl."""
    m = re.search(r'^nl_cell (\S+) %s \{(.*)\} \{(\S*)\} \{(\S*)\}$'
                  % re.escape(ref), text, re.M)
    assert m, 'no %s cell in the emitted design' % ref
    site = m.group(3)
    props = dict(re.findall(r'(\S+) \{([^}]*)\}', m.group(2)))
    return site, props


def _net_pins(text):
    """Pin references of all nl_net / nl_conn lines (the outer braces
    glue to the first / last pin of the line: strip them)."""
    out = []
    for line in text.splitlines():
        if line.startswith('nl_net ') or line.startswith('nl_conn '):
            out += [t.strip('{}') for t in line.split()[2:]]
    return out


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------

def test_param_fixups_and_recipes_registered():
    assert gen_design.PARAM_FIXUPS['DSP48E2'] is gen_design._fix_dsp48e2
    assert gen_design.HARD_RECIPES['DSP48E2'] is gen_design.recipe_dsp48e2
    assert gen_design.HARD_RECIPES['CMACE4'] is gen_design.recipe_cmac
    assert 'CMACE4' in gen_design.SITE_REFS['UltraScalePlus']
    # DSP48E2 exists in both UltraScale architectures' site refs.
    assert 'DSP48E2' in gen_design.SITE_REFS['UltraScale']
    assert 'DSP48E2' in gen_design.SITE_REFS['UltraScalePlus']


# ---------------------------------------------------------------------------
# _fix_dsp48e2
# ---------------------------------------------------------------------------

def test_checker_rejects_known_bad_combos():
    """The legality checker itself flags the known-illegal combos."""
    bad = [
        {'AREG': '1', 'ACASCREG': '0'},            # pair
        {'AREG': '2', 'ACASCREG': '0'},
        {'BREG': '0', 'BCASCREG': '1'},
        {'USE_SIMD': 'TWO24', 'USE_MULT': 'MULTIPLY'},
        {'USE_SIMD': 'FOUR12', 'USE_MULT': 'DYNAMIC'},
        {'USE_MULT': 'NONE', 'MREG': '1'},
        {'OPMODEREG': '0', 'CARRYINSELREG': '1'},
    ]
    for p in bad:
        assert not _legal_e2(p), p
    # (defaults everywhere) and one legal combo pass.
    assert _legal_e2({})
    assert _legal_e2({'AREG': '2', 'ACASCREG': '1', 'USE_SIMD': 'FOUR12',
                      'USE_MULT': 'NONE', 'MREG': '0',
                      'OPMODEREG': '0', 'CARRYINSELREG': '0'})


def test_fix_dsp48e2_legal_over_seeds():
    """500 random draws through random_params (which applies the fixup)
    yield zero illegal combinations."""
    d = _design(0, ['DSP48E2'], [('DSP48E2_X0Y0', 'DSP48E2')])
    for seed in range(500):
        d.rng = random.Random(seed)
        p = d.random_params('DSP48E2')
        assert _legal_e2(p), (seed, p)


def test_fix_dsp48e2_preserves_variety():
    """The fixup keeps every constrained parameter varied (not collapsed
    to defaults)."""
    d = _design(0, ['DSP48E2'], [('DSP48E2_X0Y0', 'DSP48E2')])
    seen = {}
    for seed in range(500):
        d.rng = random.Random(seed)
        p = d.random_params('DSP48E2')
        for k in ('AREG', 'ACASCREG', 'USE_SIMD', 'USE_MULT', 'MREG',
                  'OPMODEREG', 'CARRYINSELREG'):
            seen.setdefault(k, set()).add(p.get(k))
    for k in ('AREG', 'ACASCREG', 'USE_SIMD', 'USE_MULT', 'MREG',
              'OPMODEREG', 'CARRYINSELREG'):
        assert len(seen[k]) >= 2, (k, seen[k])
    assert seen['AREG'] >= {'0', '1', '2'}
    assert seen['USE_SIMD'] >= {'ONE48', 'TWO24', 'FOUR12'}
    assert seen['USE_MULT'] >= {'MULTIPLY', 'DYNAMIC', 'NONE'}


def test_fix_dsp48e2_handles_absent_keys():
    """Absent keys mean the primitive defaults: an absent AREG (default
    1) must not survive with an illegal ACASCREG (latent E1 gap)."""
    for casc in ('0', '2'):
        p = {'ACASCREG': casc}
        gen_design._fix_dsp48e2(p, random.Random(1))
        assert p['ACASCREG'] == '1'
        assert _legal_e2(p)
    p = {'USE_SIMD': 'TWO24'}
    gen_design._fix_dsp48e2(p, random.Random(2))
    assert p['USE_MULT'] == 'NONE' and p['MREG'] == '0'


def test_dynamic_mode_is_legal():
    """(ONE48, DYNAMIC) is legal for both DSP48E1 and DSP48E2 (UG479 /
    UG579 Table 2-3 / 3-3 and UNISIM list DYNAMIC; only TWO24 / FOUR12
    force USE_MULT=NONE), the fixups override it under SIMD, and
    random_params with the fixups can produce it."""
    for legal in (_legal_e1, _legal_e2):
        assert legal({'USE_SIMD': 'ONE48', 'USE_MULT': 'DYNAMIC'})
        assert not legal({'USE_SIMD': 'TWO24', 'USE_MULT': 'DYNAMIC'})
        assert not legal({'USE_SIMD': 'FOUR12', 'USE_MULT': 'DYNAMIC'})
    p = {'USE_SIMD': 'TWO24', 'USE_MULT': 'DYNAMIC'}
    gen_design._fix_dsp48e1(p, random.Random(0))
    assert p['USE_MULT'] == 'NONE' and p['MREG'] == '0'
    p = {'USE_SIMD': 'FOUR12', 'USE_MULT': 'DYNAMIC'}
    gen_design._fix_dsp48e2(p, random.Random(0))
    assert p['USE_MULT'] == 'NONE' and p['MREG'] == '0'
    for ref, legal in (('DSP48E1', _legal_e1), ('DSP48E2', _legal_e2)):
        d = _design(0, [ref], [('%s_X0Y0' % ref, ref)])
        found = False
        for seed in range(200):
            d.rng = random.Random(seed)
            p = d.random_params(ref)
            assert legal(p), (ref, seed, p)
            if p.get('USE_SIMD', 'ONE48') == 'ONE48' and \
                    p.get('USE_MULT') == 'DYNAMIC':
                found = True
        assert found, 'random_params never produced (ONE48, DYNAMIC) ' \
                      'for %s' % ref


# ---------------------------------------------------------------------------
# _fix_dsp48e1 extension
# ---------------------------------------------------------------------------

def test_checker_rejects_known_bad_e1():
    bad = [
        {'AREG': '0', 'ACASCREG': '1'},
        {'USE_SIMD': 'FOUR12', 'USE_MULT': 'MULTIPLY'},
        {'USE_MULT': 'NONE', 'MREG': '1'},
        {'OPMODEREG': '1', 'CARRYINSELREG': '0'},
    ]
    for p in bad:
        assert not _legal_e1(p), p
    assert _legal_e1({'AREG': '2', 'ACASCREG': '2'})


def test_fix_dsp48e1_legal_over_seeds():
    d = _design(0, ['DSP48E1'], [('DSP48E1_X0Y0', 'DSP48E1')])
    for seed in range(500):
        d.rng = random.Random(seed)
        p = d.random_params('DSP48E1')
        assert _legal_e1(p), (seed, p)


def test_fix_dsp48e1_preserves_variety():
    d = _design(0, ['DSP48E1'], [('DSP48E1_X0Y0', 'DSP48E1')])
    seen = {}
    for seed in range(500):
        d.rng = random.Random(seed)
        p = d.random_params('DSP48E1')
        for k in ('AREG', 'ACASCREG', 'USE_SIMD', 'USE_MULT', 'MREG',
                  'OPMODEREG', 'CARRYINSELREG'):
            seen.setdefault(k, set()).add(p.get(k))
    for k in ('AREG', 'USE_SIMD', 'USE_MULT'):
        assert len(seen[k]) >= 2, (k, seen[k])


def test_fix_dsp48e1_absent_key_gap():
    """Regression anchor: absent AREG (default 1) with ACASCREG 2 was an
    illegal pair surviving the old `continue`."""
    p = {'ACASCREG': '2'}
    gen_design._fix_dsp48e1(p, random.Random(1))
    assert p['ACASCREG'] == '1'
    assert _legal_e1(p)


# ---------------------------------------------------------------------------
# recipe_dsp48e2 (end-to-end against the emitted Tcl)
# ---------------------------------------------------------------------------

def test_recipe_dsp48e2_emits_legal_design(tmp_path):
    d = _design(7, ['DSP48E2'],
                [('DSP48E2_X0Y0', 'DSP48E2'), ('DSP48E2_X0Y1', 'DSP48E2')])
    gen_design.recipe_hard(d, 'DSP48E2_X0Y0', 'DSP48E2')
    assert 'DSP48E2_X0Y0' in d.sites_used
    # A second call on the same site is a no-op.
    n_before = len(d.lines)
    gen_design.recipe_dsp48e2(d, 'DSP48E2_X0Y0', 'DSP48E2')
    assert len(d.lines) == n_before
    d.emit(str(tmp_path / 'design.tcl'))
    text = (tmp_path / 'design.tcl').read_text()
    site, props = _parse_cell(text, 'DSP48E2')
    assert site == 'DSP48E2_X0Y0'
    assert _legal_e2(props), props
    # CLK is a hard clock sink (emit drives it from a global clock).
    assert any(p == 'c1/CLK' and kind == 'clock_hard'
               for p, _, _, kind in d.sinks)
    # DSP_VCC / DSP_GND tie-offs (the recipe_hard DSP48 policy): every
    # tied pin appears on the emitted nl_const0 / nl_const1 line of its
    # value, and both polarities occur (the tie-offs are 70/30 VCC/GND).
    assert d.ties
    assert any(v for _, v in d.ties) and any(not v for _, v in d.ties)
    const = {}
    for line in text.splitlines():
        m = re.match(r'^nl_conn (nl_const[01]) \{(.*)\}$', line)
        if m:
            const.setdefault(m.group(1), set()).update(m.group(2).split())
    for pin, v in d.ties:
        assert pin in const['nl_const1' if v else 'nl_const0'], (pin, v)
    # Cascade pins never appear on any net.
    pins = _net_pins(text)
    for p in pins:
        name = p.split('/', 1)[-1]
        assert not gen_design.CASCADE_PINS.search(name), p


def test_recipe_dsp48e2_sweep(tmp_path):
    """The structured sweep covers every legal (USE_SIMD, USE_MULT) and
    (A|B)REG / (A|B)CASCREG combination across seeds."""
    simd_mult, reg_ab, reg_b = set(), set(), set()
    for seed in range(100):
        d = _design(seed, ['DSP48E2'], [('DSP48E2_X0Y0', 'DSP48E2')])
        gen_design.recipe_hard(d, 'DSP48E2_X0Y0', 'DSP48E2')
        path = tmp_path / ('d%d.tcl' % seed)
        d.emit(str(path))
        _, props = _parse_cell(path.read_text(), 'DSP48E2')
        assert _legal_e2(props), props
        simd_mult.add((props['USE_SIMD'], props['USE_MULT']))
        reg_ab.add((props['AREG'], props['ACASCREG']))
        reg_b.add((props['BREG'], props['BCASCREG']))
    assert simd_mult == _SIMD_MULT
    assert reg_ab == _REG_PAIRS
    assert reg_b == _REG_PAIRS


# ---------------------------------------------------------------------------
# recipe_cmac (Stage 1 smoke test)
# ---------------------------------------------------------------------------

def test_recipe_cmac_minimal(tmp_path):
    d = _design(3, ['CMACE4'], [('CMACE4_X0Y0', 'CMACE4')])
    # A fabric driver so the clock sinks get driven at emit time.
    d.sources.append(('c9/D', 0, 0))
    gen_design.recipe_hard(d, 'CMACE4_X0Y0', 'CMACE4')
    d.emit(str(tmp_path / 'design.tcl'))
    text = (tmp_path / 'design.tcl').read_text()
    site, props = _parse_cell(text, 'CMACE4')
    assert site == 'CMACE4_X0Y0'
    # SIM_DEVICE is skipped by random_params (the primitive default is
    # used, i.e. no property is emitted); so are the sim-only
    # test-mode generics (recipe_cmac's skip list).
    assert 'SIM_DEVICE' not in props
    assert 'TEST_MODE_PIN_CHAR' not in props
    assert 'CTL_TEST_MODE_PIN_CHAR' not in props
    assert 'CTL_RX_MAX_PACKET_LEN' in props  # random CTL_* generics
    # TX_CLK / RX_CLK are hard clock sinks.
    kinds = {p: kind for p, _, _, kind in d.sinks}
    assert kinds.get('c1/TX_CLK') == 'clock_hard'
    assert kinds.get('c1/RX_CLK') == 'clock_hard'
    # DRP_CLK, lane clocks and the resets are tied low.
    tied = dict(d.ties)
    for pin in ('DRP_CLK', 'TX_RESET', 'RX_RESET'):
        assert tied.get('c1/' + pin) == 0, pin
    for i in range(10):
        assert tied.get('c1/RX_SERDES_CLK[%d]' % i) == 0
        assert tied.get('c1/RX_SERDES_RESET[%d]' % i) == 0
    # Stage 1 must not invent GT / serdes connections: only the ties to
    # constants (nl_conn) touch those pins, no net does (nl_net).
    pins = []
    for line in text.splitlines():
        if line.startswith('nl_net '):
            pins += [t.strip('{}') for t in line.split()[2:]]
    for p in pins:
        name = p.split('/', 1)[-1]
        assert 'SERDES' not in name, p