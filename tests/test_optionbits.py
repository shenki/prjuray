# Copyright 2020-2026 F4PGA Authors
# SPDX-License-Identifier: Apache-2.0
"""optionbits.py output-hardening tests (review finding F4).

write_opt replaces its output by temp+rename (the mkdb write_db
pattern, commit b67c51e): a hardlinked sibling keeps the old content
and the destination gets a fresh inode -- an in-place rewrite would
propagate through every link (the 2026-12-19 incident class).  The
CLI exposes --outdir so a caller can target a staging tree without
the URAY_DB environment dance.

Mutant: restoring the plain open(path, 'w') form fails the containment
test (the sibling is rewritten through the shared inode).

Hermetic: no DB, no designs, no Vivado.
"""
import os
import subprocess
import sys

import pytest

import optionbits

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _res(feat_bits):
    return {'feat_bits': feat_bits, 'unexplained': {}}


def test_write_opt_replaces_by_rename(tmp_path):
    out = str(tmp_path)
    path = os.path.join(out, 'segbits_opt_t.db')
    with open(path, 'w') as f:
        f.write('OLD CONTENT\n')
    sib = os.path.join(out, 'sibling.db')
    os.link(path, sib)
    old_ino = os.stat(path).st_ino

    res = _res({'BEL.FEAT=1': ['01_002', '01_001'],
                'BEL.NEG': ['!01_003'],
                'BEL.EMPTY': []})
    written = optionbits.write_opt(out, 'T', 0, res)
    assert written == path
    new = open(path).read()
    # sorted features; '!' bits filtered; all-'!' and empty feats drop
    assert new == 'T.BITSTREAM.BEL.FEAT=1 01_001 01_002\n', new
    # the hardlinked sibling kept the old content (containment)
    assert open(sib).read() == 'OLD CONTENT\n'
    # the destination is a fresh inode
    assert os.stat(path).st_ino != old_ino
    # no temp left behind
    assert not os.path.exists(path + '.%d.tmp' % os.getpid())


def test_split_markers_moves_shared_bits(tmp_path):
    """The =EXPLICIT encoding (decision 2026-12-19): a bit set for >=2
    values of the same option is a presence marker -- it moves to a
    single OPTION=EXPLICIT feature and never stays inside value
    features; a value whose bits are all shared emits no value
    feature; bits of options with a single observed value never
    move."""
    res = {
        'feat_bits': {
            'BITSTREAM.O=A': ['01_001', '01_002'],
            'BITSTREAM.O=B': ['01_002'],
            'BITSTREAM.O=C': ['01_003'],
            'BITSTREAM.P=ONLY': ['02_010'],
        },
        'defaults': {}, 'counts': {}, 'unexplained': {},
    }
    out = optionbits.split_markers(res)
    assert out['feat_bits'] == {
        # A keeps its exclusive bit; its shared 01_002 moved out
        'BITSTREAM.O=A': ['01_001'],
        # B's only bit was shared -> no value feature for B
        # C keeps its exclusive bit (single-value option P stays put)
        'BITSTREAM.O=C': ['01_003'],
        'BITSTREAM.P=ONLY': ['02_010'],
        'BITSTREAM.O=EXPLICIT': ['01_002'],
    }
    # the written file carries the EXPLICIT line in the DB grammar
    path = optionbits.write_opt(str(tmp_path), 'T', 0, out)
    lines = open(path).read().splitlines()
    assert 'T.BITSTREAM.BITSTREAM.O=EXPLICIT 01_002' in lines
    assert not any('O=B' in ln for ln in lines)
    # input dict is not mutated
    assert 'BITSTREAM.O=B' in res['feat_bits']


def test_split_markers_mutation_surface():
    """The split must be wired into the attribution path (mutant:
    correlating without split_markers re-emits marker bits inside
    value features -- the F3 defect)."""
    src = open(os.path.join(REPO, 'generic', 'python',
                            'optionbits.py')).read()
    assert 'res = split_markers(BD.correlate(samples))' in src


def test_write_opt_creates_missing_file(tmp_path):
    out = str(tmp_path / 'sub')
    os.makedirs(out)
    res = _res({'BEL.F=0': ['02_010']})
    path = optionbits.write_opt(out, 'T', 3, res)
    assert path == os.path.join(out, 'segbits_opt_t.3.db')
    assert open(path).read() == 'T.BITSTREAM.BEL.F=0 02_010\n'


def test_cli_exposes_outdir():
    proc = subprocess.run(
        [sys.executable,
         os.path.join(REPO, 'generic', 'python', 'optionbits.py'),
         '--help'],
        capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
    assert '--outdir' in proc.stdout
    assert '--allow-protected' in proc.stdout


def test_outdir_is_required():
    proc = subprocess.run(
        [sys.executable,
         os.path.join(REPO, 'generic', 'python', 'optionbits.py'),
         '--die', 'xcku3p', '--dirs', 'nowhere'],
        capture_output=True, text=True, check=False)
    assert proc.returncode == 2
    assert '--outdir' in proc.stderr


def test_check_outdir_guard(tmp_path):
    # a git work tree root: refused
    wt = tmp_path / 'checkout'
    (wt / '.git').mkdir(parents=True)
    with pytest.raises(SystemExit, match='error:'):
        optionbits.check_outdir(str(wt), False)
    # the flag lifts it
    optionbits.check_outdir(str(wt), True)
    # under a database/ directory: refused
    dbp = tmp_path / 'database' / 'some-db'
    dbp.mkdir(parents=True)
    with pytest.raises(SystemExit, match='database/'):
        optionbits.check_outdir(str(dbp), False)
    optionbits.check_outdir(str(dbp), True)
    # an ordinary build staging tree: passes
    plain = tmp_path / 'build' / 'db-v9' / 'UltraScalePlus'
    plain.mkdir(parents=True)
    optionbits.check_outdir(str(plain), False)


def test_check_outdir_guard_mutant_surface():
    # The guard must actually be wired into main(): the CLI refuses a
    # work-tree-root outdir even when --die/--dirs are valid shapes.
    # (End-to-end needs a DB tree; assert the wiring by source instead
    # of running main -- the mutant that drops the call fails here.)
    src = open(os.path.join(REPO, 'generic', 'python',
                            'optionbits.py')).read()
    assert 'check_outdir(args.outdir, args.allow_protected)' in src