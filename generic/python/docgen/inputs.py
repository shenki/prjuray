# Copyright 2020-2026 F4PGA Authors
# SPDX-License-Identifier: Apache-2.0
"""Input loaders for docgen.  Everything reads the prjuray tree
READ-ONLY; no writes, no network, no Vivado.

Inputs
------
* ``segbits_<tiletype>.db``  — the bit database (one line per named
  feature: ``NAME bit... !bit...``; names look like
  ``DSP.DSP48E2_X0Y0.DSP_ALU.AREG=2 04_017``).
* ``build/meta/prims/<arch>.txt`` — ``prim`` / ``prop`` dumps (port and
  cell-property inventory).
* ``build/meta/tiles/<die>.tsv`` — tile inventory (type census + site
  column).
* ``<published>/<die>/tilegrid.json`` — per-die tile grid (instance
  census).
* ``models/dsp48e2/mapping/param2feature.py`` — the Stage-1/2 oracle:
  the family->feature tables + UNISIM_DEFAULTS + legality predicate +
  the low-model option surface (imported live, never forked).

DB resolution (the G6-4 contract, see gates.py)
-----------------------------------------------
:func:`resolve_segbits` walks ``DB_CANDIDATES`` published-first: the
published tree is consumed when its ``segbits_<type>.db`` exists and is
non-empty; build trees (``build/db-union`` and the staged fills) are
the fallback for checkouts without the published tree; ``None`` means
"no renderable DB anywhere" (fresh CI checkout: ``build/`` is
gitignored and the published fill may be unpublished) — callers decide
the policy (the CLI errors, the drift gate skips-with-record).
"""
import hashlib
import importlib.util
import json
import os
import sys
from collections import OrderedDict

# ---------------------------------------------------------------- hashing


def file_hash(path):
    """sha256 of file content — the incremental-regeneration key.
    Content hash (not mtime): deterministic across machines and clones,
    which is what makes regeneration incremental *and* reproducible."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ------------------------------------------------------------ segbits db

# DB-resolution order for the pilot (and the drift gate): published
# first, build trees as fallback.  The published tree is flat
# (``segbits_<type>.db`` at the tree root, ``<die>/tilegrid.json`` per
# die); the build trees carry an architecture level.  A candidate only
# counts when its file exists and is non-empty — the published
# ``segbits_dsp.db`` was 0 bytes before the DSP fill published, and a
# published-only resolver must not hard-fail a checkout that has a
# staged tree (nor a fresh checkout that has neither: that is the
# gate's skip-with-record case).
DB_CANDIDATES = (
    ("database/prjuray-db-ultrascaleplus/segbits_{tile}.db",
     "published database"),
    ("build/db-union/{arch}/segbits_{tile}.db",
     "db-union (union of staged fills)"),
    ("build/db-staged-large/{arch}/segbits_{tile}.db", "db-staged-large"),
    ("build/db-staged-small/{arch}/segbits_{tile}.db", "db-staged-small"),
)


def resolve_segbits(repo, arch, tiletype):
    """First non-empty ``segbits_<tiletype>.db`` candidate, as
    ``(path, label)``, or ``None`` when no tree can render the type.
    Content-addressed provenance: because the page records the DB by
    content hash (not by tree path), byte-identical trees in different
    locations render byte-identical pages (pinned by the equivalence
    test in tests/test_docgen.py)."""
    tile = tiletype.lower()
    for tmpl, label in DB_CANDIDATES:
        p = os.path.join(repo, tmpl.format(arch=arch, tile=tile))
        if os.path.exists(p) and os.path.getsize(p) > 0:
            return p, label
    return None


TILEGRID_CANDIDATES = (
    "database/prjuray-db-ultrascaleplus/{die}/tilegrid.json",
    "build/db-union/{arch}/{die}/tilegrid.json",
    "build/db-staged-large/{arch}/{die}/tilegrid.json",
    "build/db-staged-small/{arch}/{die}/tilegrid.json",
)


def resolve_tilegrid(repo, arch, die):
    """First existing ``tilegrid.json`` candidate (same published-first
    order as :func:`resolve_segbits`), or ``None``.  Every tree carries
    the same tilegrid for a die (verified across all seven local trees
    by the census investigation), so the content hash — and hence the
    page footer — is tree-independent like the DB's."""
    for tmpl in TILEGRID_CANDIDATES:
        p = os.path.join(repo, tmpl.format(arch=arch, die=die))
        if os.path.exists(p):
            return p
    return None


def load_unexplained(repo, db_path, tiletype):
    """The corpus-residual bit list (``unexplained_<type>.txt``)
    beside the resolved DB file, if published for that tree."""
    p = os.path.join(os.path.dirname(db_path),
                     "unexplained_%s.txt" % tiletype.lower())
    if not os.path.exists(p):
        return None
    with open(p) as f:
        return [ln.strip() for ln in f if ln.strip()]


def load_segbits(path, tiletype):
    """Parse a segbits db file.  Returns a list of records:
    {name, type, site, path (family), feature, feature_base, value,
    bits (set), clears (default-clear)} plus the raw ordering.
    ``feature`` is the tail after ``<TYPE>.<SITE>.``; the value is the
    ``=value`` suffix (kept verbatim, raw dialect).  Site-pip names
    (``<INV>.SP.<D>.<O>``, 3+ parts after the site) key the family on
    the inverter and keep the pip path under it as the feature, so
    the table shows family ``ALUMODE0INV`` / feature ``SP.D.O``
    instead of splitting the pip name mid-path (review finding F7)."""
    recs = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            name, _, bitstr = line.partition(" ")
            # ``&``-conjunction names are ATOMIC features (one bit
            # pattern, fasm.rst): group under the FIRST conjunct's
            # family, label with every conjunct's feature base.
            head = name.split("&")[0]
            parts = head.split(".")
            # parts: [TYPE, SITE, ...rest]; rest[-1] is feature[=value]
            rec = {
                "name": name,
                "type": parts[0],
                "site": parts[1] if len(parts) > 1 else "",
                "bits": [],
                "clears": [],
            }
            rest = parts[2:]
            if len(rest) >= 3 and rest[1] == "SP":
                # site-pip: <INV>.SP.<D>.<O> — family is the inverter,
                # feature is the pip path under it (SP.D.O), so the
                # table shows family ``ALUMODE0INV`` / feature
                # ``SP.D.O`` instead of splitting the pip name
                # mid-path (review finding F7).
                rec["path"] = rest[0]
                rec["feature"] = ".".join(rest[1:])
            elif rest:
                rec["feature"] = rest[-1]
                rec["path"] = ".".join(rest[:-1])  # family chain
            else:
                rec["feature"] = ""
                rec["path"] = ""
            feat = rec["feature"]
            if "=" in feat:
                base, _, val = feat.partition("=")
                rec["feature_base"] = base
                rec["value"] = val
            else:
                rec["feature_base"] = feat
                rec["value"] = None
            for tok in bitstr.split():
                if tok.startswith("!"):
                    rec["clears"].append(tok[1:])
                else:
                    rec["bits"].append(tok)
            recs.append(rec)
    return recs


def group_by_family(recs):
    """``{family: {feature_base: [rec, ...]}}`` with families and
    features sorted — the deterministic grouping every table renders."""
    out = OrderedDict()
    for rec in sorted(recs, key=lambda r: (r["path"], r["feature_base"],
                                           r["name"])):
        fam = rec["path"] or "(site)"
        out.setdefault(fam, OrderedDict()).setdefault(
            rec["feature_base"], []).append(rec)
    return out


# ------------------------------------------------------------- prims dump


def load_prims(repo, arch, prim):
    """Parse build/meta/prims/<arch>.txt: returns
    {ports_in, ports_out: [(dir, name, width)], props: [(name, default,
    values)]} for one primitive.  Ports come from the ``prim`` line's
    ``IN:/OUT:`` tokens (buses collapsed); props from ``prop`` lines."""
    ports_in, ports_out = [], []
    props = []
    prim_line = None
    with open(os.path.join(repo, "build", "meta", "prims",
                           "%s.txt" % arch), "r", encoding="utf-8") as f:
        for line in f:
            if line.startswith("prim %s " % prim):
                prim_line = line.rstrip("\n")
            elif line.startswith("prop %s " % prim):
                toks = line.rstrip("\n").split(" ")
                # prop PRIM NAME {default} {values}
                name = toks[2]
                default = toks[3] if len(toks) > 3 else "{}"
                values = toks[4] if len(toks) > 4 else "{}"
                props.append((name, default.strip("{}"),
                              values.strip("{}")))
    if prim_line is None:
        raise KeyError("prim %s not in %s" % (prim, arch))
    for tok in prim_line.split(" ")[2:]:
        if ":" not in tok:
            continue  # class / category fields (ARITHMETIC, DSP, ...)
        d, _, rest = tok.partition(":")
        name, _, idx = rest.rpartition("[")
        target = ports_in if d == "IN" else ports_out
        if idx and name:
            # keep one token per bus, mark width
            for i, (dd, nn, w) in enumerate(target):
                if nn == name:
                    target[i] = (dd, nn, max(w, int(idx.rstrip("]")) + 1))
                    break
            else:
                target.append((d, name, int(idx.rstrip("]")) + 1))
        else:
            if (d, rest, 1) not in target:
                target.append((d, rest, 1))
    return {"ports_in": sorted(ports_in), "ports_out": sorted(ports_out),
            "props": sorted(props)}


# -------------------------------------------------------------- tile data


def load_tile_census(repo, die):
    """build/meta/tiles/<die>.tsv -> {tile TYPE: count} for tile lines.

    Keys on the *type* column (field 2), not the instance name
    (field 1): ``tile DSP_X0Y94 DSP ...`` counts as ``DSP``, never as
    ``DSP_X0Y94`` (review finding F2 — a name-keyed census silently
    returned 0 for every type lookup).  Type-exact counts are the
    reconciled census unit: a ``^DSP`` prefix grep over-counts the
    site-less ``DSP_RBRK``/``DSP_TERM_*`` scaffolding (the retracted
    "1,007" figure — see docgen/census.py)."""
    census = {}
    path = os.path.join(repo, "build", "meta", "tiles", "%s.tsv" % die)
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            if not line.startswith("tile "):
                continue
            toks = line.rstrip("\n").split()
            census[toks[2]] = census.get(toks[2], 0) + 1
    return census


def load_tile_sites(repo, die, site_type):
    """Count ``site_type`` instances in the TSV site column (field 6,
    ``NAME:TYPE[,NAME:TYPE]``; ``-`` = site-less tile).  This is the
    die-level site census: 912 DSP tiles x 2 = 1,824 DSP48E2 sites on
    the kintexuplus die (both Vivado devices enumerate the full die;
    per-part enablement lives in part_resources.txt / DS890, not
    here)."""
    n = 0
    path = os.path.join(repo, "build", "meta", "tiles", "%s.tsv" % die)
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            if not line.startswith("tile "):
                continue
            toks = line.rstrip("\n").split()
            col = toks[6] if len(toks) > 6 else "-"
            if col == "-":
                continue
            for entry in col.split(","):
                stype = entry.rpartition(":")[2] if ":" in entry \
                    else entry
                if stype == site_type:
                    n += 1
    return n


def count_tilegrid(die_dir):
    """Count tilegrid.json instances per tile type (the grid, not the
    TSV census — the page cites both, and the G6-8 gate requires them
    to agree type-exact)."""
    path = os.path.join(die_dir, "tilegrid.json")
    with open(path, "r", encoding="utf-8") as f:
        grid = json.load(f)
    census = {}
    for inst in grid:
        tt = inst.rsplit("_X", 1)[0]
        census[tt] = census.get(tt, 0) + 1
    return census


# --------------------------------------------------------- param2feature


def load_param2feature(repo):
    """Import models/dsp48e2/mapping/param2feature.py from the repo
    (read-only) — the oracle is the single source of truth for the
    param->feature and option tables; docgen must not fork them."""
    path = os.path.join(repo, "models", "dsp48e2", "mapping",
                         "param2feature.py")
    spec = importlib.util.spec_from_file_location("param2feature", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_fasmnames(repo):
    """Import generic/python/fasmnames.py (read-only) — the 5A
    canonical-dialect library.  Falls back to a local sorted(set())
    if the repo tree is unavailable (hermetic tests)."""
    path = os.path.join(repo, "generic", "python", "fasmnames.py")
    if not os.path.exists(path):
        return None
    if os.path.dirname(path) not in sys.path:
        sys.path.insert(0, os.path.dirname(path))
    import fasmnames  # noqa: E402  (sys.path import, repo read-only)
    return fasmnames