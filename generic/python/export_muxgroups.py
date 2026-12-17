#!/usr/bin/env python3
# Copyright 2020-2026 F4PGA Authors
# SPDX-License-Identifier: Apache-2.0
"""Export the mux groups of an architecture (muxgroups.py CLI).

Input is the PUBLISHED database's segbits files (build/db/<arch>/, or
--db-dir at a prjuray-db checkout): the SP-feature correlations of
mkdb.py, grouped per tile type -- no new fuzzer, no new TCL, no mkdb
change (spec 1.4).  Output (build/db/<arch>/sitetypes/, staged flat
by export_db.sh into the prjxray-db family-level layout):

* muxgroup_<TILETYPE>.json per tile type (the spec 1.5 schema; NOT
  named mask_*.db -- in this ecosystem the mask files mean tile
  bit-ownership, spec 1.2.2)
* .digests: per output file the digest of its input files, so an
  unchanged type is not rewritten (the export_connectivity convention)
* a consistency report (--report, default build/logs/muxgroups_<arch>.md):
  per-type group / input counts and the encoding summary, the
  wrapper-handling stats (parked PARK.* groups, '&' conditional
  features, ungrouped SP features), the exercised-vs-topology input
  gaps (pilot gate G3-5) and the mutual-exclusion violations of the
  design-corpus validation (gate G3-6 -- must be empty; the report
  shows the first SAMPLE, the FULL list goes to the
  `<report>.violations.txt` sidecar so the gate can explain every
  one).

Optional inputs, both degrading gracefully with a report note:

* --dies: the site-pip topology from build/meta/sitetypes/<die>.txt
  (the dump_sitetypes.tcl inventory -- mux inputs no design exercised
  included; without it topology_inputs equals exercised_inputs and
  single-input buckets stay ungrouped);
* --corpus <root>: the design corpus for the corpus validation and
  the encoding derivation (designs as produced by run_designs.py;
  needs exactly one --dies die for its site keys; without it every
  group's encoding stays "unknown" -- never assumed).

Options: --types <regex> filters the tile types; --no-cache rewrites
every file.
"""
import argparse
import hashlib
import json
import os
import re
import sys
import traceback

import export_connectivity as expconn
import muxgroups as mg

HERE = os.path.dirname(os.path.abspath(__file__))
URAY_DIR = os.path.dirname(os.path.dirname(HERE))
BUILD = os.environ.get('URAY_BUILD', os.path.join(URAY_DIR, 'build'))

SAMPLE = 12  # report examples per category

# The expected failure modes of the corpus path: a missing build tree /
# die registry / tiles TSV / design dumps, or malformed records in them.
# Anything else is a bug: it degrades too (the corpus is optional) but
# prints a traceback, so it never reads as "no designs".
_CORPUS_ERRORS = (OSError, ValueError, KeyError, IndexError, TypeError,
                  AttributeError)


def load_corpus(corpus_root, die):
    """([(design name, {tile: set(features)}, design path)], note) of
    the --corpus root for one die.  Degrades gracefully (note set):
    the design corpora need run_designs.py runs on a Vivado machine,
    the die registry / tiles TSV / feature dumps need the build tree
    -- without a corpus the encoding stays "unknown" and the report
    says so (pilot gate G3-6 is pilot day).  An UNEXPECTED error also
    degrades (the export must not die on the optional corpus) but its
    traceback goes to stderr and the note says so -- a registry or
    SiteKeys regression never masquerades as a missing corpus."""
    if not corpus_root:
        return [], None
    try:
        import designdata as DD
        import dies as dieslib
        import features as featlib
        d = dieslib.load().get(die)
        if d is None:
            return [], (f'corpus not validated: die {die!r} is not in '
                        'the die registry')
        sk = featlib.SiteKeys(d.tiles_tsv)
        dirs = [p for p in DD.design_dirs(corpus_root)
                if os.path.exists(os.path.join(p, 'design.features.gz'))]
        if not dirs:
            return [], (f'corpus not validated: no designs with feature '
                        f'dumps under {corpus_root}')
        designs = [(os.path.basename(p), DD.load_features(p, sk), p)
                   for p in dirs]
        return designs, None
    except _CORPUS_ERRORS as e:
        return [], f'corpus not validated: {type(e).__name__}: {e}'
    except Exception as e:
        traceback.print_exc()
        return [], (f'corpus not validated: {type(e).__name__}: {e} '
                    '(unexpected error -- traceback on stderr)')


def corpus_fingerprint(paths):
    """Digest of a corpus's (name, size, mtime_ns) listing: the cache
    input that changes when the corpus changes (the encoding derives
    from it; content digests of every design.features.gz would be
    the exact alternative, at hundreds of MB per run)."""
    h = hashlib.sha256()
    for p in sorted(paths):
        try:
            st = os.stat(os.path.join(p, 'design.features.gz'))
        except OSError:
            continue
        h.update(f'{os.path.basename(p)}:{st.st_size}:{st.st_mtime_ns}\n'
                 .encode())
    return h.hexdigest()


def encoding_summary(doc):
    """'one_hot x N, encoded x M, ...' of a document's groups."""
    counts = {}
    for g in doc['muxes'].values():
        counts[g['encoding']] = counts.get(g['encoding'], 0) + 1
    return ', '.join(f'{k} x {counts[k]}' for k in mg.ENCODINGS
                     if k in counts) or '-'


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--arch', required=True)
    ap.add_argument('--db-dir',
                    help='database directory with the segbits files '
                         '(default <build>/db/<arch>; may be a '
                         'prjuray-db checkout)')
    ap.add_argument('--out',
                    help='default <build>/db/<arch>/sitetypes')
    ap.add_argument('--dies',
                    help='comma separated dies (site-pip topology; '
                         'the corpus die)')
    ap.add_argument('--sitetypes-dir',
                    help='default <build>/meta/sitetypes')
    ap.add_argument('--corpus',
                    help='design root for the corpus validation and the '
                         'encoding derivation (needs one --dies)')
    ap.add_argument('--types', help='tile type regex to export')
    ap.add_argument('--report',
                    help='default <build>/logs/muxgroups_<arch>.md')
    ap.add_argument('--no-cache', action='store_true',
                    help='rewrite every output file')
    args = ap.parse_args()

    build = BUILD
    dbdir = args.db_dir or os.path.join(build, 'db', args.arch)
    outdir = args.out or os.path.join(build, 'db', args.arch,
                                      'sitetypes')
    stdir = args.sitetypes_dir or os.path.join(build, 'meta',
                                               'sitetypes')
    report = args.report or os.path.join(
        build, 'logs', f'muxgroups_{args.arch}.md')
    dies = [d for d in (args.dies or '').split(',') if d]
    type_re = re.compile(args.types) if args.types else None
    if not os.path.isdir(dbdir):
        sys.exit(f'no database {dbdir}')
    if args.corpus and len(dies) != 1:
        sys.exit('--corpus needs exactly one --dies die (the design '
                 'features need its site keys)')

    # Mux topology (optional): the site-pip inventory of the
    # sitetypes dumps -- every input of every mux BEL, exercised or
    # not (spec 1.4 item 2).
    topo_paths = [os.path.join(stdir, d + '.txt') for d in dies]
    topo_paths = [p for p in topo_paths if os.path.exists(p)]
    topology = mg.topology_from_sitetypes(topo_paths) if topo_paths \
        else None

    types = [t for t in mg.tile_types(dbdir)
             if not type_re or type_re.match(t)]
    docs, stats = {}, {}
    for tt in types:
        doc, st = mg.group_type(tt, mg.load_type(dbdir, tt), topology)
        docs[tt], stats[tt] = doc, st

    # Corpus validation (optional): mutual exclusion over the design
    # corpus + the per-group encoding derivation (G3-6, Q2).  Runs
    # before the writes so the derived encoding lands in the files.
    designs, corpus_note = load_corpus(args.corpus,
                                       dies[0] if dies else None)
    violations = []
    corpus_fp = None
    if designs:
        violations, _ = mg.validate(
            docs, [(n, f) for (n, f, _p) in designs])
        corpus_fp = corpus_fingerprint([p for (_n, _f, p) in designs])

    os.makedirs(outdir, exist_ok=True)
    digests = expconn.load_digests(outdir)
    base_inputs = {os.path.basename(p): expconn.file_digest(p)
                   for p in topo_paths}
    if corpus_fp:
        base_inputs['corpus'] = corpus_fp
    nwritten = 0
    for tt in types:
        name = f'muxgroup_{tt}.json'
        inputs = dict(base_inputs)
        inputs.update({os.path.basename(p): expconn.file_digest(p)
                       for p in mg.segbits_files(dbdir, tt)})
        path = os.path.join(outdir, name)
        if expconn.write_out(path, docs[tt], digests, name,
                             expconn.digest_of(docs[tt]), inputs,
                             args.no_cache):
            nwritten += 1
    with open(os.path.join(outdir, '.digests'), 'w') as f:
        json.dump(digests, f, indent=1, sort_keys=True)

    # Consistency report.
    out = []
    w = out.append
    w(f'# Mux-group export {args.arch}\n')
    w(f'* database: `{dbdir}`')
    w(f'* output: `{outdir}` (`muxgroup_<tiletype>.json`, staged flat '
      'by export_db.sh; never `mask_*.db` -- that name means tile '
      'bit-ownership in this ecosystem, spec 1.2.2)')
    w(f'* tile types: {len(types)}'
      + (f' (--types {args.types})' if type_re else '')
      + f'; files written: {nwritten} of {len(types)} (cached: '
      f'{len(types) - nwritten})')
    if topology is not None:
        w('* mux topology: the site-pip inventory of '
          + ', '.join(os.path.basename(p) for p in topo_paths))
    else:
        w('* mux topology: **unavailable** (no build/meta/sitetypes '
          'dump for the --dies) -- topology_inputs equals '
          'exercised_inputs and single-input buckets stay ungrouped')
    if designs:
        w(f'* corpus validation: {len(designs)} design(s) under '
          f'`{args.corpus}`')
    else:
        w(f'* corpus validation: **not run** -- '
          f'{corpus_note or "no --corpus given"} (design corpora need '
          'run_designs.py runs; the encoding stays unknown, pilot '
          'gate G3-6 is pilot day)')
    w('')

    # Per-type table: group / input counts, wrapper stats, encodings.
    # The G3-5 accounting identity is checkable by eye per row: the
    # "SP features" column EXCLUDES the '&' conditionals (their own
    # column), so SP features == inputs + ungrouped + folded.
    w('## Per tile type\n')
    w('| tile type | SP features | mux groups | inputs | folded '
      '| parked | conditional | ungrouped | encodings |')
    w('| --- | --- | --- | --- | --- | --- | --- | --- | --- |')
    for tt in types:
        st = stats[tt]
        ninputs = sum(g['exercised_inputs']
                      for g in docs[tt]['muxes'].values())
        w(f'| {tt} | {st["sp"]} | {st["muxes"]} | {ninputs} | '
          f'{st["folded"]} | '
          f'{st["parked"]} | {st["conditional"]} | {st["ungrouped"]} '
          f'| {encoding_summary(docs[tt])} |')
    w('')

    # G3-5 accounting: every SP-shaped record is an input of a mux
    # group, a conditional feature or ungrouped -- the table columns
    # make the identity checkable by eye; the unit test asserts it.
    w('## Wrapper handling\n')
    npark = sum(stats[tt]['parked'] for tt in types)
    w(f'Parked INT muxes (`PARK.*` features, the undriven-state muxes '
      f'of features.py): {npark} group(s), each `parked: true` -- "no '
      'input selected" is their legal default state.\n')

    def examples(key, title):
        """Up to SAMPLE "tile: entry" example lines of a per-type
        list (the report example cap of export_sitetypes)."""
        w(f'{title}:')
        shown = 0
        total = sum(len(d[key]) for d in docs.values())
        for tt in types:
            for e in docs[tt][key]:
                if shown >= SAMPLE:
                    w(f'* ... {total - shown} more')
                    return
                w(f'* {tt}: {e}')
                shown += 1
        w('')

    ncond = sum(stats[tt]['conditional'] for tt in types)
    if ncond:
        examples('conditional_features',
                 f'Conditional (`&`) features: {ncond} -- '
                 'context-conditioned (BEL config x SP selection, '
                 'spec Q2), reported, never grouped as plain inputs')
    else:
        w('No conditional (`&`) features.\n')
    nung = sum(stats[tt]['ungrouped'] for tt in types)
    if nung:
        examples('ungrouped',
                 f'Ungrouped SP features: {nung} (SP of non-mux BELs '
                 'and single-input buckets without topology evidence)')
    else:
        w('No ungrouped SP features.\n')

    # Topology gaps (G3-5): mux inputs no design exercised.
    w('## Topology gaps (G3-5)\n')
    if topology is None:
        w('Skipped: no site-pip inventory (the exercised-vs-topology '
          'comparison needs the build/meta/sitetypes dumps).\n')
    else:
        ngaps = sum(len(stats[tt]['topology_gaps']) for tt in types)
        if ngaps:
            w(f'**{ngaps} mux group(s) have inputs the corpus never '
              'exercised** (the site-pip inventory is the complete '
              'topology; the gaps are listed, not errors -- expected '
              'for rare inputs):\n')
            for tt in types:
                for (key, ex, tp, missing) in \
                        stats[tt]['topology_gaps'][:SAMPLE // 2]:
                    w(f'* {tt} {key}: exercised {ex} of {tp}; missing '
                      f'{", ".join(missing)}')
                if len(stats[tt]['topology_gaps']) > SAMPLE // 2:
                    w(f'* {tt}: ... '
                      f'{len(stats[tt]["topology_gaps"]) - SAMPLE // 2}'
                      ' more')
        else:
            w('No gaps: every inventory input of every mux group has '
              'a correlated feature.\n')

    # Corpus validation (G3-6).  The gate needs EVERY violation
    # explained, so the full list goes to a sidecar next to the report
    # (the report shows the first SAMPLE and says where the rest are);
    # a stale sidecar from an earlier run is removed when clean.
    os.makedirs(os.path.dirname(os.path.abspath(report)), exist_ok=True)
    w('## Corpus validation (G3-6)\n')
    vpath = os.path.splitext(os.path.abspath(report))[0] \
        + '.violations.txt'
    if violations:
        with open(vpath, 'w') as f:
            for v in violations:
                f.write(f'{v["design"]} {v["tile"]} {v["site"]} '
                        f'{v["group"]}: inputs {", ".join(v["inputs"])} '
                        f'(bits {", ".join(v["bits"])}; features '
                        f'{", ".join(v["features"])})\n')
        w(f'**{len(violations)} mutual-exclusion violation(s)** -- a '
          'design selects two or more inputs of one mux group in one '
          'site instance of one tile; every violation needs an '
          'explanation (e.g. a parked-mux default state) before '
          'publishing.  Showing '
          f'{min(len(violations), SAMPLE)} of {len(violations)}; the '
          f'full list is in `{vpath}`:\n')
        for v in violations[:SAMPLE]:
            w(f'* {v["design"]} {v["tile"]} {v["site"]} {v["group"]}: '
              f'inputs {", ".join(v["inputs"])} (bits '
              f'{", ".join(v["bits"])}; features '
              f'{", ".join(v["features"])})')
        w('')
    elif designs:
        if os.path.exists(vpath):
            os.remove(vpath)
        ngroups = sum(len(doc['muxes']) for doc in docs.values())
        w(f'{len(designs)} design(s) over {ngroups} mux group(s): 0 '
          'violations.\n')
    else:
        if os.path.exists(vpath):
            os.remove(vpath)
        w('Not run (see the header note): the gate needs a design '
          'corpus -- run_designs.py designs of the test die, then '
          '`--corpus <root> --dies <die>`.\n')

    with open(report, 'w') as f:
        f.write('\n'.join(out) + '\n')
    print(f'{args.arch}: {len(types)} tile types, '
          f'{sum(stats[tt]["muxes"] for tt in types)} mux groups, '
          f'{len(violations)} mux violations, report {report}',
          file=sys.stderr)


if __name__ == '__main__':
    main()