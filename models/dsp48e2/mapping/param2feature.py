# Copyright 2020-2026 F4PGA Authors
# SPDX-License-Identifier: Apache-2.0
"""param2feature — DSP48E2 cell params -> prjuray DB feature names.

Stage-1 scope: the family->feature tables (REAL data, extracted from the
corpora build/designs/xcku3p/dsp2/{s1,s2,s4} design.tcl property dicts +
design.features.gz cfg lines — see CONFIG_SURFACE.md §1 of the feasibility
study) plus the legality predicate the golden-diff matrix and the repo
tests share.  Stage 2 adds the low-model option-surface inventory
(LOW_OPTIONS / option_name — the contract dsp48e2_low.v and the
option-visibility tests pin against).  The emission / reverse-map
functions are Stage 3 (fused with the Stage-2 parity tests) and stay
stubbed here.

Precedent: nextpnr-xilinx/openXC7 fasm.cc write_dsp_cell (ISC) — a
total, tested params->features function.  Differences: our vocabulary is
the raw DB dialect (fasmnames.py canonical raw names), the tables are
data-driven, and the mapping will round-trip (injectivity asserted).

FASM line shape (consumed by generic/python/fasm2frames.py against
segbits_dsp.db once the DSP DB is published):

    DSP48E2_X<x>Y<y>.<FAMILY>.<FEATURE>[=<value>]

Bit-indexed options (inversions, data registers) emit one line per set
bit:  ...DSP_ALU.IS_OPMODE_INVERTED[7]=1 / ...DSP_OUTPUT.PATTERN[23].

Naming convention: mapping/feature_naming.md in the feasibility tree
(raw-name canonical form; no escaping; the optional --standard view
stays a fasmnames concern).
"""

# --- family -> {(cell param): (DB feature name, value domain)} -------------
# Value domains: the DB/corpus-observed domains (CONFIG_SURFACE.md §1
# table; cross-checked against build/meta/prims/UltraScalePlus.txt prop
# lines by tests/test_dsp48e2_model.py).
FAMILIES = {
    "CLK": {
        "IS_CLK_INVERTED": ("IS_CLK_INVERTED", (0, 1)),
    },
    "DSP_A_B_DATA": {
        "AREG": ("AREG", (0, 1, 2)),
        "A_INPUT": ("A_INPUT", ("DIRECT", "CASCADE")),
        "ACASCREG": ("ACASCREG", (0, 1, 2)),
        "BREG": ("BREG", (0, 1, 2)),
        "B_INPUT": ("B_INPUT", ("DIRECT", "CASCADE")),
        "BCASCREG": ("BCASCREG", (0, 1, 2)),
    },
    "DSP_C_DATA": {
        "CREG": ("CREG", (0, 1)),
    },
    "DSP_M_DATA": {
        "MREG": ("MREG", (0, 1)),
        "EN_SCAN": ("EN_SCAN", ("NO_SCAN",)),  # unexercised beyond
        # NO_SCAN (corpora gap, CONFIG_SURFACE.md §4)
    },
    "DSP_MULTIPLIER": {
        "USE_MULT": ("USE_MULT", ("MULTIPLY", "DYNAMIC", "NONE")),
        "AMULTSEL": ("AMULTSEL", ("A", "AD")),
        "BMULTSEL": ("BMULTSEL", ("B", "AD")),
    },
    "DSP_PREADD_DATA": {
        "ADREG": ("ADREG", (0, 1)),
        "DREG": ("DREG", (0, 1)),
        "INMODEREG": ("INMODEREG", (0, 1)),
        "PREADDINSEL": ("PREADDINSEL", ("A", "B")),
        "USE_MULT": ("USE_MULT", ("MULTIPLY", "DYNAMIC", "NONE")),
        # the multiplier selects are named under BOTH families by the
        # DB (DSP_MULTIPLIER + DSP_PREADD_DATA — PARAM_FAMILY emits
        # both); the cfg dump exercises both spellings.
        "AMULTSEL": ("AMULTSEL", ("A", "AD")),
        "BMULTSEL": ("BMULTSEL", ("B", "AD")),
        # din{0..26}_VCC / din{0..26}_GND: per-bit TRUE/FALSE constant
        # ties (generator leaf-driver safety net, CONFIG_SURFACE §1).
    },
    "DSP_ALU": {
        "ALUMODEREG": ("ALUMODEREG", (0, 1)),
        "OPMODEREG": ("OPMODEREG", (0, 1)),
        "CARRYINREG": ("CARRYINREG", (0, 1)),
        "CARRYINSELREG": ("CARRYINSELREG", (0, 1)),
        "MREG": ("MREG", (0, 1)),
        "USE_SIMD": ("USE_SIMD", ("ONE48", "TWO24", "FOUR12")),
        "USE_WIDEXOR": ("USE_WIDEXOR", ("TRUE", "FALSE")),
        "XORSIMD": ("XORSIMD", ("XOR24_48_96", "XOR12")),
        "RND": ("RND", None),  # DATA: 48-bit, per-bit emission
        # the DB names IS_CLK_INVERTED under BOTH CLK and DSP_ALU
        # (two spellings of one site-pip inversion).
        "IS_CLK_INVERTED": ("IS_CLK_INVERTED", (0, 1)),
        # vector inversion params (per-bit emission; domain = 2**n):
        "IS_ALUMODE_INVERTED": ("IS_ALUMODE_INVERTED", "VECTOR4"),
        "IS_OPMODE_INVERTED": ("IS_OPMODE_INVERTED", "VECTOR9"),
        "IS_INMODE_INVERTED": ("IS_INMODE_INVERTED", "VECTOR5"),
        # cinsel{0,1,2}_VCC / cinsel{0,1,2}_GND: per-bit TRUE/FALSE
        # ties.
        # CARRYIN_LEVEL / RSTALLCARRYIN_LEVEL / RSTALUMODE_LEVEL /
        # RSTCTRL_LEVEL: placement-derived, emitted from the pin layer
        # not from params.
    },
    "DSP_OUTPUT": {
        "PREG": ("PREG", (0, 1)),
        "USE_PATTERN_DETECT":
            ("USE_PATTERN_DETECT", ("NO_PATDET", "PATDET")),
        "SEL_PATTERN": ("SEL_PATTERN", ("PATTERN", "C")),
        "SEL_MASK": ("SEL_MASK", ("MASK", "C", "ROUNDING_MODE1",
                                  "ROUNDING_MODE2")),
        "AUTORESET_PATDET": ("AUTORESET_PATDET",
                             ("NO_RESET", "RESET_MATCH",
                              "RESET_NOT_MATCH")),
        "AUTORESET_PRIORITY": ("AUTORESET_PRIORITY",
                               ("RESET", "CEP")),
        "PATTERN": ("PATTERN", None),  # DATA: 48-bit, per-bit
        "MASK": ("MASK", None),        # DATA: 48-bit, per-bit
    },
}

# Per-pin site-level reset families: each carries IS_<PIN>_INVERTED
# (0/1) + <PIN>_LEVEL (0/1, placement-derived — emitted from the pin
# layer, not from cell params).  The DB attributes the reset layer to
# these families, NOT to DSP_ALU (the feature dump's cfg family column
# groups them under DSP_ALU — see CFG_TO_DB_FAMILY below); verified
# against build/db-{small,union}/UltraScalePlus/segbits_dsp.db.
for _pin in ("RSTA", "RSTB", "RSTC", "RSTD", "RSTM", "RSTP",
             "RSTINMODE", "RSTCTRL", "RSTALLCARRYIN", "RSTALUMODE",
             "CARRYIN"):
    FAMILIES[_pin] = {
        "IS_%s_INVERTED" % _pin: ("IS_%s_INVERTED" % _pin, (0, 1)),
        "%s_LEVEL" % _pin: ("%s_LEVEL" % _pin, (0, 1)),
    }

# Constant-tie features (placement-derived, CONFIG_SURFACE §1): the
# CARRYINSEL bits and the D-port bits tied to constants by the
# generator's leaf-driver safety net.  Per-bit TRUE/FALSE options, not
# cell params — emitted from the pin layer like the *_LEVEL features.
for _i in range(3):
    for _s in ("VCC", "GND"):
        FAMILIES["DSP_ALU"]["cinsel%d_%s" % (_i, _s)] = (
            "cinsel%d_%s" % (_i, _s), ("TRUE", "FALSE"))
for _i in range(27):
    for _s in ("VCC", "GND"):
        FAMILIES["DSP_PREADD_DATA"]["din%d_%s" % (_i, _s)] = (
            "din%d_%s" % (_i, _s), ("TRUE", "FALSE"))

# Which family each *cell parameter* belongs to (a param may appear in
# two families, e.g. USE_MULT in DSP_MULTIPLIER + DSP_PREADD_DATA, MREG
# in DSP_ALU + DSP_M_DATA — the DB names both emissions).
PARAM_FAMILY = {
    "ACASCREG": ("DSP_A_B_DATA",), "AREG": ("DSP_A_B_DATA",),
    "A_INPUT": ("DSP_A_B_DATA",), "BCASCREG": ("DSP_A_B_DATA",),
    "BREG": ("DSP_A_B_DATA",), "B_INPUT": ("DSP_A_B_DATA",),
    "CREG": ("DSP_C_DATA",),
    "MREG": ("DSP_ALU", "DSP_M_DATA"),
    "USE_MULT": ("DSP_MULTIPLIER", "DSP_PREADD_DATA"),
    "AMULTSEL": ("DSP_MULTIPLIER", "DSP_PREADD_DATA"),
    "BMULTSEL": ("DSP_MULTIPLIER", "DSP_PREADD_DATA"),
    "ADREG": ("DSP_PREADD_DATA",), "DREG": ("DSP_PREADD_DATA",),
    "INMODEREG": ("DSP_PREADD_DATA",),
    "PREADDINSEL": ("DSP_PREADD_DATA",),
    "ALUMODEREG": ("DSP_ALU",), "OPMODEREG": ("DSP_ALU",),
    "CARRYINREG": ("DSP_ALU",), "CARRYINSELREG": ("DSP_ALU",),
    "USE_SIMD": ("DSP_ALU",), "USE_WIDEXOR": ("DSP_ALU",),
    "XORSIMD": ("DSP_ALU",), "RND": ("DSP_ALU",),
    "PREG": ("DSP_OUTPUT",),
    "USE_PATTERN_DETECT": ("DSP_OUTPUT",),
    "SEL_PATTERN": ("DSP_OUTPUT",), "SEL_MASK": ("DSP_OUTPUT",),
    "AUTORESET_PATDET": ("DSP_OUTPUT",),
    "AUTORESET_PRIORITY": ("DSP_OUTPUT",),
    "PATTERN": ("DSP_OUTPUT",), "MASK": ("DSP_OUTPUT",),
    "IS_CLK_INVERTED": ("CLK", "DSP_ALU"),
    "IS_ALUMODE_INVERTED": ("DSP_ALU",),
    # the cfg dump groups INMODE inversion under DSP_PREADD_DATA; the
    # DB names it under DSP_ALU (DB-faithful emission family here,
    # cfg-side remap in CFG_TO_DB_FAMILY)
    "IS_INMODE_INVERTED": ("DSP_ALU",),
    "IS_OPMODE_INVERTED": ("DSP_ALU",),
    "IS_CARRYIN_INVERTED": ("CARRYIN",),
}
for _pin in ("RSTA", "RSTB", "RSTC", "RSTD", "RSTM", "RSTP",
             "RSTINMODE", "RSTCTRL", "RSTALLCARRYIN", "RSTALUMODE"):
    PARAM_FAMILY["IS_%s_INVERTED" % _pin] = (_pin,)

# The 46 cell parameters (unisim DSP48E2 surface = corpus property-dict
# surface).  NOTE: the feasibility study's prose says "39"; the true
# count on disk is 46 (LOC excluded — placement, not configuration).
DSP_PARAMS = (
    "ACASCREG", "ADREG", "ALUMODEREG", "AMULTSEL", "AREG",
    "AUTORESET_PATDET", "AUTORESET_PRIORITY", "A_INPUT", "BCASCREG",
    "BMULTSEL", "BREG", "B_INPUT", "CARRYINREG", "CARRYINSELREG",
    "CREG", "DREG", "INMODEREG", "IS_ALUMODE_INVERTED",
    "IS_CARRYIN_INVERTED", "IS_CLK_INVERTED", "IS_INMODE_INVERTED",
    "IS_OPMODE_INVERTED", "IS_RSTALLCARRYIN_INVERTED",
    "IS_RSTALUMODE_INVERTED", "IS_RSTA_INVERTED", "IS_RSTB_INVERTED",
    "IS_RSTCTRL_INVERTED", "IS_RSTC_INVERTED", "IS_RSTD_INVERTED",
    "IS_RSTINMODE_INVERTED", "IS_RSTM_INVERTED", "IS_RSTP_INVERTED",
    "MASK", "MREG", "OPMODEREG", "PATTERN", "PREADDINSEL", "PREG",
    "RND", "SEL_MASK", "SEL_PATTERN", "USE_MULT",
    "USE_PATTERN_DETECT", "USE_SIMD", "USE_WIDEXOR", "XORSIMD",
)

# Legal cross-product constraints.  The corpora randomise independently
# so illegal combos exist in the data; the mapper must refuse them and
# the model ($display+$finish at t=0) mirrors the same rules — this is
# the single source of truth shared by the golden-diff matrix and the
# repo tests (UNISIM DSP48E2.v attribute DRCs, 2020.1).
REG_CASC_PAIRS = {
    ("0", "0"), ("1", "1"), ("2", "1"), ("2", "2"),
}
# USE_SIMD vs USE_MULT (UG579 Table 3-3: TWO24/FOUR12 forbid the
# multiplier; ONE48 allows MULTIPLY/DYNAMIC/NONE).
SIMD_MULT = {
    ("ONE48", "MULTIPLY"), ("ONE48", "DYNAMIC"), ("ONE48", "NONE"),
    ("TWO24", "NONE"), ("FOUR12", "NONE"),
}


# unisim 2020.1 parameter defaults (DSP48E2.v `parameter ... = ...`
# lines, 2020-07-22 commit — identical to the fixture DEFAULT_VALUES,
# which mirror the prims default column).  Every missing key resolves
# to its default BEFORE the DRC rules evaluate, as unisim elaboration
# does.  The 15 vector IS_*_INVERTED params are omitted: their unisim
# defaults are all-zero sized constants and their full n-bit space is
# legal, so they can never contribute a violation.
UNISIM_DEFAULTS = {
    "ACASCREG": "1", "ADREG": "1", "ALUMODEREG": "1", "AMULTSEL": "A",
    "AREG": "1", "AUTORESET_PATDET": "NO_RESET",
    "AUTORESET_PRIORITY": "RESET", "A_INPUT": "DIRECT",
    "BCASCREG": "1", "BMULTSEL": "B", "BREG": "1", "B_INPUT": "DIRECT",
    "CARRYINREG": "1", "CARRYINSELREG": "1", "CREG": "1", "DREG": "1",
    "INMODEREG": "1", "MASK": "48'h3FFFFFFFFFFF", "MREG": "1",
    "OPMODEREG": "1", "PATTERN": "48'h000000000000",
    "PREADDINSEL": "A", "PREG": "1", "RND": "48'h000000000000",
    "SEL_MASK": "MASK", "SEL_PATTERN": "PATTERN",
    "USE_MULT": "MULTIPLY", "USE_PATTERN_DETECT": "NO_PATDET",
    "USE_SIMD": "ONE48", "USE_WIDEXOR": "FALSE",
    "XORSIMD": "XOR24_48_96",
}


def check_legality(params):
    """Violation list for one param dict.  Every missing key resolves
    to its unisim 2020.1 default (UNISIM_DEFAULTS) BEFORE the rules
    evaluate — unisim elaboration semantics — and values are compared
    as strings.  Empty list == legal cross-product member.
    Mirrors the unisim 2020.1 attribute DRCs exactly:
      - AREG/ACASCREG and BREG/BCASCREG pair rules
      - USE_MULT=NONE requires MREG=0
      - per-parameter legal value domains (FAMILIES tables)
    NOTE: SIMD_MULT and the OPMODEREG==CARRYINSELREG recommendation are
    gen_design.py flow rules, NOT unisim DRCs — kept out of this
    predicate on purpose (the model accepts them; see
    tests/test_gen_design_dsp.py for the flow-level checker)."""
    errs = []
    p = {k: str(v) for k, v in params.items()}
    for _name, _default in UNISIM_DEFAULTS.items():
        p.setdefault(_name, _default)

    def g(name):
        return p.get(name)

    if (g("AREG"), g("ACASCREG")) not in REG_CASC_PAIRS:
        errs.append("AREG/ACASCREG pair (%s,%s)" %
                    (g("AREG"), g("ACASCREG")))
    if (g("BREG"), g("BCASCREG")) not in REG_CASC_PAIRS:
        errs.append("BREG/BCASCREG pair (%s,%s)" %
                    (g("BREG"), g("BCASCREG")))
    if g("USE_MULT") == "NONE" and g("MREG") != "0":
        errs.append("USE_MULT=NONE requires MREG=0")
    # value domains via the family tables
    for name in DSP_PARAMS:
        if name not in p:
            continue
        doms = set()
        for fam in PARAM_FAMILY.get(name, ()):
            entry = FAMILIES.get(fam, {}).get(name)
            if entry is not None:
                doms.add(entry[1])
        for dom in doms:
            if dom is None:      # data register: any value
                continue
            if isinstance(dom, str) and dom.startswith("VECTOR"):
                continue          # n-bit vector: full space legal
            if p[name] not in [str(d) for d in dom]:
                errs.append("%s=%s not in %s" % (name, p[name], dom))
                break
    return errs


# --- cfg-dump family -> DB family remap (attribution findings) ------------
# The feature dump's ``cfg <site> <family> <feature>`` family column is
# the Vivado BEL-property grouping; the DB attributes some features to
# *site-level* families instead (per-site attribution, CONFIG_SURFACE
# §1/§5).  Verified against build/db-{small,union}/UltraScalePlus/
# segbits_dsp.db by tests/test_dsp48e2_model.py.
CFG_TO_DB_FAMILY = {}
for _pin in ("RSTA", "RSTB", "RSTC", "RSTD", "RSTM", "RSTP",
             "RSTINMODE", "RSTCTRL", "RSTALLCARRYIN", "RSTALUMODE"):
    CFG_TO_DB_FAMILY[("DSP_ALU", "IS_%s_INVERTED" % _pin)] = _pin
    CFG_TO_DB_FAMILY[("DSP_ALU", "%s_LEVEL" % _pin)] = _pin
CFG_TO_DB_FAMILY[("DSP_ALU", "CARRYIN_LEVEL")] = "CARRYIN"
CFG_TO_DB_FAMILY[("DSP_ALU", "IS_CARRYIN_INVERTED")] = "CARRYIN"
# The cfg dump groups INMODE inversion under DSP_PREADD_DATA; the DB
# names it under DSP_ALU (both spellings are in PARAM_FAMILY).
CFG_TO_DB_FAMILY[("DSP_PREADD_DATA", "IS_INMODE_INVERTED")] = "DSP_ALU"

# The single exercised pair the DB does not name today: EN_SCAN is
# always NO_SCAN in the corpora (generator gap, CONFIG_SURFACE §4) —
# no set/clear position was ever observed.
DB_UNNAMED_PAIRS = frozenset({"DSP_M_DATA.EN_SCAN"})

# Legal table options the DB does not name because no sampled site ever
# exercised them (the DB names observed positions only — the same class
# as DB_UNNAMED_PAIRS; corpus coverage would close them): 24 of the 27
# D-port VCC ties were observed, these three never were.
TABLE_DB_GAPS = frozenset({
    "DSP_PREADD_DATA.din3_VCC",
    "DSP_PREADD_DATA.din13_VCC",
    "DSP_PREADD_DATA.din23_VCC",
})

# --- Stage 2: low-model option surface (contract Stage 3 consumes) -----
# One option per DB feature, named <FAMILY>_<FEATURE> in the canonical
# raw-name form (ARCHITECTURE.md §3.3 — even where the prefix is
# redundant, e.g. RSTA_RSTA_LEVEL).  Five features the DB names under
# TWO families collapse to a single option each: the first PARAM_FAMILY
# spelling wins, and Stage-3 emission duplicates the FASM line for the
# second spelling from the one option (the DB names the same frame
# position under both families — one bit, two names).
OPTION_ALIASES = {
    ("DSP_M_DATA", "MREG"): ("DSP_ALU", "MREG"),
    ("DSP_PREADD_DATA", "USE_MULT"): ("DSP_MULTIPLIER", "USE_MULT"),
    ("DSP_PREADD_DATA", "AMULTSEL"): ("DSP_MULTIPLIER", "AMULTSEL"),
    ("DSP_PREADD_DATA", "BMULTSEL"): ("DSP_MULTIPLIER", "BMULTSEL"),
    ("DSP_ALU", "IS_CLK_INVERTED"): ("CLK", "IS_CLK_INVERTED"),
}


def option_name(family, feature):
    """Low-model option name for one DB (family, feature) pair, with
    the five dual-family spellings alias-resolved to their canonical
    option.  cfg-dump families resolve through CFG_TO_DB_FAMILY first
    (the DB attribution is the contract, not the cfg grouping)."""
    fam, feat = OPTION_ALIASES.get((family, feature), (family, feature))
    return "%s_%s" % (fam, feat)


# The complete option surface of models/dsp48e2/dsp48e2_low.v: every
# FAMILIES entry minus the five alias spellings (118 options).
# Placement-derived features are options too, in two classes:
#   - per-bit constant ties (din{0..26}_{VCC,GND}, cinsel{0,1,2}_{VCC,
#     GND}; domain TRUE/FALSE): ACTIVE configuration — a tied bit drives
#     its pin regardless of the routed value (fasm.cc write_const_pins
#     precedent); default FALSE = untied.
#   - reset/carry-in LEVEL observations (domain 0/1): INERT — an
#     observation of the pin polarity as placed (inverter-BEL or
#     routed net); the configurable part is IS_*_INVERTED, consumed
#     at the pin, so a second datapath effect would double-count;
#     exposed with the DB domain, no effect when set (flagged in
#     REPORT.md for the rung-6 audit).
# EN_SCAN is exposed-but-inert (DB_UNNAMED_PAIRS: always NO_SCAN in the
# corpora — a generator gap, not a DB gap).
LOW_OPTIONS = {}
for _fam, _table in FAMILIES.items():
    for _feat in _table:
        if (_fam, _feat) in OPTION_ALIASES:
            continue
        LOW_OPTIONS[option_name(_fam, _feat)] = (_fam, _feat)


def params_to_features(site, params):
    """Render one DSP48E2 cell's params as FASM feature lines.

    Stage 3 (emission + legality via check_legality + sorted-unique
    canonical lines per fasmnames contract).  Stubbed here by design:
    Stage 1 ships the tables + predicate only.
    """
    raise NotImplementedError("Stage 3: see docstring")


def features_to_params(lines):
    """Reverse map for the injectivity assertion (Stage 3, fused with
    the Stage-2 parity tests)."""
    raise NotImplementedError("Stage 3: see docstring")


if __name__ == "__main__":
    # smoke: table coverage vs the 46-param surface
    missing = [n for n in DSP_PARAMS
               if not any(n in FAMILIES.get(f, {})
                          for f in PARAM_FAMILY.get(n, ()))]
    print("params without a family-table entry:", missing or "none")