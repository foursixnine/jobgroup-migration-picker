#!/usr/bin/env python3
"""
Agama Migration Picker Backend Server
Provides interactive API for reviewing, filtering, customizing, previewing, and applying
openQA testsuite migration decisions for opensuse_development.yaml and opensuse_tumbleweed.yaml.
"""
import argparse
import copy
import datetime
import difflib
import json
import os
import re
import signal
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlparse

import yaml

APP_DIR = os.path.dirname(os.path.abspath(__file__))
DOCS_DIR = os.environ.get('PICKER_DOCS_DIR', '/data/docs')
JOB_GROUPS_DIR = os.environ.get('PICKER_JOB_GROUPS_DIR', '/data/job_groups')
TEMPLATES_PATH = os.environ.get('PICKER_TEMPLATES_PATH', '/data/opensuse-tumbleweed-templates.json')

CLASSIFICATION_PATH = os.path.join(DOCS_DIR, 'data', 'classification.json')
SCHEDULES_PATH = os.path.join(DOCS_DIR, 'data', 'schedules.json')
TS_SETTINGS_PATH = os.path.join(DOCS_DIR, 'data', 'testsuite_settings.json')
DECISIONS_PATH = os.path.join(DOCS_DIR, 'data', 'user-decisions.json')
PROPOSED_YAML_PATH = os.path.join(DOCS_DIR, 'proposed-agama-scenarios.yaml')

DEV_YAML_PATH = os.path.join(JOB_GROUPS_DIR, 'opensuse_development.yaml')
TW_YAML_PATH = os.path.join(JOB_GROUPS_DIR, 'opensuse_tumbleweed.yaml')

ANCHOR_MAP = {
    'create_hdd_agama_textmode': '*agama_textmode_recycled_testsuite',
    'create_hdd_agama_gnome': '*agama_gnome_recycled_testsuite',
    'create_hdd_agama_kde': '*agama_kde_recycled_testsuite',
    'create_hdd_agama_xfce': '*agama_xfce_recycled_testsuite',
    'create_hdd_agama_minimalx': '*agama_minimalx_recycled_testsuite',
    'create_hdd_agama_textmode_apparmor': '*agama_textmode_apparmor_recycled_testsuite',
    'create_hdd_agama_gnome_apparmor': '*agama_gnome_apparmor_recycled_testsuite',
}

ROOT_TO_AGAMA_PARENT = {
    'create_hdd_textmode': 'create_hdd_agama_textmode',
    'create_hdd_textmode_uefi': 'create_hdd_agama_textmode',
    'create_hdd_gnome': 'create_hdd_agama_gnome',
    'create_hdd_gnome-wayland': 'create_hdd_agama_gnome',
    'create_hdd_kde': 'create_hdd_agama_kde',
    'create_hdd_xfce': 'create_hdd_agama_xfce',
    'create_hdd_minimalx': 'create_hdd_agama_minimalx',
    'create_hdd_tumbleweed': 'create_hdd_agama_gnome',
    'create_hdd_tumbleweed_kde': 'create_hdd_agama_kde',
    'create_hdd_textmode_apparmor': 'create_hdd_agama_textmode_apparmor',
    'create_hdd_gnome_apparmor': 'create_hdd_agama_gnome_apparmor',
    'create_hdd_gnome_libyui': 'create_hdd_agama_gnome',
}

YAST_HDD_TESTS = {
    'yast2_gui', 'yast2_ncurses', 'yast2_users', 'yast2_nfs_v4_client',
    'yast2_nfs_v4_server', 'yast2_ui_devel', 'yast2_apparmor',
    'create_hdd_gnome_libyui', 'virtualization',
    'update_tw2twnext_gnome', 'update_tw2twnext_kde',
    'zdup_in_x_tw2twnext_gnome', 'zdup_in_x_tw2twnext_kde',
    'zdup_tw2twnext_gnome', 'zdup_tw2twnext_kde',
}

APPARMOR_RISKY_TESTS = {
    'apparmor', 'apparmor_profile', 'security_audit',
    'create_hdd_agama_textmode_apparmor', 'create_hdd_agama_gnome_apparmor',
    'create_hdd_textmode_apparmor', 'create_hdd_gnome_apparmor',
    'container_host_docker_apparmor', 'container_host_docker_stable_apparmor',
    'container_host_podman_apparmor',
}

PUBLISHER_CLASH_TESTS = {
    'create_swtpm_hdd', 'create_swtpm_hdd_uefi', 'security_swtpm',
    'security_swtpm_uefi', 'security_build_nested_hdd', 'create_hdd_gnome_wicked',
}

CROSS_GROUP_TESTS = {
    'create_hdd_textmode', 'create_hdd_textmode_uefi',
}

FOREIGN_MULTI_TESTS = {
    'containers_tw_image_on_centos_host', 'containers_tw_image_on_ubuntu_host',
    'desktopapps-remote-desktop-xrdp-client1', 'desktopapps-remote-desktop-xrdp-server1',
    'desktopapps-remote-desktop-xrdp-client2', 'desktopapps-remote-desktop-xrdp-server2',
}

OFFLINE_CANDIDATE_TESTS = {
    'install_offline', 'external_iso', 'mediacheck', 'textmode_zypp_medianetwork',
    'repo_inst',
}

ENTRY_RE = re.compile(r'^(\s*)- ([^\s:]+)(:?\s*)$')
FROM_ANCHOR_KEYS = {'START_AFTER_TEST', 'HDD_1', 'UEFI_PFLASH_VARS', 'BOOT_HDD_IMAGE', 'NOAUTOLOGIN', '+QEMURAM'}


def load_ts_settings():
    if os.path.exists(TS_SETTINGS_PATH):
        try:
            with open(TS_SETTINGS_PATH, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception:
            pass
    if os.path.exists(TEMPLATES_PATH):
        try:
            with open(TEMPLATES_PATH, 'r', encoding='utf-8') as f:
                tpl = json.load(f)
            return {t['name']: {x['key']: x['value'] for x in t['settings']} for t in tpl.get('TestSuites', [])}
        except Exception:
            pass
    return {}


def load_schedules():
    if os.path.exists(SCHEDULES_PATH):
        try:
            with open(SCHEDULES_PATH, 'r', encoding='utf-8') as f:
                raw = json.load(f)
            by_test = {}
            for j in raw.values():
                t = j.get('test')
                if t and t not in by_test:
                    by_test[t] = j
            return by_test
        except Exception:
            pass
    return {}


def find_product_section(lines, product, arch='x86_64'):
    """Find (start_line_idx, end_line_idx) of a product block under scenarios.<arch>."""
    in_scenarios = False
    in_arch = False
    arch_header = f'  {arch}:'
    start = None
    prod_indent = None
    for idx, line in enumerate(lines):
        if re.match(r'^\S', line) and not line.startswith('#'):
            in_scenarios = (line.rstrip() == 'scenarios:')
            in_arch = False
            continue
        if not in_scenarios:
            continue
        if re.match(r'^  [a-zA-Z0-9_]+:\s*$', line):
            in_arch = (line.rstrip() == arch_header)
            continue
        if not in_arch:
            continue
        m = re.match(r'^(\s+)' + re.escape(product) + r':\s*$', line)
        if m:
            start = idx
            prod_indent = len(m.group(1))
            break
    if start is None:
        return None, None
    end = len(lines)
    for idx in range(start + 1, len(lines)):
        line = lines[idx]
        if not line.strip() or line.lstrip().startswith('#'):
            continue
        indent = len(line) - len(line.lstrip())
        if indent <= prod_indent and not line.lstrip().startswith('-'):
            end = idx
            break
    return start, end


def parse_product_entries(lines, product, arch='x86_64'):
    """Return list of dicts with name, start, end, raw_lines for each scenario in product."""
    start, end = find_product_section(lines, product, arch)
    if start is None:
        return []
    entry_indices = []
    for i in range(start + 1, end):
        m = ENTRY_RE.match(lines[i])
        if m and len(m.group(1)) in (4, 6):
            entry_indices.append((m.group(2), i))
    results = []
    for idx_pos, (name, line_start) in enumerate(entry_indices):
        line_end = entry_indices[idx_pos + 1][1] if idx_pos + 1 < len(entry_indices) else end
        actual_start = line_start
        while actual_start > start + 1 and lines[actual_start - 1].strip().startswith('# from '):
            actual_start -= 1
        actual_end = line_end
        while actual_end > line_start + 1 and (
            not lines[actual_end - 1].strip()
            or lines[actual_end - 1].strip().startswith('# from ')
            or lines[actual_end - 1].strip().startswith('###')
            or re.match(r'^#\s*\S', lines[actual_end - 1])
        ):
            actual_end -= 1
        results.append({
            'name': name,
            'comment_start': actual_start,
            'start': line_start,
            'end': actual_end,
            'raw_lines': lines[line_start:actual_end],
            'full_lines': lines[actual_start:actual_end],
        })
    return results


def generate_yaml_snippet(name, base_lines, target_flavor, target_anchor, machine, exclude_modules='', comment='', indent=6):
    """Generate a formatted YAML scenario snippet for the given parameters."""
    pad = ' ' * indent
    prop_pad = ' ' * (indent + 4)
    set_pad = ' ' * (indent + 6)

    if target_flavor == 'drop':
        return f"{pad}# [DROP] {name} — removed as redundant"

    out = []
    if comment:
        out.append(f"{pad}# {comment}")

    if not base_lines:
        out.append(f"{pad}- {name}:")
        if machine:
            out.append(f"{prop_pad}machine: {machine}")
        if (target_anchor and target_anchor != 'none') or exclude_modules:
            out.append(f"{prop_pad}settings:")
            if target_anchor and target_anchor != 'none':
                out.append(f"{set_pad}<<: {target_anchor}")
            if exclude_modules:
                out.append(f"{set_pad}EXCLUDE_MODULES: '{exclude_modules}'")
        return '\n'.join(out)

    first_line = base_lines[0].strip()
    if not first_line.endswith(':'):
        if target_flavor == 'keep-dvd-net' and (not target_anchor or target_anchor == 'none') and not exclude_modules:
            out.append(f"{pad}- {name}:")
            if machine:
                out.append(f"{prop_pad}machine: {machine}")
            return '\n'.join(out)

    out.append(f"{pad}- {name}:")
    props = []
    settings = []
    in_settings = False
    sanchor = ''
    alias_only = None

    for l in base_lines[1:]:
        stripped = l.strip()
        if not stripped:
            continue
        if re.match(r'^\*\S+$', stripped) and not in_settings:
            alias_only = stripped
            continue
        leading = len(l) - len(l.lstrip())
        sm = re.match(r'^\s*settings:\s*(&\S+)?\s*$', l)
        if sm:
            in_settings = True
            if sm.group(1):
                sanchor = ' ' + sm.group(1)
            continue
        if in_settings:
            if leading <= 10 and re.match(r'^\s*(testsuite|machine|priority|description):', l):
                in_settings = False
                if not stripped.startswith('machine:'):
                    props.append(f"{prop_pad}{stripped}")
            else:
                settings.append(stripped)
        else:
            if not stripped.startswith('machine:'):
                props.append(f"{prop_pad}{stripped}")

    for p in props:
        out.append(p)
    if machine:
        out.append(f"{prop_pad}machine: {machine}")

    use_anchor = target_anchor if (target_anchor and target_anchor != 'none') else None
    new_settings = []
    merged = False

    if alias_only and not settings:
        if use_anchor and use_anchor != alias_only:
            new_settings.append(f"{set_pad}<<: [{use_anchor}, {alias_only}]")
            merged = True
        else:
            new_settings.append(f"{set_pad}<<: {alias_only}")
            merged = True

    for s_line in settings:
        m = re.match(r'^([^\s:]+):\s*(.*)$', s_line)
        if not m:
            new_settings.append(f"{set_pad}{s_line}")
            continue
        k, v = m.groups()
        if k == 'EXCLUDE_MODULES' and exclude_modules:
            continue
        if k == '<<':
            if use_anchor:
                if v.startswith('['):
                    inner = v.strip('[]')
                    parts = [p.strip() for p in inner.split(',') if not p.strip().startswith('*agama_')]
                    if use_anchor not in parts:
                        parts.insert(0, use_anchor)
                    new_settings.insert(0, f"{set_pad}<<: [{', '.join(parts)}]")
                elif v.startswith('*agama_') or v == '*agama':
                    new_settings.insert(0, f"{set_pad}<<: {use_anchor}")
                else:
                    new_settings.insert(0, f"{set_pad}<<: [{use_anchor}, {v}]")
                merged = True
            else:
                new_settings.append(f"{set_pad}{s_line}")
            continue
        if use_anchor and use_anchor.startswith('*agama_') and k in FROM_ANCHOR_KEYS:
            continue
        if k in ('START_AFTER_TEST', 'PARALLEL_WITH') and '@' in v and machine:
            v = re.sub(r'@[\w-]+', '@' + machine, v)
            new_settings.append(f"{set_pad}{k}: {v}")
            continue
        new_settings.append(f"{set_pad}{s_line}")

    if use_anchor and not merged:
        new_settings.insert(0, f"{set_pad}<<: {use_anchor}")

    if exclude_modules:
        new_settings.append(f"{set_pad}EXCLUDE_MODULES: '{exclude_modules}'")

    if new_settings:
        out.append(f"{prop_pad}settings:{sanchor}")
        out.extend(new_settings)

    return '\n'.join(out)


def build_scenarios_dataset():
    with open(CLASSIFICATION_PATH, 'r', encoding='utf-8') as f:
        cls_list = json.load(f)
    cls_by_name = {r['name']: r for r in cls_list}

    with open(DEV_YAML_PATH, 'r', encoding='utf-8') as f:
        dev_lines = f.read().split('\n')
    with open(TW_YAML_PATH, 'r', encoding='utf-8') as f:
        tw_lines = f.read().split('\n')
    with open(PROPOSED_YAML_PATH, 'r', encoding='utf-8') as f:
        prop_lines = f.read().split('\n')

    ts_settings = load_ts_settings()
    sched_by_test = load_schedules()

    dev_dvd_entries = parse_product_entries(dev_lines, 'opensuse-Tumbleweed-DVD-x86_64')
    dev_agama_entries = parse_product_entries(dev_lines, 'opensuse-Tumbleweed-agama-installer-x86_64')
    dev_offline_entries = parse_product_entries(dev_lines, 'opensuse-Tumbleweed-offline-installer-x86_64')
    prop_agama_entries = parse_product_entries(prop_lines, 'opensuse-Tumbleweed-agama-installer-x86_64')
    tw_dvd_entries = parse_product_entries(tw_lines, 'opensuse-Tumbleweed-DVD-x86_64')
    tw_net_entries = parse_product_entries(tw_lines, 'opensuse-Tumbleweed-NET-x86_64')

    dev_dvd_map = {e['name']: e for e in dev_dvd_entries}
    dev_agama_map = {e['name']: e for e in dev_agama_entries}
    dev_offline_map = {e['name']: e for e in dev_offline_entries}
    prop_agama_map = {e['name']: e for e in prop_agama_entries}
    tw_dvd_map = {e['name']: e for e in tw_dvd_entries}
    tw_net_map = {e['name']: e for e in tw_net_entries}

    saved_decisions = {}
    if os.path.exists(DECISIONS_PATH):
        try:
            with open(DECISIONS_PATH, 'r', encoding='utf-8') as f:
                saved_data = json.load(f)
                saved_decisions = saved_data.get('decisions', {})
        except Exception:
            pass

    all_names = list(cls_by_name.keys())
    for e in dev_dvd_entries:
        if e['name'] not in cls_by_name and e['name'] not in all_names:
            all_names.append(e['name'])
    for name in ('create_hdd_agama_textmode_apparmor', 'create_hdd_agama_gnome_apparmor'):
        if name not in all_names:
            all_names.append(name)

    items = []
    for name in all_names:
        r = copy.deepcopy(cls_by_name.get(name, {}))
        in_dev_dvd = name in dev_dvd_map
        in_dev_agama = name in dev_agama_map
        in_dev_offline = name in dev_offline_map

        if not r:
            dev_e = dev_dvd_map.get(name) or dev_agama_map.get(name) or dev_offline_map.get(name)
            raw_block = dev_e['raw_lines'] if dev_e else []
            parsed_block = yaml.safe_load('\n'.join(raw_block)) if raw_block and '*' not in '\n'.join(raw_block) else None
            val = {}
            if isinstance(parsed_block, list) and parsed_block and isinstance(parsed_block[0], dict):
                val = parsed_block[0].get(name) or {}
            ts_name = val.get('testsuite', name) if isinstance(val, dict) and 'testsuite' in val else name
            base_s = ts_settings.get(ts_name, {}) if ts_name else {}
            raw_text = '\n'.join(raw_block)
            boot_hdd = ('BOOT_HDD_IMAGE' in raw_text) or ('*wicked' in raw_text) or (base_s.get('BOOT_HDD_IMAGE') == '1')
            publishes = ('PUBLISH_HDD_1' in raw_text) or ('PUBLISH_HDD_1' in base_s)
            parent = base_s.get('START_AFTER_TEST', '').split('@')[0]
            for line in raw_block:
                m_sat = re.search(r'START_AFTER_TEST:\s*[\'"]?([^\s\'"]+)', line)
                if m_sat:
                    parent = m_sat.group(1).split('@')[0]
                elif '*wicked' in line:
                    parent = 'create_hdd_textmode'
            if not parent and 'gnome@' in raw_text:
                parent = 'create_hdd_gnome'

            machine_val = 'uefi-3G' if in_dev_agama else 'uefi'
            for line in raw_block:
                m_mach = re.search(r'^\s*machine:\s*(\S+)', line)
                if m_mach:
                    machine_val = m_mach.group(1)

            if name in ('create_hdd_agama_textmode_apparmor', 'create_hdd_agama_gnome_apparmor'):
                cat = 'move'
                reason = 'Proposed new AppArmor parent image on agama-installer (requires data/agama_auto/opensuse/*apparmor.jsonnet upstream).'
                proposal = 'Keep on agama-installer only if upstream AppArmor jsonnet profile is added; otherwise disable until ready.'
            elif boot_hdd and parent in ROOT_TO_AGAMA_PARENT:
                cat = 'dev-dvd'
                target_p = ROOT_TO_AGAMA_PARENT[parent]
                reason = f'Staged in opensuse_development.yaml under DVD. Boots existing HDD ({parent}) with no YaST installer dependency.'
                proposal = f'Strong candidate to re-parent to {target_p} ({ANCHOR_MAP.get(target_p, "")}) on uefi-3G.'
            elif 'sdboot' in name or 'grub2-bls' in name or 'grub_bls' in name:
                cat = 'dev-dvd'
                reason = 'Bootloader-specific development test (systemd-boot / grub2-bls) in opensuse_development.yaml.'
                proposal = 'Keep on DVD or port to agama INST_AUTO bootloader profile.'
            elif 'upgrade_' in name:
                cat = 'blocked'
                reason = 'Legacy offline upgrade scenario in opensuse_development.yaml (Agama has no offline upgrade mode).'
                proposal = 'Keep on DVD or drop if obsolete.'
            else:
                cat = 'dev-dvd'
                reason = 'Development scenario currently under opensuse-Tumbleweed-DVD-x86_64 in opensuse_development.yaml.'
                proposal = 'Review whether to migrate to agama-installer or keep on DVD.'

            r = {
                'name': name,
                'flavors': ['DVD'] if in_dev_dvd else (['agama-installer'] if in_dev_agama else ['offline-installer']),
                'in_agama': in_dev_agama,
                'agama_job': None,
                'machines': [machine_val],
                'jobs': [],
                'parent': parent,
                'chain': [parent] if parent else [],
                'root': parent,
                'flags': {
                    'await_install': not boot_hdd,
                    'autoyast': 'autoyast' in name,
                    'yast_modules': ['yast2_samba'] if 'samba' in name else [],
                    'yast_name': 'yast' in name,
                    'boot_hdd': boot_hdd,
                    'upgrade': 'upgrade' in name,
                    'publishes': publishes,
                    'apparmor': 'apparmor' in name,
                    'install_flow': not boot_hdd,
                },
                'yaml_schedule': base_s.get('YAML_SCHEDULE', ''),
                'hdd': base_s.get('HDD_1', ''),
                'n_modules': 0,
                'cross_group': '',
                'category': cat,
                'reason': reason,
                'proposal': proposal,
                'notes': ['Present in job_groups/opensuse_development.yaml.'],
            }

        cat = r['category']
        flags = r.get('flags', {})
        risk_tags = []
        risk_level = 'safe-move'
        risk_explanation = ''
        needs_decision = False

        if name in OFFLINE_CANDIDATE_TESTS or in_dev_offline:
            risk_tags.append('offline-sut')
            if name == 'install_offline':
                risk_level = 'offline-sut'
                needs_decision = True
                risk_explanation = 'Uses OFFLINE_SUT=1 (requires full offline repository on ISO). Staged under opensuse-Tumbleweed-offline-installer-x86_64.'

        if name in YAST_HDD_TESTS or (cat == 'adapt' and (flags.get('boot_hdd') or r.get('root') in ('create_hdd_tumbleweed', 'create_hdd_tumbleweed_kde'))):
            risk_level = 'ambiguous-yast'
            risk_tags.append('ambiguous-yast')
            needs_decision = True
            ymods = ', '.join(flags.get('yast_modules') or ['libyui / YaST UI'])
            risk_explanation = (
                f"Ambiguous YaST/libyui HDD test ({ymods}). Boots an existing HDD image ({r.get('root') or r.get('parent')}), "
                f"so it CAN move to an Agama parent image. Choose whether to keep YaST modules, exclude them via EXCLUDE_MODULES, or keep on DVD/NET."
            )
        elif cat == 'adapt':
            risk_level = 'ambiguous-jsonnet'
            risk_tags.append('ambiguous-jsonnet')
            needs_decision = True
            risk_explanation = (
                "Installer-flow test driven by YaST installation modules. Moving to agama-installer requires an unattended "
                "INST_AUTO jsonnet profile or new Agama test parameters."
            )

        if name in APPARMOR_RISKY_TESTS or (cat == 'move' and ('apparmor' in r.get('root', '') or flags.get('apparmor'))):
            risk_level = 'high-risk'
            risk_tags.append('apparmor-missing-jsonnet')
            needs_decision = True
            risk_explanation = (
                "High Risk: Depends on AppArmor parent image or profile (agama_auto/opensuse/*apparmor.jsonnet), which does NOT exist "
                "upstream in os-autoinst-distri-opensuse yet (Tumbleweed defaults to SELinux)."
            )

        if name in PUBLISHER_CLASH_TESTS or (cat == 'move' and (flags.get('publishes') or len(r.get('chain', [])) > 1)):
            if risk_level == 'safe-move':
                risk_level = 'high-risk'
            risk_tags.append('publisher-clash')
            needs_decision = True
            clash_msg = (
                "Asset Clash / Chain Risk: Publishes or consumes an intermediate HDD image within the build. "
                "If staged in agama-installer without removing from DVD in the same BUILD group, published asset names can collide."
            )
            risk_explanation = (risk_explanation + ' ' + clash_msg).strip()

        if name in CROSS_GROUP_TESTS or r.get('cross_group'):
            if risk_level in ('safe-move', 'redundant'):
                risk_level = 'high-risk'
            risk_tags.append('cross-group-dep')
            needs_decision = True
            cg_msg = r.get('cross_group') or "Cross-group parent dependency: consumed by opensuse_tumbleweed_kernel.yaml."
            risk_explanation = (risk_explanation + ' ' + cg_msg).strip()

        if name in FOREIGN_MULTI_TESTS or (cat == 'move' and not r.get('root') and name not in ('create_hdd_agama_textmode_apparmor', 'create_hdd_agama_gnome_apparmor')):
            if risk_level == 'safe-move':
                risk_level = 'high-risk'
            risk_tags.append('foreign-multi-machine')
            needs_decision = True
            fm_msg = "Multi-machine / Foreign HDD test: runs on a non-Tumbleweed or Windows/CentOS/Ubuntu image or requires parallel tap workers."
            risk_explanation = (risk_explanation + ' ' + fm_msg).strip()

        if in_dev_dvd:
            risk_tags.append('dev-dvd')
            needs_decision = True
            if risk_level == 'safe-move' or cat == 'dev-dvd':
                risk_level = 'dev-dvd'
            dev_msg = "Currently remains under opensuse-Tumbleweed-DVD-x86_64 in job_groups/opensuse_development.yaml."
            risk_explanation = (risk_explanation + ' ' + dev_msg).strip()

        if not risk_explanation:
            if cat == 'move':
                risk_level = 'safe-move'
                risk_explanation = "Clean HDD-booting test with a ready Agama parent image and no YaST installer dependencies."
            elif cat == 'redundant':
                risk_level = 'redundant'
                risk_explanation = r.get('reason', 'Already covered on agama-installer.')
            elif cat == 'blocked':
                risk_level = 'blocked'
                risk_explanation = r.get('reason', 'Blocked by YaST/DVD-specific feature.')

        root = r.get('root') or r.get('parent') or ''
        agama_parent = ROOT_TO_AGAMA_PARENT.get(root, '')
        default_anchor = ANCHOR_MAP.get(agama_parent, 'none')
        if name == 'install_offline':
            default_anchor = '*agama'
        elif name.startswith('bci_'):
            default_anchor = '*bci'

        default_machine = 'uefi-3G'
        if agama_parent == 'create_hdd_agama_minimalx':
            default_machine = '64bit-3G'
        elif not agama_parent and r.get('machines'):
            default_machine = r['machines'][0] or 'uefi-3G'

        if in_dev_offline or name == 'install_offline':
            default_action = 'offline-installer'
        elif in_dev_agama:
            default_action = 'agama-installer'
        elif cat == 'redundant' and not in_dev_dvd:
            default_action = 'drop'
        else:
            default_action = 'keep-dvd-net'

        user_dec = saved_decisions.get(name, {})
        target_flavor = user_dec.get('target_flavor', default_action)
        target_anchor = user_dec.get('target_anchor', default_anchor)
        target_machine = user_dec.get('machine', default_machine)
        exclude_modules = user_dec.get('exclude_modules', '')

        base_entry = (
            dev_agama_map.get(name)
            or dev_offline_map.get(name)
            or prop_agama_map.get(name)
            or dev_dvd_map.get(name)
            or tw_dvd_map.get(name)
            or tw_net_map.get(name)
        )
        base_lines = base_entry['raw_lines'] if base_entry else []
        comment_str = f"from opensuse-Tumbleweed-{'/'.join(r.get('flavors', ['DVD']))}-x86_64: {r.get('proposal', '')}"
        yaml_snippet = generate_yaml_snippet(
            name=name,
            base_lines=base_lines,
            target_flavor=target_flavor,
            target_anchor=target_anchor,
            machine=target_machine,
            exclude_modules=exclude_modules,
            comment=comment_str,
        )

        sched_info = sched_by_test.get(name, {})
        scheduled_modules = sched_info.get('schedule', [])

        r.update({
            'in_dev_agama': in_dev_agama,
            'in_dev_offline': in_dev_offline,
            'in_dev_dvd': in_dev_dvd,
            'needs_decision': needs_decision,
            'risk_level': risk_level,
            'risk_tags': risk_tags,
            'risk_explanation': risk_explanation,
            'default_flavor': default_action,
            'default_anchor': default_anchor,
            'default_machine': default_machine,
            'target_flavor': target_flavor,
            'target_anchor': target_anchor,
            'target_machine': target_machine,
            'exclude_modules': exclude_modules,
            'agama_parent': agama_parent,
            'yaml_snippet': yaml_snippet,
            'scheduled_modules': scheduled_modules[:40],
        })
        items.append(r)

    risk_order = {
        'ambiguous-yast': 0,
        'high-risk': 1,
        'offline-sut': 2,
        'dev-dvd': 3,
        'ambiguous-jsonnet': 4,
        'safe-move': 5,
        'redundant': 6,
        'blocked': 7,
    }
    items.sort(key=lambda x: (risk_order.get(x['risk_level'], 9), x['name']))

    counts = {
        'total': len(items),
        'needs_decision': sum(1 for x in items if x['needs_decision']),
        'ambiguous_yast': sum(1 for x in items if 'ambiguous-yast' in x['risk_tags']),
        'ambiguous_jsonnet': sum(1 for x in items if 'ambiguous-jsonnet' in x['risk_tags']),
        'high_risk': sum(1 for x in items if x['risk_level'] == 'high-risk'),
        'apparmor_risk': sum(1 for x in items if 'apparmor-missing-jsonnet' in x['risk_tags']),
        'publisher_clash': sum(1 for x in items if 'publisher-clash' in x['risk_tags']),
        'dev_dvd': sum(1 for x in items if x['in_dev_dvd']),
        'in_dev_agama': sum(1 for x in items if x['in_dev_agama']),
        'in_dev_offline': sum(1 for x in items if x['in_dev_offline']),
        'safe_move': sum(1 for x in items if x['risk_level'] == 'safe-move'),
        'redundant': sum(1 for x in items if x['category'] == 'redundant'),
        'blocked': sum(1 for x in items if x['category'] == 'blocked'),
    }

    return {
        'status': 'ok',
        'build': '20261014',
        'counts': counts,
        'anchors': [
            '*agama_textmode_recycled_testsuite',
            '*agama_gnome_recycled_testsuite',
            '*agama_kde_recycled_testsuite',
            '*agama_xfce_recycled_testsuite',
            '*agama_minimalx_recycled_testsuite',
            '*agama_textmode_apparmor_recycled_testsuite',
            '*agama_gnome_apparmor_recycled_testsuite',
            '*agama',
            '*bci',
            'none',
        ],
        'machines': [
            'uefi-3G',
            '64bit-3G',
            'uefi',
            '64bit',
            '64bit_virtio',
            'uefi-staging-3G',
            '64bit_win',
            'uefi_win',
        ],
        'items': items,
    }


def compute_updated_dev_yaml(decisions_map):
    """Apply user decisions to opensuse_development.yaml and return (new_yaml_str, diff_str, snippet_str, summary, validation)."""
    with open(DEV_YAML_PATH, 'r', encoding='utf-8') as f:
        orig_text = f.read()
    lines = orig_text.split('\n')

    with open(TW_YAML_PATH, 'r', encoding='utf-8') as f:
        tw_lines = f.read().split('\n')
    with open(PROPOSED_YAML_PATH, 'r', encoding='utf-8') as f:
        prop_lines = f.read().split('\n')

    dev_dvd_entries = parse_product_entries(lines, 'opensuse-Tumbleweed-DVD-x86_64')
    dev_agama_entries = parse_product_entries(lines, 'opensuse-Tumbleweed-agama-installer-x86_64')
    dev_offline_entries = parse_product_entries(lines, 'opensuse-Tumbleweed-offline-installer-x86_64')
    prop_agama_map = {e['name']: e for e in parse_product_entries(prop_lines, 'opensuse-Tumbleweed-agama-installer-x86_64')}
    tw_dvd_map = {e['name']: e for e in parse_product_entries(tw_lines, 'opensuse-Tumbleweed-DVD-x86_64')}
    tw_net_map = {e['name']: e for e in parse_product_entries(tw_lines, 'opensuse-Tumbleweed-NET-x86_64')}

    dev_dvd_map = {e['name']: e for e in dev_dvd_entries}
    dev_agama_map = {e['name']: e for e in dev_agama_entries}
    dev_offline_map = {e['name']: e for e in dev_offline_entries}

    ranges_to_delete = []
    add_to_agama = []
    add_to_offline = []
    add_to_dvd = []
    changes_summary = []

    for name, dec in decisions_map.items():
        flavor = dec.get('target_flavor')
        anchor = dec.get('target_anchor', 'none')
        machine = dec.get('machine', 'uefi-3G')
        exclude_mods = dec.get('exclude_modules', '')

        in_dvd = name in dev_dvd_map
        in_agama = name in dev_agama_map
        in_offline = name in dev_offline_map

        base_entry = (
            dev_agama_map.get(name)
            or dev_offline_map.get(name)
            or prop_agama_map.get(name)
            or dev_dvd_map.get(name)
            or tw_dvd_map.get(name)
            or tw_net_map.get(name)
        )
        base_lines = base_entry['raw_lines'] if base_entry else []

        snippet_6 = generate_yaml_snippet(
            name=name,
            base_lines=base_lines,
            target_flavor=flavor,
            target_anchor=anchor,
            machine=machine,
            exclude_modules=exclude_mods,
            comment=f"Migration Picker decision: {flavor} ({anchor})",
            indent=6,
        )

        if flavor == 'agama-installer':
            if in_dvd:
                e = dev_dvd_map[name]
                raw_joined = '\n'.join(e['raw_lines'])
                if '&wicked_settings' not in raw_joined and '&wicked_no_tcpdump' not in raw_joined:
                    ranges_to_delete.append((e['comment_start'], e['end']))
            if in_offline:
                e = dev_offline_map[name]
                ranges_to_delete.append((e['comment_start'], e['end']))
            if not in_agama:
                add_to_agama.append(snippet_6)
                changes_summary.append({'name': name, 'action': 'add_to_agama', 'machine': machine, 'anchor': anchor})
            elif exclude_mods or dec.get('modified'):
                e = dev_agama_map[name]
                ranges_to_delete.append((e['comment_start'], e['end']))
                add_to_agama.append(snippet_6)
                changes_summary.append({'name': name, 'action': 'update_in_agama', 'machine': machine, 'anchor': anchor})

        elif flavor == 'offline-installer':
            if in_dvd:
                e = dev_dvd_map[name]
                raw_joined = '\n'.join(e['raw_lines'])
                if '&wicked_settings' not in raw_joined and '&wicked_no_tcpdump' not in raw_joined:
                    ranges_to_delete.append((e['comment_start'], e['end']))
            if in_agama:
                e = dev_agama_map[name]
                ranges_to_delete.append((e['comment_start'], e['end']))
            if not in_offline:
                add_to_offline.append(snippet_6)
                changes_summary.append({'name': name, 'action': 'add_to_offline', 'machine': machine, 'anchor': anchor})
            elif exclude_mods or dec.get('modified'):
                e = dev_offline_map[name]
                ranges_to_delete.append((e['comment_start'], e['end']))
                add_to_offline.append(snippet_6)
                changes_summary.append({'name': name, 'action': 'update_in_offline', 'machine': machine, 'anchor': anchor})

        elif flavor == 'keep-dvd-net':
            if in_agama:
                e = dev_agama_map[name]
                ranges_to_delete.append((e['comment_start'], e['end']))
                changes_summary.append({'name': name, 'action': 'remove_from_agama_keep_dvd', 'machine': machine, 'anchor': anchor})
            if in_offline:
                e = dev_offline_map[name]
                ranges_to_delete.append((e['comment_start'], e['end']))
                changes_summary.append({'name': name, 'action': 'remove_from_offline_keep_dvd', 'machine': machine, 'anchor': anchor})

        elif flavor == 'drop':
            if in_agama:
                e = dev_agama_map[name]
                ranges_to_delete.append((e['comment_start'], e['end']))
                changes_summary.append({'name': name, 'action': 'drop_from_agama', 'machine': machine, 'anchor': anchor})
            if in_offline:
                e = dev_offline_map[name]
                ranges_to_delete.append((e['comment_start'], e['end']))
                changes_summary.append({'name': name, 'action': 'drop_from_offline', 'machine': machine, 'anchor': anchor})
            if in_dvd:
                e = dev_dvd_map[name]
                raw_joined = '\n'.join(e['raw_lines'])
                if '&wicked_settings' not in raw_joined and '&wicked_no_tcpdump' not in raw_joined:
                    ranges_to_delete.append((e['comment_start'], e['end']))
                    changes_summary.append({'name': name, 'action': 'drop_from_dev_dvd', 'machine': machine, 'anchor': anchor})

    unique_ranges = sorted(set(ranges_to_delete), key=lambda x: x[0], reverse=True)
    new_lines = list(lines)
    for s_idx, e_idx in unique_ranges:
        del new_lines[s_idx:e_idx]

    if add_to_agama:
        s_ag, e_ag = find_product_section(new_lines, 'opensuse-Tumbleweed-agama-installer-x86_64')
        if e_ag is not None:
            while e_ag > s_ag + 1 and not new_lines[e_ag - 1].strip():
                e_ag -= 1
            addition_lines = []
            for block in add_to_agama:
                addition_lines.extend(block.split('\n'))
            new_lines[e_ag:e_ag] = addition_lines

    if add_to_offline:
        s_of, e_of = find_product_section(new_lines, 'opensuse-Tumbleweed-offline-installer-x86_64')
        if e_of is not None:
            while e_of > s_of + 1 and not new_lines[e_of - 1].strip():
                e_of -= 1
            addition_lines = []
            for block in add_to_offline:
                addition_lines.extend(block.split('\n'))
            new_lines[e_of:e_of] = addition_lines

    if add_to_dvd:
        s_dv, e_dv = find_product_section(new_lines, 'opensuse-Tumbleweed-DVD-x86_64')
        if e_dv is not None:
            while e_dv > s_dv + 1 and not new_lines[e_dv - 1].strip():
                e_dv -= 1
            addition_lines = []
            for block in add_to_dvd:
                addition_lines.extend(block.split('\n'))
            new_lines[e_dv:e_dv] = addition_lines

    new_yaml_str = '\n'.join(new_lines)

    validation = {'valid': True, 'error': None, 'agama_count': 0, 'offline_count': 0, 'dvd_count': 0}
    try:
        parsed = yaml.safe_load(new_yaml_str)
        x86 = parsed.get('scenarios', {}).get('x86_64', {})
        validation['agama_count'] = len(x86.get('opensuse-Tumbleweed-agama-installer-x86_64') or [])
        validation['offline_count'] = len(x86.get('opensuse-Tumbleweed-offline-installer-x86_64') or [])
        validation['dvd_count'] = len(x86.get('opensuse-Tumbleweed-DVD-x86_64') or [])
    except Exception as exc:
        validation['valid'] = False
        validation['error'] = str(exc)

    diff_lines = list(difflib.unified_diff(
        orig_text.splitlines(),
        new_yaml_str.splitlines(),
        fromfile='a/job_groups/opensuse_development.yaml',
        tofile='b/job_groups/opensuse_development.yaml',
        lineterm='',
        n=3,
    ))
    diff_str = '\n'.join(diff_lines) if diff_lines else '# No net diff against current job_groups/opensuse_development.yaml'

    standalone_blocks = []
    if add_to_agama:
        standalone_blocks.append("    opensuse-Tumbleweed-agama-installer-x86_64:")
        standalone_blocks.extend(add_to_agama)
    if add_to_offline:
        standalone_blocks.append("    opensuse-Tumbleweed-offline-installer-x86_64:")
        standalone_blocks.extend(add_to_offline)
    snippet_str = '\n'.join(standalone_blocks) if standalone_blocks else "# All selected scenarios match current staging in opensuse_development.yaml"

    return new_yaml_str, diff_str, snippet_str, changes_summary, validation


class MigrationPickerHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def _send_json(self, status_code, payload):
        body = json.dumps(payload, separators=(',', ':')).encode('utf-8')
        self.send_response(status_code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed_url = urlparse(self.path)
        path = parsed_url.path

        if path == '/api/status':
            self._send_json(200, {
                'status': 'ok',
                'service': 'agama-migration-picker',
                'dev_yaml_exists': os.path.exists(DEV_YAML_PATH),
                'classification_exists': os.path.exists(CLASSIFICATION_PATH),
            })
            return

        if path == '/api/scenarios':
            try:
                data = build_scenarios_dataset()
                self._send_json(200, data)
            except Exception as exc:
                self._send_json(500, {'status': 'error', 'message': str(exc)})
            return

        if path in ('/', '/index.html'):
            index_file = os.path.join(APP_DIR, 'index.html')
            if os.path.exists(index_file):
                with open(index_file, 'r', encoding='utf-8') as f:
                    html_str = f.read()
                try:
                    initial_data = build_scenarios_dataset()
                    inline_json = json.dumps(initial_data, separators=(',', ':')).replace('</', '<\\/')
                    html_str = html_str.replace(
                        'const state = {',
                        f'window.__INITIAL_SCENARIOS__ = {inline_json};\n      const state = {{',
                        1,
                    )
                except Exception:
                    pass
                content = html_str.encode('utf-8')
                self.send_response(200)
                self.send_header('Content-Type', 'text/html; charset=utf-8')
                self.send_header('Content-Length', str(len(content)))
                self.send_header('Cache-Control', 'no-store')
                self.end_headers()
                self.wfile.write(content)
            else:
                self._send_json(404, {'status': 'error', 'message': 'index.html not found'})
            return

        self._send_json(404, {'status': 'error', 'message': f'Not found: {path}'})

    def do_POST(self):
        parsed_url = urlparse(self.path)
        path = parsed_url.path
        content_len = int(self.headers.get('Content-Length', 0))
        raw_body = self.rfile.read(content_len).decode('utf-8') if content_len > 0 else '{}'
        try:
            body = json.loads(raw_body) if raw_body else {}
        except Exception as exc:
            self._send_json(400, {'status': 'error', 'message': f'Invalid JSON: {exc}'})
            return

        if path == '/api/preview':
            try:
                decisions = body.get('decisions', {})
                _, diff_str, snippet_str, changes_summary, validation = compute_updated_dev_yaml(decisions)
                self._send_json(200, {
                    'status': 'ok',
                    'diff': diff_str,
                    'snippet': snippet_str,
                    'changes': changes_summary,
                    'changes_count': len(changes_summary),
                    'validation': validation,
                })
            except Exception as exc:
                self._send_json(500, {'status': 'error', 'message': str(exc)})
            return

        if path == '/api/apply':
            try:
                decisions = body.get('decisions', {})
                write_yaml = body.get('apply_to_yaml', True)
                new_yaml_str, diff_str, snippet_str, changes_summary, validation = compute_updated_dev_yaml(decisions)

                if not validation['valid']:
                    self._send_json(400, {
                        'status': 'error',
                        'message': f"YAML validation failed: {validation['error']}",
                        'validation': validation,
                    })
                    return

                os.makedirs(os.path.dirname(DECISIONS_PATH), exist_ok=True)
                with open(DECISIONS_PATH, 'w', encoding='utf-8') as f:
                    json.dump({
                        'updated_at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
                        'decisions_count': len(decisions),
                        'changes_applied': len(changes_summary),
                        'decisions': decisions,
                    }, f, indent=2)

                if write_yaml:
                    with open(DEV_YAML_PATH, 'w', encoding='utf-8') as f:
                        f.write(new_yaml_str)

                self._send_json(200, {
                    'status': 'ok',
                    'saved_decisions_path': DECISIONS_PATH,
                    'applied_to_yaml': bool(write_yaml),
                    'changes': changes_summary,
                    'changes_count': len(changes_summary),
                    'diff': diff_str,
                    'snippet': snippet_str,
                    'validation': validation,
                })
            except Exception as exc:
                self._send_json(500, {'status': 'error', 'message': str(exc)})
            return

        self._send_json(404, {'status': 'error', 'message': f'Not found: {path}'})


if __name__ == '__main__':
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    parser = argparse.ArgumentParser(description='Agama Migration Picker Server')
    parser.add_argument('--host', default='0.0.0.0')
    parser.add_argument('--port', type=int, default=8081)
    args = parser.parse_args()
    server = HTTPServer((args.host, args.port), MigrationPickerHandler)
    print(f'Agama Migration Picker listening on http://{args.host}:{args.port}', flush=True)
    server.serve_forever()

