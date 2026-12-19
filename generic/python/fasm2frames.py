#!/usr/bin/env python3
# Copyright 2020-2026 F4PGA Authors
# SPDX-License-Identifier: Apache-2.0
"""FASM assembly: .fasm text -> frames (the inverse of bit2fasm).

Usage:
  fasm2frames.py (--die <die> | --db <root> --die <die> [--arch <arch>])
      FILE.fasm [FILE.fasm ...] [options]

The library is fasmasm.py (FrameMap / Assembler); this is the CLI.
Several FASM files are concatenated (concatenation preserving
validity is a FASM format property).  Input modes mirror bit2fasm:
build-tree (--die of the die registry; the die baseline's frame list
indexes the frames) and published-DB (an explicit --db at a database
checkout; the frame order is synthesized from the tilegrid's region
bases).

Options:

  --frm FILE       .frm-style text output (prjxray's convention:
                   '0x<addr> <w0>,<w1>,...' at the architecture's word
                   count); without --frm/--npz the text goes to stdout
  --npz FILE       bits.npz-compatible output: far/word/bit arrays of
                   the set bits (design-directory shape, readable by
                   check.py --designs / bit2fasm --designs)
  --sparse         only frames with at least one set bit (the default
                   zero-fills every frame of the frame order)
  --required FILE  required_features.fasm to inject (default: the
                   per-die export's <dbdir>/<die>/required_features.fasm
                   when it exists; --no-required disables)
  --no-required    do not auto-inject the per-die required features
  --raw-bits FILE  raw-bits sidecar to apply (default: the per-die
                   <dbdir>/<die>/required_bits_<die>.txt when it
                   exists)
  --standard       the input is the escaped (--standard) view: every
                   line is unescaped (fasmnames.unescape_name) before
                   parsing
  --muxgroups DIR  run muxgroups.check_fasm over the resolved lines
                   BEFORE writing: violations are a hard error (the
                   Stage 3B semantic validator gate; count and first
                   violations on stdout, exit 1, no frames written)
  --tile-type RE   drop the lines of tile types not matching RE
  --roi-x1 --roi-x2 --roi-y1 --roi-y2
                   drop the lines of tiles whose NAME coordinates lie
                   outside the box (line filters like bit2fasm's
                   reading filters -- the dropped lines are counted in
                   the report, defaults still materialize die-wide;
                   full ROI frame-set assembly is 5C)
  --sitetypes P    a dump_sitetypes.tcl dump extending the site-key
                   inventory (spec 7-Q5: a site key the inventory does
                   not know is a WARNING, never a failure)
  --report FILE    assembly report: frames touched, defaults bits
                   set, feature count, per-tile-type rows, warnings,
                   violations, and the gate sections below
  --baseline FILE  G5-3 support: account the assembled frames against
                   a baseline .bit (ECC-masked): every baseline bit
                   must be covered by required features ∪ defaults ∪
                   the raw-bits sidecar; the residual is reported
  --census         G5-4 support: the defaults materialization census
                   (exact per-region set equality; the report carries
                   the missing/extra totals, the gate's pass criterion
                   is 0/0)

Exit status: 0 on success, 1 on mux-group violations (check.py's
exit-1 semantics), non-zero SystemExit for unknown features/tiles,
feature conflicts, and input/database errors.
"""
import argparse
import collections
import functools
import json
import os
import sys

import numpy as np

import bit2fasm
import check
import designdata as DD
import fasmasm
import fasmnames
import muxgroups


def auto_path(dbdir, die_name, name):
    """The per-die published-file location of an export artifact."""
    for d in (os.path.join(dbdir, die_name), dbdir):
        p = os.path.join(d, name)
        if os.path.exists(p):
            return p
    return None


def frm_text(frames):
    """prjxray's .frm convention: '0x%08X ' + comma-separated
    '0x%08X' words, frames in address order."""
    out = []
    for addr in sorted(frames):
        words = frames[addr]
        out.append('0x%08X ' % addr + ','.join('0x%08X' % int(w)
                                               for w in words))
    return '\n'.join(out)


def npz_bits(frames):
    """(far, word, bit) arrays of the set bits, sorted -- the
    bits.npz design-directory shape."""
    far, word, bit = [], [], []
    for addr in sorted(frames):
        words = frames[addr]
        for w in np.flatnonzero(words).tolist():
            v = int(words[w])
            for b in range(32):
                if (v >> b) & 1:
                    far.append(addr)
                    word.append(w)
                    bit.append(b)
    dt = np.uint32
    return (np.array(far, dtype=dt), np.array(word, dtype=dt),
            np.array(bit, dtype=dt))


def main():
    ap = argparse.ArgumentParser(
        description='FASM assembly to frames (docs/format/fasm.rst).')
    ap.add_argument('--die', default=None,
                    help='die of the die registry (build-tree mode) or '
                         'a die directory of --db (published-DB mode)')
    ap.add_argument('--db', default=None, metavar='DIR',
                    help='database root -- an explicit --db means '
                         'published-DB mode (a database checkout, e.g. '
                         'database/prjuray-db-ultrascaleplus)')
    ap.add_argument('--arch', default=None,
                    help='override the architecture (Series7 / '
                         'UltraScale / UltraScalePlus)')
    ap.add_argument('--frm', default=None, metavar='FILE')
    ap.add_argument('--npz', default=None, metavar='FILE')
    ap.add_argument('--sparse', action='store_true',
                    help='only frames with at least one set bit')
    ap.add_argument('--required', default=None, metavar='FILE')
    ap.add_argument('--no-required', action='store_true')
    ap.add_argument('--raw-bits', default=None, metavar='FILE')
    ap.add_argument('--standard', action='store_true',
                    help='the input is the escaped (--standard) view')
    ap.add_argument('--muxgroups', default=None, metavar='DIR')
    ap.add_argument('--tile-type', default=None, metavar='REGEX')
    ap.add_argument('--roi-x1', type=int, default=None)
    ap.add_argument('--roi-x2', type=int, default=None)
    ap.add_argument('--roi-y1', type=int, default=None)
    ap.add_argument('--roi-y2', type=int, default=None)
    ap.add_argument('--sitetypes', default=None, metavar='PATH')
    ap.add_argument('--report', default=None, metavar='FILE')
    ap.add_argument('--baseline', default=None, metavar='FILE',
                    help='account the frames against a baseline .bit '
                         '(G5-3)')
    ap.add_argument('--census', action='store_true',
                    help='defaults materialization census (G5-4)')
    ap.add_argument('fasm', nargs='+', metavar='FILE.fasm')
    args = ap.parse_args()
    roi = [args.roi_x1, args.roi_x2, args.roi_y1, args.roi_y2]
    if any(v is not None for v in roi) and any(v is None for v in roi):
        ap.error('--roi-x1/--roi-x2/--roi-y1/--roi-y2 must be given '
                 'together')

    mode, die, arch, dbdir, die_name = bit2fasm.resolve(args, None)
    if args.sitetypes and not os.path.exists(args.sitetypes):
        raise SystemExit(f'error: no sitetype dump at {args.sitetypes}')
    if args.baseline and not os.path.exists(args.baseline):
        raise SystemExit(f'error: baseline not found: {args.baseline}')
    tg_path = os.path.join(dbdir, die_name, 'tilegrid.json')
    if not os.path.exists(tg_path):
        raise SystemExit(f'error: no tilegrid at {tg_path}')
    tiles = json.load(open(tg_path))
    grid = fasmnames.TileGrid(tiles)
    db = check.Database(dbdir)
    order = DD.DieFrames(die).frames if mode == 'tree' else None
    fmap = fasmasm.FrameMap(tiles, arch, order)

    # inputs (concatenated) + the required_features injection
    lines = []
    for path in args.fasm:
        if not os.path.exists(path):
            raise SystemExit(f'error: input FASM not found: {path}')
        lines += fasmasm.read_fasm_file(path, standard=args.standard)
    req_path = args.required
    if req_path is None and not args.no_required:
        req_path = auto_path(dbdir, die_name, 'required_features.fasm')
    if req_path:
        if not os.path.exists(req_path):
            raise SystemExit('error: required features not found: '
                             f'{req_path}')
        lines = fasmasm.read_fasm_file(req_path) + lines
    raw_path = args.raw_bits
    if raw_path is None:
        raw_path = auto_path(dbdir, die_name,
                             f'required_bits_{die_name}.txt')
    if raw_path and not os.path.exists(raw_path):
        raise SystemExit(f'error: raw-bits sidecar not found: {raw_path}')

    # line filters (bit2fasm's reading-filter semantics: dropped lines
    # are counted, defaults still materialize die-wide)
    keep = bit2fasm.make_filter(args, grid)
    kept, dropped = [], 0
    for line in lines:
        if line.feature is None:
            kept.append(line)
            continue
        inst = line.feature.partition('.')[0]
        if keep(inst, grid.type_of(inst)):
            kept.append(line)
        else:
            dropped += 1

    asm = fasmasm.Assembler(fmap, db, grid)
    inventory = (lambda tt: fasmnames.site_key_inventory(
        dbdir, tt, sitetypes=args.sitetypes))
    asm.run(kept, site_inventory=inventory)
    if raw_path:
        for far, w, b in fasmasm.load_required_bits(raw_path):
            asm.add_raw(far, w, b)

    # Without --frm/--npz the frames go to stdout: keep it to the frames
    # alone, so that a redirect yields a readable .frm file.
    info = functools.partial(
        print, file=sys.stderr if not (args.frm or args.npz) else sys.stdout)
    report = []
    rc = 0
    # resolution errors first (batched), then the mux gate
    asm.check_errors()
    mux = muxgroups.load_index(args.muxgroups) if args.muxgroups else None
    viol = muxgroups.check_fasm(sorted(set(asm.resolved)), mux) \
        if mux else []
    if viol:
        rc = 1
        info(f'{die_name}: {len(viol)} mux group violation(s)')
        for v in viol[:10]:
            info(f'  {v}')
        if len(viol) > 10:
            info(f'  ... {len(viol) - 10} more')
    for w in asm.site_warnings:
        info(w)
    if rc == 0:
        frames, rep = asm.frames(sparse=args.sparse)
        summary = (f'{die_name}: frames {rep["frames"]} '
                   f'(nonzero {rep["frames_nonzero"]}) '
                   f'features {rep["features"]} set {rep["bits_set"]} '
                   f'cleared {rep["bits_cleared"]} defaults '
                   f'{rep["defaults"]} raw {rep["raw"]} noops '
                   f'{rep["noops"]} dropped {dropped}')
        info(summary)
        # per tile type (distinct feature labels; cleared assignments)
        by_type = collections.defaultdict(collections.Counter)
        labels = collections.defaultdict(set)
        for d in asm.assign.values():
            for lab, v in d.items():
                tt = grid.type_of(lab.partition('.')[0]) or '?'
                by_type[tt]['bits'] += 1
                if v == 0:
                    by_type[tt]['cleared'] += 1
                labels[tt].add(lab)
        head = [f'# fasm2frames report '
                f'({"build-tree" if mode == "tree" else "published-DB"} '
                f'mode, die {die_name}, arch {arch})']
        if args.sparse:
            head.append('# --sparse: frames with set bits only')
        if args.standard:
            head.append('# --standard: input unescaped before parsing')
        if args.tile_type or args.roi_x1 is not None:
            head.append(f'# filters: --tile-type={args.tile_type} '
                        f'roi={roi} (dropped lines {dropped})')
        if req_path:
            head.append(f'# required: {req_path}')
        if raw_path:
            head.append(f'# raw-bits: {raw_path}')
        report += head + ['== ' + ', '.join(args.fasm), summary]
        for tt in sorted(by_type):
            c = by_type[tt]
            report.append(f'{tt}: features {len(labels[tt])} '
                          f'assignments {c["bits"]} cleared '
                          f'{c["cleared"]}')
        # sidecar bits outside every region + the every-owner watch
        # item: reported, never silent (findings 1/3)
        ph, gp, _own = asm.raw_own
        if ph or gp:
            items = [(k, f, w, b)
                     for k, lst in (('phantom', ph), ('gap', gp))
                     for f, w, b in lst]
            ex = ', '.join(f'{f:08x}:{w}:{b}:{k}'
                           for k, f, w, b in items[:3])
            unowned = (f'{die_name}: {len(ph) + len(gp)} sidecar '
                       'bit(s) outside every tile region '
                       f'({len(ph)} phantom frame, {len(gp)} gap) -- '
                       'written as-is (tileless-row baseline bits '
                       'can only come from the sidecar); e.g. '
                       f'{ex}')
            info(unowned)
            report.append(unowned)
        if rep['defaults_partial']:
            partial = (f'{die_name}: {rep["defaults_partial"]} shared '
                       'bit(s) default for some owners only -- '
                       'every-owner blocks them while disassembly '
                       'documents them (any-owner): the G5-2 watch '
                       'item on DB refreshes')
            info(partial)
            report.append(partial)
        if asm.site_warnings:
            report.append('site-key warnings:')
            report.extend(asm.site_warnings)
        if args.baseline:
            res = fasmasm.check_baseline(fmap, args.baseline, arch,
                                         frames)
            line = (f'baseline {args.baseline}: {res["n_base"]} bits, '
                    f'covered {res["n_covered"]}, residual '
                    f'{res["n_residual"]}')
            info(line)
            report.append('== baseline coverage (G5-3)')
            report.append(line)
            for f_, w_, b_ in res['residual'][:20]:
                report.append(f'  residual {f_:08x}:{w_}:{b_}')
            if res['n_residual'] > 20:
                report.append(f'  ... {res["n_residual"] - 20} more')
        if args.census:
            rows, (miss, extra) = asm.census(frames)
            line = (f'census: missing {miss} extra {extra} '
                    '(pass: 0/0)')
            info(line)
            report.append('== defaults census (G5-4)')
            report.append(line)
            bad = [r for r in rows if r[6] or r[7]]
            for r in bad[:10]:
                info(f'  census mismatch: region {r[0]} {r[1]} '
                      f'{r[2]} k={r[3]} missing {r[6]} extra {r[7]}')
            if len(bad) > 10:
                info(f'  ... {len(bad) - 10} more')
            # the G5-4 evidence table: every region, machine-readable
            report.append('# region instance type k expected present '
                          'missing extra pass')
            for r in rows:
                report.append(f'{r[0]} {r[1]} {r[2]} {r[3]} {r[4]} '
                              f'{r[5]} {r[6]} {r[7]} '
                              f'{0 if r[6] or r[7] else 1}')
        if args.frm:
            with open(args.frm, 'w') as f:
                text = frm_text(frames)
                f.write(text + '\n' if text else '')
            print(f'{die_name}: .frm {args.frm}', file=sys.stderr)
        if args.npz:
            far, word, bit = npz_bits(frames)
            np.savez(args.npz, far=far, word=word, bit=bit)
            print(f'{die_name}: .npz {args.npz}', file=sys.stderr)
        if not args.frm and not args.npz:
            text = frm_text(frames)
            if text:
                sys.stdout.write(text + '\n')
    else:
        head = [f'# fasm2frames report '
                f'({"build-tree" if mode == "tree" else "published-DB"} '
                f'mode, die {die_name}, arch {arch})']
        report += head + ['== ' + ', '.join(args.fasm),
                          f'{die_name}: mux-group violations abort '
                          'the assembly (no frames written)']
        report.append(f'mux group violations: {len(viol)}')
        report.extend(f'  {v}' for v in viol)
        if asm.site_warnings:
            report.append('site-key warnings:')
            report.extend(asm.site_warnings)
    if args.report:
        with open(args.report, 'w') as f:
            f.write('\n'.join(report) + '\n')
        print(f'report {args.report}', file=sys.stderr)
    return rc


if __name__ == '__main__':
    sys.exit(main())