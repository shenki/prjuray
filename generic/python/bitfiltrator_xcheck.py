#!/usr/bin/env python3
# Copyright 2020-2026 F4PGA Authors
# SPDX-License-Identifier: Apache-2.0
"""Cross-check the published UltraScale+ database against bitfiltrator.

bitfiltrator (EPFL VLSC) independently extracted the LUT / FF / BRAM
bit positions of UltraScale(+) devices from bitstreams; its published
resources are an external ground-truth source for our segbits hold-out
data (gate G5-bitfiltrator).  This tool compares, per tile type:

(a) LUT INIT positions -- every LUT variant the published DB names:
    the 64-bit 6LUT space in full (named lines are position-checked,
    unnamed positions are classified), and the named 5LUT lines
    (INIT[30:0] of the 32-bit 5LUT space -- a 5LUT INIT[i] lives at
    the 6LUT INIT[i] position, so both variants are checked against
    the same external table);
(b) FF INIT positions (the base FFINIT=INIT* lines, 16 BELs);
(c) BRAM content + parity positions (region 1 -- the RAMB18E2_L/U and
    the interleaved RAMB36E2 layouts below);
(d) positions bitfiltrator publishes that our segbits does not name:
    default-classified (the position is in defaults_<type>.db) or
    truly missing (listed and counted -- a failure).

BRAM BEL layouts (verified by exact bijection over the published DB,
2026-12-17: 36,864 / 36,864 RAMB36E2 points, zero ambiguity):

* ``RAMB18E2_L`` / ``RAMB18E2_U`` (RAMB18 sites): ``INIT_00..3F`` and
  ``INITP_00..07`` x 256 bits; flat index ``group * 256 + bit``; the
  18-K half is the site's own Y offset -- RAMB18E2_L on an even Y
  (table ``Y_ofst`` y mod 24), RAMB18E2_U on an odd Y.
* ``RAMB36E2`` (RAMB36 sites): ``INIT_00..7F`` and ``INITP_00..0F`` x
  256 bits; every 256-bit group spans both 18-K halves bit by bit --
  flat index ``group * 128 + (bit // 2)``, half = ``bit % 2`` (even
  bits lower, odd bits upper), so the BEL is compared against table
  ``Y_ofst`` y mod 24 and the next one (RAMB36 sites sit on even Y).

Y_ofst convention (bitfiltrator ``bit_locator.py``, UG574): the
encodings are per major column, so a tile's table index is its site Y
modulo the column height -- 60 CLBs (the CLE tables) or 24 18-K BRAMs
(the BRAM tables) per column.

Naming direction (no names to map): bitfiltrator publishes positional
data only.  Our DB's ``&`` conjunction names (e.g.
``AFF.FFORLATCH=LATCH&SLICE_X0Y0.FFMUXA1.SP.XORIN.OUT1``) are the
lexicographic-canonical form mkdb has produced since a5ad192 and the
old published DB carries them identically -- the positional comparison
skips them, together with the ``@`` conditioned names and the FFMUX /
OUTMUX mux-tree endpoint lines; each kind is counted under its own
bucket (``conjunctive`` / ``conditioned`` / ``ffmux`` / ``outmux`` /
``other``), never read as corruption.  The comparison is
position-to-position, name-free in both directions.

External reference data: bitfiltrator, (c) 2022 EPFL VLSC, MIT
License -- its published ``resources/`` (device and architecture JSONs)
are read, not vendored; point ``--bitfiltrator`` at a checkout (the
directory may be the checkout root or its ``resources/``).

Usage::

    bitfiltrator_xcheck.py --bitfiltrator <path> [--db <root>]
        [--die <die>]... [--out <report.md>] [--jobs N]

Exit codes (the check.py / bitinspect.py convention of this package):
0 clean, 1 disagreements, 2 usage errors.  Decision path: main() maps
UsageError -- bad --bitfiltrator / --db paths, an unknown or
unmappable --die, malformed bitfiltrator resources -- to 2; run()
returns 1 when any compared point disagrees or is truly missing,
else 0.
"""
import argparse
import collections
import concurrent.futures
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import dbquery

CLE_TYPES = ('CLEL_L', 'CLEL_R', 'CLEM', 'CLEM_R')
LETTERS = 'ABCDEFGH'
FF_BELS = tuple(f'{l}{s}' for l in LETTERS for s in ('FF', 'FF2'))
# UG574 column heights (bitfiltrator arch_spec.py cites the same).
CLB_PER_COLUMN = 60
BRAM18_PER_COLUMN = 24
LUT_BITS = 64
CONTENT_BITS = 16384  # flat INIT index space of one 18-K half
PARITY_BITS = 2048
# BEL -> (content groups, parity groups) of the region-1 DB lines.
BRAM_BELS = {
    'RAMB18E2_L': (64, 8),
    'RAMB18E2_U': (64, 8),
    'RAMB36E2': (128, 16),
}
SITE_Y_RE = re.compile(r'_X\d+Y(\d+)$')
LUT_BEL_RE = re.compile(r'^([A-H])([56])LUT$')
INIT_RE = re.compile(r'^INIT\[(\d+)\]$')
FF_BEL_RE = re.compile(r'^[A-H]FF2?$')
FF_INIT_RE = re.compile(r'^FFINIT=INIT\d$')
BRAM_RE = re.compile(r'^INIT(P)?_([0-9A-F]{2})\[(\d+)\]$')
EXAMPLES = 12


class UsageError(Exception):
    """CLI / input-shape error (exit code 2)."""


# ---------------------------------------------------------------------------
# bitfiltrator resources


def resources_dir(path):
    """The bitfiltrator ``resources/`` of a checkout (or the directory
    itself when it is the resources directory)."""
    if os.path.isdir(os.path.join(path, 'archs')):
        return path
    cand = os.path.join(path, 'resources')
    if os.path.isdir(os.path.join(cand, 'archs')):
        return cand
    raise UsageError(
        f'no bitfiltrator resources (archs/) under {path} -- point '
        '--bitfiltrator at the checkout or its resources/ directory')


def load_parts_map(res):
    """parts_all.json -> {part: (arch, device)}."""
    path = os.path.join(res, 'parts_all.json')
    if not os.path.isfile(path):
        raise UsageError(f'bitfiltrator resources without '
                         f'parts_all.json: {res}')
    with open(path) as f:
        data = json.load(f)
    part2 = {}
    for label, devs in data.items():
        low = label.lower()
        if 'ultrascale+' in low:
            arch = 'ULTRASCALE_PLUS'
        elif 'ultrascale' in low:
            arch = 'ULTRASCALE'
        else:
            continue
        for dev, parts in devs.items():
            for p in parts:
                part2[p] = (arch, dev)
    return part2


def device_info(res, dev):
    """(path or None, idcode or None) of a bitfiltrator device file."""
    path = os.path.join(res, 'devices', f'{dev}.json')
    if not os.path.isfile(path):
        return None, None
    with open(path) as f:
        d = json.load(f)
    if d.get('device') != dev:
        raise UsageError(f'bitfiltrator device file mislabeled: {path} '
                         f'declares {d.get("device")!r}')
    idc = None
    for slr in (d.get('slrs') or {}).values():
        idc = slr.get('idcode')
        break
    return path, idc


def load_arch(res, arch):
    """The architecture summary JSON, shape-validated (a format drift
    is a usage error, not a silent mismatch)."""
    path = os.path.join(res, 'archs', f'{arch}.json')
    if not os.path.isfile(path):
        raise UsageError(f'bitfiltrator has no {arch} summary: {path}')
    with open(path) as f:
        data = json.load(f)
    want = {str(i) for i in range(CLB_PER_COLUMN)}
    for tt in CLE_TYPES:
        t = data.get(tt)
        if t is None or 'LutLoc' not in t or 'RegLoc' not in t:
            raise UsageError(f'{arch} summary lacks the {tt} tables')
        for loc in ('LutLoc', 'RegLoc'):
            if set(t[loc]['Y_ofst']) != want:
                raise UsageError(f'{arch} {tt} {loc} Y_ofst keys are '
                                 f'not 0..{CLB_PER_COLUMN - 1}')
            for y in t[loc]['Y_ofst'].values():
                if loc == 'LutLoc':
                    for bel in y['minor']:
                        n = len(y['minor'][bel])
                        if n != LUT_BITS:
                            raise UsageError(f'{arch} {tt} {loc} '
                                             f'{bel} has {n} entries, '
                                             f'expected {LUT_BITS}')
                        if len(y['frame_ofst'][bel]) != n:
                            raise UsageError(f'{arch} {tt} {loc} '
                                             f'{bel} minor/'
                                             'frame_ofst mismatch')
                elif set(y['minor']) != set(FF_BELS) \
                        or set(y['frame_ofst']) != set(FF_BELS):
                    raise UsageError(f'{arch} {tt} {loc} BELs are not '
                                     'the 16 FF BELs')
    b = data.get('BRAM')
    if b is None or 'BramMemLoc' not in b \
            or 'BramMemParityLoc' not in b:
        raise UsageError(f'{arch} summary lacks the BRAM tables')
    want_b = {str(i) for i in range(BRAM18_PER_COLUMN)}
    for loc, size in (('BramMemLoc', CONTENT_BITS),
                      ('BramMemParityLoc', PARITY_BITS)):
        if set(b[loc]['Y_ofst']) != want_b:
            raise UsageError(f'{arch} {loc} Y_ofst keys are not '
                             f'0..{BRAM18_PER_COLUMN - 1}')
        for y in b[loc]['Y_ofst'].values():
            if len(y['minor']) != size or len(y['frame_ofst']) != size:
                raise UsageError(f'{arch} {loc} table is not {size} '
                                 'entries')
    return data


def checkout_rev(path):
    """Commit id of a checkout, read from its HEAD file (None if
    unknown) -- the xcheck_prjxray.py convention."""
    d = os.path.join(path, '.git')
    head = os.path.join(d, 'HEAD')
    if not os.path.exists(head):
        return None
    ref = open(head).read().strip()
    if not ref.startswith('ref: '):
        return ref
    ref = ref[5:]
    p = os.path.join(d, ref)
    if os.path.exists(p):
        return open(p).read().strip()
    p = os.path.join(d, 'packed-refs')
    if os.path.exists(p):
        for line in open(p):
            x = line.split()
            if len(x) == 2 and x[1] == ref:
                return x[0]
    return None


# ---------------------------------------------------------------------------
# Registry-driven die mapping


class Die:
    """The registry die shape this tool reads (dies.DieInfo)."""

    def __init__(self, name, arch, devices, parts):
        self.name = name
        self.arch = arch
        self.devices = list(devices)
        self.parts = list(parts)


def map_dies(registry, res, part2, wants):
    """Registry-driven die -> bitfiltrator device mapping.

    ``registry`` is an iterable of die records (the ``dies.DieInfo``
    shape: ``name``, ``arch``, ``devices``, ``parts``).  A die maps
    when it is UltraScalePlus and at least one of its registry devices
    has a bitfiltrator device JSON; the architecture summary comes from
    the die's parts via parts_all.json.  Returns ``(rows, notes)``;
    raises UsageError for a wanted die that is unknown or unmappable.
    """
    known = {d.name for d in registry}
    for w in wants or ():
        if w not in known:
            raise UsageError(f'--die {w}: not a die of the registry '
                             '(generic/python/dies.py)')
    rows, notes = [], []
    for d in registry:
        wanted = wants is not None and d.name in wants
        if d.arch != 'UltraScalePlus':
            if wanted:
                raise UsageError(f'die {d.name}: {d.arch} -- this '
                                 'cross-check targets the '
                                 'UltraScalePlus published database')
            if wants is None:
                notes.append(f'die {d.name}: {d.arch} -- outside the '
                             'UltraScalePlus database this tool checks')
            continue
        covered = []
        for dev in d.devices:
            path, idc = device_info(res, dev)
            if path is not None:
                covered.append((dev, idc))
        if not covered:
            if wanted:
                raise UsageError(f'die {d.name}: bitfiltrator has no '
                                 f'device JSON for '
                                 f'{", ".join(d.devices)}')
            if wants is None:
                notes.append(f'die {d.name}: bitfiltrator has no device '
                             f'JSON for {", ".join(d.devices)}')
            continue
        if len(covered) < len(d.devices):
            miss = [x for x in d.devices
                    if x not in dict(covered)]
            notes.append(f'die {d.name}: devices without a bitfiltrator '
                         f'JSON: {", ".join(miss)}')
        arch = None
        for p in d.parts:
            hit = part2.get(p)
            if hit is not None:
                arch = hit[0]
                break
        if arch is None:
            if wanted:
                raise UsageError(f'die {d.name}: parts not listed in '
                                 'bitfiltrator parts_all.json')
            notes.append(f'die {d.name}: parts not listed in bitfiltrator '
                         'parts_all.json')
            continue
        if not wanted and wants is not None:
            continue
        rows.append({'die': d.name, 'devices': d.devices,
                     'covered': covered, 'arch': arch})
    if not rows:
        raise UsageError('no selected die maps to a bitfiltrator device')
    return rows, notes


# ---------------------------------------------------------------------------
# Database side


def load_defaults(db_root, ttype, k=None):
    """The set of (minor, offset) bits of defaults_<type>[.k].db
    (empty when the file is absent)."""
    suffix = ttype.lower() + (f'.{k}' if k else '')
    path = os.path.join(db_root, f'defaults_{suffix}.db')
    out = set()
    if os.path.exists(path):
        for line in open(path):
            if line.strip():
                mi, _, of = line.split()[0].partition('_')
                out.add((int(mi), int(of)))
    return out


def _pos(tok):
    mi, _, of = tok.partition('_')
    return int(mi), int(of)


def _name_skip_kind(name, parts):
    """Which skip bucket a name that is not a single BEL feature
    position falls in, or None when it splits into exactly 4 parts
    and carries no ``&`` / ``@`` (so the caller parses it):
    ``conjunctive`` / ``conditioned`` names, the ``FFMUX*`` /
    ``OUTMUX*`` mux-tree endpoint lines (which do not split into
    BEL.site.bel.feature), or ``other``."""
    if '&' in name:
        return 'conjunctive'
    if '@' in name:
        return 'conditioned'
    if len(parts) == 4:
        return None
    bel = parts[2] if len(parts) > 2 else ''
    if bel.startswith('FFMUX'):
        return 'ffmux'
    if bel.startswith('OUTMUX'):
        return 'outmux'
    return 'other'


def parse_cle_sites(path, tt):
    """segbits_<cle>.db -> ({site: {(kind, ...): pos}}, skipped
    Counter).  Positional keys: ('6', letter, i) / ('5', letter, i) /
    ('ff', bel).  Names that are not a single BEL feature position
    are counted, not compared, under the _name_skip_kind buckets:
    'conjunctive' ('&') / 'conditioned' ('@') names (the bit of a
    conjunction is a correlation artifact, not a BEL position), the
    'ffmux' / 'outmux' mux-tree endpoint lines, and 'other' (4-part
    lines on non-LUT/FF BELs such as CARRY8 / SRST)."""
    sites = collections.defaultdict(dict)
    skipped = collections.Counter()
    for line in open(path):
        p = line.split()
        if not p:
            continue
        name = p[0]
        parts = name.split('.')
        kind = _name_skip_kind(name, parts)
        if kind is not None:
            skipped[kind] += 1
            continue
        tt0, site, bel, feat = parts
        if tt0 != tt:
            skipped['tile-type-mismatch'] += 1
            continue
        set_bits = [b for b in p[1:] if not b.startswith('!')]
        if len(set_bits) != 1:
            skipped['multi-bit' if set_bits else 'clear-only'] += 1
            continue
        pos = _pos(set_bits[0])
        mb = LUT_BEL_RE.match(bel)
        mf = INIT_RE.match(feat) if mb is not None else None
        if mb is not None and mf is not None:
            i = int(mf.group(1))
            if i >= (LUT_BITS if mb.group(2) == '6' else LUT_BITS // 2):
                skipped['out-of-range'] += 1
                continue
            key = (mb.group(2), mb.group(1), i)
        elif FF_BEL_RE.match(bel) and FF_INIT_RE.match(feat):
            key = ('ff', bel)
        else:
            skipped['other'] += 1
            continue
        if key in sites[site]:
            skipped['duplicate'] += 1
            continue
        sites[site][key] = pos
    return sites, skipped


def parse_bram_sites(path):
    """segbits_bram.1.db -> ({(site, bel): {(parity, group, bit):
    pos}}, skipped Counter; non-position names bucketed by
    _name_skip_kind, as in parse_cle_sites)."""
    sites = collections.defaultdict(dict)
    skipped = collections.Counter()
    for line in open(path):
        p = line.split()
        if not p:
            continue
        name = p[0]
        parts = name.split('.')
        kind = _name_skip_kind(name, parts)
        if kind is not None:
            skipped[kind] += 1
            continue
        tt, site, bel, feat = parts
        if tt != 'BRAM':
            skipped['tile-type-mismatch'] += 1
            continue
        if bel not in BRAM_BELS:
            skipped['other-bel'] += 1
            continue
        m = BRAM_RE.match(feat)
        if m is None:
            skipped['other'] += 1
            continue
        parity = m.group(1) is not None
        group = int(m.group(2), 16)
        bit = int(m.group(3))
        n_content, n_parity = BRAM_BELS[bel]
        if bit >= 256 or (parity and group >= n_parity) \
                or (not parity and group >= n_content):
            skipped['out-of-range'] += 1
            continue
        set_bits = [b for b in p[1:] if not b.startswith('!')]
        if len(set_bits) != 1:
            skipped['multi-bit' if set_bits else 'clear-only'] += 1
            continue
        key = (parity, group, bit)
        if key in sites[(site, bel)]:
            skipped['duplicate'] += 1
            continue
        sites[(site, bel)][key] = _pos(set_bits[0])
    return sites, skipped


def site_y(site):
    """The Y of a Vivado site name (SLICE_X0Y0 -> 0)."""
    m = SITE_Y_RE.search(site)
    if m is None:
        raise UsageError(f'site {site} has no _X<col>Y<row> suffix')
    return int(m.group(1))


def classify(pos, defaults):
    """One published point our segbits does not name: 'default' when
    the position is a default bit of the tile type, else 'missing'."""
    return 'default' if pos in defaults else 'missing'


def fmt(pos):
    return f'{pos[0]:02d}_{pos[1]:03d}'


def check_cle(db_root, arch, tt):
    """LUT / FF INIT positions of one CLE tile type vs the published
    tables."""
    path = dbquery.segbits_path(db_root, tt)
    if path is None:
        raise UsageError(f'database has no segbits file for {tt}: '
                         f'{db_root}')
    defaults = load_defaults(db_root, tt)
    sites, skipped = parse_cle_sites(path, tt)
    r = {'kind': 'CLE', 'tt': tt, 'sites': {}, 'skipped': skipped,
         'examples': [], 'missing': []}
    tot = collections.Counter()
    used = set()
    for site in sorted(sites):
        entries = sites[site]
        y_ofst = site_y(site) % CLB_PER_COLUMN
        lut = arch[tt]['LutLoc']['Y_ofst'][str(y_ofst)]
        reg = arch[tt]['RegLoc']['Y_ofst'][str(y_ofst)]
        c = collections.Counter()
        theirs = {}
        for letter in LETTERS:
            bel = letter + '6LUT'
            for i in range(LUT_BITS):
                theirs[(letter, i)] = (lut['minor'][bel][i],
                                       lut['frame_ofst'][bel][i])
        # (a) the full published 6-LUT space, named or classified.
        for (letter, i), tpos in sorted(theirs.items()):
            name = f'{tt}.{site}.{letter}6LUT.INIT[{i}]'
            opos = entries.get(('6', letter, i))
            if opos is None:
                kind = classify(tpos, defaults)
                c[f'lut6_{kind}'] += 1
                if kind == 'default':
                    used.add(tpos)
                elif len(r['missing']) < EXAMPLES:
                    r['missing'].append((name, tpos))
                continue
            if opos == tpos:
                c['lut6_ok'] += 1
            else:
                c['lut6_bad'] += 1
                if len(r['examples']) < EXAMPLES:
                    r['examples'].append((name, opos, tpos))
        # (a) named 5-LUT lines against the same published positions.
        for key in sorted(entries):
            if key[0] != '5':
                continue
            letter, i = key[1], key[2]
            name = f'{tt}.{site}.{letter}5LUT.INIT[{i}]'
            tpos = theirs[(letter, i)]
            if entries[key] == tpos:
                c['lut5_ok'] += 1
            else:
                c['lut5_bad'] += 1
                if len(r['examples']) < EXAMPLES:
                    r['examples'].append((name, entries[key], tpos))
        # (b) FF INIT.
        for bel in FF_BELS:
            name = f'{tt}.{site}.{bel}.FFINIT=INIT0'
            opos = entries.get(('ff', bel))
            tpos = (reg['minor'][bel], reg['frame_ofst'][bel])
            if opos is None:
                kind = classify(tpos, defaults)
                c[f'ff_{kind}'] += 1
                if kind == 'default':
                    used.add(tpos)
                elif len(r['missing']) < EXAMPLES:
                    r['missing'].append((name, tpos))
                continue
            if opos == tpos:
                c['ff_ok'] += 1
            else:
                c['ff_bad'] += 1
                if len(r['examples']) < EXAMPLES:
                    r['examples'].append((name, opos, tpos))
        r['sites'][site] = {'y_ofst': y_ofst, 'counts': c}
        tot.update(c)
    r['counts'] = tot
    r['defaults_used'] = used
    r['defaults_extra'] = sorted(defaults - used)
    return r


def check_bram(db_root, arch):
    """BRAM content + parity positions (region 1) vs the published
    tables."""
    path = dbquery.segbits_path(db_root, 'BRAM', 1)
    if path is None:
        raise UsageError('database has no segbits_bram.1.db: '
                         f'{db_root}')
    defaults = load_defaults(db_root, 'BRAM', 1)
    sites, skipped = parse_bram_sites(path)
    mem = arch['BRAM']['BramMemLoc']['Y_ofst']
    par = arch['BRAM']['BramMemParityLoc']['Y_ofst']
    r = {'kind': 'BRAM', 'sites': {}, 'skipped': skipped,
         'examples': [], 'missing': []}
    tot = collections.Counter()
    used = set()
    for (site, bel) in sorted(sites):
        entries = sites[(site, bel)]
        y0 = site_y(site) % BRAM18_PER_COLUMN
        interleaved = bel == 'RAMB36E2'
        halves = (y0, (y0 + 1) % BRAM18_PER_COLUMN) if interleaved \
            else (y0,)
        stride = 128 if interleaved else 256
        c = collections.Counter()
        for h, y in enumerate(halves):
            for i in range(CONTENT_BITS):
                g, lo = divmod(i, stride)
                # RAMB36E2: even bits live in the lower half, odd in
                # the upper one (bit-by-bit interleave).
                b = lo * 2 + h if interleaved else lo
                name = f'{site}.{bel}.INIT_{g:02X}[{b}]'
                tpos = (mem[str(y)]['minor'][i],
                        mem[str(y)]['frame_ofst'][i])
                opos = entries.get((False, g, b))
                if opos is None:
                    kind = classify(tpos, defaults)
                    c[f'content_{kind}'] += 1
                    if kind == 'default':
                        used.add(tpos)
                    elif len(r['missing']) < EXAMPLES:
                        r['missing'].append((name, tpos))
                    continue
                if opos == tpos:
                    c['content_ok'] += 1
                else:
                    c['content_bad'] += 1
                    if len(r['examples']) < EXAMPLES:
                        r['examples'].append((name, opos, tpos))
            for j in range(PARITY_BITS):
                g, lo = divmod(j, stride)
                b = lo * 2 + h if interleaved else lo
                name = f'{site}.{bel}.INITP_{g:02X}[{b}]'
                tpos = (par[str(y)]['minor'][j],
                        par[str(y)]['frame_ofst'][j])
                opos = entries.get((True, g, b))
                if opos is None:
                    kind = classify(tpos, defaults)
                    c[f'parity_{kind}'] += 1
                    if kind == 'default':
                        used.add(tpos)
                    elif len(r['missing']) < EXAMPLES:
                        r['missing'].append((name, tpos))
                    continue
                if opos == tpos:
                    c['parity_ok'] += 1
                else:
                    c['parity_bad'] += 1
                    if len(r['examples']) < EXAMPLES:
                        r['examples'].append((name, opos, tpos))
        r['sites'][f'{site}.{bel}'] = {
            'y_ofst': y0, 'halves': halves, 'counts': c}
        tot.update(c)
    r['counts'] = tot
    r['defaults_used'] = used
    r['defaults_extra'] = sorted(defaults - used)
    return r


# ---------------------------------------------------------------------------
# Units and report


def _run_unit(spec):
    """One check unit: (db_root, resources, arch, kind, tile type)."""
    db_root, res, arch, kind, tt = spec
    data = load_arch(res, arch)
    if kind == 'CLE':
        return check_cle(db_root, data, tt)
    return check_bram(db_root, data)


def run_units(units, db_root, res, arch, jobs):
    """Run the check units, optionally across --jobs processes."""
    specs = [(db_root, res, arch, k, t) for k, t in units]
    if jobs > 1 and len(specs) > 1:
        with concurrent.futures.ProcessPoolExecutor(
                max_workers=min(jobs, len(specs))) as ex:
            return list(ex.map(_run_unit, specs))
    return [_run_unit(s) for s in specs]


def _bram_combined(c):
    """content + parity counters of one BRAM site/BEL as one row."""
    out = collections.Counter()
    for cls in ('content', 'parity'):
        for st in ('ok', 'bad', 'default', 'missing'):
            out[st] += c[f'{cls}_{st}']
    return out


def summary_rows(results):
    """[(label, {ok, bad, default, missing or None})] per check
    class; the 5-bit row has no default/missing columns (the named
    lines are a subset check of the published 6-bit space)."""
    rows = []
    for r in results:
        if r['kind'] == 'CLE':
            c = r['counts']
            tt = r['tt']
            rows.append((f'{tt} LUT 6-bit', {
                'ok': c['lut6_ok'], 'bad': c['lut6_bad'],
                'default': c['lut6_default'],
                'missing': c['lut6_missing']}))
            rows.append((f'{tt} LUT 5-bit (named)', {
                'ok': c['lut5_ok'], 'bad': c['lut5_bad'],
                'default': None, 'missing': None}))
            rows.append((f'{tt} FF INIT', {
                'ok': c['ff_ok'], 'bad': c['ff_bad'],
                'default': c['ff_default'],
                'missing': c['ff_missing']}))
        else:
            for name in sorted(r['sites']):
                rows.append((f'BRAM {name}',
                             _bram_combined(r['sites'][name]
                                            ['counts'])))
    return rows


def _example_lines(out, r):
    if r['examples']:
        out.append('Named-point disagreements (ours vs bitfiltrator):')
        for name, o, t in r['examples']:
            out.append(f'* `{name}`: {fmt(o)} vs {fmt(t)}')
    if r['missing']:
        out.append('Published positions no feature and no default '
                   'explains:')
        for name, t in r['missing']:
            out.append(f'* `{name}`: {fmt(t)}')
    if r['examples'] or r['missing']:
        out.append('')


def _cle_detail(r):
    out = []
    w = out.append
    w(f'### {r["tt"]}\n')
    for site in sorted(r['sites']):
        s = r['sites'][site]
        w(f'Site `{site}`: table `Y_ofst` {s["y_ofst"]} (site Y mod '
          f'{CLB_PER_COLUMN}).')
    c = r['counts']
    n6 = (c['lut6_ok'] + c['lut6_bad'] + c['lut6_default']
          + c['lut6_missing'])
    w(f'Published 6-LUT space ({n6} points): {c["lut6_ok"]} agree, '
      f'{c["lut6_bad"]} disagree, {c["lut6_default"]} '
      f'default-classified, {c["lut6_missing"]} missing.')
    n5 = c['lut5_ok'] + c['lut5_bad']
    w(f'Named 5-LUT lines ({n5}): {c["lut5_ok"]} agree with the '
      f'published 6-LUT positions, {c["lut5_bad"]} disagree.')
    nff = (c['ff_ok'] + c['ff_bad'] + c['ff_default']
           + c['ff_missing'])
    w(f'FF INIT ({nff} points): {c["ff_ok"]} agree, '
      f'{c["ff_bad"]} disagree, {c["ff_default"]} '
      f'default-classified, {c["ff_missing"]} missing.')
    if r['skipped']:
        w('Not comparable (counted): ' + ', '.join(
            f'{k} {v}' for k, v in sorted(r['skipped'].items()))
          + '.')
    if r['defaults_extra']:
        w('Default bits no published point needed: '
          + ', '.join(fmt(p) for p in r['defaults_extra'][:8])
          + (' ...' if len(r['defaults_extra']) > 8 else '') + '.')
    _example_lines(out, r)
    return out


def _bram_detail(r):
    out = []
    w = out.append
    w('### BRAM (region 1, segbits_bram.1.db)\n')
    for name in sorted(r['sites']):
        s = r['sites'][name]
        c = _bram_combined(s['counts'])
        halves = ', '.join(f'Y_ofst {y}' for y in s['halves'])
        n = c['ok'] + c['bad'] + c['default'] + c['missing']
        w(f'* `{name}`: tables {halves}; {n} points: {c["ok"]} '
          f'agree, {c["bad"]} disagree, {c["default"]} '
          f'default-classified, {c["missing"]} missing.')
    if r['skipped']:
        w('Not comparable (counted): ' + ', '.join(
            f'{k} {v}' for k, v in sorted(r['skipped'].items()))
          + '.')
    _example_lines(out, r)
    return out


def build_report(res, db_root, rows, notes, arch_results):
    """The report lines plus the totals Counter (for the exit code)."""
    out = []
    w = out.append
    w('# Cross-check of the published database against bitfiltrator\n')
    w(f'* bitfiltrator resources: `{os.path.abspath(res)}`')
    root = os.path.dirname(res) \
        if os.path.basename(res) == 'resources' else res
    rev = checkout_rev(root)
    if rev:
        w(f'* bitfiltrator commit: `{rev}`')
    w(f'* our database: `{os.path.abspath(db_root)}`\n')

    w('## Device mapping (registry-driven)\n')
    w('The die registry (`generic/python/dies.py`) maps each die to '
      'its Vivado devices; a device maps to bitfiltrator when '
      '`resources/devices/<device>.json` exists (the JSON\'s '
      '`device` field must agree with the file name).  The '
      'architecture summary comes from the die\'s parts via '
      'parts_all.json.  Idcodes are informational only.\n')
    w('| die | registry devices | bitfiltrator devices '
      '(idcode) | arch |')
    w('| --- | --- | --- | --- |')
    for row in rows:
        cov = ', '.join(f'{d} ({i or "no idcode"})'
                        for d, i in row['covered'])
        w(f'| {row["die"]} | {", ".join(row["devices"])} | {cov} '
          f'| {row["arch"]} |')
    w('')
    for n in notes:
        w(f'* {n}')
    if notes:
        w('')

    w('## Summary\n')
    w('One row per check class.  "points" is the compared space (the '
      'full published 6-LUT / FF / BRAM space; named 5-LUT lines are '
      'a subset check of the published 6-bit positions); '
      '"default-classified" points are ones our segbits does not name '
      'whose bitfiltrator position is a default bit of the tile type; '
      '"missing" points are ones no feature and no default explains '
      '(a failure).\n')
    w('| check | points | agree | disagree | '
      'default-classified | missing |')
    w('| --- | --- | --- | --- | --- | --- |')
    totals = collections.Counter()
    for arch in sorted(arch_results):
        results = arch_results[arch]
        if len(arch_results) > 1:
            w(f'| _{arch}_ | | | | | |')
        for label, s in summary_rows(results):
            pts = (s['ok'] + s['bad'] + (s['default'] or 0)
                   + (s['missing'] or 0))
            d = '-' if s['default'] is None else s['default']
            m = '-' if s['missing'] is None else s['missing']
            w(f'| {label} | {pts} | {s["ok"]} | {s["bad"]} | {d} '
              f'| {m} |')
            totals['ok'] += s['ok']
            totals['bad'] += s['bad']
            totals['default'] += s['default'] or 0
            totals['missing'] += s['missing'] or 0
    totals['points'] = totals['ok'] + totals['bad'] + totals['default'] \
        + totals['missing']
    w(f'| **total** | **{totals["points"]}** | **{totals["ok"]}** '
      f'| **{totals["bad"]}** | **{totals["default"]}** '
      f'| **{totals["missing"]}** |')
    w('')

    for arch in sorted(arch_results):
        w(f'## CLE details ({arch})\n')
        for r in arch_results[arch]:
            if r['kind'] == 'CLE':
                out.extend(_cle_detail(r))
        w(f'## BRAM details ({arch})\n')
        for r in arch_results[arch]:
            if r['kind'] == 'BRAM':
                out.extend(_bram_detail(r))

    w('## Scope and naming\n')
    w('* Region 0 (`segbits_bram.db`: port INIT_A/B, DIAL/DIPBL, FIFO '
      'BELs) has no bitfiltrator counterpart and is out of scope; '
      'region 1 (`segbits_bram.1.db`, BRAM_CONTENT) is the compared '
      'BRAM space.')
    w('* The RAMB36E2 flat-index rule (group * 128 + bit // 2, half '
      '= bit % 2 -- even bits lower, odd bits upper) was read off the '
      'published DB and verified as an exact bijection (zero '
      'ambiguity over all RAMB36E2 points); bitfiltrator\'s own '
      'extractor places RAMB18E2 cells only, so the 36-K layout is '
      'our reading of their two 18-K tables.')
    w('* 5-LUT lines are compared against the published 6-LUT '
      'positions (a 5LUT INIT[i] lives at the 6LUT INIT[i] position '
      '-- verified over every named 5LUT line of the published DB).')
    w('* `&` conjunction names (e.g. '
      '`AFF.FFORLATCH=LATCH&SLICE_X0Y0.FFMUXA1.SP.XORIN.OUT1`) are '
      'the lexicographic-canonical form mkdb produces since a5ad192; '
      'the old published DB carries them identically.  bitfiltrator '
      'publishes positions only, so the comparison is name-free: '
      'conjunctive (`&`), conditioned (`@`) and FFMUX / OUTMUX '
      'mux-tree endpoint lines are each skipped and counted under '
      'their own bucket, never read as corruption.')
    w('* Y_ofst phase: a tile\'s table index is its site Y modulo the '
      'major-column height (60 CLBs, 24 18-K BRAMs -- UG574).  The '
      'published DB exercises the CLE rule at phase 0 only (one '
      'SLICE site per CLE type) and the BRAM rule at phases 0/1; a '
      'CLE phase bug would surface only if a future database refresh '
      'adds SLICE sites at other phases.')
    w('')

    w('## Verdict\n')
    if totals['bad'] == 0 and totals['missing'] == 0:
        w(f'PASS: {totals["points"]} published positions compared, '
          f'{totals["ok"]} agree, {totals["default"]} '
          'default-classified, 0 missing, 0 disagreements (gate '
          'G5-bitfiltrator).')
    else:
        w(f'FAIL: {totals["bad"]} disagreements, '
          f'{totals["missing"]} truly missing positions.')
    return out, totals


def run(args, registry=None):
    """The cross-check run; ``registry`` overrides the die registry
    (the ``dies.load()`` default) for testing."""
    res = resources_dir(os.path.abspath(args.bitfiltrator))
    db = args.db or os.environ.get('URAY_DB', dbquery.DEFAULT_DB)
    if not os.path.isdir(db):
        raise UsageError(f'database not found: {db} (use --db or '
                         'URAY_DB)')
    if args.jobs < 1:
        raise UsageError('--jobs must be >= 1')
    part2 = load_parts_map(res)
    if registry is None:
        import dies as dieslib
        registry = list(dieslib.load().values())
    rows, notes = map_dies(registry, res, part2, args.die)
    arch_results = {}
    for arch in sorted({row['arch'] for row in rows}):
        load_arch(res, arch)  # validate the shape once in the parent
        units = [('CLE', tt) for tt in CLE_TYPES] + [('BRAM', None)]
        arch_results[arch] = run_units(units, db, res, arch, args.jobs)
    out, totals = build_report(res, db, rows, notes, arch_results)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)),
                exist_ok=True)
    with open(args.out, 'w') as f:
        f.write('\n'.join(out) + '\n')
    print(f'wrote {args.out}', file=sys.stderr)
    # Exit path (see the module docstring): 1 when any compared
    # point disagrees or is truly missing, else 0; UsageError, raised
    # above, is mapped to 2 by main().
    return 1 if (totals['bad'] or totals['missing']) else 0


def main(argv=None, registry=None):
    """``registry`` is the test hook for the die registry (the
    ``dies.load()`` default); the CLI never passes it."""
    ap = argparse.ArgumentParser(
        description=__doc__.splitlines()[0])
    ap.add_argument('--bitfiltrator', required=True, metavar='PATH',
                    help='bitfiltrator checkout or its resources/ '
                         'directory')
    ap.add_argument('--db', default=None,
                    help='database root (default: URAY_DB or '
                         'database/prjuray-db-ultrascaleplus)')
    ap.add_argument('--die', action='append', default=None,
                    metavar='DIE',
                    help='registry die to check (repeatable; default: '
                         'every UltraScalePlus die bitfiltrator '
                         'covers)')
    ap.add_argument('--out', required=True, metavar='REPORT.md')
    ap.add_argument('--jobs', type=int, default=1,
                    help='check units run in parallel processes')
    args = ap.parse_args(argv)
    try:
        return run(args, registry)
    except UsageError as e:
        print(f'error: {e}', file=sys.stderr)
        return 2  # usage errors exit 2 (check.py/bitinspect.py)


if __name__ == '__main__':
    sys.exit(main())
