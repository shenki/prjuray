#!/usr/bin/env python3
# Copyright 2020-2026 F4PGA Authors
# SPDX-License-Identifier: Apache-2.0
"""Mux-group derivation library: segbits SP features -> muxgroup_*.json.

A mux group is a set of configuration bits belonging to one multiplexer
(one BEL input selection): exactly one input is selected at a time, so
when the bit(s) of one input are set, the bits of the sibling inputs
must be clear -- the prjuray README's "bits that must be clear when
another input of the same mux is selected".

No first-class mux-group structure exists in the 7-series / prjxray
ecosystem: mutual exclusion is encoded per feature in the segbits "!"
(must-be-clear) bits.  Nor does one need to be added -- the US+ mux
groups derive from the PUBLISHED database's existing SP-feature
correlations (dump_features.tcl -> features.py -> mkdb.py), pure
Python over segbits_*.db: no new fuzzer, no new TCL, no mkdb change
(spec 1.4).

Feature names encode the structure: "<SITE>.<BEL>.SP.<input>.<output>"
(routing BEL input selection).  Grouping rules:

* SP features bucket by (<normalized site key>, BEL, output); the site
  key loses its "_X<dx>Y<dy>" coordinates -- the mux structure is
  site-invariant (the reduce_site_types principle).  A bucket with
  fewer than two exercised inputs and no site-pip-inventory evidence
  of more is no mux and is listed as ungrouped;
* a feature whose name contains '&' is context-conditioned (e.g.
  "OUTMUXB.SP.CY.OUT&...FFORLATCH=LATCH"): the SP candidates among
  them are reported as conditional_features, never grouped as a
  plain input (spec 1.4 -- BEL config and SP selection interact,
  Q2); a '&' feature without '.SP.' is no mux candidate at all;
* "PARK.<input>-><node>" features are the parked INT muxes
  (features.py, upstream commits a7381f7 / e36f7b4): grouped per node
  with "parked": true -- for those, "no input selected" is a legal
  (default) state.  (The published DB snapshot holds no PARK
  features: a DB refresh that exposes them is this path's first
  real-data exposure -- synthetic tests only until then.);
* the output files are never named mask_*.db: in this ecosystem the
  mask files mean tile bit-ownership, not mux groups (spec 1.2.2).

The per-input "set" / "clear" bit lists are copied verbatim from the
segbits lines ("!" bits -> clear, check.py semantics) and document ONE
canonical site instance per input (the first by site key) -- for
multi-site tile types (an HPIO_L tile holds 26 IOB sites) the
canonical instances of different inputs of one group CAN differ.  The
additive "instance_bits" map (every SP group carries it; the parked
groups have no site dimension) gives each contributing site instance's
own {feature, set, clear} -- segbits remains the authoritative
per-instance source for a bitstream writer.  The "encoding" (one_hot /
encoded / mixed / unknown) is derived from the design corpus (validate),
never assumed.

Mutual-exclusion validation over a design corpus (validate, cached by
designdata.load_features) asserts that no design selects two inputs of
one group in one SITE INSTANCE: SP features bucket by their raw site
token (IOB_X0Y0 and IOB_X0Y1 of one HPIO tile are independent muxes;
the PARK features carry no site token, so those bucket per tile) --
pilot gate G3-6; real corpora need run_designs.py runs (pilot day).
The checker side is load_index / check_fasm, used by
"check.py --muxgroups" (spec 4.6).

Encoding contract (spec 1.5, Q2): "one_hot" means exactly one input's
set-bits active per site instance; "encoded" / "mixed" do NOT license
naive simultaneous selection -- the per-input set/clear bits fully
describe the exclusion only for one_hot, the select encoding itself
lives in the BEL CONFIG.* properties this stage does not consume, and
co-activity is reported as a violation whatever the encoding.  The
derived encodings are corpus evidence pending pilot gate G3-6, not
consumer license.

What check_fasm does NOT catch: spec 1.3's class (b) -- a feature's
bit set not clearing its siblings' bits (sibling set-bits set without
a feature match) -- is invisible at FASM level; such bits surface only
through check.py's undocumented-bits report.  The feature-level
co-activity check is spec 4.6's reference implementation.
"""
import json
import os
import re

# The SP feature grammar: "<SITE>.<BEL>.SP.<input>.<output>" (the sp
# records of features.py / dump_features.tcl).  None of the tokens
# contains a dot, so this is exactly the SP shape; every SP name of
# the published US+ DB matches (verified over all segbits_*.db).  The
# raw site token (coordinates included) identifies the site instance
# for the canonical-instance selection; strip_xy normalizes it for the
# group key.
SP_RE = re.compile(r'^(?P<site>[^.]+)\.'
                   r'(?P<bel>[^.]+)\.SP\.'
                   r'(?P<input>[^.]+)\.(?P<output>[^.]+)$')
# Parked INT mux features: "PARK.<input>-><node>" (features.py).
PARK_RE = re.compile(r'^PARK\.(.+)->(.+)$')
# Trailing "_X<dx>Y<dy>" of a site key / tile name.
XY_RE = re.compile(r'_X\d+Y\d+$')

# The encoding vocabulary of the spec 1.5 schema.
ENCODINGS = ('one_hot', 'encoded', 'mixed', 'unknown')


def strip_xy(name):
    """Site key / tile name without its "_X<dx>Y<dy>" coordinates: the
    mux structure is site-invariant, so SLICE_X0Y0 and SLICE_X1Y0
    normalize to the same SLICE group (the reduce-to-prototype
    principle of sitetypes / reduce_site_types)."""
    return XY_RE.sub('', name)


def segbits_files(dbdir, tile_type):
    """[paths] of a tile type's segbits files: segbits_<type>[.k].db
    (the connectivity.segbits_features multi-region pattern).  The
    segbits_opt_* option files are NOT scanned: they carry
    BITSTREAM.* option features, never SP mux inputs (none of the
    published US+ DB's opt files has an SP feature; spec 4.5)."""
    if not os.path.isdir(dbdir):
        return []
    pat = re.compile(r'^segbits_%s(\.\d+)?\.db$'
                     % re.escape(tile_type.lower()))
    return [os.path.join(dbdir, n)
            for n in sorted(os.listdir(dbdir)) if pat.match(n)]


def tile_types(dbdir):
    """[tile type] of every segbits_*.db of a database directory (the
    region files .1, .2, ... collapse; the segbits_opt_* option files
    are not a tile type)."""
    if not os.path.isdir(dbdir):
        return []
    pat = re.compile(r'^segbits_(?!opt_)([a-z0-9_]+?)(?:\.\d+)?\.db$')
    out = set()
    for n in os.listdir(dbdir):
        m = pat.match(n)
        if m:
            out.add(m.group(1).upper())
    return sorted(out)


def load_type(dbdir, tile_type):
    """[(feature, sorted set bits, sorted clear bits)] of a tile type's
    segbits files: the feature names without the "<TT>." prefix, the
    set / clear split verbatim per line ("!" bits -> clear, the
    check.py Database.get semantics).  A line without the type's
    prefix is a corrupt database and raises."""
    out = []
    prefix = tile_type + '.'
    for path in segbits_files(dbdir, tile_type):
        with open(path) as f:
            for line in f:
                p = line.split()
                if not p:
                    continue
                if not p[0].startswith(prefix):
                    raise ValueError(f'{path}: {p[0]!r} does not start '
                                     f'with the {tile_type!r} prefix')
                out.append((p[0][len(prefix):],
                            sorted(b for b in p[1:]
                                   if not b.startswith('!')),
                            sorted(b[1:] for b in p[1:]
                                   if b.startswith('!'))))
    return out


def feature_group(feature):
    """A design / decoded feature name (no "<TT>." prefix) ->
    (kind, group key, input, site) or None: ('sp',
    "<site>.<bel>.<output>", input, raw site token), ('park',
    "PARK.<node>", input, '').

    The raw site token is the site-INSTANCE dimension the co-activity
    checks bucket on (spec 4.6: "any site instance"): IOB_X0Y0 and
    IOB_X0Y1 of one HPIO tile are independent muxes even though their
    group keys normalize alike.  PARK features carry no site token, so
    their instance dimension is the tile alone ('').

    A '&' feature is context-conditioned -- never a plain group member
    (spec 1.4), so None; anything that is not an SP / PARK feature is
    not a mux candidate, so None."""
    if '&' in feature:
        return None
    m = PARK_RE.match(feature)
    if m:
        return ('park', f'PARK.{m.group(2)}', m.group(1), '')
    m = SP_RE.match(feature)
    if m:
        site = m.group('site')
        return ('sp', f'{strip_xy(site)}.{m.group("bel")}'
                f'.{m.group("output")}', m.group('input'), site)
    return None


def _merge_same_site(recs):
    """One site instance's records of one input -> (feature, sorted
    set bits, sorted clear bits): the union when an instance has two
    lines for one input (a multi-bit select -- the comma-joined
    feature; no duplicate feature names per type exist in the current
    DB, so consumers see a single name in practice)."""
    feats, sset, cset = [], set(), set()
    for feat, s, c, _site in recs:
        feats.append(feat)
        sset.update(s)
        cset.update(c)
    return ', '.join(feats), sorted(sset), sorted(cset)


def _merge_input(recs):
    """One input's records -> (canonical feature, canonical set bits,
    canonical clear bits, instance_bits).

    The canonical record is the FIRST site instance by site key: for
    multi-site tile types the canonical instances of different inputs
    of one group can differ (the site-invariant schema of spec 1.5
    documents the structure with one instance's bits per input).
    instance_bits maps EVERY contributing site instance's raw key to
    its own {feature, set, clear} -- the per-instance truth a writer
    needs (segbits stays the authoritative source)."""
    recs = sorted(recs, key=lambda r: (r[3], r[0]))
    site = recs[0][3]
    canon = _merge_same_site([r for r in recs if r[3] == site])
    inst = {}
    for st in sorted({r[3] for r in recs}):
        inst[st] = dict(zip(('feature', 'set', 'clear'),
                            _merge_same_site([r for r in recs
                                              if r[3] == st])))
    return canon[0], canon[1], canon[2], inst


def _instance_info(info, site):
    """One input's per-instance record: the site instance's own bits
    when it contributed (instance_bits), the canonical record as the
    fallback (a design feature whose site has no segbits line, and the
    parked groups, which carry no site dimension)."""
    return info.get('instance_bits', {}).get(site, info)


def _active_bits(group, site, inputs):
    """The set bits of the active inputs of one group, resolved for
    the violating site instance (coherent per-site reporting)."""
    return sorted({b for i in inputs
                   for b in _instance_info(group['inputs'][i],
                                           site)['set']})


def _group(bel, output, inputs, parked):
    """One mux group of the spec 1.5 schema (encoding derived from the
    corpus later, "unknown" until then).  The additive per-input
    instance_bits map is emitted for the SP groups; the parked groups
    have no site dimension to map."""
    ins = {}
    for inp, recs in sorted(inputs.items()):
        feat, s, c, inst = _merge_input(recs)
        info = {'feature': feat, 'set': s, 'clear': c}
        if not parked:
            info['instance_bits'] = inst
        ins[inp] = info
    return {
        'bel': bel,
        'output': output,
        'encoding': 'unknown',
        'inputs': ins,
        'exercised_inputs': len(inputs),
        'topology_inputs': len(inputs),
        'parked': parked,
    }


def group_type(tile_type, records, topology=None):
    """Group one tile type's segbits records (load_type) into the spec
    1.5 document:

        {tile_type, muxes: {key: group}, conditional_features,
         ungrouped}

    with the group key "<site>.<bel>.<output>" (site normalized) or
    "PARK.<node>" for the parked INT muxes.  topology: optional
    {(normalized site key, BEL, output pin): {from pins}} from the
    site-pip inventory (topology_from_sitetypes) -- the COMPLETE mux
    topology, inputs no design exercised included (spec 1.4 item 2).
    It settles single-input buckets (a mux whose other inputs no
    design exercised: exercised < topology, a listed gap, not an
    error -- G3-5) and fills topology_inputs; without it
    topology_inputs equals exercised_inputs and single-input buckets
    stay ungrouped.

    Returns (doc, stats); stats: {'sp', 'muxes', 'parked', 'folded',
    'conditional', 'ungrouped', 'topology_gaps': [(key, exercised,
    topology, missing inputs)]}.  Accounting (G3-5): sp == mux-group
    inputs + ungrouped + folded, where "folded" counts the records
    the site-invariant reduction merged into an existing input
    (another site instance of the same mux input, or a multi-bit
    select of one instance) -- every SP-shaped record is thereby an
    input of a mux group, an entry of conditional_features or an
    entry of ungrouped.
    """
    buckets = {}  # (site, bel, output) -> {input: [(feat, s, c, site)]}
    parks = {}    # node -> {input: [(feat, s, c, '')]}
    conditional = []
    ungrouped = []
    muxes = {}
    gaps = []
    folded = 0
    n_sp = 0
    for feat, s, c in records:
        is_sp = '.SP.' in feat
        if '&' in feat:
            # Context-conditioned (spec 1.4): only the SP candidates
            # are reported (the spec 1.5 "SP features containing '&'"
            # list); a '&' feature without SP is no mux candidate at
            # all and stays out of the file.
            if is_sp:
                conditional.append(feat)
            continue
        m = PARK_RE.match(feat)
        if m:
            parks.setdefault(m.group(2), {}).setdefault(
                m.group(1), []).append((feat, s, c, ''))
            continue
        m = SP_RE.match(feat)
        if m:
            n_sp += 1
            site = strip_xy(m.group('site'))
            buckets.setdefault(
                (site, m.group('bel'), m.group('output')),
                {}).setdefault(m.group('input'), []).append(
                    (feat, s, c, m.group('site')))
        elif is_sp:
            # An SP feature whose name fits no mux pattern at all:
            # accounted (G3-5), listed as ungrouped.
            n_sp += 1
            ungrouped.append(feat)
    for (site, bel, output), inputs in sorted(buckets.items()):
        key = f'{site}.{bel}.{output}'
        topo = topology.get((site, bel, output)) if topology else None
        if len(inputs) < 2 and not (topo and len(topo) >= 2):
            # No mux: fewer than two exercised inputs and no inventory
            # evidence of more (e.g. the SP of a non-mux BEL).
            ungrouped.extend(sorted(f for recs in inputs.values()
                                    for f, _s, _c, _st in recs))
            continue
        folded += sum(len(recs) for recs in inputs.values()) \
            - len(inputs)
        g = _group(bel, output, inputs, parked=False)
        if topo:
            g['topology_inputs'] = len(topo)
            missing = sorted(topo - set(inputs))
            if missing:
                gaps.append((key, len(inputs), len(topo), missing))
        muxes[key] = g
    nparked = 0
    for node, inputs in sorted(parks.items()):
        muxes[f'PARK.{node}'] = _group('PARK', node, inputs, parked=True)
        nparked += 1
    doc = {
        'tile_type': tile_type,
        'muxes': muxes,
        'conditional_features': sorted(conditional),
        'ungrouped': sorted(ungrouped),
    }
    stats = {
        'sp': n_sp,
        'muxes': len(muxes),
        'parked': nparked,
        'folded': folded,
        'conditional': len(conditional),
        'ungrouped': len(doc['ungrouped']),
        'topology_gaps': gaps,
    }
    return doc, stats


def topology_from_sitetypes(paths):
    """{(normalized site key, BEL, output pin): {from pins}} of
    dump_sitetypes.tcl raw dumps (build/meta/sitetypes/<die>.txt):
    the site-pip inventory is the complete mux topology -- every input
    of every mux BEL, exercised or not (spec 1.4 item 2).  The SP
    "<from>" / "<to>" of a routing BEL are its site pip's FROM_PIN /
    TO_PIN (dump_features.tcl builds the SP records from exactly
    those, per-BEL output pin via _df_to_pin)."""
    import sitetypes
    topo = {}
    for path in paths:
        for (_st, inst, bel, fp, tp) in sitetypes.parse(path)['sitepips']:
            if fp in ('', '-') or tp in ('', '-'):
                continue
            topo.setdefault((strip_xy(inst), bel, tp), set()).add(fp)
    return topo


def derive_encoding(st):
    """The encoding of one group from its corpus stats (spec 4.5
    item 3, Q2 -- never assumed):

    * no design of the corpus exercised the group -> unknown;
    * the co-active input count is always <= 1 -> one_hot;
    * a co-active count >= 2 with ONE consistent input pattern across
      designs -> encoded (the consistent-select-pattern case of gate
      G3-6);
    * several different co-active patterns -> mixed.

    A co-active count >= 2 is a mutual-exclusion violation as well
    (validate reports it; the gate needs every violation explained).

    The derived values are corpus evidence pending pilot gate G3-6,
    not consumer license: "encoded" / "mixed" do not license naive
    simultaneous selection -- the per-input set/clear exclusion
    contract is complete only for one_hot (the select encoding itself
    lives in the BEL CONFIG.* properties this stage does not consume),
    and violations are reported whatever the encoding.
    """
    if not st['designs_active']:
        return 'unknown'
    if st['max_coactive'] <= 1:
        return 'one_hot'
    return 'encoded' if len(st['patterns']) == 1 else 'mixed'


def validate(doc_by_type, designs):
    """Mutual-exclusion validation over a design corpus (spec 1.4
    item 3, pilot gate G3-6): per (tile, mux group) of every design,
    count the simultaneously active inputs -- a group with two or
    more violates mutual exclusion ("bits that must be clear when
    another input of the same mux is selected").

    designs: [(design name, {tile: {feature, ...}})] as cached by
    designdata.load_features (feature names without the "<TT>."
    prefix, tile names as in the tile grid).  Co-activity buckets by
    (tile, RAW site instance, group): two inputs of one group are
    co-active only within one site instance (spec 4.6 "any site
    instance"; the HPIO_L tile's 26 IOBs are independent muxes).
    PARK features carry no site token, so those bucket per tile.
    Sets the derived "encoding" of every group of doc_by_type in place
    (groups no design exercised stay "unknown") and returns
    (violations, stats): violations are dicts {design, tile, site,
    tile_type, group, inputs, bits, features} -- the bits resolved for
    the violating site instance; stats keyed (tile type, group key)
    with designs_active / max_coactive / patterns (the co-active input
    sets of size >= 2).
    """
    index = {}  # (tile type, group key) -> group
    for tt, doc in doc_by_type.items():
        for key, g in doc['muxes'].items():
            index[(tt, key)] = g
    tts = {tt for (tt, _key) in index}
    stats = {}
    violations = []
    for name, tiles in designs:
        # (tile, site instance, tile type, group key) ->
        # {input: [design features]}
        active = {}
        seen_design = set()
        for tile, feats in tiles.items():
            tt = strip_xy(tile)
            if tt not in tts:
                continue
            for feat in feats:
                parsed = feature_group(feat)
                if parsed is None:
                    continue
                _kind, key, inp, site = parsed
                g = index.get((tt, key))
                if g is None or inp not in g['inputs']:
                    continue
                active.setdefault((tile, site, tt, key), {}).setdefault(
                    inp, []).append(feat)
        for (tile, site, tt, key), amap in sorted(active.items()):
            g = index[(tt, key)]
            st = stats.setdefault((tt, key), dict(
                designs_active=0, max_coactive=0, patterns=set()))
            if amap and (tt, key, name) not in seen_design:
                # One design counts once per group, however many of
                # its tiles / site instances exercise it.
                seen_design.add((tt, key, name))
                st['designs_active'] += 1
            k = len(amap)
            if k > st['max_coactive']:
                st['max_coactive'] = k
            if k < 2:
                continue
            st['patterns'].add(frozenset(amap))
            inputs = sorted(amap)
            violations.append({
                'design': name, 'tile': tile, 'site': site,
                'tile_type': tt, 'group': key, 'inputs': inputs,
                'bits': _active_bits(g, site, inputs),
                'features': sorted(f for v in amap.values()
                                   for f in v),
            })
    for (tt, key), g in index.items():
        g['encoding'] = derive_encoding(
            stats.get((tt, key), dict(designs_active=0, max_coactive=0,
                                      patterns=set())))
    return violations, stats


def load_index(muxdir):
    """{tile type: {group key: group}} of the muxgroup_*.json files of
    a directory (the check.py --muxgroups input)."""
    index = {}
    for n in sorted(os.listdir(muxdir)):
        if not n.startswith('muxgroup_') or not n.endswith('.json'):
            continue
        with open(os.path.join(muxdir, n)) as f:
            doc = json.load(f)
        index[doc['tile_type']] = doc['muxes']
    return index


def check_fasm(lines, index):
    """Mux violations of decoded "<tile>.<feature>" lines -- check.py's
    FASM output, spec 1.3 / 4.6: a SITE INSTANCE with two or more
    active inputs of one mux group violates the mutual exclusion.  SP
    features bucket by their raw site token (the site-instance
    dimension: IOB_X0Y0 and IOB_X0Y1 of one HPIO tile are independent
    muxes; the group lookup itself stays on the normalized key); the
    PARK features carry no site token, so those bucket per tile.

    The "!"-bit mechanism of the segbits decode already guarantees each
    matched feature's own clear bits, so the co-activity of two
    features of one group IS the violation (the group's set bits,
    resolved for the violating site instance, are reported with it).
    What this does NOT catch: spec 1.3's class (b) -- sibling
    set-bits set WITHOUT a feature match -- is invisible at FASM
    level (spec 4.6's feature-level reference implementation); such
    bits surface only through the undocumented-bits report.

    Call once per input (design / bitstream); returns [violation
    strings]."""
    out = []
    # (tile, site instance, tile type, group key) ->
    # {input: [feature names]}
    active = {}
    for line in lines:
        tile, _, feat = line.partition('.')
        parsed = feature_group(feat)
        if parsed is None:
            continue
        _kind, key, inp, site = parsed
        muxes = index.get(strip_xy(tile))
        if not muxes:
            continue
        g = muxes.get(key)
        if g is None or inp not in g['inputs']:
            continue
        active.setdefault((tile, site, strip_xy(tile), key),
                          {}).setdefault(inp, []).append(feat)
    for (tile, site, tt, key), amap in sorted(active.items()):
        if len(amap) < 2:
            continue
        inputs = sorted(amap)
        bits = _active_bits(index[tt][key], site, inputs)
        feats = ', '.join(sorted(f for v in amap.values() for f in v))
        loc = f'{tile} {site}' if site else tile
        out.append(f'{loc}: {key}: inputs {", ".join(inputs)} selected '
                   f'at once (set bits {", ".join(bits)}; features '
                   f'{feats})')
    return out


def write_json(path, obj):
    with open(path + '.tmp', 'w') as f:
        json.dump(obj, f, indent=2, sort_keys=True)
        f.write('\n')
    os.replace(path + '.tmp', path)