#!/usr/bin/env python3
"""Generate a ready-to-review YAML snippet for the 'move' candidates and a proposed copy of the job group.

Outputs (docs/):
  proposed-agama-scenarios.yaml          new anchors/parents + scenarios to append to the agama-installer product
  data/opensuse_tumbleweed.proposed.yaml copy of job_groups/opensuse_tumbleweed.yaml with the moves applied
                                         (nothing under job_groups/ is modified)
"""
import json, os, re

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, '..', 'job_groups', 'opensuse_tumbleweed.yaml')
PRODUCT = {'DVD': 'opensuse-Tumbleweed-DVD-x86_64', 'NET': 'opensuse-Tumbleweed-NET-x86_64'}
AGAMA = 'opensuse-Tumbleweed-agama-installer-x86_64'

ANCHORS = {
    'create_hdd_agama_textmode': 'agama_textmode_recycled_testsuite',
    'create_hdd_agama_gnome': 'agama_gnome_recycled_testsuite',
    'create_hdd_agama_kde': 'agama_kde_recycled_testsuite',
    'create_hdd_agama_xfce': 'agama_xfce_recycled_testsuite',
    'create_hdd_agama_minimalx': 'agama_minimalx_recycled_testsuite',
    'create_hdd_agama_textmode_apparmor': 'agama_textmode_apparmor_recycled_testsuite',
    'create_hdd_agama_gnome_apparmor': 'agama_gnome_apparmor_recycled_testsuite',
}
NEW_ANCHORS = '''\
# --- NEW anchors (proposal) -------------------------------------------------
.agama_xfce_recycled_testsuite: &agama_xfce_recycled_testsuite
  BOOT_HDD_IMAGE: '1'
  NOAUTOLOGIN: '1'
  HDD_1: '%DISTRI%-%VERSION%-%ARCH%-%BUILD%-%DESKTOP%-agama@%MACHINE%.qcow2'
  UEFI_PFLASH_VARS: '%DISTRI%-%VERSION%-%ARCH%-%BUILD%-%DESKTOP%-agama@%MACHINE%-uefi-vars.qcow2'
  START_AFTER_TEST: 'create_hdd_agama_xfce'

.agama_minimalx_recycled_testsuite: &agama_minimalx_recycled_testsuite
  BOOT_HDD_IMAGE: '1'
  NOAUTOLOGIN: '1'
  HDD_1: '%DISTRI%-%VERSION%-%ARCH%-%BUILD%-%DESKTOP%-agama@%MACHINE%.qcow2'
  UEFI_PFLASH_VARS: '%DISTRI%-%VERSION%-%ARCH%-%BUILD%-%DESKTOP%-agama@%MACHINE%-uefi-vars.qcow2'
  START_AFTER_TEST: 'create_hdd_agama_minimalx'

.agama_textmode_apparmor_recycled_testsuite: &agama_textmode_apparmor_recycled_testsuite
  BOOT_HDD_IMAGE: '1'
  HDD_1: '%DISTRI%-%VERSION%-%ARCH%-%BUILD%-%DESKTOP%-apparmor-agama@%MACHINE%.qcow2'
  UEFI_PFLASH_VARS: '%DISTRI%-%VERSION%-%ARCH%-%BUILD%-%DESKTOP%-apparmor-agama@%MACHINE%-uefi-vars.qcow2'
  START_AFTER_TEST: 'create_hdd_agama_textmode_apparmor'

.agama_gnome_apparmor_recycled_testsuite: &agama_gnome_apparmor_recycled_testsuite
  BOOT_HDD_IMAGE: '1'
  NOAUTOLOGIN: '1'
  HDD_1: '%DISTRI%-%VERSION%-%ARCH%-%BUILD%-%DESKTOP%-apparmor-agama@%MACHINE%.qcow2'
  UEFI_PFLASH_VARS: '%DISTRI%-%VERSION%-%ARCH%-%BUILD%-%DESKTOP%-apparmor-agama@%MACHINE%-uefi-vars.qcow2'
  START_AFTER_TEST: 'create_hdd_agama_gnome_apparmor'
'''
# agama_auto/opensuse/apparmor*.jsonnet do not exist yet in os-autoinst-distri-opensuse
NEW_PARENTS = '''\
      # --- NEW parents (proposal; needs data/agama_auto/opensuse/apparmor*.jsonnet:
      #     software.patterns: ['apparmor'], bootloader.extraKernelParams: 'security=apparmor')
      - create_hdd_agama_textmode_apparmor:
          testsuite: create_hdd_agama_textmode
          machine: uefi-3G
          settings:
            INST_AUTO: agama_auto/opensuse/apparmor.jsonnet
            PUBLISH_HDD_1: '%DISTRI%-%VERSION%-%ARCH%-%BUILD%-%DESKTOP%-apparmor-agama@%MACHINE%.qcow2'
            PUBLISH_PFLASH_VARS: '%DISTRI%-%VERSION%-%ARCH%-%BUILD%-%DESKTOP%-apparmor-agama@%MACHINE%-uefi-vars.qcow2'
      - create_hdd_agama_gnome_apparmor:
          testsuite: create_hdd_agama_gnome
          machine: uefi-3G
          settings:
            INST_AUTO: agama_auto/opensuse/gnome_apparmor.jsonnet
            PUBLISH_HDD_1: '%DISTRI%-%VERSION%-%ARCH%-%BUILD%-%DESKTOP%-apparmor-agama@%MACHINE%.qcow2'
            PUBLISH_PFLASH_VARS: '%DISTRI%-%VERSION%-%ARCH%-%BUILD%-%DESKTOP%-apparmor-agama@%MACHINE%-uefi-vars.qcow2'
'''
APPARMOR_PARENT = {
    'create_hdd_textmode_apparmor': 'create_hdd_agama_textmode_apparmor',
    'create_hdd_gnome_apparmor': 'create_hdd_agama_gnome_apparmor',
}
FROM_ANCHOR = {'START_AFTER_TEST', 'HDD_1', 'UEFI_PFLASH_VARS', 'BOOT_HDD_IMAGE', 'NOAUTOLOGIN', '+QEMURAM'}
ENTRY = re.compile(r'^      - ([^\s:]+):?\s*$')


def product_section(lines, product):
    start = next(i for i, l in enumerate(lines) if l.rstrip() == f'    {product}:')
    end = next((i for i in range(start + 1, len(lines))
                if re.match(r'^    \S', lines[i]) or re.match(r'^  \S', lines[i]) or re.match(r'^\S', lines[i])), len(lines))
    return start, end


def entries(lines, start, end):
    """yield (name, first_line_idx, end_idx) for every scenario entry in a product section"""
    idx = [i for i in range(start + 1, end) if ENTRY.match(lines[i])]
    for n, i in enumerate(idx):
        stop = idx[n + 1] if n + 1 < len(idx) else end
        while stop > i + 1 and not lines[stop - 1].strip():
            stop -= 1
        yield ENTRY.match(lines[i]).group(1), i, stop


def rewrite(name, block, target, machine, chained, extra=()):
    """block: list of lines of one scenario entry; returns rewritten lines"""
    out = [f'      - {name}:']
    body = block[1:]
    props, settings, in_settings, sanchor = [], [], False, ''
    for l in body:
        if re.match(r'^          \S', l):
            sm = re.match(r'^\s*settings:\s*(&\S+)?\s*$', l)
            in_settings = bool(sm)
            if sm and sm.group(1):
                sanchor = ' ' + sm.group(1)
            if not in_settings and not l.strip().startswith('machine:'):
                props.append(l)
            continue
        (settings if in_settings else props).append(l)
    anchor = ANCHORS.get(target)
    new_settings, merged = [], False
    skip_cont = False
    for l in settings:
        m = re.match(r'^            ([^\s:]+):\s*(.*)$', l)
        if not m:
            if not skip_cont:
                new_settings.append(l)
            continue
        skip_cont = False
        key, val = m.groups()
        if key == '<<' and anchor and not chained:
            new_settings.insert(0, f'            <<: [*{anchor}, {val}]')
            merged = True
            continue
        if key in FROM_ANCHOR and anchor and not chained:
            skip_cont = True
            continue
        if key in ('START_AFTER_TEST', 'PARALLEL_WITH') and '@' in val:
            l = re.sub(r'@[\w-]+', '@' + machine, l)
        new_settings.append(l)
    if anchor and not chained and not merged:
        new_settings.insert(0, f'            <<: *{anchor}')
    new_settings[1 if anchor and not chained else 0:0] = list(extra)
    out += props
    out.append(f'          machine: {machine}')
    if new_settings:
        out.append('          settings:' + sanchor)
        out += new_settings
    return out


def main():
    cls = {r['name']: r for r in json.load(open(f'{HERE}/data/classification.json'))}
    movers = [r for r in cls.values() if r['category'] == 'move']
    lines = open(SRC).read().split('\n')
    orig = yaml.safe_load(open(SRC))['scenarios']['x86_64']
    tpl = json.load(open(os.path.join(HERE, '..', 'opensuse-tumbleweed-templates.json')))
    ts_settings = {t['name']: {x['key']: x['value'] for x in t['settings']} for t in tpl['TestSuites']}

    def effective(product, name):
        for e in orig[product]:
            if isinstance(e, dict) and name in e:
                v = e[name] or {}
                ts = v.get('testsuite', name) or name
                return {**ts_settings.get(ts, {}), **(v.get('settings') or {})}
        return dict(ts_settings.get(name, {}))

    snippet, remove = [], []
    for fl, product in PRODUCT.items():
        s, e = product_section(lines, product)
        seen = set()
        for name, i, j in entries(lines, s, e):
            r = cls.get(name)
            if not r or r['category'] != 'move' or fl not in r['flavors']:
                continue
            remove.append((i, j))
            if name in seen:
                continue
            seen.add(name)
            root = r['root']
            target = APPARMOR_PARENT.get(root) or {
                'create_hdd_textmode': 'create_hdd_agama_textmode', 'create_hdd_textmode_uefi': 'create_hdd_agama_textmode',
                'create_hdd_gnome': 'create_hdd_agama_gnome', 'create_hdd_gnome-wayland': 'create_hdd_agama_gnome',
                'create_hdd_kde': 'create_hdd_agama_kde', 'create_hdd_xfce': 'create_hdd_agama_xfce',
                'create_hdd_minimalx': 'create_hdd_agama_minimalx'}.get(root)
            machine = '64bit-3G' if target == 'create_hdd_agama_minimalx' else ('uefi-3G' if target else r['machines'][0])
            chained = len(r['chain']) > 1
            eff = effective(product, name)
            extra = []
            ram = eff.get('+QEMURAM') or eff.get('QEMURAM')
            if target == 'create_hdd_agama_textmode' and not chained and ram and ram != '1536':
                # the textmode anchor forces +QEMURAM: 1536, keep the RAM the test had on DVD/NET
                extra.append(f"            +QEMURAM: '{ram}'")
            sat = eff.get('START_AFTER_TEST', '')
            if chained and '@' in sat and not re.search(r'START_AFTER_TEST', '\n'.join(lines[i:j])):
                extra.append(f"            START_AFTER_TEST: '{sat.split('@')[0]}@{machine}'")
            snippet.append(f'      # from {product}: {r["proposal"]}')
            snippet += rewrite(name, lines[i:j], target, machine, chained, extra)

    header = ['# Proposed additions to the agama-installer product (generated by docs/make_snippet.py).',
              '# Remove the same entries from the DVD/NET products in the same change: several of them',
              '# publish HDDs whose names would otherwise clash within one BUILD.', '']
    open(f'{HERE}/proposed-agama-scenarios.yaml', 'w').write(
        '\n'.join(header) + NEW_ANCHORS + '\n' + f'scenarios:\n  x86_64:\n    {AGAMA}:\n' + NEW_PARENTS + '\n'.join(snippet) + '\n')

    # proposed full job group: drop moved entries from DVD/NET, append them to agama, add anchors
    prop = list(lines)
    for i, j in sorted(remove, reverse=True):
        del prop[i:j]
    s, e = product_section(prop, AGAMA)
    while not prop[e - 1].strip():
        e -= 1
    prop[e:e] = NEW_PARENTS.rstrip('\n').split('\n') + snippet
    anchor_at = next(i for i, l in enumerate(prop) if l.startswith('.textmode_recycled_testsuite'))
    prop[anchor_at:anchor_at] = NEW_ANCHORS.split('\n')
    open(f'{HERE}/data/opensuse_tumbleweed.proposed.yaml', 'w').write('\n'.join(prop))
    print(f'{len(movers)} movers, {len(remove)} scenario entries moved')


if __name__ == '__main__':
    main()
