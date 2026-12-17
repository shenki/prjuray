#!/usr/bin/env python3
# Copyright 2020-2026 F4PGA Authors
# SPDX-License-Identifier: Apache-2.0
"""Export the BEL / site-type definitions of an architecture
(sitetypes.py CLI).

Inputs are the raw dumps of generic/tcl/dump_sitetypes.tcl
(build/meta/sitetypes/<die>.txt, run on a Vivado machine by
generic/dump_sitetypes.sh).  Output (build/db/<arch>/sitetypes/, staged
flat by export_db.sh into the prjxray-db family-level layout):

* site_type_<TYPE>.json per site type (prjxray-db schema + the additive
  bels / alternate_types fields, see sitetypes.py; NOT the nextpnr
  --metadata format -- the published README states the distinction).
  site_pins are keyed by the BARE pin name -- the convention of all
  275 files the schema was verified against (commit b47e478: 234 of
  prjxray-db-openxc7 + 41 of the old prjuray-db zynqusp/site_types;
  51336 pin keys, none structured).  The dump's hierarchical
  <instance>/<pin> sitepin names are stripped per record before
  reducing (strip_instance_prefixes); instance identity stays in the
  Stage 2 tile_type export and this report's census / G3-1 evidence
* wire_intents.json scaffold with --wire-intents (the full intents
  table, empty tiles; wire names for the suggestions come from the
  Stage 2 tile_type_*.json export when it exists)
* .digests: per output file the digest of its input records, so an
  unchanged type is not rewritten (the export_connectivity convention)
* a consistency report (--report, default build/logs/sitetypes_<arch>.md):
  per-type BEL / site-PIP census against the nbels / nsitepips of
  build/meta/types/<die>.txt (dump_types.tcl sitetype records, pilot
  gate G3-2), the alternate-type report (alternate-only types, MANUAL_
  ROUTING switch failures, full and partial -- G3-1 / Q13), the
  cross-die merge disagreements (Q8), the validation problems and the
  multi-instance disagreements, and the tile_type site-pin join
  (pilot gate G3-7).

Options: --types <regex> filters the site types; --no-cache rewrites
every file.
"""
import argparse
import collections
import glob
import json
import os
import re
import sys

import export_connectivity as expconn
import sitetypes as stl

HERE = os.path.dirname(os.path.abspath(__file__))
URAY_DIR = os.path.dirname(os.path.dirname(HERE))
BUILD = os.environ.get('URAY_BUILD', os.path.join(URAY_DIR, 'build'))

SAMPLE = 12  # report examples per category

# The hierarchical site-pin NAME of the Stage 2 export
# (<SITE>_X<col>Y<row>/<pin>, e.g. SLICE_X0Y24/A): the G3-7 join
# strips it -- the site-type export is bare-keyed (see
# strip_instance_prefixes).  A bare key never matches the pattern (it
# would need the _X<col>Y<row>/ structure), so the strip is a no-op on
# an already-bare Stage 2 export.
SITE_PREFIX_RE = re.compile(
    r'^[A-Za-z0-9]+(?:_[A-Za-z0-9]+)*_X[0-9]+Y[0-9]+/')


def strip_instance_prefixes(records):
    """Bare-name the sitepin records: each pin that starts with its own
    instance name ("BSCAN_X0Y0/CAPTURE" on instance BSCAN_X0Y0 ->
    "CAPTURE", the exact per-record form of the prjxray-db bare-key
    convention -- a pin that does not start with its instance name is
    left untouched).  The stripped keys then merge across the instances
    of a type in reduce_types, which asserts the direction equality
    the per-instance keys used to hide (ConflictError on disagreement;
    G3-1).  Returns (n_stripped, n_bare, n_collapsed): a collapsed key
    (two sitepin records for one pin of one instance) is a dump
    anomaly, counted for the report."""
    out = {}
    n_stripped = n_bare = n_collapsed = 0
    for (st, inst, pin), d in records['sitepins'].items():
        pre = inst + '/'
        if pin.startswith(pre):
            bare = pin[len(pre):]
            n_stripped += 1
        else:
            bare = pin
            n_bare += 1
        key = (st, inst, bare)
        if key in out:
            n_collapsed += 1
        else:
            out[key] = d
    records['sitepins'] = out
    return n_stripped, n_bare, n_collapsed


def read_sitetypes_txt(path):
    """build/meta/types/<die>.txt -> {site type: (example, nbels,
    nsitepips)} (dump_types.tcl sitetype records; the G3-2 census
    ground truth).  Produced by the device-metadata step (no script in
    the repo runs dump_types.tcl -- see the README Site types section
    for the command)."""
    out = {}
    if not os.path.exists(path):
        return out
    with open(path) as f:
        for line in f:
            p = line.split()
            if p and p[0] == 'sitetype' and len(p) >= 4:
                out[p[1]] = (p[2], p[3], p[4] if len(p) > 4 else '-')
    return out


def _count(v):
    """int(v) for a census expectation, None for '-' / junk / the
    dump_types.tcl failure marker -1: a malformed
    build/meta/types/<die>.txt record degrades to "no expectation"
    instead of crashing the export."""
    try:
        n = int(v)
    except (TypeError, ValueError):
        return None
    return n if n >= 0 else None


def census(records, types_txt):
    """Per site type of one die: the dumped instances' BEL / site-PIP
    counts against the nbels / nsitepips of build/meta/types/<die>.txt
    (dump_types.tcl counts get_bels -include_routing_bels and
    get_site_pips of one example instance -- the same queries the dump
    issues, so any mismatch is an extraction bug, pilot gate G3-2).

    Records of a failed alternate dump (sitetype count -1) are skipped;
    types without a types.txt record (or with a non-numeric count) get
    expected = None.  The per-instance site-pin / BEL / site-PIP counts
    are the G3-1 count-level evidence: a later instance missing pins,
    BELs or PIPs shows up as a varying column."""
    n_pins = collections.Counter()
    n_bels = collections.Counter()
    n_pips = collections.Counter()
    for (st, inst, _pin) in records['sitepins']:
        n_pins[(st, inst)] += 1
    for (st, inst, _bel) in records['bels']:
        n_bels[(st, inst)] += 1
    for (st, inst, _bel, _fp, _tp) in records['sitepips']:
        n_pips[(st, inst)] += 1
    rows = []
    for st in sorted(records['instances']):
        insts = records['instances'][st]
        exp = types_txt.get(st)
        npins = [n_pins[(st, i)] for i in insts]
        nbels = [n_bels[(st, i)] for i in insts]
        npips = [n_pips[(st, i)] for i in insts]
        eb = _count(exp[1]) if exp else None
        ep = _count(exp[2]) if exp else None
        rows.append({
            'type': st,
            'instances': len(insts),
            'pins': npins[0] if npins else 0,
            'bels': nbels[0] if nbels else 0,
            'sitepips': npips[0] if npips else 0,
            'pins_uniform': len(set(npins)) <= 1,
            'bels_uniform': len(set(nbels)) <= 1,
            'sitepips_uniform': len(set(npips)) <= 1,
            'exp_bels': eb,
            'exp_sitepips': ep,
            'mismatch': (eb is not None and ep is not None and
                         (nbels != [eb] * len(nbels) or
                          npips != [ep] * len(npips))),
        })
    return rows


def tile_type_wires(dbdir):
    """Wire names of the Stage 2 connectivity export (input for the
    wire-intent name suggestions; empty when it was not run)."""
    wires = set()
    for path in glob.glob(os.path.join(dbdir, 'connectivity',
                                       'tile_type_*.json')):
        with open(path) as f:
            wires.update(json.load(f).get('wires', {}))
    return sorted(wires)


def tile_type_site_pin_problems(dbdir, protos):
    """Pilot gate G3-7 (second half): every site pin referenced by the
    Stage 2 connectivity export (tile_type_*.json sites[].site_pins)
    must exist in the site type's site_pins, with the same direction
    (both exports read the same DIRECTION property).  The Stage 2 side
    keys the pins by the hierarchical NAME (<SITE>_X<col>Y<row>/<pin>);
    the site-type export is bare-keyed, so the join strips that prefix
    (SITE_PREFIX_RE) before the lookup.  Site types not exported
    (--types filter) are skipped; returns a violation list."""
    problems = []
    for path in sorted(glob.glob(os.path.join(dbdir, 'connectivity',
                                              'tile_type_*.json'))):
        tt = os.path.basename(path)[len('tile_type_'):-len('.json')]
        with open(path) as f:
            tj = json.load(f)
        for s in tj.get('sites', []):
            proto = protos.get(s.get('type'))
            if proto is None:
                continue
            for pin, info in s.get('site_pins', {}).items():
                if info is None:
                    continue
                bare = SITE_PREFIX_RE.sub('', pin, count=1)
                d = proto['pins'].get(bare)
                if d is None:
                    problems.append(
                        f'{tt} {s.get("name")}: site pin {bare} of site '
                        f'type {s["type"]} is not in the site type '
                        f'export')
                elif info.get('direction') != d:
                    problems.append(
                        f'{tt} {s.get("name")}: site pin {bare} of site '
                        f'type {s["type"]}: direction '
                        f'{info.get("direction")} != {d}')
    return problems


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--arch', required=True)
    ap.add_argument('--dies', required=True,
                    help='comma separated dies to export')
    ap.add_argument('--out',
                    help='default <build>/db/<arch>/sitetypes')
    ap.add_argument('--raw-dir',
                    help='default <build>/meta/sitetypes')
    ap.add_argument('--types', help='site type regex to export')
    ap.add_argument('--wire-intents', action='store_true',
                    help='write the wire_intents.json scaffold '
                         '(full intents table, empty tiles)')
    ap.add_argument('--report',
                    help='default <build>/logs/sitetypes_<arch>.md')
    ap.add_argument('--no-cache', action='store_true',
                    help='rewrite every output file')
    args = ap.parse_args()

    build = BUILD
    raw_dir = args.raw_dir or os.path.join(build, 'meta', 'sitetypes')
    outdir = args.out or os.path.join(build, 'db', args.arch,
                                      'sitetypes')
    dbdir = os.path.join(build, 'db', args.arch)
    report = args.report or os.path.join(
        build, 'logs', f'sitetypes_{args.arch}.md')
    dies = [d for d in args.dies.split(',') if d]
    type_re = re.compile(args.types) if args.types else None

    # Parse and merge the raw dumps of all dies.  Site names collide
    # across dies (SLICE_X0Y0 exists in every die), so the merge
    # detects the collisions instead of silently merging (spec Q8).
    records = stl.empty_records()
    merge_conflicts = []
    for die in dies:
        path = os.path.join(raw_dir, die + '.txt')
        if not os.path.exists(path):
            sys.exit(f'{args.arch}: no site-type dump {path}')
        stl.merge_records(records, stl.parse(path), merge_conflicts)
    if type_re:
        records = dict(
            sitetypes={k: v for k, v in records['sitetypes'].items()
                       if type_re.match(k)},
            instances=collections.OrderedDict(
                (k, v) for k, v in records['instances'].items()
                if type_re.match(k)),
            sitepins={k: v for k, v in records['sitepins'].items()
                      if type_re.match(k[0])},
            sitepips=[t for t in records['sitepips']
                      if type_re.match(t[0])],
            bels={k: v for k, v in records['bels'].items()
                  if type_re.match(k[0])},
            belpins=[b for b in records['belpins']
                     if type_re.match(b[0])],
            belcfg=[c for c in records['belcfg']
                    if type_re.match(c[0])],
            parse_problems=list(records['parse_problems']),
        )
    # The dump's sitepin records carry the hierarchical NAME
    # (<instance>/<pin>); bare-name them before reducing so the export
    # follows the published per-type key convention (and reduce_types'
    # cross-instance direction assertions fire on the merged keys).
    n_stripped, n_bare, n_collapsed = strip_instance_prefixes(records)
    protos, disagreements = stl.reduce_types(records)

    os.makedirs(outdir, exist_ok=True)
    digests = expconn.load_digests(outdir)
    # Input digests recorded per output file.
    rawd = {die: expconn.file_digest(os.path.join(raw_dir,
                                                  die + '.txt'))
            for die in dies}

    # Per-type site_type_<TYPE>.json + validation problems.
    problems = {}
    stats = {}
    nwritten = 0
    for st, proto in sorted(protos.items()):
        sj = stl.build_sitetypes_json(st, proto)
        problems[st], stats[st] = stl.validate_type(st, proto)
        path = os.path.join(outdir, f'site_type_{st}.json')
        if expconn.write_out(path, sj, digests, f'site_type_{st}.json',
                             expconn.digest_of(sj), rawd,
                             args.no_cache):
            nwritten += 1

    # wire_intents.json scaffold (suggestions from the Stage 2 export).
    wi_suggestions = []
    if args.wire_intents:
        wi, wi_suggestions = stl.wire_intents_scaffold(
            tile_type_wires(dbdir))
        expconn.write_out(os.path.join(outdir, 'wire_intents.json'),
                          wi, digests, 'wire_intents.json',
                          expconn.digest_of(wi), {}, args.no_cache)

    with open(os.path.join(outdir, '.digests'), 'w') as f:
        json.dump(digests, f, indent=1, sort_keys=True)

    # Consistency report.
    out = []
    w = out.append
    w(f'# Site-type export {args.arch}\n')
    w(f'* raw dumps: `{raw_dir}/<die>.txt` for '
      f'{", ".join(dies)}')
    w(f'* output: `{outdir}`')
    w(f'* site types exported: {len(protos)}'
      + (f' (--types {args.types})' if type_re else '')
      + f'; files written: {nwritten} of {len(protos)} (cached: '
      f'{len(protos) - nwritten})')
    if args.wire_intents:
        w(f'* wire_intents.json scaffold: {len(wi_suggestions)} wire '
          'name suggestions (tiles left empty -- spec Q5)')
    w('')
    w('These are prjxray-schema site-type files with the additive '
      '`bels` / `alternate_types` fields -- **not** the nextpnr '
      '`--metadata` site_type schema (spec 2.2.3; feeding them to a '
      'metadata consumer crashes its reader).\n')
    w(f'Site-pin keys: {n_stripped} record(s) stripped of the dump\'s '
      'instance prefix (<site>/<pin> -> <pin>, the prjxray-db bare-key '
      'convention), '
      + (f'{n_collapsed} collapsed duplicate(s) ' if n_collapsed else '')
      + f'{n_bare} already bare.\n')

    # Alternate-type report (Q12 / Q13).
    failed = sorted(st for st, v in records['sitetypes'].items()
                    if v['failed'])
    partial = sorted((st, v['failed_instances'])
                     for st, v in records['sitetypes'].items()
                     if v['failed_instances'] > 0 and not v['failed'])
    w('## Alternate types\n')
    if failed:
        w(f'**Site types whose dump failed on every sampled instance '
          f'(MANUAL_ROUTING switch): {len(failed)}**: '
          + ', '.join(failed[:SAMPLE])
          + (' ...' if len(failed) > SAMPLE else '')
          + ' -- no site_type file was written for them (G3-1 / Q13); '
          'check the dump log.\n')
    if partial:
        w(f'**Site types with partially failed alternate dumps** '
          f'(sampled instances whose MANUAL_ROUTING switch was rejected '
          f'while others dumped -- Q13): '
          + ', '.join(f'{st} ({n})' for st, n in partial[:SAMPLE])
          + (' ...' if len(partial) > SAMPLE else '')
          + '; their site_type file covers the switchable instances '
          'only.\n')
    alts_of = {st: v['alts'] for st, v in records['sitetypes'].items()
               if v['alts']}
    if alts_of:
        w('Types and their alternate site types (dumped as their own '
          'types): ' + '; '.join(f'{st}: {", ".join(a)}'
                                 for st, a in sorted(alts_of.items()))
          + '\n')
    if not failed and not alts_of and not partial:
        w('No alternate site types seen.\n')

    # Cross-die merge disagreements (Q8: site names collide across
    # dies; the merge keeps the first die and reports the rest -- a
    # site-PIP / BEL-CFG disagreement instead reaches reduce_types and
    # aborts the export).
    if merge_conflicts:
        w(f'**Cross-die disagreements: {len(merge_conflicts)}** (site '
          f'structure is type-invariant across the die family, so these '
          f'are anomalies; the first die was kept for the dict records '
          f'-- Q8):\n')
        for c in merge_conflicts[:SAMPLE]:
            w(f'* {c}')
        if len(merge_conflicts) > SAMPLE:
            w(f'* ... {len(merge_conflicts) - SAMPLE} more\n')
        w('')

    # Per-die census against build/meta/types/<die>.txt (G3-2).
    for die in dies:
        types_txt = read_sitetypes_txt(
            os.path.join(build, 'meta', 'types', die + '.txt'))
        rows = census(records, types_txt)
        w(f'## Die {die}\n')
        if types_txt:
            w(f'Site types dumped: {len(rows)} of {len(types_txt)} in '
              f'build/meta/types/{die}.txt.\n')
        else:
            w(f'Site types dumped: {len(rows)} (no '
              f'build/meta/types/{die}.txt to compare against).\n')
        w('| type | instances | site pins | BELs | site PIPs '
          '| expected BELs | expected site PIPs |')
        w('| --- | --- | --- | --- | --- | --- | --- |')
        for r in rows:
            note = ''
            if not r['pins_uniform']:
                note += ' **site-pin count varies**'
            if not r['bels_uniform']:
                note += ' **BEL count varies**'
            if not r['sitepips_uniform']:
                note += ' **site PIP count varies**'
            eb = '-' if r['exp_bels'] is None else r['exp_bels']
            ep = '-' if r['exp_sitepips'] is None else r['exp_sitepips']
            w(f'| {r["type"]} | {r["instances"]} | {r["pins"]} | '
              f'{r["bels"]} | '
              f'{r["sitepips"]} | {eb} | {ep}{note} |')
        w('')
        bad = [r for r in rows if r['mismatch']]
        if bad:
            w(f'**BEL / site-PIP counts do not match nbels / nsitepips '
              f'of build/meta/types/{die}.txt for {len(bad)} type(s)** '
              f'({", ".join(r["type"] for r in bad[:SAMPLE])}'
              f'{" ..." if len(bad) > SAMPLE else ""}): an extraction '
              f'bug, not a data difference (pilot gate G3-2).\n')
        missing = sorted(set(types_txt) - {r['type'] for r in rows})
        if missing:
            w('Site types with no dump: ' + ', '.join(missing[:SAMPLE])
              + (' ...' if len(missing) > SAMPLE else '') + '\n')

    # Validation + invariance (G3-1).
    w('## Validation\n')
    if records['parse_problems']:
        w(f'**{len(records["parse_problems"])} malformed dump line(s)** '
          f'(wrong field count or unknown record kind -- skipped, the '
          f'records around them still exported; a truncated dump keeps '
          f'its evidence in the log):\n')
        for pb in records['parse_problems'][:SAMPLE]:
            w(f'* {pb}')
        if len(records['parse_problems']) > SAMPLE:
            w(f'* ... {len(records["parse_problems"]) - SAMPLE} more\n')
        w('')
    nprob = sum(len(p) for p in problems.values())
    if nprob:
        w(f'**{nprob} validation problem(s)** (site pip BEL / endpoint '
          f'resolution against the BEL-pin inventory and the site pins, '
          f'site pin direction vocabulary, BEL CONFIG default not in '
          f'VALUES):\n')
        for st in sorted(problems):
            for p in problems[st][:SAMPLE // 2]:
                w(f'* {p}')
            if len(problems[st]) > SAMPLE // 2:
                w(f'* ... {len(problems[st]) - SAMPLE // 2} more for '
                  f'{st}')
        w('')
    else:
        w('No validation problems (site pip BELs in the inventory, '
          'endpoints in the BEL-pin inventory or the site pins, '
          'directions in IN/OUT/INOUT, BEL CONFIG defaults in their '
          'VALUES).\n')
    site_ends = sum(s['site_pin_ends'] for s in stats.values())
    bel_ends = sum(s['bel_pin_ends'] for s in stats.values())
    unres = sum(s['unresolved_ends'] for s in stats.values())
    w(f'Site pip endpoints: {site_ends} site-pin, {bel_ends} BEL-pin, '
      f'{unres} unresolved (the BEL-pin class is checked against the '
      f'dumped get_bel_pins inventory per BEL; an endpoint in neither '
      f'class is a validation problem above).\n')
    # N-3: the inventory presence self-reports, so an empty one (a
    # dropped belpin merge, a dump without get_bel_pins results) can
    # never masquerade as "checked against the inventory".
    n_bels = sum(len(p['bels']) for p in protos.values())
    n_inv = sum(len(p['belpins']) for p in protos.values())
    if n_bels and n_inv < n_bels:
        w(f'**BEL-pin inventory: {n_inv} of {n_bels} BELs have belpin '
          f'records -- endpoint validation DEGRADED to site-pin-only '
          f'for the rest** (get_bel_pins probe / dump completeness, '
          f'README Site types).\n')
    else:
        w(f'BEL-pin inventory: {n_inv} of {n_bels} BELs have belpin '
          f'records (endpoint validation active).\n')
    if disagreements:
        w(f'Multi-instance disagreements / fills: {len(disagreements)}'
          f' (superset merges of G3-1 -- fills from a LATER instance, '
          f'the first instance seeds silently; conflicts raised):\n')
        for d in disagreements[:SAMPLE]:
            w(f'* {d}')
        if len(disagreements) > SAMPLE:
            w(f'* ... {len(disagreements) - SAMPLE} more\n')
        w('')

    # G3-7 second half: the Stage 2 <-> Stage 3A site-pin join.
    conn_dir = os.path.join(dbdir, 'connectivity')
    if os.path.isdir(conn_dir):
        w('## Site-type join (G3-7)\n')
        joinp = tile_type_site_pin_problems(dbdir, protos)
        if joinp:
            w(f'**{len(joinp)} tile_type site-pin reference(s) missing '
              f'from, or disagreeing with, the site types** (the '
              f'tile_type_*.json sites[].site_pins vs the site_type '
              f'site_pins):\n')
            for p in joinp[:SAMPLE]:
                w(f'* {p}')
            if len(joinp) > SAMPLE:
                w(f'* ... {len(joinp) - SAMPLE} more\n')
        else:
            w('Every site pin referenced by the Stage 2 '
              'tile_type_*.json exists in the site type export with the '
              'same direction.\n')

    os.makedirs(os.path.dirname(os.path.abspath(report)), exist_ok=True)
    with open(report, 'w') as f:
        f.write('\n'.join(out) + '\n')
    print(f'{args.arch}: {len(protos)} site types, report {report}',
          file=sys.stderr)


if __name__ == '__main__':
    main()