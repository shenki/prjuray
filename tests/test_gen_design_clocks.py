# Copyright 2020-2026 F4PGA Authors
# SPDX-License-Identifier: Apache-2.0
"""Tests for the clock-buffer input driver exclusion in gen_design's
emit() (the Vivado 2025.2 US+ locked-non-CIO-to-BUFG placer DRC
segfault of the dsp2 pilot).

The pilot correlation (build/designs/xcku3p/dsp2): the crash
(place_design's precondition DRC, HAPIClkRuleDesSniff null deref)
correlates with a locked (LOCed) non-CIO driver on a BUFG data-input
net -- present in every crashing design (seeds 3, 5, 6, 11) and
absent from every completed non-crasher, but not a proven sufficient
condition: seeds 7, 8 and 10 ran to the bitstream with such a net
(the exact crash geometry is decided inside Vivado's rule sniffer,
invisible from the netlist).  The filter therefore removes that
driver class entirely; it keys on the primitive class at emit() time
and never consults BUFGCE properties.  The invariant tested here is
re-derived independently from the emitted Tcl: the driver cell of a
clock-buffer data-input net is never a cell emitted with a site
(LOC = "locked").

Synthetic primitives mirror the dump_prims.tcl output (``Prim`` objects
with ``(default, values)`` params and pins from the UNISIM headers),
and a fake die provides the site attributes the recipes touch.
"""
import random
import re

import gen_design
import prims as primlib


# ---------------------------------------------------------------------------
# Synthetic primitives (pin subsets of the UNISIM DSP48E2 / BUFG headers)
# ---------------------------------------------------------------------------

_E2_IN = [('IN', p) for p in
          (['A[%d]' % i for i in range(4)] + ['CLK'] +
           ['OPMODE[%d]' % i for i in range(2)] + ['CEA1', 'CEB1'])]
# The pilot's crash drivers were P[..], XOROUT[..], PATTERNBDETECT and
# CARRYOUT[..] outputs: all non-cascade, all sourced by the recipe.
_E2_OUT = [('OUT', p) for p in
           (['P[%d]' % i for i in range(8)] +
            ['XOROUT[0]', 'XOROUT[1]', 'PATTERNBDETECT', 'CARRYOUT[0]'])]
_BUFGCE_PINS = [('OUT', 'O'), ('IN', 'CE'), ('IN', 'I')]
_BUFGCTRL_PINS = [('OUT', 'O')] + [
    ('IN', p) for p in ('CE0', 'CE1', 'I0', 'I1', 'IGNORE0', 'IGNORE1',
                        'S0', 'S1')]
# UNISIM data input pins of the fixture's clock buffers (independent
# of gen_design's own regexps: the regexp sets have their own test).
_DATA_IN = {'BUFGCE': ('I',), 'BUFGCTRL': ('I0', 'I1')}


def _dsp_params():
    return {'AREG': ('1', ['0', '1', '2']),
            'ACASCREG': ('1', ['0', '1', '2']),
            'BREG': ('1', ['0', '1', '2']),
            'BCASCREG': ('1', ['0', '1', '2']),
            'USE_MULT': ('MULTIPLY', ['NONE', 'MULTIPLY', 'DYNAMIC']),
            'USE_SIMD': ('ONE48', ['ONE48', 'TWO24', 'FOUR12']),
            'OPMODEREG': ('1', ['0', '1']),
            'CARRYINSELREG': ('1', ['0', '1'])}


def _bufg_params():
    return {'CE_TYPE': ('ASYNC', ['ASYNC', 'SYNC']),
            'IS_CE_INVERTED': ("1'b0", []),
            'IS_I_INVERTED': ("1'b0", []),
            'STARTUP_SYNC': ('TRUE', ['TRUE', 'FALSE'])}


def _prim(ref):
    if ref == 'DSP48E2':
        p = primlib.Prim(ref, 'DSP', 'DSP', _E2_IN + _E2_OUT)
        p.params = _dsp_params()
    elif ref == 'BUFGCE':
        p = primlib.Prim(ref, 'CLOCK', 'BUFFER', _BUFGCE_PINS)
        p.params = _bufg_params()
    else:
        p = primlib.Prim(ref, 'CLOCK', 'MUX', _BUFGCTRL_PINS)
        p.params = {}
    return p


class _FakeDie:
    """The site attributes Design / the recipes touch."""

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
        self.part = 'xcku3p-ffvb676-2L-e'
        self.device = 'xcku3p'
        self.arch = 'kintexu'


def _design(seed, refs, sites):
    prims = {r: _prim(r) for r in refs}
    return gen_design.Design(_FakeDie(sites), prims, random.Random(seed))


def _bufg_dsp_design(seed, fabric=False):
    """The pilot's dense-DSP shape: two unLOCed BUFGCEs (recipe_bufg)
    whose grid bucket is full of LOCed DSP48E2 outputs.  With
    ``fabric`` six unLOCed LUT6 sources join the pool (the real
    designs always have slice fabric around the clock buffers)."""
    sites = [('BUFGCE_X0Y0', 'BUFGCE'), ('BUFGCE_X1Y1', 'BUFGCE')]
    sites += [('DSP48E2_X%dY%d' % (i, j), 'DSP48E2')
              for i in range(2) for j in range(2)]
    d = _design(seed, ['BUFGCE', 'DSP48E2'], sites)
    gen_design.recipe_bufg(d, 'BUFGCE_X0Y0')
    gen_design.recipe_bufg(d, 'BUFGCE_X1Y1')
    for s in ('DSP48E2_X0Y0', 'DSP48E2_X1Y1',
              'DSP48E2_X0Y1', 'DSP48E2_X1Y0'):
        gen_design.recipe_dsp48e2(d, s, 'DSP48E2')
    if fabric:
        for _ in range(6):
            n = d.cell('LUT6')
            d.add_source(n + '/O', 'BUFGCE_X0Y0')
    return d


def _emit(d, path):
    d.emit(str(path))
    return open(str(path)).read()


def _parse(text):
    """(cell refs, cell LOCed set, nets, const pins) of an emitted Tcl:
    the locked-driver rule re-derived from the output, independent of
    the Design registries the patch adds.  nl_cell's props hold nested
    braces, so the site / bel fields are matched anchored at the end of
    the line (they are single tokens: empty in every recipe)."""
    refs, loced = {}, set()
    nets, const = [], set()
    for line in text.splitlines():
        m = re.match(r'^nl_cell (\S+) (\S+) .* \{(\S*)\} \{(\S*)\}$', line)
        if m:
            refs[m.group(1)] = m.group(2)
            if m.group(3):
                loced.add(m.group(1))
            continue
        m = re.match(r'^nl_net \S+ \{(.*)\}$', line)
        if m:
            nets.append(m.group(1).split())
            continue
        m = re.match(r'^nl_conn (nl_const\d) \{(.*)\}$', line)
        if m:
            const.update(m.group(2).split())
    return refs, loced, nets, const


def _clkbuf_i_pins(refs):
    """Data input pins (I / I0 / I1 per UNISIM) of every clock-buffer
    cell of the emitted design, by the fixture's own pin tables."""
    out = set()
    for cell, ref in refs.items():
        if ref in _DATA_IN and gen_design.CLOCK_BUF_REFS.match(ref):
            out |= {cell + '/' + p for p in _DATA_IN[ref]}
    return out


# ---------------------------------------------------------------------------
# Registries and regexps backing the exclusion
# ---------------------------------------------------------------------------

def test_clock_buf_regexp_sets():
    for ref in ('BUFGCE', 'BUFG', 'BUFGCTRL', 'BUFGMUX', 'BUFH', 'BUFHCE',
                'BUFGCE_DIV', 'BUFG_GT', 'BUFG_PS', 'BUFR', 'BUFIO',
                'BUFMR', 'BUFMRCE'):
        assert gen_design.CLOCK_BUF_REFS.match(ref), ref
    for ref in ('DSP48E2', 'DSP48E1', 'CMACE4', 'MMCME3_ADV', 'PLLE4_ADV',
                'LUT6', 'CARRY8', 'FDRE', 'RAMB36E2', 'IBUFDS_GTE3'):
        assert not gen_design.CLOCK_BUF_REFS.match(ref), ref
    for pin in ('I', 'I0', 'I1'):
        assert gen_design.CLOCK_BUF_DATA_IN.match(pin), pin
    # CE / S / IGNORE control pins are not clock-path pins: the pilot's
    # completed seed 9 ran DSP48E2 outputs on BUFGCE CE nets fine.
    for pin in ('CE', 'CE0', 'CLR', 'S0', 'S1', 'IGNORE0', 'CLK', 'O'):
        assert not gen_design.CLOCK_BUF_DATA_IN.match(pin), pin


def test_locked_cell_registry():
    """cell() records the primitive and marks LOCed cells; recipe_bufg's
    BUFGs stay unLOCed (the placer places them), recipe_dsp48e2's DSPs
    are LOCed (locked sources).  recipe_bufg registers the BUFG I / CE
    sinks as plain data sinks -- the pilot's representation: no kind
    marks them as clock pins, which is why the exclusion keys on the
    primitive, not on the sink kind."""
    d = _design(0, ['BUFGCE', 'DSP48E2'],
                [('BUFGCE_X0Y0', 'BUFGCE'), ('DSP48E2_X0Y1', 'DSP48E2')])
    lut = d.cell('LUT6')            # unLOCed fabric cell
    dsp = d.cell('DSP48E2', 'DSP48E2_X0Y1')
    assert d.cellrefs[lut] == 'LUT6' and lut not in d.locked
    assert d.cellrefs[dsp] == 'DSP48E2' and dsp in d.locked
    gen_design.recipe_bufg(d, 'BUFGCE_X0Y0')
    bufgs = [c for c, r in d.cellrefs.items() if r == 'BUFGCE']
    assert bufgs and not (set(bufgs) & d.locked)
    kinds = {p: k for p, _, _, k in d.sinks}
    for c in bufgs:
        assert kinds[c + '/I'] == 'data' and kinds[c + '/CE'] == 'data'
    gen_design.recipe_dsp48e2(d, 'DSP48E2_X0Y1', 'DSP48E2')
    dsps = [c for c, r in d.cellrefs.items() if r == 'DSP48E2']
    assert dsps and set(dsps) <= d.locked


def test_pad_macros_registered_locked():
    """recipe_io's nl_iob cells join the locked set (a pad output must
    not drive a clock-buffer input through the generic data path).
    (Only the in / diffin / inout modes instantiate without extra
    primitives -- IBUF / IBUFDS / IOBUF are IO_MACROS.)"""
    found = 0
    for seed in range(20):
        d = _design(seed, [], [('HPIOB_X0Y0', 'HPIOB')])
        gen_design.recipe_io(d, 'HPIOB_X0Y0', 'HPIOB')
        ios = [c for c in d.cellrefs if re.match(r'^io\d+$', c)]
        for c in ios:
            assert c in d.locked, (seed, c)
        found += len(ios)
    assert found > 0, 'recipe_io never instantiated in 20 seeds'


# ---------------------------------------------------------------------------
# The exclusion itself (regression anchor for the pilot segfault)
# ---------------------------------------------------------------------------

def test_bufg_i_never_locked_driven(tmp_path):
    """No emitted net puts a LOCed (locked) cell output on a clock
    buffer data input.  Dense-DSP fixture, 50 seeds: before the fix,
    294/300 seeds of this shape produced e.g. seed 0's
    ``c3/P[1] (DSP48E2) -> c1/I`` -- the exact topology of the
    pilot's crashing seeds (3, 5, 6, 11).  Mutation check: reverting
    the emit() filter (or the cellrefs registry) fails this test at
    seed 0."""
    for seed in range(50):
        d = _bufg_dsp_design(seed)
        text = _emit(d, tmp_path / ('bufg%d.tcl' % seed))
        refs, loced, nets, _ = _parse(text)
        i_pins = _clkbuf_i_pins(refs)
        assert i_pins, 'fixture lost its BUFGCE I pins'
        for pins in nets:
            drv = pins[0].split('/', 1)[0]
            if set(pins[1:]) & i_pins:
                assert drv not in loced, (seed, pins)


def test_bufg_i_fabric_and_const_topology_kept(tmp_path):
    """The exclusion does not collapse the topology: with fabric sources
    around, BUFGCE I nets are still drawn from unLOCed fabric cells,
    constant ties still occur, and no I pin is ever left floating
    (recipe_bufg's sinks are soft: const or net, never float)."""
    fab, const_pins = 0, set()
    for seed in range(50):
        d = _bufg_dsp_design(seed, fabric=True)
        text = _emit(d, tmp_path / ('fab%d.tcl' % seed))
        refs, loced, nets, const = _parse(text)
        i_pins = _clkbuf_i_pins(refs)
        seen = set()
        for pins in nets:
            drv = pins[0].split('/', 1)[0]
            for q in set(pins[1:]) & i_pins:
                seen.add(q)
                assert drv not in loced, (seed, pins)
                if refs[drv] == 'LUT6':
                    fab += 1
        const_pins |= const & i_pins
        # soft sinks: every I pin is on a net or a const line
        for q in i_pins:
            assert q in seen or q in const, (seed, q)
    assert fab > 0, 'no fabric driver drawn in 50 seeds'
    assert const_pins, 'no constant tie drawn in 50 seeds'


def test_bufg_ce_still_accepts_macro_drivers(tmp_path):
    """The exclusion is scoped to the data input pins: BUFGCE CE nets
    may still be driven by DSP48E2 outputs (pilot seed 9 completed to
    the bitstream with c5613/CARRYOUT[1] and c5623/XOROUT[3] on its
    BUFGCE CE nets)."""
    found = 0
    for seed in range(50):
        d = _bufg_dsp_design(seed)
        text = _emit(d, tmp_path / ('ce%d.tcl' % seed))
        refs, loced, nets, _ = _parse(text)
        ce_pins = {c + '/CE' for c, r in refs.items()
                   if r in ('BUFGCE', 'BUFGCTRL')}
        for pins in nets:
            drv = pins[0].split('/', 1)[0]
            if drv in loced and set(pins[1:]) & ce_pins:
                found += 1
    assert found > 0, 'CE pins never drew a locked driver in 50 seeds'


def test_connect_drivers_bypass_the_filter(tmp_path):
    """The dedicated clock paths are untouched: connect() (how the
    MMCM / PLL / GT recipes feed global_buffer and friends) emits its
    net verbatim, even from a LOCed cell output onto a BUFG I pin."""
    d = _design(0, ['BUFGCE'],
                [('MMCME3_ADV_X0Y1', 'MMCME3_ADV'),
                 ('BUFGCE_X0Y0', 'BUFGCE')])
    mmcm = d.cell('MMCME3_ADV', 'MMCME3_ADV_X0Y1')   # LOCed: locked
    b = d.cell('BUFGCE')                             # unLOCed
    assert mmcm in d.locked and b not in d.locked
    d.connect(mmcm + '/CLKOUT0', [b + '/I'])
    text = _emit(d, tmp_path / 'connect.tcl')
    _, loced, nets, _ = _parse(text)
    assert mmcm in loced
    assert any(pins[0] == mmcm + '/CLKOUT0' and b + '/I' in pins[1:]
               for pins in nets), text


def test_recipe_hard_clock_buffer_inputs_protected(tmp_path):
    """The same exclusion covers the recipe_hard instantiation of a
    clock buffer (the BUFGCTRL / BUFGCE site types of SITE_REFS): with
    an empty clock pool its I0 / I1 sinks (kind clock_hard) fall
    through to the data path, where locked sources must be excluded;
    unLOCed fabric drivers still get drawn."""
    fab = 0
    for seed in range(40):
        sites = [('BUFGCTRL_X0Y0', 'BUFGCTRL')] + [
            ('DSP48E2_X%dY%d' % (i, j), 'DSP48E2')
            for i in range(2) for j in range(2)]
        d = _design(seed, ['BUFGCTRL', 'DSP48E2'], sites)
        gen_design.recipe_hard(d, 'BUFGCTRL_X0Y0', 'BUFGCTRL')
        for s in ('DSP48E2_X0Y0', 'DSP48E2_X1Y1',
                  'DSP48E2_X0Y1', 'DSP48E2_X1Y0'):
            gen_design.recipe_dsp48e2(d, s, 'DSP48E2')
        for _ in range(4):
            n = d.cell('LUT6')
            d.add_source(n + '/O', 'BUFGCTRL_X0Y0')
        assert not d.clocks, 'fixture must have an empty clock pool'
        text = _emit(d, tmp_path / ('hard%d.tcl' % seed))
        refs, loced, nets, _ = _parse(text)
        i_pins = _clkbuf_i_pins(refs)
        assert i_pins == {'c1/I0', 'c1/I1'}, i_pins
        kinds = {p: k for p, _, _, k in d.sinks if p in i_pins}
        assert set(kinds.values()) == {'clock_hard'}, kinds
        for pins in nets:
            drv = pins[0].split('/', 1)[0]
            if set(pins[1:]) & i_pins:
                assert drv not in loced, (seed, pins)
                if refs[drv] == 'LUT6':
                    fab += 1
    assert fab > 0, 'no fabric driver drawn in 40 seeds'