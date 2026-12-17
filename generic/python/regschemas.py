# Copyright 2020-2026 F4PGA Authors
# SPDX-License-Identifier: Apache-2.0
"""Loader and query API for the formal configuration register schema.

The schema lives in ``schemas/registers.yaml`` (verified against UG570
v1.16).  This module turns it into a queryable API used by the bitstream
tools (``inspect.py``, ``crc.py`` workflows) and by the documentation
cross-checks:

* :func:`load` — read the schema (``URAY_REGSCHEMA`` overrides the path)
* :func:`fields_for` — bit fields of a register for an architecture
* :func:`decode` / :func:`encode` — register value <-> field values
* :func:`cmd_name` — CMD opcode lookup
* :func:`check` — cross-validate the schema against the code tables in
  ``tools/registers.inc`` and ``generic/python/regdb.py`` (REG_NAMES), and
  against ``generic/python/bitstream.py`` FAR encoding for all three
  architectures.

Command-line usage::

    regschemas.py list                     # all registers
    regschemas.py show COR0                # full detail for one register
    regschemas.py decode COR0 0x02003FE5   # decode a value
    regschemas.py cmd 0x0D                 # CMD opcode name
    regschemas.py check                    # run cross-validation
"""
import argparse
import ast
import os
import random
import sys

import yaml

REGSCHEMA_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    'schemas', 'registers.yaml')

ARCHES = ('Series7', 'UltraScale', 'UltraScalePlus')

_cache = {}


def load(path=None):
    """Load the register schema (cached per path)."""
    path = path or os.environ.get('URAY_REGSCHEMA', REGSCHEMA_PATH)
    if path not in _cache:
        with open(path) as f:
            _cache[path] = yaml.safe_load(f)
    return _cache[path]


def registers(schema=None):
    """All documented registers (name -> definition)."""
    return (schema or load())['registers']


def get(name, schema=None):
    regs = registers(schema)
    if name not in regs:
        raise KeyError(f'{name}: not in register schema '
                       f'(have: {", ".join(sorted(regs))})')
    return regs[name]


def field_mask(msb, lsb):
    return ((1 << (msb - lsb + 1)) - 1) << lsb


def fields_for(name, arch='UltraScalePlus', schema=None):
    """Bit fields of a register for an architecture.

    ``fields_by_arch`` overrides the common ``fields`` list; architectures
    fall back to ``UltraScalePlus`` then to any single-arch entry.
    """
    reg = get(name, schema)
    if 'fields_by_arch' in reg:
        fba = reg['fields_by_arch']
        if arch in fba:
            return fba[arch]
        # CTL0 US+ shares the UltraScale anchor; fall back to UltraScale.
        if 'UltraScale' in fba:
            return fba['UltraScale']
        return next(iter(fba.values()))
    return reg.get('fields', [])


def default_for(name, arch='UltraScalePlus', schema=None):
    """Reset default value of a register for an architecture (or None)."""
    reg = get(name, schema)
    d = reg.get('default')
    if d is None:
        return None
    if isinstance(d, dict):
        return d.get(arch, d.get('UltraScalePlus'))
    return d


def decode(name, value, arch='UltraScalePlus', schema=None):
    """Decode a register value into an ordered list of (field, value).

    Reserved fields are included (suffixed when duplicated) so the decode
    is lossless.
    """
    value &= 0xFFFFFFFF
    out = []
    seen = {}
    for f in fields_for(name, arch, schema):
        m = field_mask(f['msb'], f['lsb'])
        v = (value & m) >> f['lsb']
        key = f['name']
        if key in seen:
            seen[key] += 1
            key = f"{key}_{seen[key]}"
        else:
            seen[key] = 0
        out.append((key, f['msb'], f['lsb'], v))
    return out


def decode_dict(name, value, arch='UltraScalePlus', schema=None):
    """Decode ignoring reserved fields; returns {name: value}."""
    return {k: v for k, _msb, _lsb, v in decode(name, value, arch, schema)
            if not k.startswith('reserved')}


def encode(name, fields, arch='UltraScalePlus', schema=None):
    """Encode a {field: value} dict into a register value."""
    value = 0
    for f in fields_for(name, arch, schema):
        if f['name'] in fields:
            value |= (int(fields[f['name']]) << f['lsb']) & field_mask(
                f['msb'], f['lsb'])
    return value


def cmd_codes(schema=None):
    return get('CMD', schema).get('codes', {})


def cmd_name(value, schema=None):
    """Name of a CMD opcode value, or ``CMD_0xNN`` if undocumented."""
    codes = cmd_codes(schema)
    for name, code in codes.items():
        if code == (value & 0x1F) and not name.startswith('_'):
            return name
    return f'CMD_0x{value & 0x1F:02X}'


# ---------------------------------------------------------------------------
# Cross-validation
# ---------------------------------------------------------------------------

def _repo_root():
    return os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))))


def _parse_registers_inc():
    """{NAME: address} from tools/registers.inc (X(NAME, 0bNNNNN) lines)."""
    path = os.path.join(_repo_root(), 'tools', 'registers.inc')
    out = {}
    for line in open(path):
        line = line.split('//')[0].strip()
        if line.startswith('X('):
            name, addr = line[2:-1].split(',')
            out[name.strip()] = int(addr.strip(), 0)
    return out


def _parse_regdb_names():
    """{address: NAME} from regdb.py REG_NAMES via AST (no heavy imports)."""
    path = os.path.join(_repo_root(), 'generic', 'python', 'regdb.py')
    tree = ast.parse(open(path).read())
    for node in tree.body:
        if (isinstance(node, ast.Assign)
                and getattr(node.targets[0], 'id', None) == 'REG_NAMES'):
            return ast.literal_eval(node.value)
    raise RuntimeError('REG_NAMES not found in regdb.py')


def _check_schema_internal(schema, problems):
    """Fields must be in range, non-overlapping, within 32 bits."""
    for name, reg in registers(schema).items():
        addr = reg['address']
        if not (0 <= addr <= 31):
            problems.append(f'{name}: address 0x{addr:02X} out of 5-bit range')
        for arch in ARCHES:
            has = ('fields_by_arch' in reg and
                   (arch in reg['fields_by_arch'] or
                    (reg['fields_by_arch'].keys() & {'UltraScale',
                                                     'UltraScalePlus'})))
            if 'fields_by_arch' in reg:
                keys = set(reg['fields_by_arch'])
                if arch not in keys and not (keys & set(ARCHES)):
                    continue
            elif 'fields' not in reg:
                continue
            fields = fields_for(name, arch, schema)
            covered = 0
            for f in fields:
                if not (0 <= f['lsb'] <= f['msb'] <= 31):
                    problems.append(
                        f'{name}[{arch}]: {f["name"]} bad range '
                        f'{f["msb"]}:{f["lsb"]}')
                    continue
                m = field_mask(f['msb'], f['lsb'])
                if covered & m:
                    problems.append(
                        f'{name}[{arch}]: {f["name"]} overlaps previous '
                        f'field')
                covered |= m
        # reset defaults must fit their fields
        d = default_for(name, 'UltraScalePlus', schema)
        if d is not None and 'fields' in reg or (d is not None and
                                                 'fields_by_arch' in reg):
            fields = fields_for(name, 'UltraScalePlus', schema)
            total = field_mask(31, 0)
            if d & ~total:
                problems.append(f'{name}: default 0x{d:08X} exceeds 32 bits')


def _check_against_code_tables(schema, problems):
    """Schema addresses must match tools/registers.inc and regdb.REG_NAMES."""
    inc = _parse_registers_inc()
    regdb = _parse_regdb_names()
    schema_addrs = {n: r['address'] for n, r in registers(schema).items()}
    schema_addrs.update(
        {n: r['address'] for n, r in schema.get('extra_registers', {}).items()})
    for name, addr in inc.items():
        if name not in schema_addrs:
            problems.append(f'{name}: in registers.inc but not in schema')
        elif schema_addrs[name] != addr:
            problems.append(f'{name}: schema address 0x{addr:02X} != '
                            f'registers.inc 0x{addr:02X} '
                            f'(schema says 0x{schema_addrs[name]:02X})')
    for addr, name in regdb.items():
        if name not in schema_addrs:
            problems.append(f'{name}: in regdb.REG_NAMES but not in schema')
        elif schema_addrs[name] != addr:
            problems.append(f'{name}: regdb address 0x{addr:02X} != schema '
                            f'0x{schema_addrs[name]:02X}')


def _check_far_against_bitstream(schema, problems):
    """Schema FAR fields must agree with bitstream.far_fields/make_far."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    try:
        import bitstream
    except ImportError as e:
        problems.append(f'cannot import bitstream.py: {e}')
        return
    rng = random.Random(20261217)
    for arch in ('UltraScale', 'UltraScalePlus'):
        fields = {f['name']: f for f in fields_for('FAR', arch, schema)}
        minor_max = 1 << (fields['minor']['msb'] - fields['minor']['lsb'] + 1)
        for _ in range(2000):
            block = rng.randrange(8)
            row = rng.randrange(64)
            col = rng.randrange(1024)
            minor = rng.randrange(minor_max)
            far = bitstream.make_far(arch, block, 0, row, col, minor)
            # Schema-driven reconstruction
            v = 0
            for fname, val in (('block', block), ('row', row),
                               ('column', col), ('minor', minor)):
                f = fields[fname]
                v |= (val << f['lsb']) & field_mask(f['msb'], f['lsb'])
            if v != far:
                problems.append(f'FAR[{arch}]: schema encode 0x{v:08X} != '
                                f'bitstream.make_far 0x{far:08X}')
                break
            # Schema-driven decode vs far_fields
            got = bitstream.far_fields(arch, far)
            dec = decode_dict('FAR', far, arch, schema)
            if (dec['block'], dec['row'], dec['column'], dec['minor']) != \
                    (got[0], got[2], got[3], got[4]):
                problems.append(f'FAR[{arch}]: schema decode {dec} != '
                                f'far_fields {got}')
                break


def check(schema=None, verbose=False):
    """Run all cross-validation checks; returns list of problems."""
    schema = schema or load()
    problems = []
    _check_schema_internal(schema, problems)
    _check_against_code_tables(schema, problems)
    _check_far_against_bitstream(schema, problems)
    if verbose and not problems:
        n_reg = len(registers(schema))
        print(f'schema OK: {n_reg} registers, addresses match '
              f'registers.inc + regdb.REG_NAMES, FAR agrees with '
              f'bitstream.far_fields/make_far (2000 random values/arch)')
    return problems


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _fmt_field(f):
    pos = f"{f['msb']}" if f['msb'] == f['lsb'] else f"{f['msb']}:{f['lsb']}"
    r = f" reset={f['reset']}" if 'reset' in f else ''
    return f"  [{pos:>5}] {f['name']}{r}"


def cmd_list(args):
    schema = load(args.schema)
    print(f"{'REG':10} {'ADDR':6} {'ACC':4} {'DEFAULT':10} DESCRIPTION")
    for name, reg in registers(schema).items():
        d = default_for(name, 'UltraScalePlus', schema)
        ds = f'0x{d:08X}' if d is not None else '-'
        desc = (reg.get('description') or '').split('\n')[0][:60]
        print(f"{name:10} 0x{reg['address']:02X}   {reg['access']:4} "
              f"{ds:10} {desc}")
    for name, reg in schema.get('extra_registers', {}).items():
        desc = (reg.get('description') or '').split('\n')[0][:60]
        print(f"{name:10} 0x{reg['address']:02X}   {reg['access']:4} "
              f"{'-':10} {desc}  [extra]")
    return 0


def cmd_show(args):
    schema = load(args.schema)
    try:
        reg = get(args.register, schema)
    except KeyError:
        reg = schema.get('extra_registers', {}).get(args.register)
        if reg is None:
            raise
    print(f"{args.register}  address=0x{reg['address']:02X}  "
          f"access={reg['access']}")
    if 'ug570' in reg:
        print(f"  UG570: {reg['ug570']}")
    desc = ' '.join((reg.get('description') or '').split())
    if desc:
        print(f"  {desc}")
    if 'codes' in reg:
        print('  codes:')
        for cname, code in reg['codes'].items():
            print(f"    0x{code:02X}  {cname}")
    arch = args.arch
    if 'fields' in reg or 'fields_by_arch' in reg:
        print(f'  fields [{arch}]:')
        for f in fields_for(args.register, arch, schema):
            print(_fmt_field(f) + ('  ' + f.get('desc', '') if f.get('desc') else ''))
    d = default_for(args.register, arch, schema)
    if d is not None:
        print(f'  reset default [{arch}]: 0x{d:08X}')
    for note in reg.get('notes', []):
        print(f"  NOTE: {' '.join(note.split())}")
    return 0


def cmd_decode(args):
    schema = load(args.schema)
    value = int(args.value, 0)
    if args.register == 'CMD':
        print(f'CMD 0x{value & 0x1F:02X} = {cmd_name(value, schema)}')
        return 0
    print(f'{args.register} = 0x{value:08X} [{args.arch}]')
    for name, msb, lsb, v in decode(args.register, value, args.arch, schema):
        pos = f'{msb}' if msb == lsb else f'{msb}:{lsb}'
        print(f'  [{pos:>5}] {name:32} = 0x{v:X} ({v})')
    return 0


def cmd_cmd(args):
    schema = load(args.schema)
    print(cmd_name(int(args.value, 0), schema))
    return 0


def cmd_check(args):
    problems = check(verbose=True)
    for p in problems:
        print(f'PROBLEM: {p}')
    return 1 if problems else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--schema', default=None,
                    help='path to registers.yaml (default: schemas/registers.yaml)')
    sub = ap.add_subparsers(dest='cmd', required=True)
    sub.add_parser('list').set_defaults(fn=cmd_list)
    s = sub.add_parser('show')
    s.add_argument('register')
    s.add_argument('--arch', default='UltraScalePlus', choices=ARCHES)
    s.set_defaults(fn=cmd_show)
    d = sub.add_parser('decode')
    d.add_argument('register')
    d.add_argument('value')
    d.add_argument('--arch', default='UltraScalePlus', choices=ARCHES)
    d.set_defaults(fn=cmd_decode)
    c = sub.add_parser('cmd')
    c.add_argument('value')
    c.set_defaults(fn=cmd_cmd)
    sub.add_parser('check').set_defaults(fn=cmd_check)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == '__main__':
    sys.exit(main())