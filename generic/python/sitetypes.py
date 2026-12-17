#!/usr/bin/env python3
# Copyright 2020-2026 F4PGA Authors
# SPDX-License-Identifier: Apache-2.0
"""Site-type export library: raw dumps -> prjxray-schema site types.

Reads the TSV written by generic/tcl/dump_sitetypes.tcl
(build/meta/sitetypes/<die>.txt), reduces the dumped instances of a site
type to one prototype (site pins / site PIPs / BELs unioned across
instances, directions and BEL types asserted equal -- the pattern of
fuzzers/004-tileinfo/reduce_site_types.py and connectivity.reduce_types)
and exports site_type_<TYPE>.json in the prjxray-db schema:

* site_pins: every site pin of the type, {"direction": "IN"|"OUT"} only
* site_pips: "<BEL>:<from_pin>" keys with from_pin / to_pin
* type: the site type (equals the filename suffix)
* additive fields (ignored by the prjxray API, prjxray/site_type.py
  reads only type and site_pins[*].direction, and by the old-DB
  consumers): bels -- {bel: {"type", "is_routing"}} with the "0"/"1"
  string flags of the tile_type convention -- and alternate_types.

This is NOT the nextpnr --metadata site_type schema: the metadata
format's site-wire names (D5FFMUX_OUT & co) and its BEL-type taxonomy
are gatecat's modelling choices, not Vivado properties (spec 2.2.3).
The BEL pins themselves ARE dumped (generic/tcl/dump_sitetypes.tcl
`belpin` records via get_bel_pins) and validate the site-pip endpoints.
The wire_intents.json scaffold (full intents table, empty tiles) plus
name-pattern suggestions is emitted alongside.

No Vivado anywhere: the raw dump is the only input (the unit tests use
synthetic dumps).
"""
import collections
import json
import os

# The nextpnr wire-intent table (nextpnr-xilinx constids, gatecat /
# openXC7 wire_intents.json "intents"; id -> intent name).  Consumer-side
# constants, arch independent -- the scaffold publishes them verbatim;
# "tiles" stays empty (every wire then resolves to GENERIC, which is
# valid but routing-quality-limiting: the site-wire names and the US+
# BEL taxonomy the metadata format needs are not Vivado properties, so
# the intent derivation for US+ wire names is a follow-up, spec Q5).
WIRE_INTENTS = {
    '0': 'GENERIC', '1': 'DOUBLE', '2': 'INPUT', '3': 'BENTQUAD',
    '4': 'SLOWSINGLE', '5': 'CLKPIN', '6': 'GLOBAL', '7': 'OUTPUT',
    '8': 'PINFEED', '9': 'BOUNCEIN', '10': 'LUTINPUT', '11': 'IOBOUTPUT',
    '12': 'BOUNCEACROSS', '13': 'VLONG', '14': 'OUTBOUND', '15': 'HLONG',
    '16': 'PINBOUNCE', '17': 'BUFGROUT', '19': 'OPTDELAY',
    '20': 'IOBIN2OUT', '21': 'HQUAD', '22': 'IOBINPUT', '23': 'PADINPUT',
    '24': 'PADOUTPUT', '25': 'VLONG12', '26': 'HVCCGNDOUT', '28': 'VQUAD',
    '29': 'SINGLE', '30': 'BUFINP2OUT', '31': 'REFCLK',
}

# Name-pattern classes a future intent-derivation pass would key on
# (the WEIRD_PREFIXES precedent, connectivity.py:38-41: the consumers
# detect GND/VCC by wire name).  Suggestions only -- nothing here is
# exported as a derived intent.
INTENT_NAME_PATTERNS = (
    ('GND', 'GND'),
    ('VCC', 'VCC'),
    ('BOUNCE', 'BOUNCEIN'),
    ('LEAF', 'PINFEED'),
    ('CLK', 'CLKPIN'),
)


class ConflictError(Exception):
    """Instances of a site type disagree where the superset cannot merge
    (conflicting pin directions, site-pip targets, BEL types or BEL
    CONFIG defaults)."""


def parse(path):
    """Parse a dump_sitetypes.tcl output file into typed records:

      sitetypes {type: {alts: [...], count: int, failed: bool,
                        failed_instances: int}}
      instances {type: [instance-site, ...]}   (dump order)
      sitepins  {(type, instance, pin): direction}
      sitepips  [(type, instance, bel, from_pin, to_pin)]
      bels      {(type, instance, bel): {type, is_routing}}
      belpins   [(type, instance, bel, pin)]
      belcfg    [(type, instance, bel, cfgname, default, values)]
      parse_problems ['path:lineno: ...', ...]

    A line whose field count does not match its record kind (a
    truncated final write, a partial dump) is collected in
    parse_problems and skipped -- never an IndexError, never a silent
    misparse; the exporter reports them.
    """
    # Per-record-kind field counts (the header contract of
    # dump_sitetypes.tcl): sitetype takes 3 or 4 fields (the
    # switch-failures field is optional), everything else is exact.
    FIELDS = {
        'sitetype': (4, 5),
        'sitetypeinst': 3,
        'sitepin': 5,
        'sitepip': 6,
        'bel': 6,
        'belpin': 5,
        'belcfg': 7,
    }
    sitetypes = {}
    instances = collections.OrderedDict()
    sitepins = {}
    sitepips = []
    bels = {}
    belpins = []
    belcfg = []
    problems = []
    with open(path) as f:
        for lineno, line in enumerate(f, 1):
            line = line.rstrip('\n')
            if not line or line.startswith('#'):
                continue
            p = line.split('\t')
            kind = p[0]
            n = len(p)
            spec = FIELDS.get(kind)
            if spec is None:
                problems.append(f'{path}:{lineno}: unknown record kind '
                                f'{kind!r}')
                continue
            ok = (spec[0] <= n <= spec[1] if isinstance(spec, tuple)
                  else n == spec)
            if not ok:
                problems.append(f'{path}:{lineno}: {kind} record with '
                                f'{n} fields (expected {spec})')
                continue
            if kind == 'sitetype':
                sitetypes[p[1]] = {
                    'alts': [] if p[2] == '-' else p[2].split(','),
                    # "-1": the MANUAL_ROUTING switch failed on every
                    # sampled instance (no count, reported not exported).
                    'count': None if p[3] in ('-', '-1') else int(p[3]),
                    'failed': p[3] == '-1',
                    # Sampled instances whose switch was rejected while
                    # others dumped (the partial-failure path, Q13).
                    'failed_instances': 0 if len(p) < 5 or p[4] == '-'
                    else int(p[4]),
                }
            elif kind == 'sitetypeinst':
                instances.setdefault(p[1], []).append(p[2])
            elif kind == 'sitepin':
                sitepins[(p[1], p[2], p[3])] = p[4]
            elif kind == 'sitepip':
                sitepips.append((p[1], p[2], p[3], p[4], p[5]))
            elif kind == 'bel':
                bels[(p[1], p[2], p[3])] = dict(type=p[4],
                                                is_routing=p[5])
            elif kind == 'belpin':
                belpins.append((p[1], p[2], p[3], p[4]))
            elif kind == 'belcfg':
                belcfg.append((p[1], p[2], p[3], p[4], p[5], p[6]))
    return dict(sitetypes=sitetypes, instances=instances,
                sitepins=sitepins, sitepips=sitepips, bels=bels,
                belpins=belpins, belcfg=belcfg, parse_problems=problems)


def merge_records(out, rec, conflicts=None):
    """Add another die's records to a combined record set.

    Site names are NOT globally unique across dies (SLICE_X0Y0 exists
    in every die), so a collision is detected rather than silently
    merged: the dict records (site pins, BELs) keep the first die's
    value and a differing one is appended to ``conflicts`` (a list the
    caller reports -- spec Q8's per-die disagreement pattern); the list
    records (site PIPs, BEL pins, belcfg) keep both variants -- an
    exact duplicate is deduped, a cross-die disagreement reaches
    reduce_types as two instances and raises ConflictError there (to_pin
    / default clash).  A belpin tuple carries every field, so its union
    across dies is the superset the validator wants (a pin one die
    lacks simply does not collide)."""
    if conflicts is None:
        conflicts = []
    for st, info in rec['sitetypes'].items():
        old = out['sitetypes'].get(st)
        if old is None or (old['failed'] and not info['failed']):
            out['sitetypes'][st] = info
    for st, insts in rec['instances'].items():
        out['instances'].setdefault(st, [])
        for s in insts:
            if s not in out['instances'][st]:
                out['instances'][st].append(s)
    for key, d in rec['sitepins'].items():
        old = out['sitepins'].get(key)
        if old is None:
            out['sitepins'][key] = d
        elif old != d:
            conflicts.append(
                f'{key[0]} site {key[1]} pin {key[2]}: direction '
                f'{old} != {d} (cross-die disagreement, first die kept)')
    for key, info in rec['bels'].items():
        old = out['bels'].get(key)
        if old is None:
            out['bels'][key] = dict(info)
        elif old != info:
            conflicts.append(
                f'{key[0]} site {key[1]} BEL {key[2]}: '
                f'{old["type"]}/{old["is_routing"]} != '
                f'{info["type"]}/{info["is_routing"]} (cross-die '
                f'disagreement, first die kept)')
    for t in rec['sitepips']:
        if t not in out['sitepips']:
            out['sitepips'].append(t)
    for t in rec['belpins']:
        if t not in out['belpins']:
            out['belpins'].append(t)
    for c in rec['belcfg']:
        if c not in out['belcfg']:
            out['belcfg'].append(c)
    out['parse_problems'].extend(rec['parse_problems'])
    return out


def empty_records():
    return dict(sitetypes={}, instances=collections.OrderedDict(),
                sitepins={}, sitepips=[], bels={}, belpins=[],
                belcfg=[], parse_problems=[])


def _merge_pins(proto, new, st, dis):
    """Site pins: union across instances.  Directions are asserted
    equal; a "-" direction (the dump's missing-value marker) is filled
    from an instance that has one.  A pin an instance lacks emits no
    record at all (the TCL iterates only the pins the site has), so the
    note fires when a LATER instance has a pin the earlier ones lack;
    a pin an earlier instance has and a later one lacks is silent (the
    prototype keeps it; the exporter's per-instance census reports the
    count variation)."""
    for pin, d in new.items():
        old = proto['pins'].get(pin)
        if old is None:
            proto['pins'][pin] = d
            dis.append(f'{st}: site pin {pin} filled from another '
                       f'instance')
        elif old == '-' and d != '-':
            proto['pins'][pin] = d
            dis.append(f'{st}: site pin {pin}: direction filled from '
                       f'another instance')
        elif old != d and old != '-' and d != '-':
            raise ConflictError(
                f'{st}: site pin {pin}: direction {old} != {d}')


def _merge_pips(proto, new, st, dis):
    """Site PIPs keyed "<BEL>:<from_pin>": union across instances; the
    to_pin of an existing key is asserted equal (a from_pin selects one
    output of the BEL, so two to_pins would be a dump disagreement;
    "-" fills from an instance that has the target)."""
    for key, tp in new.items():
        old = proto['pips'].get(key)
        if old is None:
            proto['pips'][key] = tp
        elif old == '-' and tp != '-':
            proto['pips'][key] = tp
        elif old != tp and old != '-' and tp != '-':
            raise ConflictError(
                f'{st}: site pip {key[0]}:{key[1]}: to_pin {old} != {tp}')


def _merge_bels(proto, new, st, dis):
    """BELs: union across instances; type and is_routing asserted equal
    (both are structural: the bels field and the G3-2 census; "-" fills
    from an instance that has the value)."""
    for bel, info in new.items():
        old = proto['bels'].get(bel)
        if old is None:
            proto['bels'][bel] = dict(info)
        else:
            for k in ('type', 'is_routing'):
                if old[k] == '-' or info[k] == '-':
                    if old[k] == '-' and info[k] != '-':
                        old[k] = info[k]
                elif old[k] != info[k]:
                    raise ConflictError(
                        f'{st}: BEL {bel}: {k} {old[k]} != {info[k]}')


def _merge_cfgs(proto, new, st, dis):
    """BEL CONFIG properties: union across instances; the default is
    asserted equal ("-" fills), the VALUES list one instance lacks is
    filled from another, a differing list is reported (not exported per
    instance)."""
    for key, c in new.items():
        old = proto['cfgs'].get(key)
        if old is None:
            proto['cfgs'][key] = dict(c)
            continue
        if old['default'] == '-' and c['default'] != '-':
            old['default'] = c['default']
        elif (old['default'] != c['default'] and old['default'] != '-'
              and c['default'] != '-'):
            raise ConflictError(
                f'{st}: BEL {key[0]} CONFIG.{key[1]}: default '
                f'{old["default"]} != {c["default"]}')
        if old['values'] == '-' and c['values'] != '-':
            old['values'] = c['values']
        elif old['values'] != c['values']:
            dis.append(f'{st}: BEL {key[0]} CONFIG.{key[1]}: VALUES '
                       f'{old["values"]} != {c["values"]} (first kept)')


def reduce_types(records):
    """Reduce the dumped instances of every site type to one prototype:
    site pins, site PIPs, BELs and BEL CONFIG properties are unioned
    across instances (an entry one instance lacks is filled from
    another), directions / BEL types / CONFIG defaults are asserted
    equal and conflicts raise ConflictError.

    Returns ({type: prototype, ...}, disagreements) where each prototype
    has type / pins / pips / bels / belpins / cfgs / alts / instances
    and disagreements lists the filled-from-another-instance merges and
    the reported anomalies as strings (the connectivity.reduce_types
    pattern; upstream compare_prototype_site drops per-instance fields,
    fuzzers/004-tileinfo/reduce_site_types.py:64-72).

    The first instance of a type seeds the prototype silently (Stage 2's
    `proto = inst`): a fill note only fires for entries a LATER instance
    contributes, so the G3-1 note evidence stays discriminative -- a
    clean dump produces no notes.

    Site types whose dump failed on every sampled instance (the TCL's
    sitetype count -1 path, spec Q13) are left out -- the exporter
    reports them from the records.
    """
    by_inst = collections.defaultdict(lambda: collections.defaultdict(list))
    for (st, inst, pin), d in records['sitepins'].items():
        by_inst[st][inst].append(('pin', pin, d))
    for (st, inst, bel, fp, tp) in records['sitepips']:
        by_inst[st][inst].append(('pip', (bel, fp), tp))
    for (st, inst, bel), info in records['bels'].items():
        by_inst[st][inst].append(('bel', bel, info))
    for (st, inst, bel, pin) in records['belpins']:
        by_inst[st][inst].append(('belpin', bel, pin))
    for (st, inst, bel, name, d, v) in records['belcfg']:
        by_inst[st][inst].append(('cfg', (bel, name),
                                  dict(default=d, values=v)))

    types = {}
    disagreements = []
    for st in sorted(by_inst):
        failed = records['sitetypes'].get(st, {}).get('failed', False)
        if failed:
            continue
        proto = dict(type=st, pins={}, pips={}, bels={}, belpins={},
                     cfgs={}, instances=0)
        alts = records['sitetypes'].get(st, {}).get('alts')
        proto['alts'] = list(alts) if alts else []
        insts = list(records['instances'].get(st, []))
        # Instances that dumped records without a sitetypeinst line are
        # still reduced (the fallback must not silently drop them).
        insts += sorted(set(by_inst[st]) - set(insts))
        seeded = False
        for inst in insts:
            proto['instances'] += 1
            # The first instance seeds without notes (Stage 2 seeds
            # proto = inst); a throwaway sink keeps its fills quiet.
            sink = disagreements if seeded else []
            for rec in by_inst[st].get(inst, []):
                if rec[0] == 'pin':
                    _merge_pins(proto, {rec[1]: rec[2]}, st, sink)
                elif rec[0] == 'pip':
                    _merge_pips(proto, {rec[1]: rec[2]}, st, sink)
                elif rec[0] == 'bel':
                    _merge_bels(proto, {rec[1]: rec[2]}, st, sink)
                elif rec[0] == 'belpin':
                    proto['belpins'].setdefault(rec[1], set()).add(rec[2])
                else:
                    _merge_cfgs(proto, {rec[1]: rec[2]}, st, sink)
            seeded = True
        types[st] = proto
    return types, disagreements


def build_sitetypes_json(st, proto):
    """The prjxray-db site_type_<ST>.json schema (docs/dev_database/
    common/site_type.rst; verified against prjuray-db-old/zynqusp/
    site_types/, e.g. site_type_DSP48E2.json): site_pins with direction
    only, site_pips keyed "<BEL>:<from_pin>" (the site prefix stripped,
    prjxray 074 reduce_tile_types.py check_and_strip_prefix) with
    from_pin / to_pin, and type.  Additive: bels ({"type", "is_routing"}
    string flags, the tile_type convention) and alternate_types -- both
    ignored by prjxray/site_type.py and the old-DB consumers."""
    site_pins = {pin: {'direction': d}
                 for pin, d in sorted(proto['pins'].items())}
    site_pips = {}
    for (bel, fp), tp in sorted(proto['pips'].items()):
        site_pips[f'{bel}:{fp}'] = {'from_pin': fp, 'to_pin': tp}
    bels = {bel: {'type': info['type'],
                  'is_routing': '1' if info['is_routing'] == '1' else '0'}
            for bel, info in sorted(proto['bels'].items())}
    return {
        'site_pins': site_pins,
        'site_pips': site_pips,
        'type': st,
        'bels': bels,
        'alternate_types': sorted(set(proto['alts'])),
    }


def validate_type(st, proto):
    """Validation rules of spec 4.2, over one prototype:

    * every site pip must name a BEL of the BEL inventory;
    * every from_pin / to_pin endpoint must be a pin of the named BEL
      (the get_bel_pins inventory dumped as belpin records -- the
      prjxray-db files mix both classes, e.g. CLKINV:CLK where CLK is a
      site pin vs A6LUT:A1 where A1 is a LUT pin) or a site pin; an
      endpoint in neither is a problem.  When a dump carries no belpin
      records for a BEL (older raw dump, filtered export), the endpoint
      is classified site-pin vs BEL-pin from the site-pin set alone;
    * every site pin direction must be IN / OUT / INOUT (the
      prjxray/site_type.py enum -- a "-" leaked from a failed DIRECTION
      query would otherwise crash the consumer);
    * every belcfg default must appear in the property's VALUES (an
      empty / "-" VALUES list is an unenumerated property: skipped).

    Returns (problems, stats): problems lists the violations as strings,
    stats the endpoint classification counts per class.
    """
    problems = []
    stats = {'pips': len(proto['pips']), 'bel_pin_ends': 0,
             'site_pin_ends': 0, 'unresolved_ends': 0}
    pins = set(proto['pins'])
    for pin, d in sorted(proto['pins'].items()):
        if d not in ('IN', 'OUT', 'INOUT'):
            problems.append(
                f'{st}: site pin {pin}: direction {d!r} is not '
                f'IN/OUT/INOUT (prjxray/site_type.py would reject it)')
    for (bel, fp), tp in sorted(proto['pips'].items()):
        if bel not in proto['bels']:
            problems.append(
                f'{st}: site pip {bel}:{fp} names BEL {bel}, which is '
                f'not in the BEL inventory')
        have_belpins = bool(proto['belpins'].get(bel))
        for fname, e in (('from_pin', fp), ('to_pin', tp)):
            if e in ('', '-'):
                problems.append(f'{st}: site pip {bel}:{fp}: missing '
                                f'{fname}')
            elif have_belpins:
                if e in proto['belpins'][bel]:
                    stats['bel_pin_ends'] += 1
                elif e in pins:
                    stats['site_pin_ends'] += 1
                else:
                    stats['unresolved_ends'] += 1
                    problems.append(
                        f'{st}: site pip {bel}:{fp}: {fname} {e!r} is '
                        f'neither a pin of BEL {bel} nor a site pin')
            elif e in pins:
                stats['site_pin_ends'] += 1
            else:
                stats['bel_pin_ends'] += 1
    for (bel, name), c in sorted(proto['cfgs'].items()):
        vals = [v for v in c['values'].split(',')
                if v not in ('', '-')]
        if vals and c['default'] not in vals:
            problems.append(
                f'{st}: BEL {bel} CONFIG.{name}: default '
                f'{c["default"]!r} not in VALUES {c["values"]!r}')
    return problems, stats


def wire_intents_scaffold(wires=()):
    """The wire_intents.json scaffold (spec 2.2.3): the full intents
    table (consumer-side constants, arch independent) with "tiles" left
    empty -- every wire of every tile_type_*.json then resolves to
    GENERIC (xilinx_device.py:447-452), which is valid but
    routing-quality-limiting.

    Returns (doc, suggestions): suggestions lists (wire, class) for the
    wire names whose pattern suggests an intent class (GND / VCC /
    BOUNCE / LEAF / CLK substrings -- input for a future derivation
    pass, not exported as intents)."""
    doc = {'intents': dict(WIRE_INTENTS), 'tiles': {}}
    suggestions = []
    for w in sorted(set(wires)):
        for pat, cls in INTENT_NAME_PATTERNS:
            if pat in w:
                suggestions.append((w, cls))
                break
    return doc, suggestions


def write_json(path, obj):
    with open(path + '.tmp', 'w') as f:
        json.dump(obj, f, indent=2, sort_keys=True)
        f.write('\n')
    os.replace(path + '.tmp', path)