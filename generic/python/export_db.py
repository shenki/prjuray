#!/usr/bin/env python3
# Copyright 2020-2026 F4PGA Authors
# SPDX-License-Identifier: Apache-2.0
"""Export the generated database into database/generic/:

  database/generic/<arch>/segbits_<type>.db, segbits_opt_<type>.db,
      defaults_<type>.db, registers.db, registers.txt
  database/generic/<arch>/site_type_<type>.json, muxgroup_<type>.json,
      wire_intents.json (site-type / mux-group export, when it has
      been run)
  database/generic/<arch>/<die>/tilegrid.json
  database/generic/<arch>/<die>/<part>/package_pins.csv (package-pin
      export, when it has been run)
  database/generic/devices.json   device/part -> {arch, die}
"""
import argparse
import glob
import json
import os
import shutil

import dies as dieslib


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out',
                    default=os.path.join(dieslib.URAY_DIR, 'database',
                                         'generic'))
    args = ap.parse_args()
    src = dieslib.DB
    devices = {}
    for die in dieslib.load().values():
        tg = os.path.join(src, die.arch, die.name, 'tilegrid.json')
        if not os.path.exists(tg):
            print('no tilegrid for', die.name)
            continue
        dst = os.path.join(args.out, die.arch, die.name)
        os.makedirs(dst, exist_ok=True)
        shutil.copy(tg, os.path.join(dst, 'tilegrid.json'))
        for dev in die.devices:
            devices[dev] = dict(arch=die.arch, die=die.name)
        for part in die.parts:
            devices[part] = dict(arch=die.arch, die=die.name)
        # Package pins (export_packagepins.py): per part/package
        # <part>/package_pins.csv -- the prjxray-db per-device-
        # directory layout nested under the die directories (the old
        # prjuray-db US+ precedent).  Absent when the export was not
        # run for this architecture.
        pinsrc = os.path.join(src, die.arch, 'packagepins')
        for part in die.parts:
            p = os.path.join(pinsrc, part + '.csv')
            if os.path.exists(p):
                pd = os.path.join(dst, part)
                os.makedirs(pd, exist_ok=True)
                shutil.copy(p, os.path.join(pd, 'package_pins.csv'))
    for arch in ('Series7', 'UltraScale', 'UltraScalePlus'):
        d = os.path.join(src, arch)
        if not os.path.isdir(d):
            continue
        dst = os.path.join(args.out, arch)
        os.makedirs(dst, exist_ok=True)
        for pat in ('segbits_*.db', 'defaults_*.db', 'registers.db',
                    'registers.txt'):
            for f in glob.glob(os.path.join(d, pat)):
                shutil.copy(f, dst)
        # Tile connectivity (export_connectivity.py): arch-level
        # tile_type_*.json / tileconn.json and the per-die tileconn and
        # nextpnr-shape tilegrid adapter.
        conn = os.path.join(d, 'connectivity')
        if os.path.isdir(conn):
            for pat in ('tile_type_*.json', 'tileconn.json'):
                for f in glob.glob(os.path.join(conn, pat)):
                    shutil.copy(f, dst)
            for die in sorted(os.listdir(conn)):
                sub = os.path.join(conn, die)
                dst_die = os.path.join(dst, die)
                if not os.path.isdir(sub) or not os.path.isdir(dst_die):
                    continue
                for f in glob.glob(os.path.join(sub, '*.json')):
                    shutil.copy(f, dst_die)
        # Site types / BEL definitions (export_sitetypes.py) and mux
        # groups (export_muxgroups.py): arch-level site_type_*.json /
        # muxgroup_*.json (prjxray-db flat family layout) and the
        # wire_intents.json scaffold.
        sitestypes = os.path.join(d, 'sitetypes')
        if os.path.isdir(sitestypes):
            for pat in ('site_type_*.json', 'muxgroup_*.json',
                        'wire_intents.json'):
                for f in glob.glob(os.path.join(sitestypes, pat)):
                    shutil.copy(f, dst)
    with open(os.path.join(args.out, 'devices.json'), 'w') as f:
        json.dump(devices, f, indent=1, sort_keys=True)
    shutil.copy(os.path.join(dieslib.URAY_DIR, 'generic', 'README.md'),
                os.path.join(args.out, 'README.md'))
    print('exported', len(devices), 'devices/parts to', args.out)


if __name__ == '__main__':
    main()
