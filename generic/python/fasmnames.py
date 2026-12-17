# Copyright 2020-2026 F4PGA Authors
# SPDX-License-Identifier: Apache-2.0
"""FASM naming layer for the prjuray bit databases.

FASM (FPGA Assembly) is the line-oriented text format for FPGA
configuration; this module is the naming layer between the databases'
feature names and FASM text (docs/format/fasm.rst is the format
chapter, spec 5A):

* ``FasmLine`` / ``parse_line`` / ``emit_line``: a permissive line
  parser over the databases' own alphabet -- feature names carry ``=``,
  ``&``, ``@``, ``->``, ``<->``, ``'`` and value dots, so 36.6% of the
  published DB's vocabulary is not standard-grammar clean (measured
  split in the format chapter) -- plus an emitter.  The canonical form
  is ``canonical_lines`` (sorted, unique: the same ``sorted(set(...))``
  check.py's ``--fasm`` writes; FASM's sorting-does-not-change-the-
  bitstream contract).
* ``escape_name`` / ``unescape_name``: the optional ``--standard``
  view's token map for the dirty classes (raw-name canonical text
  stays the default -- spec 7-Q1).  The map is injective: asserted by
  tests/test_fasmnames.py over the whole in-repo DB (spec 6-V3), so
  every DB refresh re-proves it.
* ``TileGrid`` / ``site_key_inventory`` / ``resolve``: tile-instance
  and site-key resolution.  Site keys are already tile-relative
  (features.py: relative to the lowest same-prefix sites in the tile),
  so this is resolution and validation, not translation; the DB-key
  existence check goes through check.Database.
* ``check_standard``: an optional cross-check against the
  chipsalliance/fasm parser (import-guarded -- the third_party/fasm
  submodule is not checked out by default, spec 1.4; the naming layer
  has no runtime dependency on it).

Standard library only, like the rest of the flow.
"""
import dataclasses
import json
import os
import re

# ---------------------------------------------------------------- lines


@dataclasses.dataclass(frozen=True)
class FasmLine:
    """One parsed FASM line, mirroring the chipsalliance/fasm model:
    ``FasmLine(set_feature=SetFasmFeature(feature, start, end, value,
    value_format), annotations, comment)`` -- the tuple shape the
    legacy disassembler's mk_fasm built (the reference this replaces).

    ``feature`` is the full dot-separated path (tile instance +
    tile-relative tail) or None for an enabling-less line (the
    unknown-bit annotation shape of disassembly); ``address`` is None
    or ``(start,)`` / ``(start, end)``; ``value`` is None (bare
    enable) or an int -- the canonical decimal, the source's
    ``value_format`` is not kept; ``annotations`` a tuple of
    ``(name, value)`` strings; ``comment`` None or str."""
    feature: object = None
    address: object = None
    value: object = None
    annotations: tuple = ()
    comment: object = None


_ADDR = re.compile(r'\[(\d+)(?::(\d+))?\]$')
_VALUE = re.compile(r"^(?:\d+'[hbdfo][0-9a-fA-F_]+|[0-9][0-9_]*)$")
_RADIX = {'h': 16, 'b': 2, 'd': 10, 'o': 8}
_ANNOT = re.compile(r'\{([^{}]*)\}\s*$')
_ANN_ITEM = re.compile(r'^(\.?[A-Za-z_][0-9A-Za-z_]*)\s*=\s*"([^"]*)"$')


def _parse_value(text):
    text = text.strip()
    m = re.match(r"^(\d+)'([hbdfo])([0-9a-fA-F_]+)$", text)
    if m:
        return int(m.group(3).replace('_', ''), _RADIX[m.group(2)])
    return int(text.replace('_', ''))


def parse_line(text):
    """The permissive line parser: the DB's own alphabet is the name
    alphabet, so ``=``/``&``/``@``/``->``/``<->``/``'``/value dots stay
    name text.  The one value split: a bracketed address followed by a
    pure FASM value (``INIT[63:32] = 32'h0``, and the DB's zero-bit
    names ``INIT[3]=0``, which round-trip identically) -- never a bare
    ``NAME=value`` (those are dirty names, spec 7-Q4).  ``#`` starts a
    comment, a trailing ``{name="value", ...}`` group is annotations;
    returns None for an empty line."""
    line = text.strip()
    comment = None
    h = line.find('#')
    if h >= 0:
        comment = line[h + 1:].strip() or None
        line = line[:h].strip()
    annotations = ()
    m = _ANNOT.search(line)
    if m:
        line = line[:m.start()].strip()
        items = []
        for item in filter(None, (s.strip() for s in m.group(1).split(','))):
            im = _ANN_ITEM.match(item)
            if im is None:
                raise ValueError(f'{text!r}: malformed annotation {item!r}')
            items.append((im.group(1), im.group(2)))
        annotations = tuple(items)
    feature, address, value = line, None, None
    if line:
        head, eq, tail = line.rpartition('=')
        head = head.strip()
        if eq and head.endswith(']') and _VALUE.match(tail.strip()):
            am = _ADDR.search(head)
            if am:
                feature = head[:am.start()]
                address = (int(am.group(1)),) if am.group(2) is None \
                    else (int(am.group(1)), int(am.group(2)))
                value = _parse_value(tail)
        else:
            am = _ADDR.search(line)
            if am:
                feature = line[:am.start()]
                address = (int(am.group(1)),) if am.group(2) is None \
                    else (int(am.group(1)), int(am.group(2)))
    if not feature:
        feature = None  # annotation / comment only (no set feature)
    if feature is None and not annotations and comment is None:
        return None
    return FasmLine(feature, address, value, annotations, comment)


def emit_line(line):
    """The emitter: feature + address + canonical decimal value +
    annotations + comment.  ``emit_line(parse_line(t))`` is the
    canonical text of ``t``; for DB feature names (no annotations, no
    comments, bare or ``[i]``/``[i]=<value>`` tails) it is the identity
    (asserted over the whole in-repo DB by the tests)."""
    parts = []
    if line.feature is not None:
        s = line.feature
        if line.address:
            s += '[' + ':'.join(str(a) for a in line.address) + ']'
        if line.value is not None:
            s += f'={line.value}'
        parts.append(s)
    if line.annotations:
        inner = ', '.join(f'{n}="{v}"' for n, v in line.annotations)
        parts.append('{' + inner + '}')
    if line.comment:
        parts.append('# ' + line.comment)
    return ' '.join(parts)


def canonical_lines(lines):
    """Canonical FASM text lines: sorted and unique (check.py's
    ``sorted(set(...))``; sorting a FASM file does not change the
    resulting bitstream)."""
    return sorted(set(lines))


def split_feature(line):
    """(tile token, tile-relative feature tail) of a
    ``<instance>.<tail>`` FASM line -- the shape check.py / bit2fasm
    emit and muxgroups.check_fasm consumes."""
    tile, _, tail = line.partition('.')
    return tile, tail


# ------------------------------------------------------------ escaping

# The --standard (escaped) view's token map (spec 7-Q1): dirty name
# characters become letter/underscore tokens.  The spec's recommended
# tokens _EQ_ / _TO_ / _Q_ are NOT usable: they occur literally in the
# published vocabulary (PD_TRANS_TIME_TO_P2, ..._COR_EQ_EN,
# ..._Q_LOOP_RST_CFG -- the injectivity gate, spec 6-V3, caught all
# three), so those three use collision-free variants (_EQS_ / _TOS_ /
# _QS_); the other four recommended tokens are used as verified
# (_AMP_, _AT_, _BTO_, _DOT_: zero literal occurrences AND zero
# straddle risks -- no published name has a token ending in a token's
# prefix-minus-underscore right before a dirty character, which is the
# other way a replacement could misfire).  Injectivity is empirical by
# design: tests/test_fasmnames.py asserts round-trip + uniqueness over
# every published name, so a DB refresh that introduces a literal
# token fails the gate.
#
# Dots are structural token separators EXCEPT inside a value (after
# the first ``=``), which escapes to _DOT_ (VCCO=3.3 ->
# VCCO_EQS_3_DOT_3).  Characters outside the map remain: mid-name
# brackets (50,584 of the published names, e.g. INIT[0]@RX_DATA_WIDTH=8
# -> INIT[0]_AT_...) and the lone '-' of two negative values; no
# digit-start token survives the map (value digits glue after _EQS_,
# value dots become _DOT_).  So --standard is 75.5% grammar-clean on
# the published vocabulary -- lossless round-trip is the guarantee,
# 100% cleanliness the hope; the clean 63.4% is compatible as-is.
_TOKENS = {'=': '_EQS_', '&': '_AMP_', '@': '_AT_', '->': '_TOS_',
           '<->': '_BTO_', "'": '_QS_', '.': '_DOT_'}
_UNESCAPE = tuple(sorted(
    ((v, k) for k, v in _TOKENS.items()), key=lambda p: -len(p[0])))


def escape_name(name):
    """The --standard view of a feature name: the token map above."""
    out = []
    value = False
    i, n = 0, len(name)
    while i < n:
        ch = name[i]
        if name.startswith('<->', i):
            out.append(_TOKENS['<->'])
            i += 3
            continue
        if name.startswith('->', i):
            out.append(_TOKENS['->'])
            i += 2
            continue
        if ch == '=':
            value = True
            out.append(_TOKENS['='])
        elif ch == '&':
            out.append(_TOKENS['&'])
        elif ch == '@':
            out.append(_TOKENS['@'])
        elif ch == "'":
            out.append(_TOKENS["'"])
        elif value and ch == '.':
            out.append(_TOKENS['.'])
        else:
            out.append(ch)
        i += 1
    return ''.join(out)


def unescape_name(name):
    """The inverse of escape_name (exact on names without literal
    escape tokens -- the injectivity gate covers the DB vocabulary)."""
    for a, b in _UNESCAPE:
        name = name.replace(a, b)
    return name


# ----------------------------------------------------------- resolution

XY_RE = re.compile(r'_X(\d+)Y(\d+)$')


class TileGrid:
    """A die's tilegrid.json: tile instance -> {type, gx, gy, bits}.

    FASM names use the tilegrid KEYS -- the flow's logical tile grid,
    what check.py / bit2fasm print.  The entries carry a second
    coordinate system (gx/gy and the bits[] frame geometry); entry()
    exposes both (spec 7-Q6: ROI/frame math must choose deliberately,
    FASM naming stays on the keys)."""

    def __init__(self, tiles):
        self.tiles = tiles
        self._types = {}
        for name, t in tiles.items():
            self._types.setdefault(t['type'], []).append(name)
        for lst in self._types.values():
            lst.sort()

    @classmethod
    def load(cls, path):
        with open(path) as f:
            return cls(json.load(f))

    def type_of(self, instance):
        t = self.tiles.get(instance)
        return t['type'] if t else None

    def entry(self, instance):
        """The tilegrid entry (both coordinate systems), None unknown."""
        return self.tiles.get(instance)

    def instances_of(self, ttype):
        return list(self._types.get(ttype, ()))

    def types(self):
        return sorted(self._types)

    def coordinates(self, instance):
        """(x, y) of a tile NAME's logical coordinates; None when the
        key does not carry them (every published-DB key does)."""
        m = XY_RE.search(instance)
        return (int(m.group(1)), int(m.group(2))) if m else None


def sitetypes_keys(path):
    """Site instances of a dump_sitetypes.tcl dump
    (build/meta/sitetypes/<die>.txt): the third field of the
    'sitetypeinst' lines."""
    out = set()
    for line in open(path):
        p = line.split()
        if len(p) > 2 and p[0] == 'sitetypeinst':
            out.add(p[2])
    return out


def site_key_inventory(dbdir, ttype, sitetypes=None):
    """Site keys a tile type's segbits prove: the second token of the
    feature names when it carries ``_X<dx>Y<dy>`` coordinates
    (features.py's SITEKEY, tile-relative).  Segbits only prove
    EXERCISED keys; pass the die's sitetype dump path as ``sitetypes``
    to merge in every site the inventory knows (spec 7-Q5: validate
    against the site_type dumps when present)."""
    suffix = re.escape(ttype.lower())
    pat = re.compile(r'segbits_' + suffix + r'(\.\d+)?\.db\Z')
    keys = set()
    for n in sorted(os.listdir(dbdir)):
        if not pat.match(n):
            continue
        for line in open(os.path.join(dbdir, n)):
            p = line.split(' ', 1)
            if not p[0]:
                continue
            tail = p[0].partition('.')[2]
            site = tail.partition('.')[0]
            if XY_RE.search(site):
                keys.add(site)
    if sitetypes:
        keys |= sitetypes_keys(sitetypes)
    return sorted(keys)


def feature_names(db, ttype, nregions=1):
    """The DB feature keys of a tile type (segbits + segbits_opt, all
    region files) -- the vocabulary a FASM tail must be in."""
    names = set()
    for k in range(nregions):
        names.update(f[0] for f in db.get(ttype, k)[0])
    return names


def resolve(instance, tail, grid, db, names=None):
    """Resolution of one FASM line's (tile instance, tile-relative
    tail): (tile type or None, DB-key existence or None) -- None tile
    type for an instance outside the tilegrid.  ``names`` is an
    optional precomputed feature_names() set (bulk use)."""
    ttype = grid.type_of(instance)
    if ttype is None:
        return None, None
    if names is None:
        entry = grid.entry(instance) or {}
        names = feature_names(db, ttype, max(1, len(entry.get('bits', ()))))
    return ttype, f'{ttype}.{tail}' in names


# ------------------------------------------------------- fasm library


def standard_fasm():
    """The chipsalliance/fasm module when importable, else None (the
    third_party/fasm submodule is not checked out by default, spec 1.4;
    the naming layer never hard-depends on it)."""
    try:
        import fasm
        return fasm
    except ImportError:
        return None


def check_standard(lines):
    """Parse FASM text lines with the chipsalliance/fasm parser when it
    is importable -- the clean-subset compatibility gate (spec 6-V3;
    tests skip when the library is absent).  Returns None when the
    library is unavailable, else the list of (line, error) pairs that
    do not parse."""
    fasm = standard_fasm()
    if fasm is None:
        return None
    errs = []
    for line in lines:
        try:
            fasm.parse_fasm_string(line)
        except Exception as e:  # textx / ANTLR raise varied types
            text = str(e)
            errs.append((line, text.splitlines()[0] if text
                         else e.__class__.__name__))
    return errs