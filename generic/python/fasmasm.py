# Copyright 2020-2026 F4PGA Authors
# SPDX-License-Identifier: Apache-2.0
"""FASM assembly: FASM text -> feature bit assignments -> frames.

The assembly direction of the FASM naming layer (docs/format/fasm.rst,
spec 5B) -- the inverse of bit2fasm's decode path:

* ``FrameMap``: the die's tilegrid regions in the flow's bit-id space
  ((frame index * words + word) * 32 + bit, the designdata.DieFrames
  convention).  A region's frames are consecutive minors of its frame
  column (the model mkdb / RegionMap / bit2fasm's PublishedCollector
  all assume), so a region's frame j sits at ``base + j``; the frame
  order is synthesized from the region bases.
* ``Assembler``: FASM lines -> DB feature keys (unknown tiles and
  features batch-collected -- prjxray's missing_features pattern) ->
  per-bit assignments, with the US+ semantics the format chapter
  specifies:
  - the ``[i]=0`` caveat: a line whose reconstruction is a DB feature
    name resolves as that KEY even with an explicit 0 value (a parsed
    address+value that came from a DB name is name text, not FASM
    value semantics); an explicit 0 that is no DB name is the FASM
    no-op (counted, never silent);
  - ``[a:b]=value`` range sugar expands per bit -- value bit k belongs
    to address lo+k (chipsalliance/fasm canonical_features' rule); a
    value-less range enables only its lowest address (the library's
    rule for value 1);
  - defaults materialization with the every-owner rule for shared
    regions (bit2fasm --skip-defaults' accounting: a default bit
    materializes only when EVERY owning region lists it) and
    defaults-aware conflicts (spec 7-Q9: feature-set > feature-clear >
    default; a conflict is two FEATURES disagreeing on a physical bit
    -- the issue #24 rule: defaults lose to any feature);
  - the required-bits sidecar as a defaults-like layer below features.
* ``read_fasm_file`` / ``load_required_bits``: the input layers
  (fasmnames; ``--standard`` unescapes first).
* ``Assembler.census`` / ``Assembler.raw_ownership`` /
  ``check_baseline``: the G5-3/G5-4 gate support -- exact per-region
  set equality, baseline coverage, and the two visibility counters
  (sidecar bits outside every region; shared bits default for some
  owners only -- the every-owner loss class of DB refreshes).

Standard library + numpy, like the rest of the flow.
"""
import collections
import os

import numpy as np

import bitstream
import check
import fasmnames
import regionmap

# The minor-field widths of the FAR layouts (bitstream.far_fields): a
# region's frames are consecutive minors, so minor+frames must not
# overflow the field (no FAR carry) -- bit2fasm's same check.
MINOR_LIMIT = {'Series7': 128, 'UltraScale': 128, 'UltraScalePlus': 256}


def is_bit_name(name):
    """True for a regionmap relative bit name (``<frame>_<bit>``).

    >>> is_bit_name('13_007')
    True
    >>> is_bit_name('BOUNCE_E_BLN_13_FT1->INODE_E_5_FT1')
    False
    """
    f, sep, b = name.partition('_')
    return bool(f) and bool(b) and sep and f.isdigit() and b.isdigit()


class FrameMap:
    """The die's tilegrid regions in the flow's bit-id space.

    >>> tiles = {'T_X0Y0': {'type': 'T',
    ...                     'bits': [{'base': '00000100', 'frames': 2,
    ...                              'offset': 8, 'nbits': 48}]}}
    >>> fm = FrameMap(tiles, 'UltraScalePlus')
    >>> fm.regions
    [('T_X0Y0', 'T', 0, 2, 8, 48)]
    >>> fm.code_to_gid(0, regionmap.name_code('00_003'))
    11
    >>> fm.gid_to_phys(11)
    (256, 0, 11)
    >>> fm.frame_addr(0, 1)
    257

    ``order`` (the frame list) is synthesized from the region bases:
    every frame address any region covers, sorted.  The global bit id
    of a region-relative code is then the flow's convention
    ((frame index * words + word) * 32 + bit), so the census and the
    baseline check speak the same ids as check.py / designdata."""

    def __init__(self, tiles, arch, order=None):
        self.arch = arch
        self.wpf = bitstream.ARCHES[arch]['words']
        self.nbf = self.wpf * 32
        bases = set()
        for t in tiles.values():
            for r in t['bits']:
                base = int(r['base'], 16)
                bases.update(range(base, base + r['frames']))
        limit = MINOR_LIMIT[arch]
        broken = []
        for name, t in tiles.items():
            for r in t['bits']:
                base = int(r['base'], 16)
                _b, _h, _row, _col, minor = \
                    bitstream.far_fields(arch, base)
                if minor + r['frames'] > limit:
                    broken.append(f'{name}: {r["frames"]} frames from '
                                  f'minor {minor} exceed the '
                                  f'{limit}-value minor field')
        if broken:
            raise SystemExit('error: region frame run overflows the FAR '
                             'minor field: ' + broken[0] +
                             (f' ({len(broken)} region(s))'
                              if len(broken) > 1 else ''))
        if order is None:
            order = sorted(bases)
        # Only the region BASE frames need to be in the order (the
        # mkdb.Collector / bit2fasm PublishedCollector rule): a
        # region's frame j is frame fi+j of the order -- contiguous in
        # index space, and base+j when the order is synthesized or a
        # full device frame list.
        #
        # 5C note: a RESTRICTED (ROI) frame order will trip this check
        # unless it keeps every region's base frame.  Relax it there
        # deliberately through the `order` parameter (the injection
        # point) -- a partial order must still be self-consistent for
        # the gid arithmetic, so the relaxation belongs to 5C, not a
        # weakening of this guard.
        missing = sorted({int(r['base'], 16) for t in tiles.values()
                          for r in t['bits']}
                         - {int(f) for f in order})
        if missing:
            raise SystemExit('error: the frame order does not carry the '
                             f'base frame of {len(missing)} tile '
                             'region(s), e.g. '
                             + ', '.join(f'{m:08x}' for m in missing[:5]))
        self.order = [int(f) for f in order]
        self.findex = {f: i for i, f in enumerate(self.order)}
        self.regions = []
        for name, t in tiles.items():
            for r in t['bits']:
                self.regions.append(
                    (name, t['type'], self.findex[int(r['base'], 16)],
                     r['frames'], r['offset'], r['nbits']))
        self.tile_regions = collections.defaultdict(list)
        for i, r in enumerate(self.regions):
            self.tile_regions[r[0]].append(i)
        seen = {}
        self.rk = []  # region index within the tile (the DB's k)
        for i, r in enumerate(self.regions):
            self.rk.append(seen.get(r[0], 0))
            seen[r[0]] = self.rk[-1] + 1
        self.rmap = regionmap.RegionMap(self.regions, self.nbf)

    def frame_addr(self, i, j):
        """The frame address of frame j of region i (base + j)."""
        return self.order[self.regions[i][2] + j]

    def code_to_gid(self, i, code):
        """Global bit id of region i's region-relative code.

        The code's bit part is the offset from the region's first bit
        (mkdb/regionmap's naming), so the physical bit offset within
        the frame is ``offset + bit``."""
        f, o = divmod(int(code), regionmap.CODE_M)
        reg = self.regions[i]
        if f >= reg[3] or o >= reg[5]:
            raise SystemExit(
                f'error: feature bit {regionmap.code_name(code)} outside '
                f'region {reg[0]} ({reg[3]} frames x {reg[5]} bits) -- '
                'wrong region index?')
        off = reg[4] + o
        return ((reg[2] + f) * self.wpf + off // 32) * 32 + off % 32

    def gid_to_phys(self, gid):
        """(frame address, word, bit) of a global bit id."""
        cell, bit = divmod(int(gid), 32)
        fi, word = divmod(cell, self.wpf)
        return self.order[fi], word, bit

    def phys_to_gid(self, far, word, bit):
        """Global bit id of a physical bit; the frame must be in the
        die's frame order."""
        fi = self.findex.get(int(far))
        if fi is None:
            raise SystemExit(f'error: frame {int(far):08x} is not in the '
                             "die's frame order (stale sidecar?)")
        return (fi * self.wpf + int(word)) * 32 + int(bit)

    def region_gids(self, i):
        """The global bit ids of every bit of region i (numpy)."""
        reg = self.regions[i]
        f = np.arange(reg[3], dtype=np.int64)[:, None]
        o = np.arange(reg[4], reg[4] + reg[5], dtype=np.int64)[None, :]
        gid = ((reg[2] + f) * self.wpf + o // 32) * 32 + o % 32
        return gid.ravel()


class Assembler:
    """FASM lines -> bit assignments -> frames (the 5B core).

    Resolution of one line (``resolve``): the tile instance keys the
    tilegrid, the DB key is ``<tile type>.<tail>`` searched in the
    type's region files.  A line is resolved by RECONSTRUCTION: the
    as-written text first -- the DB's ``[i]=0`` zero-bit names are
    feature KEYS, so a parsed address+value that came from a DB name
    must not become a FASM no-op (fasm.rst's assembler caveat) -- then
    the value-less forms, then the per-bit expansions of a valued
    range.  Unknown tiles and features are batch-collected
    (``unknown_tiles`` / ``unknown_features``); ``conflicts`` collects
    the defaults-aware feature disagreements (spec 7-Q9).

    Assignments are physical (global bit ids): ``assign[gid]`` maps
    feature labels to 1 (set) / 0 (clear).  ``frames()`` materializes
    them: per bit, feature-set > feature-clear > default (every-owner
    filtered) / raw sidecar; ``census`` and ``check_baseline`` are the
    gate support."""

    def __init__(self, fmap, db, grid):
        self.fmap = fmap
        self.db = db
        self.grid = grid
        self.assign = {}    # gid -> {feature label: 1 set / 0 clear}
        self.raw = set()    # (far, word, bit) sidecar layer
        self.raw_clear = set()  # (far, word, bit) clear_bit annotations
        self.unknown_tiles = []
        self.unknown_features = []
        self.conflicts = []
        self.noops = 0
        self.annotated = 0  # unknown_bit / unowned_bit annotation bits
        self.resolved = []  # original feature-line texts (mux input)
        self.site_warnings = []
        self.partial = 0    # shared bits default for SOME owners only
        self.raw_own = ([], [], 0)  # (phantom, gap, owned) after frames()
        self._names = {}
        self._maxreg = {}
        self._inv = {}
        self._dflt = {}
        self._warned = set()
        self._final = {}    # set after frames(): gid -> (value, source)

    # -- resolution ----------------------------------------------------

    def max_regions(self, ttype):
        """How many region files of a tile type to search (the most
        regions any instance of the type has; published BRAM carries
        segbits_bram.db + segbits_bram.1.db)."""
        m = self._maxreg.get(ttype)
        if m is None:
            m = max([len(self.grid.entry(i).get('bits', ()))
                     for i in self.grid.instances_of(ttype)] or [1])
            self._maxreg[ttype] = max(1, m)
        return m

    def lookup(self, ttype, tail):
        """(region index k, pos, neg) of the DB key
        ``<ttype>.<tail>``, or None.  The pos/neg sets are the
        region-relative bit names of the feature."""
        key = f'{ttype}.{tail}'
        for k in range(self.max_regions(ttype)):
            names = self._names.get((ttype, k))
            if names is None:
                # first entry of a name wins, as the scan it replaces
                names = {}
                for name, pos, neg in self.db.get(ttype, k)[0]:
                    names.setdefault(name, (pos, neg))
                self._names[(ttype, k)] = names
            hit = names.get(key)
            if hit is not None:
                return (k,) + hit
        return None

    def defaults_of(self, ttype, k):
        """The default bit codes of a (tile type, region index), read
        straight from defaults_*.db -- materialization needs the
        defaults, not the feature vocabulary, and the segbits files of
        the big types are megabytes (the Database.get reading, same
        result)."""
        key = (ttype, k)
        d = self._dflt.get(key)
        if d is None:
            suffix = ttype.lower() + (f'.{k}' if k else '')
            path = os.path.join(self.db.dbdir, f'defaults_{suffix}.db')
            names = set()
            if os.path.exists(path):
                with open(path) as f:
                    names = {l.split()[0] for l in f if l.strip()}
            d = (np.unique(np.array(
                [regionmap.name_code(b) for b in names],
                dtype=np.int64)) if names
                else np.zeros(0, dtype=np.int64))
            self._dflt[key] = d
        return d

    def resolve(self, line):
        """Resolve one FASM line to assignments.  Returns True when
        the line enabled a feature (False: annotation/comment, FASM
        no-op, or collected as unknown -- unknowns are batched, not
        raised one by one).

        The value/address semantics are chipsalliance/fasm's
        (canonical_features / the textx parser's start-end mapping):

        * the as-written reconstruction (``emit_line``) is tried first
          and resolves the line ALONE -- the ``[i]=0`` caveat: a DB
          name with an embedded value (``COMMON_N_DESTS[0]=0``) is a
          feature KEY, so a parsed address+value that came from a DB
          name must not become a FASM no-op (fasm.rst's assembler
          caveat);
        * a value-less range then tries its lowest address (the
          library's rule for value 1: only bit 0 of the value is set);
        * a valued range is a CONJUNCTION: every 1-bit of the value is
          a feature of its own at address lo+k (value bit k <->
          address lo+k, the library's ``address - start`` rule), all
          must resolve, and the missing ones are reported with the
          line; a 0-bit applies the database's ``[lo+k]=0`` feature
          when there is one and is a no-op otherwise;
        * an explicit 0 that matches no DB name is the FASM no-op
          ("an explicit 0 has no effect on the bitstream output") --
          counted in ``noops``, never silent;
        * a value wider than its address is an error (the library
          asserts the same)."""
        if line.feature is None:
            return False
        text = line.feature
        inst, tail = fasmnames.split_feature(text)
        ttype = self.grid.type_of(inst)
        if ttype is None:
            self.unknown_tiles.append(text)
            return False
        hit = self.lookup(ttype, fasmnames.emit_line(
            fasmnames.FasmLine(tail, line.address, line.value)))
        if hit is not None:
            self.apply(inst, ttype, *hit, text)
            return True
        addr, value = line.address, line.value
        if addr is not None:
            lo, hi = min(addr), max(addr)
            width = hi - lo + 1
            if value is not None and value >= (1 << width):
                raise SystemExit(f'error: value {value} wider than the '
                                 f'{width}-bit address of {tail} '
                                 f'(must be < {1 << width})')
            if value is None:
                if hi > lo:
                    hit = self.lookup(ttype, f'{tail}[{lo}]')
                    if hit is not None:
                        self.apply(inst, ttype, *hit, text)
                        return True
            elif value:
                miss = []
                for k in range(width):
                    if not (value >> k) & 1:
                        # A 0 bit is a no-op unless the database names
                        # it: '<name>[i]=0' is a feature with bits.
                        hit = self.lookup(ttype, f'{tail}[{lo + k}]=0')
                        if hit is not None:
                            self.apply(inst, ttype, *hit, text)
                        continue
                    key = f'{tail}[{lo + k}]'
                    hit = self.lookup(ttype, key)
                    if hit is None:
                        miss.append(key)
                    else:
                        self.apply(inst, ttype, *hit, text)
                if miss:
                    self.unknown_features.append(
                        text + ' (missing ' + ', '.join(miss) + ')')
                    return False
                return True
        if value == 0:
            zero = []
            if addr is not None:
                zero = [h for h in (
                    self.lookup(ttype, f'{tail}[{a}]=0')
                    for a in range(min(addr), max(addr) + 1))
                    if h is not None]
            for hit in zero:
                self.apply(inst, ttype, *hit, text)
            if zero:
                return True
            self.noops += 1  # FASM: an explicit 0 has no effect
            return False
        self.unknown_features.append(text)
        return False

    def site_check(self, inst, ttype, tail, inventory):
        """Spec 7-Q5: a site key the inventory does not know is a
        WARNING, not a failure (segbits prove only exercised keys; the
        sitetype dump extends the inventory when given).  Warned once
        per (tile type, site key)."""
        site = tail.partition('.')[0]
        if not fasmnames.XY_RE.search(site):
            return
        inv = self._inv.get(ttype)
        if inv is None:  # scan the segbits files once per tile type
            inv = self._inv[ttype] = inventory(ttype)
        if site in inv:
            return
        key = (ttype, site)
        if key not in self._warned:
            self._warned.add(key)
            self.site_warnings.append(
                f'warning: site key {site} of {inst} ({ttype}) is not in '
                'the site-key inventory; assembling anyway (spec 7-Q5)')

    def apply(self, inst, ttype, k, pos, neg, label):
        """Assign a feature's bits in region k of the instance."""
        rlist = self.fmap.tile_regions[inst]
        if k >= len(rlist):
            raise SystemExit(f'error: feature {label} lives in region '
                             f'{k} of type {ttype}, but instance {inst} '
                             f'has {len(rlist)} region(s)')
        i = rlist[k]
        for bits, value in ((pos, 1), (neg, 0)):
            for b in sorted(bits):
                if not is_bit_name(b):
                    raise SystemExit(f'error: feature {label} has a bad '
                                     f'bit name {b!r} in the database')
                self.put(i, b, value, label)
        self.resolved.append(label)

    def put(self, i, bitname, value, label):
        """Record one bit assignment (gid-keyed), conflict-checked:
        two FEATURES disagreeing on a physical bit is a conflict
        (spec 7-Q9); defaults and the raw layer lose to any feature
        and never conflict."""
        code = regionmap.name_code(bitname)
        gid = self.fmap.code_to_gid(i, code)
        d = self.assign.setdefault(gid, {})
        prev = d.get(label)
        if prev is not None and prev != value:
            self.conflicts.append(
                f'{label} gives bit {bitname} of region {i} both values')
            d[label] = value
            return
        d[label] = value
        for other, v in d.items():
            if other != label and v != value:
                far, w, b = self.fmap.gid_to_phys(gid)
                self.conflicts.append(
                    f'{label} and {other} disagree on physical bit '
                    f'{far:08x}:{w}:{b} (bit {bitname} of region {i}, '
                    f'{self.fmap.regions[i][0]})')

    def run(self, lines, site_inventory=None):
        """Resolve every line.  ``site_inventory``: an optional
        callable tile type -> site-key inventory (the Q5 warning)."""
        for line in lines:
            if line.feature is not None and site_inventory is not None:
                inst, tail = fasmnames.split_feature(line.feature)
                ttype = self.grid.type_of(inst)
                if ttype is not None:
                    self.site_check(inst, ttype, tail, site_inventory)
            self.resolve(line)
            self.resolve_annotations(line)
        return self

    def resolve_annotations(self, line):
        """The bits a disassembly could not name, carried as
        annotations so that the round trip loses nothing:

        * ``unknown_bit="<tile>.<frame>_<bit>"`` (optionally with
          ``region="<k>"``, the region index within the tile; 0 when
          absent): an undocumented bit of a tile region;
        * ``unowned_bit="0x<far> <word> <bit>"``: a bit in no tile
          region;
        * ``clear_bit="0x<far> <word> <bit>"``: a bit the assembly of
          the other lines would set (a default, in practice) that is
          clear in the disassembled bitstream.

        The first two join the raw layer (``add_raw``): set unless a
        feature clears the bit.  A clear_bit clears a default or raw
        bit, and loses to a feature that sets it."""
        ann = dict(line.annotations or ())
        if 'unknown_bit' in ann:
            inst, _, bit = ann['unknown_bit'].rpartition('.')
            regs = self.fmap.tile_regions.get(inst)
            try:
                k = int(ann.get('region', 0))
                if not regs or not is_bit_name(bit) or k < 0:
                    raise IndexError
                i = regs[k]
            except (ValueError, IndexError):
                self.unknown_tiles.append(
                    f'{{unknown_bit="{ann["unknown_bit"]}"}}')
            else:
                gid = self.fmap.code_to_gid(i, regionmap.name_code(bit))
                self.add_raw(*self.fmap.gid_to_phys(gid))
                self.annotated += 1
        if 'unowned_bit' in ann:
            p = ann['unowned_bit'].split()
            try:
                far, word, bit = int(p[0], 16), int(p[1]), int(p[2])
                if len(p) != 3:
                    raise ValueError
            except (ValueError, IndexError):
                raise SystemExit('error: malformed annotation '
                                 f'unowned_bit="{ann["unowned_bit"]}"')
            self.add_raw(far, word, bit)
            self.annotated += 1
        if 'clear_bit' in ann:
            p = ann['clear_bit'].split()
            try:
                far, word, bit = int(p[0], 16), int(p[1]), int(p[2])
                if len(p) != 3:
                    raise ValueError
            except (ValueError, IndexError):
                raise SystemExit('error: malformed annotation '
                                 f'clear_bit="{ann["clear_bit"]}"')
            self.raw_clear.add((far, word, bit))
            self.annotated += 1

    def add_raw(self, far, word, bit):
        """Add a required-bits sidecar bit (the defaults-like layer
        below features)."""
        self.raw.add((int(far), int(word), int(bit)))

    # -- assembly -------------------------------------------------------

    def check_errors(self):
        """Batch-reported hard errors: unknown tiles/features and
        feature conflicts (the prjxray missing_features pattern)."""
        msgs = []
        if self.unknown_tiles:
            msgs.append(self._batch('unknown tile instance(s)',
                                    self.unknown_tiles))
        if self.unknown_features:
            msgs.append(self._batch('unknown feature line(s)',
                                    self.unknown_features))
        if self.conflicts:
            msgs.append(self._batch('conflicting feature assignment(s)',
                                    self.conflicts))
        if msgs:
            raise SystemExit('error: ' + '\n'.join(msgs))

    @staticmethod
    def _batch(what, items, cap=20):
        lines = [f'{len(items)} {what}:']
        for it in items[:cap]:
            lines.append(f'  {it}')
        if len(items) > cap:
            lines.append(f'  ... {len(items) - cap} more')
        return '\n'.join(lines)

    def final_values(self):
        """gid -> (value, source) for every candidate bit: feature
        assignments win; the raw sidecar and the every-owner-filtered
        defaults fill the rest.  The default accounting is
        bit2fasm --skip-defaults' every-owner rule, via the same
        RegionMap.pairs grouping."""
        wpf = self.fmap.wpf
        dgid = []
        for i, reg in enumerate(self.fmap.regions):
            d = self.defaults_of(reg[1], self.fmap.rk[i])
            if len(d):
                f, o = np.divmod(d.astype(np.int64), regionmap.CODE_M)
                off, fi = reg[4], reg[2]
                dgid.append(((fi + f) * wpf + (off + o) // 32) * 32
                            + (off + o) % 32)
        cand = [np.unique(np.array(sorted(self.assign), dtype=np.int64))
                if self.assign else np.zeros(0, dtype=np.int64)]
        if dgid:
            cand.append(np.unique(np.concatenate(dgid)))
        cand = np.unique(np.concatenate(cand))
        pos, reg, code = self.fmap.rmap.pairs(cand)
        final = {}
        for g, d in self.assign.items():
            final[g] = (1 if 1 in d.values() else 0, 'feature')
        if len(pos):
            kidx_of, keys = check.col_region_keys(self.fmap)
            kidx = kidx_of[reg]
            dflt = np.zeros(len(reg), dtype=bool)
            order = np.argsort(kidx, kind='stable')
            bounds = np.flatnonzero(np.diff(kidx[order])) + 1
            for grp in np.split(order, bounds):
                if not len(grp):
                    continue
                tt, k = keys[kidx[grp[0]]]
                dflt[grp] = np.isin(code[grp], self.defaults_of(tt, k))
            uq, inv = np.unique(pos, return_inverse=True)
            cnt = np.bincount(inv)
            hit = np.bincount(inv, weights=dflt)
            for p, d_ok in zip(uq.tolist(), (hit == cnt).tolist()):
                g = int(cand[p])
                if g not in final and d_ok:
                    final[g] = (1, 'default')
                # not every owner defaults it: no bit (the
                # every-owner rule leaves it alone)
            # The watch item (spec G5-2, DB refreshes): a shared bit
            # default for SOME owners only is blocked by the
            # every-owner rule here while disassembly documents it
            # (any-owner) -- the loss class -- unless a feature
            # re-materializes it.  Zero on every published die at 5B
            # review; counted, never silent.
            self.partial = sum(
                1 for p, h, c in zip(uq.tolist(), hit.tolist(),
                                     cnt.tolist())
                if 0 < h < c and int(cand[p]) not in self.assign)
        self._final = final
        return final

    def frames(self, sparse=False):
        """Materialize the frames: every region's defaults (minus
        feature-assigned bits, every-owner filtered for shared
        regions) plus the feature-set bits; the raw sidecar layer
        fills the rest and loses to any feature-assigned bit.
        ``--sparse`` keeps only frames with at least one set bit;
        the default zero-fills every frame of the frame order --
        the tilegrid coverage in published-DB mode, the full device
        frame list (padding/tileless rows included) in build-tree
        mode.  Returns (frames, report): frames is
        {frame address: numpy.uint32 words}."""
        self.check_errors()
        wpf = self.fmap.wpf
        final = self.final_values()
        self.raw_own = self.raw_ownership()
        frames = {}
        for g, (v, _src) in final.items():
            if not v:
                continue
            far, w, b = self.fmap.gid_to_phys(g)
            fr = frames.setdefault(far, np.zeros(wpf, dtype=np.uint32))
            fr[w] |= np.uint32(1 << b)
        assigned = set(self.assign)
        raw_n = 0
        for far, w, b in sorted(self.raw):
            fi = self.fmap.findex.get(far)
            if fi is not None and (fi * wpf + w) * 32 + b in assigned:
                continue  # a feature beats the raw layer
            fr = frames.setdefault(far, np.zeros(wpf, dtype=np.uint32))
            fr[w] |= np.uint32(1 << b)
            raw_n += 1
        for far, w, b in sorted(self.raw_clear):
            fi = self.fmap.findex.get(far)
            g = None if fi is None else (fi * wpf + w) * 32 + b
            if g is not None and final.get(g, (0, ''))[1] == 'feature' \
                    and final[g][0]:
                continue  # a feature that sets the bit wins
            if far in frames:
                frames[far][w] &= np.uint32(~(1 << b) & 0xFFFFFFFF)
        if not sparse:
            for far in self.fmap.order:
                frames.setdefault(far, np.zeros(wpf, dtype=np.uint32))
        report = collections.Counter()
        report['lines'] = len(set(self.resolved)) + self.noops
        report['features'] = len({lab for d in self.assign.values()
                                  for lab in d})
        report['bits_set'] = sum(1 for v, _s in final.values() if v)
        report['bits_cleared'] = sum(1 for v, _s in final.values()
                                     if not v)
        report['defaults'] = sum(1 for _v, s in final.values()
                                 if s == 'default')
        report['raw'] = raw_n
        report['noops'] = self.noops
        report['frames'] = len(frames)
        report['frames_nonzero'] = sum(1 for w in frames.values()
                                       if np.any(w))
        report['warnings'] = len(self.site_warnings)
        ph, gp, _own = self.raw_own
        report['raw_unowned'] = len(ph) + len(gp)
        report['defaults_partial'] = self.partial
        return frames, report

    def raw_ownership(self):
        """Classify the sidecar bits -- (phantom, gap, owned):
        'phantom' = the frame is not in the die's frame order (a
        stale sidecar, or a tileless-row baseline bit assembled in
        published-DB mode, whose synthesized order carries region
        frames only); 'gap' = the frame is in the order but no
        region's bit window covers it (a tileless offset inside a
        covered frame); 'owned' = some region owns it.  All are
        WRITTEN as-is (the sidecar is the only layer that can carry
        tileless-row baseline bits, and G5-3 needs them for residual
        0), but the census is per-region and blind to the first two
        classes -- they are REPORTED (frames() counts them), never
        silent."""
        phantom, gap, owned = [], [], 0
        gids, keep = [], []
        for far, w, b in sorted(self.raw):
            fi = self.fmap.findex.get(far)
            if fi is None:
                phantom.append((far, w, b))
            else:
                gids.append((fi * self.fmap.wpf + w) * 32 + b)
                keep.append((far, w, b))
        if gids:
            g = np.array(gids, dtype=np.int64)
            order = np.argsort(g)
            pos, _reg, _code = self.fmap.rmap.pairs(g[order])
            covered = {int(order[i]) for i in pos.tolist()}
            for i, loc in enumerate(keep):
                if i in covered:
                    owned += 1
                else:
                    gap.append(loc)
        return phantom, gap, owned

    def census(self, frames):
        """G5-4 support: the defaults materialization census -- exact
        per-region set equality.  Expected bits of a region: the final
        values (defaults ∖ assigned ∪ feature-set, every-owner
        filtered) plus the raw sidecar bits the region owns that no
        feature assigns; actual: the bits the frames dict carries for
        the region.  Returns (rows, totals): rows are (region idx,
        instance, type, k, n_expected, n_present, n_missing,
        n_extra); totals are (missing, extra) -- the gate's pass
        criterion is totals == (0, 0)."""
        final = self._final or self.final_values()
        wpf = self.fmap.wpf
        assigned = set(self.assign)
        # actual set bits per region (from the frames dict)
        setgids = []
        for far in sorted(frames):
            fi = self.fmap.findex.get(far)
            if fi is None:
                continue
            words = frames[far]
            for w in np.flatnonzero(words).tolist():
                word = int(words[w])
                cell = fi * wpf + w
                setgids.extend(cell * 32 + b for b in range(32)
                               if (word >> b) & 1)
        actual = collections.defaultdict(set)
        if setgids:
            pos, reg, _code = self.fmap.rmap.pairs(
                np.array(setgids, dtype=np.int64))
            for p, r in zip(pos.tolist(), reg.tolist()):
                actual[r].add(setgids[p])
        # raw sidecar bits per owning region (frame-index map)
        by_fi = collections.defaultdict(list)
        for i, reg in enumerate(self.fmap.regions):
            for j in range(reg[3]):
                by_fi[reg[2] + j].append(i)
        raw_by_region = collections.defaultdict(set)
        for far, w, b in self.raw:
            fi = self.fmap.findex.get(far)
            if fi is None:
                continue
            off = w * 32 + b
            gid = (fi * wpf + w) * 32 + b
            for i in by_fi.get(fi, ()):
                reg = self.fmap.regions[i]
                if 0 <= off - reg[4] < reg[5]:
                    raw_by_region[i].add(gid)
        rows = []
        tot_missing = tot_extra = 0
        for i, reg in enumerate(self.fmap.regions):
            e = {g for g in self.fmap.region_gids(i).tolist()
                 if final.get(g, (0,))[0]}
            e |= {g for g in raw_by_region.get(i, ()) if g not in assigned}
            a = actual.get(i, set())
            missing = e - a
            extra = a - e
            tot_missing += len(missing)
            tot_extra += len(extra)
            rows.append((i, reg[0], reg[1], self.fmap.rk[i],
                         len(e), len(e & a), len(missing), len(extra)))
        return rows, (tot_missing, tot_extra)


def read_fasm_file(path, standard=False):
    """FASM text -> fasmnames.FasmLine list (blank lines dropped;
    annotation/comment-only lines parse to feature=None and enable
    nothing).  ``standard``: the --standard escaped view -- every line
    is unescaped (fasmnames.unescape_name) before parsing."""
    lines = []
    with open(path) as f:
        for n, text in enumerate(f, 1):
            text = text.strip()
            if not text:
                continue
            if standard:
                text = fasmnames.unescape_name(text)
            try:
                line = fasmnames.parse_line(text)
            except ValueError as e:
                raise SystemExit(f'error: {path}:{n}: {e}')
            if line is not None:
                lines.append(line)
    return lines


def load_required_bits(path):
    """The raw-bits sidecar of the required_features export: one
    baseline bit per line that no database feature explains, as
    ``0x<far> <word> <bit>`` (the exact physical location -- honest
    for owned and unowned bits alike).  Returns [(far, word, bit)].

    >>> import tempfile, os
    >>> p = os.path.join(tempfile.mkdtemp(), 'r.txt')
    >>> _ = open(p, 'w').write('# comment\\n0x00000500 12 7\\n')
    >>> load_required_bits(p)
    [(1280, 12, 7)]
    """
    out = []
    with open(path) as f:
        for n, text in enumerate(f, 1):
            text = text.strip()
            if not text or text.startswith('#'):
                continue
            p = text.split()
            if len(p) != 3:
                raise SystemExit(f'error: {path}:{n}: expected '
                                 f'"0x<far> <word> <bit>", got {text!r}')
            try:
                out.append((int(p[0], 16), int(p[1]), int(p[2])))
            except ValueError:
                raise SystemExit(f'error: {path}:{n}: bad bit location '
                                 f'{text!r}')
    return out


def check_baseline(fmap, path, arch, frames):
    """G5-3 support: the baseline coverage accounting -- the set bits
    of a baseline .bit (ECC bits masked: container overhead, not
    configuration) not covered by the assembled frames.  Returns
    dict(n_base, n_covered, n_residual, residual) with residual the
    (far, word, bit) list (capped by the caller for reporting)."""
    _idcode, frames_b, _order = bitstream.frames_explicit(path, arch)
    far, word, bit = bitstream.set_bits(frames_b, arch)
    have = set()
    for addr, words in frames.items():
        for w in np.flatnonzero(words).tolist():
            word_bits = int(words[w])
            for b in range(32):
                if (word_bits >> b) & 1:
                    have.add((int(addr), w, b))
    base = set()
    for f, w, b in zip(far.tolist(), word.tolist(), bit.tolist()):
        if not bitstream.is_ecc_bit(arch, w, b):
            base.add((int(f), int(w), int(b)))
    covered = base & have
    residual = sorted(base - have)
    return dict(n_base=len(base), n_covered=len(covered),
                n_residual=len(residual), residual=residual)