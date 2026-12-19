# Copyright 2020-2026 F4PGA Authors
# SPDX-License-Identifier: Apache-2.0
"""DSP48E2 pilot page renderer.

Content spec: the umbrella doc's per-primitive page requirement +
CONFIG_SURFACE.md (the four configuration layers) + the census
investigation's reconciled counts (docgen/census.py).  Everything in
the generated sections comes from the DB / prims dump / param2feature
tables; prose is a ``TODO(prose)`` slot the maintainer fills.

Determinism: all iteration is over sorted structures; the only
non-fixed content is the sha256 of the input files (a content hash —
stable for identical inputs, which is exactly the incremental key).
The two tree-resolved inputs (the DB, the tilegrid) are recorded
content-addressed (stable label + hash, never tree path), so
byte-identical trees — e.g. the published tree and its build-tree
mirror — render byte-identical pages (the G6-4 drift gate depends on
this; pinned by the equivalence test).
"""
import os
import textwrap
from collections import OrderedDict

from . import DOCGEN_VERSION
from . import census
from . import rstutil as R
from .inputs import group_by_family

# Families the DB attributes to the datapath (CONFIG_SURFACE §1
# Layer A) and to the site-level pin layer (Layer B: the inversion /
# level families — NOT the Layer C constant-tie PIN families).
_DATA_FAMILIES = ("DSP_A_B_DATA", "DSP_C_DATA", "DSP_M_DATA",
                  "DSP_MULTIPLIER", "DSP_PREADD_DATA", "DSP_ALU",
                  "DSP_OUTPUT")
_RESET_FAMILIES = ("CLK", "RSTA", "RSTB", "RSTC", "RSTD", "RSTM",
                   "RSTP", "RSTINMODE", "RSTCTRL", "RSTALLCARRYIN",
                   "RSTALUMODE", "CARRYIN")

# Port classification (name prefix -> group), for the port table.
_PORT_GROUPS_IN = OrderedDict([
    ("Operand data", ("A[", "B[", "C[", "D[")),
    ("Cascade data in", ("ACIN", "BCIN", "PCIN")),
    ("Control bus", ("ALUMODE", "OPMODE", "INMODE", "CARRYINSEL")),
    ("Carry / sign in", ("CARRYIN", "CARRYCASCIN", "MULTSIGNIN")),
    ("Clock", ("CLK",)),
    ("Enable", ("CE",)),
    ("Reset", ("RST",)),
])
_PORT_GROUPS_OUT = OrderedDict([
    ("Result", ("P[", "PCOUT", "XOROUT")),
    ("Cascade out", ("ACOUT", "BCOUT")),
    ("Carry / flags", ("CARRYOUT", "CARRYCASCOUT", "MULTSIGNOUT",
                       "OVERFLOW", "UNDERFLOW")),
    ("Pattern detect", ("PATTERNDETECT", "PATTERNBDETECT")),
])

BIT_SAMPLE = 3          # bits shown per table row before "…"

# Layer section order (documented in the page's prose slot); layers
# whose families the resolved DB does not name are skipped.
_LAYER_ORDER = [
    "Datapath BEL families (Layer A: ``cfg``)",
    "Site-level pin families (Layer B: clock, reset, carry-in "
    "polarity)",
    "Pin layer (Layer C: constant ties)",
    "Site-pip layer (Layer B: ``*.SP.D.O`` inverters)",
]


def db_fasm_line(name):
    """DB name -> canonical FASM feature line (the 5A raw dialect):
    strip the ``<TYPE>.`` prefix; the site key stays as the tile token.
    ``generic/python/fasmnames.py`` owns this spelling."""
    parts = name.split(".")
    return ".".join(parts[1:])


def _fmt_bits(bits):
    """Up to BIT_SAMPLE bits + an ellipsis counter — table cells stay
    one line; the full inventory is the FASM/appendix section."""
    if not bits:
        return "—"
    head = " ".join(bits[:BIT_SAMPLE])
    if len(bits) > BIT_SAMPLE:
        head += " … (+%d)" % (len(bits) - BIT_SAMPLE)
    return head


def _feature_label(base):
    """Collapse per-bit spellings for the table: ``AREG[3]`` ->
    ``AREG[bit]``-style.  The generator groups the *base* (bracket
    suffix stripped); the FASM list keeps every spelling verbatim."""
    if "[" in base:
        stem, _, rest = base.partition("[")
        return "%s[%s]" % (stem, rest.split("]")[0].split(":")[-1])
    return base


def _dom_s(dom):
    """Value-domain spelling shared by the param tables: tuple ->
    ``0/1/2``; VECTORn -> ``n-bit vector``; None -> per-bit data."""
    if isinstance(dom, tuple):
        return "/".join(str(x) for x in dom)
    if dom is None:
        return "48-bit data (per-bit)"
    if isinstance(dom, str) and dom.startswith("VECTOR"):
        return "%d-bit vector" % int(dom[len("VECTOR"):])
    return str(dom)


def _census_rows(ctx):
    """The reconciled census rows (census investigation §5.2): one
    tile count source-attributed to BOTH sources when they agree
    type-exact, live site/enablement/DB counts.  The tilegrid carries
    no site information and no per-part enablement — the site row is
    the TSV site column, the enablement rows are DS890 Table 7 data
    (docgen/census.py, keyed by die; absent for a die without a
    reconciled reference)."""
    die = ctx["die"]
    recs = ctx["records"]
    n_grid = ctx["census_grid"].get("DSP", 0)
    n_tsv = ctx["census_tsv"].get("DSP")   # None -> TSV absent
    rows = [["Tile type",
             "``DSP`` (two ``DSP48E2`` sites per tile)"]]
    if n_tsv is None:
        rows.append(["DSP tiles in die ``%s`` (tilegrid)" % die,
                     "%d" % n_grid])
    elif n_grid == n_tsv:
        rows.append(["DSP tiles in die ``%s`` (tilegrid = tiles TSV, "
                     "type-exact)" % die, "%d" % n_grid])
    else:
        # Disagreement is rendered, never smoothed over — the G6-8
        # gate fails until the counts are reconciled or recorded.
        rows.append(["DSP tiles in die ``%s`` (tilegrid)" % die,
                     "%d" % n_grid])
        rows.append(["DSP tiles in die ``%s`` (tiles TSV, type-exact)"
                     % die, "%d" % n_tsv])
    n_sites = ctx["census_sites"]
    if n_sites is not None:
        rows.append(["DSP48E2 sites in die (TSV site column; 2 per "
                     "DSP tile)", "{:,}".format(n_sites)])
    ref = census.RECONCILED.get(die)
    if ref is not None:
        for device, n_en in ref["enabled"]:
            pct = 100 * n_en // ref["sites"]
            rows.append(["DSP48E2 sites enabled — ``%s`` (all parts)"
                         % device,
                         "%s (%d%%)" % ("{:,}".format(n_en), pct)])
    rows.append(["Named config-bit features (DB)",
                 "%d lines" % len(recs)])
    rows.append(["Unexplained set bits (corpus residual)",
                 ("%d (``unexplained_dsp.txt``)" % len(ctx["unexplained"])
                  if ctx["unexplained"] is not None else
                  "not published for this tree")])
    return rows


def render(ctx):
    """Render the full DSP48E2 page.  ``ctx`` keys:
    repo, arch, die, db_path, db_label, records, census_tsv,
    census_sites, census_grid, unexplained (list|None), param2feature
    module, fasmnames module|None, input_hashes (dict path->sha256)."""
    p2f = ctx["param2feature"]
    out = []
    recs = ctx["records"]

    # Repo convention: every committed .rst opens with the SPDX pair
    # (docs/format/*.rst, docs/methodology/*.rst, ...).
    out += [
        ".. SPDX-License-Identifier: Apache-2.0",
        ".. Copyright 2020-2026 F4PGA Authors",
        "",
    ]

    # ------------------------------------------------------------- header
    out += R.title("DSP48E2", "=")
    out += R.para(
        "`Project U-Ray`_ names every configuration bit of the "
        "UltraScale+ DSP48E2 slice.  This page is the primitive's "
        "reference: its port and parameter surface, the generated "
        "config-bit tables (one row per named feature and value), the "
        "canonical FASM vocabulary for the site, and the citations "
        "behind every name.\n\n"
        "The generated content comes from the "
        "bit database (``segbits_dsp.db``, %d named features) and the "
        "Vivado primitive dump "
        "(``build/meta/prims/%s.txt``); it regenerates from those "
        "inputs and must not be hand-edited."
        % (len(recs), ctx["arch"]))
    out += R.todo_prose(
        "one-paragraph overview: what a DSP48E2 is, why the bit-level "
        "documentation matters to a Verilog-to-bitstream flow "
        "(maintainer prose)")

    # ------------------------------------------------------------ census
    out += R.section("Site census", "=")
    out += R.list_table(["Item", "Value"], _census_rows(ctx),
                        widths=[45, 55])
    die_note = census.DIE_NOTE.get(ctx["die"])
    if die_note is not None:
        # Wrap at spaces only: RST joins paragraph lines with spaces,
        # so any mid-word break (hyphen or long-word) would corrupt
        # the rendered text.
        out += R.note(textwrap.fill(die_note, 72,
                                    break_on_hyphens=False,
                                    break_long_words=False))

    # --------------------------------------------------- block diagram slot
    out += R.section("Block diagram", "=")
    out += R.todo_prose(
        "caption: what the reader should take from the sub-block "
        "composition figure (UG579 Fig 2-1 style overview)")
    out += R.para(
        "Diagram slot — generated from Verilog, not hand-drawn "
        "(ARCHITECTURE.md §5 recipe): Yosys ``read_verilog; proc; "
        "opt; write_json`` per sub-block of ``dsp48e2_low.v``, then "
        "netlistsvg to SVG; the top-level diagram keeps sub-blocks as "
        "boxes (``hierarchy`` without flatten).  Until the low-level "
        "model lands, the slot shows the UG579 sub-block outline:")
    out += R.literal_block([
        "  .. figure:: ../_static/dsp48e2_top.svg",
        "     :alt: DSP48E2 sub-block composition",
        "     :width: 90%",
        "",
        "  .. TODO(diagram): run SKELETON/diagrams/gen_diagrams.sh",
        "     (yosys write_json -> netlistsvg) once rtl/ is real;",
        "     until then this figure:: is inert.",
    ])
    out += [
        ".. _Project U-Ray: https://github.com/f4pga/prjuray",
        "",
    ]

    # ------------------------------------------------------ port surface
    prims = ctx["prims"]
    out += R.section("Port surface", "=")
    n_in_bits = sum(w for _, _, w in prims["ports_in"])
    n_out_bits = sum(w for _, _, w in prims["ports_out"])
    out += R.para(
        "The primitive view exposes %d IN and %d OUT pins "
        "(bit-blasted buses; the unisim module surface is %d inputs / "
        "%d outputs).  Pin names are the DB's routing vocabulary — "
        "they are the wires the site-pip (``sp``) and pin layers "
        "below connect."
        % (len(prims["ports_in"]), len(prims["ports_out"]),
           len(prims["ports_in"]), len(prims["ports_out"])))
    out += R.todo_prose(
        "prose: how the port groups below map onto the UG579 block "
        "diagram (maintainer prose)")
    for direction, groups in (("IN", _PORT_GROUPS_IN),
                              ("OUT", _PORT_GROUPS_OUT)):
        ports = prims["ports_in" if direction == "IN" else "ports_out"]
        used = set()
        rows = []
        for gname, prefixes in groups.items():
            members = [(d, n, w) for d, n, w in ports
                       if any(n.startswith(p) or n == p.rstrip("[")
                              for p in prefixes)
                       and (d, n, w) not in used]
            for m in members:
                used.add(m)
            if members:
                widths = sorted({w for _, _, w in members},
                                reverse=True)
                names = sorted(n for _, n, _ in members)
                if len(names) > 6:
                    shown = ", ".join("``%s``" % x for x in names[:6])
                    shown += ", … (%d pins)" % len(names)
                else:
                    shown = ", ".join("``%s``" % x for x in names)
                rows.append([gname, shown,
                             "%d" % widths[0] if len(widths) == 1
                             else "variable"])
        leftover = [p for p in ports if p not in used]
        for d, n, w in sorted(leftover):
            rows.append(["(ungrouped)", "``%s``" % n, "%d" % w])
        out += R.para("**%s ports** (%d pins, %d bits):"
                      % (direction, len(ports),
                         sum(w for _, _, w in ports)))
        out += R.list_table(["Group", "Pins", "Width"], rows,
                            widths=[20, 62, 18])

    # ------------------------------------------------ parameter surface
    out += R.section("Configuration parameters", "=")
    props = {name: (default, values)
             for name, default, values in prims["props"]}
    db_bases = {r["feature_base"].partition("[")[0] for r in recs}
    rows = []
    for pname in p2f.DSP_PARAMS:
        fams = p2f.PARAM_FAMILY.get(pname, ())
        dom = None
        for fam in fams:
            entry = p2f.FAMILIES.get(fam, {}).get(pname)
            if entry is not None:
                dom = entry[1]
                break
        default = p2f.UNISIM_DEFAULTS.get(pname)
        prim_default, _prim_values = props.get(pname, ("", ""))
        if not prim_default:
            prim_default = "(none)"
        if default is None:
            if isinstance(dom, str) and dom.startswith("VECTOR"):
                default = "0 (vector)"
            elif dom == (0, 1):
                default = "0"
            else:
                default = "?"
        named = "yes" if pname in db_bases else "**no**"
        rows.append(["``%s``" % pname,
                     ", ".join("``%s``" % f for f in fams) or "—",
                     "``%s``" % _dom_s(dom),
                     "``%s``" % default,
                     "``%s``" % prim_default,
                     named])
    out += R.para(
        "The Vivado primitive dump lists %d cell properties for "
        "DSP48E2; only the %d below are configuration (the rest are "
        "synthesis/placement attributes with no bitstream effect — "
        "``BLOCK_SYNTH.*``, ``AIE.*`` and friends).  Legal values and "
        "defaults are the prims dump's own columns, cross-checked "
        "against the unisim 2020.1 defaults in "
        "``param2feature.UNISIM_DEFAULTS`` (the Stage-1 oracle); the "
        "last column is whether the current DB names the feature."
        % (len(prims["props"]), len(p2f.DSP_PARAMS)))
    out += R.list_table(
        ["Parameter", "DB family(ies)", "Legal values",
         "unisim default", "prims default", "DB names it"],
        rows, widths=[24, 22, 22, 16, 12, 10])
    out += R.todo_prose(
        "prose: the register-pair and SIMD/multiplier legality rules "
        "(check_legality in param2feature.py) and why the corpora "
        "randomise illegal combinations (maintainer prose)")

    # -------------------------------------------------- config-bit tables
    out += R.section("Configuration bits (generated from the DB)", "=")
    out += R.para(
        "One table per DB family.  *Values* are the ``=value`` "
        "spellings observed in the corpus; *features* counts distinct "
        "DB names (per-bit spellings included); *bits* is the distinct "
        "set-bit population with a sample — the full inventory is the "
        "FASM list below, which carries every name verbatim.  ``!`` "
        "default-clear bits are listed per name in the DB, not "
        "repeated here.")
    out += R.todo_prose(
        "prose: the four-layer story (cfg / inversion / pin / pip, "
        "CONFIG_SURFACE.md §1) — how a cell parameter becomes bits, "
        "and why inversions are config bits, not Verilog ``~`` "
        "(maintainer prose)")

    grouped = group_by_family(recs)
    # Re-group: family label per the layer classification.
    layered = OrderedDict()
    for fam in grouped:
        if fam in _DATA_FAMILIES:
            key = _LAYER_ORDER[0]
        elif fam in _RESET_FAMILIES:
            key = _LAYER_ORDER[1]
        elif fam == "PIN":
            key = _LAYER_ORDER[2]
        elif (".SP." in fam or fam.endswith("INV")
              or "SP" in fam.split(".")):
            key = _LAYER_ORDER[3]
        else:
            key = fam
        layered.setdefault(key, OrderedDict()).update({fam: grouped[fam]})
    for key in _LAYER_ORDER + [k for k in layered if k not in
                               _LAYER_ORDER]:
        if key not in layered:
            continue
        out += R.section(key, "-")
        for fam, feats in layered[key].items():
            out += R.title("``%s``" % fam, "~")
            rows = []
            for base in sorted(feats):
                rlist = feats[base]
                values = sorted({r["value"] for r in rlist
                                 if r["value"] is not None})
                bits = sorted({b for r in rlist for b in r["bits"]})
                example = db_fasm_line(rlist[0]["name"])
                label = _feature_label(base)
                val_s = ("—" if not values
                         else ("``%s``" % "`` / ``".join(values)
                               if len(values) <= 4 else
                               "``%s`` / … (%d values)"
                               % (values[0], len(values))))
                rows.append(["``%s``" % label, val_s, "%d" % len(rlist),
                             "%d" % len(bits),
                             "``%s``" % example,
                             _fmt_bits(bits)])
            out += R.list_table(
                ["Feature", "Values in DB", "Names", "Bits",
                 "FASM example", "Bits (sample)"],
                rows, widths=[26, 16, 7, 6, 26, 19])
    out += R.note(
        "The DB names *observed* positions only.  Legal table options "
        "no sampled site ever exercised are tracked in "
        "``param2feature``: ``DB_UNNAMED_PAIRS`` (EN_SCAN — always "
        "NO_SCAN in the corpora) and ``TABLE_DB_GAPS`` "
        "(din3/din13/din23 VCC).  Closing them is corpus work "
        "(walk-ones/walk-zeros designs), not a docs task.")

    # -------------------------------------------- param -> feature tables
    out += R.section("Parameter → feature mapping (Stage-1 oracle)",
                     "=")
    out += R.para(
        "Generated from ``models/dsp48e2/mapping/param2feature.py`` — "
        "the tables the low-level model's mapping layer will use, so "
        "the documentation and the model cannot drift: the docs read "
        "the oracle's own data structures, they do not fork them.  "
        "Per-bit options emit one FASM line per set bit "
        "(``...IS_OPMODE_INVERTED[7]=1``); data registers "
        "(PATTERN/MASK/RND) are 48-bit settable options.")
    rows = []
    for fam in sorted(p2f.FAMILIES):
        for feat in sorted(p2f.FAMILIES[fam]):
            fname, dom = p2f.FAMILIES[fam][feat]
            rows.append(["``%s``" % fam, "``%s``" % fname,
                         "``%s``" % _dom_s(dom)])
    out += R.list_table(["DB family", "Feature", "Value domain"], rows,
                        widths=[26, 32, 42])

    # --------------------------------------------- low-model option surface
    out += R.section("Low-model option surface (Stage 2)", "=")
    low = p2f.LOW_OPTIONS
    n_spellings = sum(len(t) for t in p2f.FAMILIES.values())
    out += R.para(
        "Generated from ``param2feature.LOW_OPTIONS`` — the complete "
        "option surface of ``models/dsp48e2/dsp48e2_low.v``: every "
        "family/feature spelling above minus the %d dual-family "
        "aliases (``OPTION_ALIASES``), %d options against %d "
        "spellings.  Option names are the canonical raw form "
        "``<FAMILY>_<FEATURE>`` via ``option_name()``."
        % (len(p2f.OPTION_ALIASES), len(low), n_spellings))
    rows = []
    for opt in sorted(low):
        fam, feat = low[opt]
        dom = p2f.FAMILIES[fam][feat][1]
        rows.append(["``%s``" % opt, "``%s``" % fam, "``%s``" % feat,
                     "``%s``" % _dom_s(dom)])
    out += R.list_table(["Option", "DB family", "Feature",
                         "Value domain"], rows,
                        widths=[34, 22, 26, 18])
    alias_items = []
    for (fam, feat), target in sorted(p2f.OPTION_ALIASES.items()):
        alias_items.append(
            "``%s.%s`` -> ``%s``" % (fam, feat,
                                     p2f.option_name(*target)))
    out += R.para(
        "The %d collapses: Stage-3 emission duplicates the FASM line "
        "for the second spelling from the one option — the DB names "
        "the same frame position under both families (one bit, two "
        "names): %s." % (len(p2f.OPTION_ALIASES),
                         "; ".join(alias_items)))

    # ------------------------------------------------------- FASM list
    out += R.section("FASM feature inventory (5A canonical dialect)",
                     "=")
    fn = ctx["fasmnames"]
    lines = [db_fasm_line(r["name"]) for r in recs]
    if fn is not None:
        canon = fn.canonical_lines(lines)
    else:
        canon = sorted(set(lines))
    out += R.para(
        "Every named feature as a canonical FASM line — the raw-name "
        "dialect :doc:`/format/fasm` specifies (sorted and unique per "
        "``fasmnames.canonical_lines``; %d lines from %d DB records).  "
        "These lines are the DB's own names in canonical form: they "
        "resolve against ``segbits_dsp.db`` through "
        "``fasm2frames.py`` with zero translation." % (len(canon),
                                                      len(recs)))
    out += R.literal_block(canon)

    # -------------------------------------------------------- UG citations
    out += R.section("Citations", "=")
    out += R.list_table(
        ["Doc", "Title", "Used for"],
        [["UG579", "UltraScale Architecture DSP48E2 Slice (v1.11)",
          "Control encodings: Tables 2-1..2-11 (OPMODE/INMODE/ALUMODE/"
          "CARRYINSEL), Figs 2-5..2-13 (pipeline stages, carry-in mux, "
          "multiplier), Ch. 5 (cascade); §4 (dedicated column routing)"],
         ["UG570", "UltraScale Architecture Configuration",
          "Frame geometry / configuration frames the DB's "
          "``frame_bit`` codes address"],
         ["DS890", "UltraScale Architecture and Product Data Sheet",
          "Site/tile census cross-check (two DSP48E2 sites per DSP "
          "tile) and per-part DSP enablement (Table 7: the census "
          "rows above)"]],
        widths=[10, 40, 50])
    out += R.todo_prose(
        "per-row citation audit: confirm each table/figure number "
        "against the pinned UG579 revision before publish (maintainer "
        "prose task — the generator emits the mapping the model track "
        "already verified, the reviewer confirms the doc numbers)")

    # --------------------------------------------------------- link plan
    out += R.section("Related pages and external references", "=")
    out += R.bullet([
        ":doc:`/format/fasm` — the FASM naming layer this page's "
        "inventory obeys (5A dialect, raw-name canonical text)",
        ":doc:`/methodology/bit_database` — the segbits file format "
        "the config-bit tables are generated from",
        ":doc:`/methodology/differential_analysis` — how the DB is "
        "mined (gates G1–G5)",
        "`XilinxUnisimLibrary <https://github.com/Xilinx/"
        "XilinxUnisimLibrary>`_ — the Apache-2.0 2020.1 snapshot "
        "(commit ``1c8e05f``) whose ``DSP48E2.v`` parameter surface "
        "``UNISIM_DEFAULTS`` mirrors",
        "`prjxray features.py (DSP48E1 position families) "
        "<https://github.com/f4pga/prjxray>`_ — the 7-series "
        "precedent for the 23 position-family bits this DB's "
        "unexplained list contains",
        "siliconprawn xcku5p die map — TODO(link): pin the exact "
        "URL in the review pass (link plan §'silicon-photo links' of "
        "the umbrella doc)",
    ])

    # ----------------------------------------------------------- footer
    out += R.section("Regeneration", "=")
    out += R.para(
        "Generated by ``generic/python/docgen/run_docgen.py`` "
        "(version %s).  The bit database and the tile grid are "
        "resolved published-first with build-tree fallback; this page "
        "records resolved inputs by content hash, not tree path, so "
        "byte-identical trees render byte-identical pages — the tree "
        "consumed at generation time is printed by the CLI and "
        "recorded in the regeneration manifest (build state, not "
        "committed).  A DB refresh changes a hash, which changes this "
        "footer, which is the incremental-regeneration key and the "
        "reviewer's drift signal:" % DOCGEN_VERSION)
    rows = []
    for p, h in sorted(ctx["input_hashes"].items()):
        if p == ctx["db_path"]:
            label = "segbits_dsp.db (bit database)"
        elif p == ctx["tilegrid_path"]:
            label = "%s/tilegrid.json (tile grid)" % ctx["die"]
        else:
            label = os.path.relpath(p, ctx["repo"])
        rows.append([label, "``%s``" % h[:16]])
    # Sort by LABEL, not path: the two resolved inputs' paths vary
    # with the tree order (published vs build-tree fallback) while
    # their labels do not — label order keeps the footer byte-
    # identical across equivalent trees (the drift gate's
    # equivalence premise).
    rows.sort()
    out += R.list_table(["Input", "sha256 (first 16)"], rows,
                        widths=[70, 30])
    return out