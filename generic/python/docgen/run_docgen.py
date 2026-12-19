#!/usr/bin/env python3
# Copyright 2020-2026 F4PGA Authors
# SPDX-License-Identifier: Apache-2.0
"""docgen CLI — renders primitive documentation pages from the
prjuray databases (read-only).

Usage:
  run_docgen.py [--repo PATH] [--arch ARCH] [--die DIE] [--page PAGE]
                [--out DIR] [--force] [--manifest FILE]

Pages: ``primitive:dsp48e2`` (the pilot).  ``--page`` selects one;
the default regenerates every page whose inputs changed since the
last run.

Incremental regeneration: every input file is content-hashed into
``build/docgen-manifest.json`` (build state, next to ``build/`` — not
a repo artifact); a page is skipped when every input hash matches the
manifest (``--force`` overrides).  The DB tree is resolved
published-first with build-tree fallback (``inputs.resolve_segbits``);
the tree consumed is printed and recorded in the manifest, while the
page itself records DB inputs by content hash, so byte-identical
trees render byte-identical pages (the drift gate depends on this).
"""
import argparse
import hashlib
import json
import os
import sys

# Package-internal imports work both when run as a script and when
# imported (the parent of the package dir goes on sys.path).
sys.path.insert(
    0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from docgen import DOCGEN_VERSION  # noqa: E402
from docgen import dsp48e2  # noqa: E402
from docgen.inputs import (count_tilegrid, file_hash,  # noqa: E402
                           load_fasmnames, load_param2feature,
                           load_prims, load_segbits, load_tile_census,
                           load_tile_sites, load_unexplained,
                           resolve_segbits, resolve_tilegrid)

# The checkout this file lives in (generic/python/docgen/ -> root).
REPO_ROOT = os.path.abspath(os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "..", ".."))

# Page registry: name -> spec.  Adding a primitive page (S3: CMAC) is
# a spec entry + a renderer module, not a CLI change.
PAGES = {
    "primitive:dsp48e2": {
        "out": "dsp48e2.rst",
        "tiletype": "dsp",
        "prim": "DSP48E2",
        "render": dsp48e2.render,
    },
}


def generator_hash():
    """sha256 over the docgen package's own sources — a renderer edit
    must invalidate the manifest just like an input edit does (the
    drift gate regenerates unconditionally; this keeps the CLI's
    up-to-date skip honest)."""
    here = os.path.dirname(os.path.abspath(__file__))
    h = hashlib.sha256()
    for name in sorted(os.listdir(here)):
        if name.endswith(".py"):
            with open(os.path.join(here, name), "rb") as f:
                h.update(name.encode())
                h.update(f.read())
    return h.hexdigest()


def build_context(repo, arch, die, tiletype, prim, db_path, db_label,
                  records):
    """Assemble the renderer context.  Every input is content-hashed
    (the manifest key); census inputs degrade soft (absent tiles TSV
    -> tilegrid-only census row, no site row), core inputs (prims,
    tilegrid, oracle) are required.  ``db_label`` is recorded for the
    manifest/stdout only — the page itself is tree-path-independent."""
    tg_path = resolve_tilegrid(repo, arch, die)
    if tg_path is None:
        raise FileNotFoundError(
            "no tilegrid.json for %s/%s in %s" % (arch, die, repo))
    tsv = os.path.join(repo, "build", "meta", "tiles", "%s.tsv" % die)
    inputs = {
        db_path: None,
        os.path.join(repo, "build", "meta", "prims",
                     "%s.txt" % arch): None,
        os.path.join(repo, "build", "meta", "tiles", "%s.tsv" % die):
            None,
        tg_path: None,
        os.path.join(repo, "models", "dsp48e2", "mapping",
                     "param2feature.py"): None,
        os.path.join(repo, "generic", "python", "fasmnames.py"): None,
    }
    inputs = {p: file_hash(p) for p in inputs if os.path.exists(p)}

    has_tsv = os.path.exists(tsv)
    hashes = dict(sorted(inputs.items()))
    return {
        "repo": repo,
        "arch": arch,
        "die": die,
        "db_path": db_path,
        "db_label": db_label,
        "tilegrid_path": tg_path,
        "records": records,
        "unexplained": load_unexplained(repo, db_path, tiletype),
        "param2feature": load_param2feature(repo),
        "fasmnames": load_fasmnames(repo),
        "prims": load_prims(repo, arch, prim),
        "census_tsv": (load_tile_census(repo, die)
                       if has_tsv else {}),
        "census_sites": (load_tile_sites(repo, die, "DSP48E2")
                         if has_tsv else None),
        "census_grid": count_tilegrid(os.path.dirname(tg_path)),
        "input_hashes": hashes,
        # The manifest key: data-input hashes + the generator's own
        # source hash (a renderer edit invalidates like an input
        # edit; the footer shows input_hashes only).
        "manifest_key": {"inputs": hashes,
                         "generator": generator_hash()},
    }


def render_page(repo, arch, die, spec):
    """Resolve the DB for one page spec and return
    ``(db_path, db_label, ctx, lines)`` — shared by the CLI and the
    drift gate (G6-4), so both render through one code path."""
    tiletype = spec["tiletype"]
    db = resolve_segbits(repo, arch, tiletype)
    if db is None:
        return None
    db_path, db_label = db
    records = load_segbits(db_path, tiletype.upper())
    ctx = build_context(repo, arch, die, tiletype, spec["prim"],
                        db_path, db_label, records)
    return db_path, db_label, ctx, spec["render"](ctx)


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Render the generated documentation pages "
                    "(docs/primitives/) from the prjuray databases.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__.split("Usage:", 1)[-1])
    ap.add_argument("--repo", default=REPO_ROOT,
                    help="prjuray tree (default: the checkout docgen "
                         "lives in)")
    ap.add_argument("--arch", default="UltraScalePlus",
                    help="architecture (default: UltraScalePlus)")
    ap.add_argument("--die", default="xcku3p",
                    help="census die (default: xcku3p, the "
                         "kintexuplus group's representative device)")
    ap.add_argument("--page", default=None,
                    help="one page to render: %s (default: all)"
                         % ", ".join(sorted(PAGES)))
    ap.add_argument("--out", default=None,
                    help="output dir (default: <repo>/docs/primitives)")
    ap.add_argument("--force", action="store_true",
                    help="regenerate even if input hashes match")
    ap.add_argument("--manifest", default=None,
                    help="manifest path (default: "
                         "<repo>/build/docgen-manifest.json)")
    args = ap.parse_args(argv)

    repo = os.path.abspath(args.repo)
    out = os.path.abspath(args.out or os.path.join(repo, "docs",
                                                   "primitives"))
    manifest_path = os.path.abspath(
        args.manifest or os.path.join(repo, "build",
                                      "docgen-manifest.json"))
    names = [args.page] if args.page else sorted(PAGES)
    unknown = [n for n in names if n not in PAGES]
    if unknown:
        ap.error("unknown page %s (choose from: %s)"
                 % (", ".join(repr(u) for u in unknown),
                    ", ".join(sorted(PAGES))))

    prev = {}
    prev_trees = {}
    if os.path.exists(manifest_path):
        with open(manifest_path) as f:
            man = json.load(f)
        prev = man.get("pages", {})
        prev_trees = man.get("trees", {})

    wrote = False
    for name in names:
        spec = PAGES[name]
        page_key = os.path.join("primitives", spec["out"])
        try:
            resolved = render_page(repo, args.arch, args.die, spec)
        except (KeyError, FileNotFoundError, OSError) as e:
            print("docgen: %s: %s" % (name, e), file=sys.stderr)
            return 2
        if resolved is None:
            print("docgen: %s: no non-empty segbits_%s.db for %s in %s "
                  "(published tree absent/empty, build trees absent)"
                  % (name, spec["tiletype"], args.arch, repo),
                  file=sys.stderr)
            return 2
        db_path, db_label, ctx, lines = resolved
        if not args.force and prev.get(page_key) == ctx["manifest_key"]:
            print("up-to-date: %s (tree %s; --force regenerates)"
                  % (page_key, db_label))
            continue
        print("docgen %s: rendering %s from %s"
              % (DOCGEN_VERSION, page_key, db_label))
        os.makedirs(out, exist_ok=True)
        dst = os.path.join(out, spec["out"])
        text = "".join(ln + "\n" for ln in lines)
        with open(dst, "w", encoding="utf-8") as f:
            f.write(text)
        print("  wrote %s (%d lines)" % (dst, text.count("\n")))
        prev[page_key] = ctx["manifest_key"]
        # Tree provenance is build state (the page itself is
        # content-addressed and tree-path-independent).
        prev_trees[page_key] = {"path": os.path.relpath(db_path, repo),
                                "label": db_label}
        wrote = True

    if wrote:
        os.makedirs(os.path.dirname(manifest_path), exist_ok=True)
        with open(manifest_path, "w") as f:
            json.dump({"version": DOCGEN_VERSION, "pages": prev,
                       "trees": prev_trees}, f, indent=1, sort_keys=True)
            f.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())