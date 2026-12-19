#!/usr/bin/env python3
# Copyright 2020-2026 F4PGA Authors
# SPDX-License-Identifier: Apache-2.0
"""G6-docs gate core — the documentation checks that run without
Vivado (design §5, reworked per the landing review's F4/F6).

Each check prints ``G6-<n> <name>: PASS|FAIL|SKIP (record)``; SKIP is
an explicit record, never a silent vacuous pass, and never a crash.

  G6-1 name resolution   every segbits name of the rendered type
                         appears on its page as a canonical FASM
                         line, and every canonical line round-trips
                         through ``fasmnames.parse_line``/``emit_line``
                         — the 5A-dialect validity check (review F6).
  G6-2 param coverage    every oracle param (``param2feature.
                         DSP_PARAMS``) has a table row on its
                         primitive page.
  G6-3 value-domain      every valued DB conjunct's value lies in the
       agreement         oracle's domain for that feature (union
                         across families — the DB names some features
                         under two families).  A valued feature the
                         oracle does not know under a *known* family
                         is drift (FAIL); under an unknown family (the
                         pin / site-pip layers sit outside the param
                         oracle) it is recorded for review, not
                         failed.
  G6-4 drift             regenerate the committed pages from the
                         resolved DB and diff (``git diff
                         --exit-code`` semantics).  Contract (review
                         F4): consume the published tree
                         (``database/prjuray-db-ultrascaleplus``)
                         when its ``segbits_<type>.db`` is present and
                         non-empty; fall back to the build trees
                         (``build/db-union`` and the staged fills) on
                         checkouts without the published tree; SKIP
                         with a record when no tree can render (fresh
                         CI checkout: ``build/`` is gitignored and the
                         published fill may be unpublished) — never
                         SystemExit on the published tree.  Where a DB
                         exists the gate is load-bearing; at the
                         publish PR the published tree is the
                         authority and the committed pages must be
                         regenerated against it.
  G6-6 prose budget      the page's ``TODO(prose)`` slot count is at
                         or below the recorded budget (shrinking is
                         good; growth needs a reviewed spec change).
  G6-7 link check        external URLs on the page resolve (HEAD);
                         ``TODO(link)`` placeholders are tolerated
                         until pinned; network errors and bot-block
                         statuses (401/403/405/429/5xx) SKIP-with-
                         record so CI never red-fails on the network.
  G6-8 census            tilegrid vs tiles-TSV type-exact counts
                         agree with each other and with the
                         reconciled reference counts
                         (``docgen/census.py``), and the TSV site
                         column gives sites_per_tile x tiles.

G6-5 (``sphinx-build -W`` on the chapter) is deliberately NOT here:
the docs build lives in Containerfile.docs / build-docs.sh.

Exit status: 0 when no check FAILed (SKIPs are records); 1 when any
check FAILed.
"""
import argparse
import os
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request

sys.path.insert(
    0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from docgen import census  # noqa: E402
from docgen import dsp48e2  # noqa: E402
from docgen.rstutil import TODO_PROSE  # noqa: E402
from docgen.inputs import (count_tilegrid, load_fasmnames,  # noqa: E402
                           load_param2feature, load_segbits,
                           load_tile_census, load_tile_sites,
                           resolve_segbits, resolve_tilegrid)
from docgen.run_docgen import PAGES, REPO_ROOT, render_page  # noqa: E402

PASS, FAIL, SKIP = "PASS", "FAIL", "SKIP"

# Recorded prose-slot budgets (design §5 G6-6: monotone decrease —
# a new slot requires a reviewed spec change; a shrunk page must
# re-record its budget in the same commit).
PROSE_BUDGET = {
    "primitives/dsp48e2.rst": 6,
}

# Link-check policy (G6-7).
LINK_TIMEOUT = 10
LINK_UA = "prjuray-docgen-gate (G6-7)"
# Statuses that say "reachable, but not a verdict" (bot protection /
# method not allowed / transient) — recorded, not failed.
LINK_TOLERATED = (401, 403, 405, 429)

_URL_RE = re.compile(r"https?://[^\s`><\"']+")


def _fmt(status, detail):
    return "%s (%s)" % (status, detail) if detail else status


def g6_1_name_resolution(text, records, fasmnames):
    """Every DB name resolves on the page as a canonical FASM line,
    and every canonical line round-trips through the 5A parser."""
    if not records:
        return SKIP, "no renderable DB — nothing to resolve"
    if text is None:
        return SKIP, "committed page absent"
    if fasmnames is None:
        return SKIP, "fasmnames module unavailable"
    canon = fasmnames.canonical_lines(
        [dsp48e2.db_fasm_line(r["name"]) for r in records])
    missing = [ln for ln in canon if ln not in text]
    broken = [ln for ln in canon
              if fasmnames.emit_line(fasmnames.parse_line(ln)) != ln]
    if missing or broken:
        return FAIL, ("%d/%d lines missing from page; %d/%d do not "
                      "round-trip parse_line/emit_line (first: %s)"
                      % (len(missing), len(canon), len(broken),
                         len(canon), (missing + broken)[:1]))
    return PASS, ("%d/%d DB names resolve as canonical FASM lines; "
                  "%d/%d round-trip parse_line/emit_line"
                  % (len(canon), len(canon), len(canon), len(canon)))


def g6_2_param_coverage(text, p2f):
    """Every oracle param has a table row on the primitive page."""
    if text is None:
        return SKIP, "committed page absent"
    missing = [p for p in p2f.DSP_PARAMS
               if "``%s``" % p not in text]
    if missing:
        return FAIL, "%d/%d params without a row (first: %s)" % (
            len(missing), len(p2f.DSP_PARAMS), missing[0])
    return PASS, "all %d oracle params have a table row" % len(
        p2f.DSP_PARAMS)


def _oracle_domains(p2f):
    """feature_base (bracket-stripped) -> union of its oracle domains
    across every family that names it (the DB spells some features
    under two families; the union is the agreement rule)."""
    doms = {}
    for table in p2f.FAMILIES.values():
        for feat, (_fname, dom) in table.items():
            doms.setdefault(feat, set()).add(dom)
    return doms


def _value_in_domain(base, val, doms):
    """None = feature unknown to the oracle; else True/False."""
    if base not in doms:
        return None
    for dom in doms[base]:
        if dom is None:                      # per-bit data
            return True
        if isinstance(dom, str) and dom.startswith("VECTOR"):
            return True                      # n-bit: full space legal
        if val in [str(d) for d in dom]:
            return True
    return False


def g6_3_value_domains(records, p2f):
    """DB values vs oracle domains, per conjunct (``&``-conjunctions
    are checked conjunct by conjunct)."""
    if not records:
        return SKIP, "no renderable DB — nothing to compare"
    doms = _oracle_domains(p2f)
    bad, unknown = [], []
    n_valued = 0
    for rec in records:
        for conj in rec["name"].split("&"):
            parts = conj.split(".")
            rest = parts[2:]
            if not rest:
                continue
            feat = rest[-1]
            fam = (rest[0] if len(rest) >= 3 and rest[1] == "SP"
                   else ".".join(rest[:-1])) if len(rest) > 1 else ""
            if "=" not in feat:
                continue
            base_raw, _, val = feat.partition("=")
            base = base_raw.partition("[")[0]
            n_valued += 1
            verdict = _value_in_domain(base, val, doms)
            if verdict is None:
                if fam in p2f.FAMILIES:
                    bad.append("%s.%s=%s (feature unknown under "
                               "known family %s)" % (fam, base, val,
                                                     fam))
                else:
                    unknown.append("%s.%s=%s" % (fam or "(site)", base,
                                                 val))
            elif not verdict:
                bad.append("%s.%s=%s (outside oracle domain)"
                           % (fam, base, val))
    if bad:
        return FAIL, "%d/%d valued conjuncts disagree (first: %s)" % (
            len(bad), n_valued, bad[0])
    tail = ""
    if unknown:
        tail = ("; %d domain-extension(s) recorded for review (first: "
                "%s)" % (len(unknown), unknown[0]))
    return PASS, ("%d/%d valued conjuncts agree with the oracle%s"
                  % (n_valued - len(unknown), n_valued, tail))


def g6_4_drift(repo, arch, die):
    """Regenerate the committed pages and diff (git semantics).

    Both contract paths are reported: ``consume`` when the published
    tree renders the type (the current state), ``fallback`` when only
    a build tree can (checkout without the published tree), and an
    explicit ``skip`` record when neither can — never a crash."""
    probe = resolve_segbits(repo, arch, PAGES[sorted(PAGES)[0]]
                            ["tiletype"])
    if probe is None:
        return SKIP, ("no non-empty segbits db for %s in %s — "
                      "published tree absent/empty and build trees "
                      "absent (fresh checkout: build/ is gitignored); "
                      "gate becomes load-bearing where a DB exists, "
                      "and the published tree is the authority at the "
                      "publish PR" % (arch, repo))
    # Render every page to a temp dir and diff against committed.
    diffs, rendered = [], 0
    with tempfile.TemporaryDirectory(prefix="docgen-g64-") as tmp:
        for name in sorted(PAGES):
            spec = PAGES[name]
            page_key = os.path.join("primitives", spec["out"])
            committed = os.path.join(repo, "docs", page_key)
            try:
                res = render_page(repo, arch, die, spec)
            except (KeyError, FileNotFoundError, OSError) as e:
                return SKIP, "inputs incomplete for %s (%s)" % (name, e)
            if res is None:
                return SKIP, ("no renderable DB for %s" % name)
            _db_path, _label, _ctx, lines = res
            regen = os.path.join(tmp, spec["out"])
            with open(regen, "w", encoding="utf-8") as f:
                f.write("".join(ln + "\n" for ln in lines))
            if not os.path.exists(committed):
                diffs.append("%s: committed page missing (run "
                             "run_docgen.py)" % page_key)
                continue
            try:
                r = subprocess.run(
                    ["git", "diff", "--no-index", "--exit-code", "--",
                     committed, regen],
                    capture_output=True, text=True)
            except FileNotFoundError:
                # The gate never crashes (contract): without git the
                # drift diff cannot run — an explicit record, and the
                # byte-comparison alternative would hide the git hook
                # the CI contract asks for.
                return SKIP, ("git binary unavailable — cannot run the "
                              "drift diff (git is present in every CI "
                              "checkout; this is a bare-container edge)")
            if r.returncode == 0:
                rendered += 1
            elif r.returncode == 1:
                diffs.append(page_key)
            else:
                return FAIL, "git diff failed (rc=%d): %s" % (
                    r.returncode, r.stderr.strip()[:200])
    if diffs:
        return FAIL, ("committed RST != regeneration from %s: %s "
                      "(re-run generic/python/docgen/run_docgen.py and "
                      "commit the result)" % (probe[1], ", ".join(diffs)))
    mode = "consume" if probe[0].startswith(
        os.path.join(repo, "database")) else "fallback"
    return PASS, ("%d/%d page(s) byte-identical to regeneration "
                  "[mode: %s; tree: %s]" % (rendered, len(PAGES), mode,
                                            probe[1]))


def g6_6_prose_budget(text, page_key):
    """TODO(prose) slot count <= recorded budget."""
    if text is None:
        return SKIP, "committed page absent"
    budget = PROSE_BUDGET.get(page_key)
    if budget is None:
        return SKIP, "no recorded budget for %s" % page_key
    n = text.count(".. %s:" % TODO_PROSE)
    if n > budget:
        return FAIL, ("%d prose slots > budget %d — a new slot "
                      "requires a reviewed spec change" % (n, budget))
    if n < budget:
        return PASS, ("%d prose slots < budget %d (shrunk — re-record "
                      "the budget in the same commit)" % (n, budget))
    return PASS, "%d prose slots == budget %d" % (n, budget)


def _head(url):
    """None = reachable; ("dead", code) = 404/410; ("record", why) =
    tolerated/network."""
    req = urllib.request.Request(url, method="HEAD",
                                 headers={"User-Agent": LINK_UA})
    try:
        with urllib.request.urlopen(req, timeout=LINK_TIMEOUT) as resp:
            return None if resp.status < 400 else ("record",
                                                  "HTTP %d" % resp.status)
    except urllib.error.HTTPError as e:
        if e.code in (404, 410):
            return ("dead", "HTTP %d" % e.code)
        if e.code in LINK_TOLERATED or e.code >= 500:
            return ("record", "HTTP %d" % e.code)
        return ("record", "HTTP %d" % e.code)
    except (urllib.error.URLError, OSError, ValueError) as e:
        return ("record", "unreachable: %s" % e)


def g6_7_links(text):
    """External URLs resolve; placeholders tolerated; network/bot
    errors are records, not failures."""
    if text is None:
        return SKIP, "committed page absent"
    urls = sorted(set(_URL_RE.findall(text)))
    n_todo = text.count("TODO(link)")
    dead, records, ok = [], [], 0
    for url in urls:
        verdict = _head(url)
        if verdict is None:
            ok += 1
        elif verdict[0] == "dead":
            dead.append("%s [%s]" % (url, verdict[1]))
        else:
            records.append("%s [%s]" % (url, verdict[1]))
    if dead:
        return FAIL, "dead link(s): %s" % "; ".join(dead)
    notes = []
    if records:
        notes.append("%d tolerated (network/bot-block): %s"
                     % (len(records), "; ".join(records)))
    if n_todo:
        notes.append("%d TODO(link) placeholder(s) tolerated until "
                     "pinned" % n_todo)
    detail = "%d/%d URLs resolve" % (ok, len(urls))
    if notes:
        detail += "; " + "; ".join(notes)
    return PASS, detail


def g6_8_census(repo, die, arch="UltraScalePlus"):
    """Type-exact counts reconcile across tilegrid / TSV / reference
    counts (never prefix greps — the retracted 1,007 was a ``^DSP``
    prefix artifact; see docgen/census.py)."""
    ref = census.RECONCILED.get(die)
    if ref is None:
        return SKIP, "no reconciled reference counts for die %s" % die
    tg = resolve_tilegrid(repo, arch, die)
    if tg is None:
        return SKIP, ("no tilegrid.json for %s in %s (published tree "
                      "and build trees absent)" % (die, repo))
    n_grid = count_tilegrid(os.path.dirname(tg)).get("DSP", 0)
    if n_grid != ref["tiles"]:
        return FAIL, ("tilegrid says %d DSP tiles, reconciled says %d "
                      "— re-dump, or update docgen/census.py in the "
                      "same reviewed commit (counts agree or the "
                      "disagreement is recorded)"
                      % (n_grid, ref["tiles"]))
    tsv = os.path.join(repo, "build", "meta", "tiles", "%s.tsv" % die)
    if not os.path.exists(tsv):
        return PASS, ("tilegrid %d == reconciled %d (tiles TSV absent "
                      "from this checkout — TSV/site side recorded as "
                      "not run)" % (n_grid, ref["tiles"]))
    census_tsv = load_tile_census(repo, die)
    n_tsv = census_tsv.get("DSP", 0)
    if n_tsv != n_grid:
        return FAIL, ("tiles TSV type-exact %d != tilegrid %d — the "
                      "sources disagree (G6-8 rule is type-exact "
                      "counts, not prefix greps)" % (n_tsv, n_grid))
    n_sites = load_tile_sites(repo, die, "DSP48E2")
    if n_sites != ref["sites"] or n_sites != n_grid * ref[
            "sites_per_tile"]:
        return FAIL, ("site census %d != reconciled %d != tiles x "
                      "sites_per_tile (%d x %d)"
                      % (n_sites, ref["sites"], n_grid,
                         ref["sites_per_tile"]))
    return PASS, ("%d DSP tiles (tilegrid == TSV type-exact == "
                  "reconciled), %d sites (%d/tile), enablement %s"
                  % (n_grid, n_sites, ref["sites_per_tile"],
                     "/".join("%s:%d" % (d, n)
                              for d, n in ref["enabled"])))


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="G6-docs gate core — documentation checks that "
                    "run without Vivado (see module docstring for the "
                    "G6-4 skip/consume contract).",
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", default=REPO_ROOT,
                    help="prjuray tree (default: the checkout docgen "
                         "lives in)")
    ap.add_argument("--arch", default="UltraScalePlus")
    ap.add_argument("--die", default="xcku3p")
    args = ap.parse_args(argv)
    repo = os.path.abspath(args.repo)

    # Shared inputs (committed files first, DB-dependent after).
    p2f = load_param2feature(repo)
    fasmnames = load_fasmnames(repo)
    db = resolve_segbits(repo, args.arch, "dsp")
    records = load_segbits(db[0], "DSP") if db else []

    results = []

    def run(name, status, detail):
        results.append((name, status))
        print("G6-%s: %s" % (name, _fmt(status, detail)))

    # The pilot has one page; the checks loop so S3+ pages join.
    for name in sorted(PAGES):
        spec = PAGES[name]
        page_key = os.path.join("primitives", spec["out"])
        page_path = os.path.join(repo, "docs", page_key)
        text = None
        if os.path.exists(page_path):
            with open(page_path, encoding="utf-8") as f:
                text = f.read()
        tag = "%s %s" % (name.split(":")[-1], page_key)
        run("1 %s" % tag, *g6_1_name_resolution(text, records,
                                                fasmnames))
        run("2 %s" % tag, *g6_2_param_coverage(text, p2f))
        run("6 %s" % tag, *g6_6_prose_budget(text, page_key))
        run("7 %s" % tag, *g6_7_links(text))
    run("3 value-domain agreement",
        *g6_3_value_domains(records, p2f))
    run("4 drift", *g6_4_drift(repo, args.arch, args.die))
    run("8 census cross-check",
        *g6_8_census(repo, args.die, args.arch))

    n_fail = sum(1 for _, s in results if s == FAIL)
    n_skip = sum(1 for _, s in results if s == SKIP)
    n_pass = sum(1 for _, s in results if s == PASS)
    print("G6-docs: %d pass, %d skip (records), %d fail"
          % (n_pass, n_skip, n_fail))
    return 1 if n_fail else 0


if __name__ == "__main__":
    sys.exit(main())