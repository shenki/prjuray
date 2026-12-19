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