#!/usr/bin/env python3
# Copyright 2020-2026 F4PGA Authors
# SPDX-License-Identifier: Apache-2.0
"""Export the package pins of an architecture (packagepins.py CLI).

Inputs are the raw dumps of generic/tcl/dump_packagepins.tcl
(build/meta/packagepins/<part>.txt, run on a Vivado machine by
generic/dump_packagepins.sh -- one run per (device, package): the
speed / temperature grade does not change the file).  Output
(build/db/<arch>/packagepins/, re-nested by export_db.sh into the
published <die>/<part>/package_pins.csv layout):

* <part>.csv per part of every dumped (device, package) group -- all
  speed / temperature variants of a package get the same CSV (the
  prjxray-db invariance; openXC7's package scanner dedups by package
  name, so the duplicates are expected)
* .digests: per output file the digest of its content and inputs, so
  an unchanged CSV is not rewritten (the export_connectivity
  convention)
* a consistency report (--report, default build/logs/packagepins_<arch>.md):
  per-group census (total / mapped / unmapped, the pkgcensus record),
  the unmapped-pin table (the G4-1 GT-pin probe evidence -- the pins
  fuzzers/005-pins silently drops), the bank and site-prefix
  histograms (the G4-3 datasheet cross-check), the (site, tile) join
  against the flow's own tiles TSV / Stage 2 site records (G4-2), the
  Stage 2 pkgpin-hook containment check, the multi-part group
  agreement and the consumer-contract validation.

Selection: --dies expands every die to the canonical part of each of
its (device, package) groups (dies.DieInfo.parts over parts.txt -- the
package list is never hardcoded); --parts lists parts explicitly (what
dump_packagepins.sh passes after its own expansion).
"""
import argparse
import collections
import hashlib
import json
import os
import sys

import connectivity as conn
import dies as dieslib
import export_connectivity as expconn
import packagepins as pkg

HERE = os.path.dirname(os.path.abspath(__file__))
URAY_DIR = os.path.dirname(os.path.dirname(HERE))
BUILD = os.environ.get('URAY_BUILD', os.path.join(URAY_DIR, 'build'))

SAMPLE = 12  # report examples per category
PP_FIELDS = ('bank', 'site', 'tile', 'pin_function')


def write_csv_out(path, text, digests, key, inputs, no_cache):
    """Write a CSV output file unless its contents are unchanged: the
    .digests sidecar records, per file, the digest of the CSV text and
    of its input dumps (the export_connectivity.write_out convention --
    adapted to a text output; write_out itself is JSON-only).
    Returns True when written."""
    entry = {'content': hashlib.sha256(text.encode()).hexdigest(),
             'inputs': inputs}
    old = digests['files'].get(key)
    if (not no_cache and isinstance(old, dict)
            and old.get('content') == entry['content']
            and os.path.exists(path)):
        digests['files'][key] = entry
        return False
    with open(path + '.tmp', 'w') as f:
        f.write(text)
    os.replace(path + '.tmp', path)
    digests['files'][key] = entry
    return True


def read_conn_records(path):
    """(site records [(tile, site, type)], pkgpin hook records
    [(site, pin)]) of a build/meta/connectivity/<die>.txt dump -- a
    local reader: the full connectivity.parse() would load the whole
    wire / pip inventory for these two record kinds."""
    sites = []
    hooks = []
    with open(path) as f:
        for line in f:
            p = line.split()
            if not p:
                continue
            if p[0] == 'site' and len(p) >= 4:
                sites.append((p[1], p[2], p[3]))
            elif p[0] == 'pkgpin' and len(p) >= 3:
                hooks.append((p[1], p[2]))
    return sites, hooks


def tiles_sites_for(die, tiles_dir, conn_dir):
    """{site: (tile, type)} for the (site, tile) join (G4-2): the
    die's tiles TSV (connectivity.parse_tiles_tsv -- every tile's site
    list), filled by the Stage 2 connectivity dump's site records
    (sampled tiles only).  None when neither exists (the join is
    skipped and the report says so)."""
    sites = {}
    tsv = os.path.join(tiles_dir, die + '.tsv')
    if os.path.exists(tsv):
        _part, tiles = conn.parse_tiles_tsv(tsv)
        for tile, t in tiles.items():
            for s, st in t['sites'].items():
                sites[s] = (tile, st)
    conn_txt = os.path.join(conn_dir, die + '.txt')
    if os.path.exists(conn_txt):
        csites, _hooks = read_conn_records(conn_txt)
        for tile, site, st in csites:
            sites.setdefault(site, (tile, st))
    return sites or None


def compare_group_records(base, other):
    """Field-level agreement of two dumps of one (device, package)
    group -- the speed-grade invariance (spec 1.3): pin-set and
    per-pin field diffs as strings (the first dump is kept; the
    sitetypes merge_records disagreement pattern).  The caller only
    invokes this when both dumps carry the part identity record (the
    exporter degrades to a reported note otherwise -- a dump without
    one cannot be attributed to the group)."""
    dis = []
    tb = (base['part'] or {}).get('part', '?')
    to = (other['part'] or {}).get('part', '?')
    if base['census'] != other['census']:
        dis.append(f'census {base["census"]} != {other["census"]}')
    bp, op = base['pins'], other['pins']
    only_b = sorted(set(bp) - set(op))
    only_o = sorted(set(op) - set(bp))
    if only_b:
        dis.append(f'{len(only_b)} pins missing in {to} '
                   f'({", ".join(only_b[:SAMPLE])}'
                   f'{" ..." if len(only_b) > SAMPLE else ""})')
    if only_o:
        dis.append(f'{len(only_o)} pins only in {to} '
                   f'({", ".join(only_o[:SAMPLE])}'
                   f'{" ..." if len(only_o) > SAMPLE else ""})')
    for pin in sorted(set(bp) & set(op)):
        if bp[pin] != op[pin]:
            diffs = [f'{k} {bp[pin][k]!r} != {op[pin][k]!r}'
                     for k in PP_FIELDS
                     if bp[pin][k] != op[pin][k]]
            dis.append(f'{pin}: ' + ', '.join(diffs))
    return [f'{tb} vs {to}: {d}' for d in dis]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--arch', required=True)
    ap.add_argument('--dies',
                    help='comma separated dies, expanded to the '
                         'canonical part of every (device, package) '
                         'group of the die')
    ap.add_argument('--parts',
                    help='comma separated parts (the explicit '
                         'escape hatch; groups expand to every '
                         'parts.txt member of the (device, package))')
    ap.add_argument('--raw-dir',
                    help='default <build>/meta/packagepins')
    ap.add_argument('--out',
                    help='default <build>/db/<arch>/packagepins')
    ap.add_argument('--tiles-tsv-dir',
                    help='default <build>/meta/tiles (the (site, tile) '
                         'join, G4-2)')
    ap.add_argument('--report',
                    help='default <build>/logs/packagepins_<arch>.md')
    ap.add_argument('--no-cache', action='store_true',
                    help='rewrite every output file')
    args = ap.parse_args()

    build = BUILD
    meta = os.path.join(build, 'meta')
    parts_txt = os.path.join(meta, 'parts.txt')
    if not os.path.exists(parts_txt):
        sys.exit(f'{args.arch}: no parts list {parts_txt} (the '
                 '(device, package) grouping needs it)')
    raw_dir = args.raw_dir or os.path.join(build, 'meta', 'packagepins')
    outdir = args.out or os.path.join(build, 'db', args.arch,
                                      'packagepins')
    report = args.report or os.path.join(
        build, 'logs', f'packagepins_{args.arch}.md')
    tiles_dir = args.tiles_tsv_dir or os.path.join(meta, 'tiles')
    conn_dir = os.path.join(build, 'meta', 'connectivity')

    sel = [d for d in (args.dies or '').split(',') if d]
    plist = [p for p in (args.parts or '').split(',') if p]
    if not sel and not plist:
        sys.exit('need --dies and/or --parts')
    items = []
    if sel:
        try:
            registry = dieslib.load()
        except Exception:  # the registry is optional for --parts alone
            registry = {}
        for die in sel:
            if die not in registry:
                sys.exit(f'{args.arch}: no die {die}')
            items += pkg.part_devices(registry[die].parts, meta)
    items += pkg.part_devices(plist, meta)
    # Deterministic group order: parts.txt order regardless of the
    # argument order -- the canonical part of a group is its first
    # part in parts.txt order (spec 3.3).  Parts missing from
    # parts.txt sort last.
    all_parts = [line.split()[0] for line in open(parts_txt)
                 if line.split()]
    order = {p: i for i, p in enumerate(all_parts)}
    seen = set()
    uniq = []
    for it in items:
        if it[0] not in seen:
            seen.add(it[0])
            uniq.append(it)
    uniq.sort(key=lambda it: order.get(it[0], len(order)))
    groups = pkg.group_by_device_package(uniq)

    # Every part of a group gets the same CSV (the speed-grade
    # invariance): the group expands to its full parts.txt membership.
    full_groups = {(d, p): members for d, p, members
                   in pkg.group_by_device_package(
                       pkg.part_devices(all_parts, meta))}

    # Which die owns a part (the tiles-TSV join and the Stage 2 hook
    # cross-check): a missing / broken registry degrades to "no join,
    # no hook check" instead of failing the export.
    try:
        registry = dieslib.load()
    except Exception:
        registry = {}
    die_of = {}
    for d in registry.values():
        for p in d.parts:
            die_of[p] = d.name

    os.makedirs(outdir, exist_ok=True)
    digests = expconn.load_digests(outdir)

    out = []
    w = out.append
    w(f'# Package-pin export {args.arch}\n')
    w(f'* raw dumps: `{raw_dir}/<part>.txt` (one per (device, package) '
      f'group)')
    w(f'* output: `{outdir}`')
    w(f'* groups: {len(groups)}')
    w('')
    w('One run per (device, package): the speed / temperature grade '
      'does not change the file (prjxray-db publishes byte-identical '
      'package_pins.csv across the grades of a package), so every '
      'part of a group gets the same CSV -- openXC7\'s package '
      'scanner dedups by package name, so the per-grade duplicates '
      'are expected.\n')

    summary = []
    nwritten = 0
    nfiles = 0
    totals = collections.Counter()
    for device, package, members in groups:
        canonical = members[0]
        raw = os.path.join(raw_dir, canonical + '.txt')
        if not os.path.exists(raw):
            sys.exit(f'{args.arch}: no package-pin dump {raw}')
        rec = pkg.parse(raw, expect_part=canonical)
        inputs = {canonical: expconn.file_digest(raw)}
        # Group agreement: every other dumped member is compared
        # against the canonical (first kept).  A member dump without
        # the part identity record cannot be attributed to the group:
        # the comparison degrades to a reported note -- parse
        # tolerates the state by design, and the member's parse
        # problems are surfaced with the group's.
        disagreements = []
        other_problems = []
        for other in members[1:]:
            raw2 = os.path.join(raw_dir, other + '.txt')
            if os.path.exists(raw2):
                rec2 = pkg.parse(raw2, expect_part=other)
                other_problems += [f'{other}: {pb}'
                                   for pb in rec2['parse_problems']]
                if rec['part'] is None or rec2['part'] is None:
                    disagreements.append(
                        f'{other}: no part identity record -- group '
                        f'agreement comparison skipped')
                else:
                    disagreements += compare_group_records(rec, rec2)
                inputs[other] = expconn.file_digest(raw2)
        # The die-owned joins: (site, tile) against the flow's own
        # dumps, and the Stage 2 pkgpin-hook containment.
        die = die_of.get(canonical)
        tiles_sites = None
        hooks = None
        if die:
            tiles_sites = tiles_sites_for(die, tiles_dir, conn_dir)
            conn_txt = os.path.join(conn_dir, die + '.txt')
            if os.path.exists(conn_txt):
                _csites, hooks = read_conn_records(conn_txt)
        problems, stats = pkg.validate(rec, tiles_sites=tiles_sites)
        hook_missing = []
        if hooks is not None:
            for hsite, hpin in hooks:
                info = rec['pins'].get(hpin)
                if info is None or info['site'] != hsite:
                    hook_missing.append((hpin, hsite, info))
        problems += [
            f'{canonical}: Stage 2 pkgpin hook ({hpin} -> {hsite}) is '
            + ('missing from the export' if info is None else
               f'mapped to {info["site"]}, not {hsite}')
            for hpin, hsite, info in hook_missing]

        csv_text = pkg.build_csv(rec)
        rows = pkg.consumer_rows(rec)
        # Every part of the group gets the same CSV (the speed-grade
        # invariance): the full parts.txt membership of the group.
        export_members = full_groups.get((device, package), members)
        for part in export_members:
            nfiles += 1
            if write_csv_out(os.path.join(outdir, part + '.csv'),
                             csv_text, digests, part + '.csv', inputs,
                             args.no_cache):
                nwritten += 1

        census = rec['census'] or {}
        summary.append((device, package, canonical, members,
                        export_members, census, len(rows)))
        totals['unmapped'] += census.get('unmapped', 0)
        totals['rows'] += len(rows)
        totals['empty_bank'] += stats['empty_bank']
        totals['problems'] += len(problems)
        totals['tiles_checked'] += stats['tiles_checked']
        totals['tiles_unmatched'] += stats['tiles_unmatched']
        totals['hooks'] += len(hooks) if hooks is not None else 0
        totals['hook_missing'] += len(hook_missing)

        # Per-group report section.
        w(f'## Group {device} / {package} (canonical {canonical})\n')
        w(f'Parts in group: {len(export_members)} '
          f'({", ".join(export_members)}); dumped: {len(inputs)} of '
          f'{len(members)}.\n')
        w(f'Census: total {census.get("total", "-")}, mapped '
          f'{census.get("mapped", "-")}, unmapped '
          f'{census.get("unmapped", "-")} (the pkgcensus record); CSV '
          f'rows: {len(rows)}.\n')
        pre = stats['prefixes']
        if pre:
            w('Site prefixes: '
              + ', '.join(f'{k} {v}' for k, v in pre.most_common())
              + '.\n')
        banks = collections.Counter(
            i['bank'] for i in rec['pins'].values()
            if i['site'] != '-')
        if banks:
            items_b = ', '.join(f'{k} (x{v})'
                                for k, v in banks.most_common(SAMPLE))
            w('Banks: ' + items_b
              + (f' ... (+{len(banks) - SAMPLE} more)'
                 if len(banks) > SAMPLE else '') + '\n')
        ug = pkg.unmapped_groups(rec)
        if ug:
            w('Unmapped pins (excluded from the CSV -- the 005-pins '
              'skip case, made visible; the G4-1 probe evidence):\n')
            for g, cls, pins in ug[:SAMPLE]:
                w(f'* {cls} {g}: {len(pins)} pin(s) '
                  f'({", ".join(pins[:8])}'
                  f'{" ..." if len(pins) > 8 else ""})')
            if len(ug) > SAMPLE:
                w(f'* ... {len(ug) - SAMPLE} more groups\n')
            w('')
        else:
            w('No unmapped pins (every package pin resolved to a '
              'site).\n')
        if die:
            if stats['tiles_checked']:
                w(f'(site, tile) join: {stats["tiles_checked"]} of '
                  f'{stats["mapped"]} mapped rows checked against '
                  f'build/meta/tiles/{die}.tsv / the Stage 2 site '
                  f'records'
                  + (f', **{stats["tiles_unmatched"]} unmatched**'
                     if stats['tiles_unmatched'] else '')
                  + ' (G4-2).\n')
            else:
                w(f'**No tiles TSV / Stage 2 site records for die '
                  f'{die}: the (site, tile) join (G4-2) was skipped.**\n')
            if hooks is not None:
                if hook_missing:
                    w(f'**Stage 2 pkgpin-hook containment: '
                      f'{len(hook_missing)} of {len(hooks)} hook '
                      f'record(s) missing from / disagreeing with the '
                      f'export** (an extraction bug):\n')
                    for hpin, hsite, info in hook_missing[:SAMPLE]:
                        w(f'* {hpin}: hook site {hsite}, export '
                          + ('has no pin record' if info is None else
                             f'site {info["site"]}'))
                    if len(hook_missing) > SAMPLE:
                        w(f'* ... {len(hook_missing) - SAMPLE} more\n')
                    w('')
                elif hooks:
                    w(f'Stage 2 pkgpin-hook containment: all '
                      f'{len(hooks)} hook record(s) appear in the '
                      f'export with the same site.\n')
                else:
                    # The dump itself does not record whether
                    # dump_connectivity.sh ran with --package-pins,
                    # so the wording covers both true cases.
                    w(f'Stage 2 pkgpin-hook containment: the '
                      f'connectivity dump for die {die} carries no '
                      f'pkgpin hook records (dump_connectivity.sh ran '
                      f'without --package-pins, or its sampled tiles '
                      f'carry none) -- nothing to cross-check.\n')
        else:
            w('No die registry entry for the part: the (site, tile) '
              'join and the hook cross-check were skipped.\n')
        if disagreements:
            w(f'Group agreement: **{len(disagreements)} '
              f'disagreement(s)** between the dumped members of the '
              f'group (the speed-grade invariance expects none; the '
              f'canonical dump was kept):\n')
            for d in disagreements[:SAMPLE]:
                w(f'* {d}')
            if len(disagreements) > SAMPLE:
                w(f'* ... {len(disagreements) - SAMPLE} more\n')
            w('')
        elif len(inputs) > 1:
            w(f'Group agreement: the {len(inputs)} dumped members of '
              f'the group agree pin-for-pin.\n')
        pbs = list(rec['parse_problems']) + other_problems
        if pbs:
            w(f'**{len(pbs)} malformed dump '
              f'line(s)** (skipped, the records around them still '
              f'exported; a truncated dump keeps its evidence in the '
              f'log):\n')
            for pb in pbs[:SAMPLE]:
                w(f'* {pb}')
            if len(pbs) > SAMPLE:
                w(f'* ... {len(pbs) - SAMPLE} more\n')
            w('')
        if problems:
            w(f'**{len(problems)} validation problem(s)**:\n')
            for p in problems[:SAMPLE]:
                w(f'* {p}')
            if len(problems) > SAMPLE:
                w(f'* ... {len(problems) - SAMPLE} more\n')
            w('')

    # Summary table + the consumer-contract totals.
    w('## Summary\n')
    w('| device / package | canonical part | parts | total | '
      'mapped | unmapped | CSV rows |')
    w('| --- | --- | --- | --- | --- | --- | --- |')
    for device, package, canonical, members, export_members, census, \
            nrows in summary:
        w(f'| {device} / {package} | {canonical} | '
          f'{len(export_members)} | '
          f'{census.get("total", "-")} | {census.get("mapped", "-")} | '
          f'{census.get("unmapped", "-")} | {nrows} |')
    w('')
    w(f'CSV rows: {totals["rows"]} (unmapped pins excluded: '
      f'{totals["unmapped"]}; empty-bank rows kept with "-": '
      f'{totals["empty_bank"]}).  Validation problems: '
      f'{totals["problems"]}.  (site, tile) join: '
      f'{totals["tiles_checked"]} checked, '
      f'{totals["tiles_unmatched"]} unmatched.  Stage 2 hook: '
      f'{totals["hooks"]} record(s), '
      f'{totals["hook_missing"]} missing.  Files written: {nwritten} '
      f'of {nfiles} (cached: {nfiles - nwritten}).\n')

    with open(os.path.join(outdir, '.digests'), 'w') as f:
        json.dump(digests, f, indent=1, sort_keys=True)
    os.makedirs(os.path.dirname(os.path.abspath(report)),
                exist_ok=True)
    with open(report, 'w') as f:
        f.write('\n'.join(out) + '\n')
    print(f'{args.arch}: {len(groups)} groups, {nfiles} CSVs '
          f'({nwritten} written), report {report}', file=sys.stderr)


if __name__ == '__main__':
    main()