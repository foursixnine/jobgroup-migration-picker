#!/usr/bin/env python3
"""Classify TW DVD/NET (+BCI) x86_64 testsuites as candidates to move to the agama-installer product.

Inputs (all in docs/):
  diff-NET-vs-agama.txt, diff-DVD-vs-agama.txt   output of ./testsuite-diff -all
  data/schedules.json                            produced by analyze.py (settings + scheduled modules per job)
  data/jobs-agama.json, data/logs-agama/*.sched  agama-installer jobs of the same build
Output:
  data/classification.json
"""
import json, os, re
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
O3 = 'https://openqa.opensuse.org/tests/'

# Agama image that can replace a DVD/NET published HDD (same %DESKTOP%, published as *-agama@uefi-3G)
AGAMA_PARENT = {
    'create_hdd_textmode': 'create_hdd_agama_textmode',
    'create_hdd_textmode_uefi': 'create_hdd_agama_textmode',
    'create_hdd_gnome': 'create_hdd_agama_gnome',
    'create_hdd_gnome-wayland': 'create_hdd_agama_gnome',
    'create_hdd_kde': 'create_hdd_agama_kde',
    'create_hdd_xfce': 'create_hdd_agama_xfce',
    'create_hdd_minimalx': 'create_hdd_agama_minimalx',
    'create_hdd_tumbleweed': 'create_hdd_agama_gnome',
    'create_hdd_tumbleweed_kde': 'create_hdd_agama_kde',
}
ANCHOR = {
    'create_hdd_agama_textmode': '*agama_textmode_recycled_testsuite',
    'create_hdd_agama_gnome': '*agama_gnome_recycled_testsuite',
    'create_hdd_agama_kde': '*agama_kde_recycled_testsuite',
    'create_hdd_agama_xfce': 'new *agama_xfce_recycled_testsuite',
    'create_hdd_agama_minimalx': 'new *agama_minimalx_recycled_testsuite (machine 64bit-3G)',
}
# Parents that do not exist on agama yet; children can move once the parent is recreated there
NEW_PARENT = {
    'create_hdd_textmode_apparmor': 'create_hdd_agama_textmode_apparmor (agama profile selecting AppArmor instead of SELinux)',
    'create_hdd_gnome_apparmor': 'create_hdd_agama_gnome_apparmor (agama profile selecting AppArmor instead of SELinux)',
}

# Installation testsuites already re-implemented for agama under another name
EQUIVALENT = {
    'create_hdd_textmode': 'create_hdd_agama_textmode',
    'create_hdd_textmode_uefi': 'create_hdd_agama_textmode (already UEFI, uefi-3G)',
    'create_hdd_gnome': 'create_hdd_agama_gnome',
    'create_hdd_gnome-wayland': 'create_hdd_agama_gnome (GNOME is Wayland by default)',
    'create_hdd_kde': 'create_hdd_agama_kde',
    'create_hdd_xfce': 'create_hdd_agama_xfce',
    'create_hdd_minimalx': 'create_hdd_agama_minimalx',
    'create_hdd_tumbleweed': 'create_hdd_agama_gnome',
    'create_hdd_tumbleweed_kde': 'create_hdd_agama_kde',
    'textmode': 'create_hdd_agama_textmode',
    'minimalx': 'create_hdd_agama_minimalx',
    'xfce': 'create_hdd_agama_xfce',
    'cryptlvm': 'storage_lvm_fde_tpm (old cryptlvm)',
    'cryptlvm_with_tpm': 'storage_lvm_fde_tpm',
    'cryptlvm_only_password': 'storage_lvm_fde_password',
    'lvm-full-encrypt': 'storage_lvm_fde_password',
    'lvm-encrypt-separate-boot': 'storage_lvm_fde_password (lvm_encrypt_separate_boot test data)',
    'crypt_no_lvm': 'storage_fde',
    'crypt_no_lvm_with_tpm': 'storage_fde_tpm (old crypt_no_lvm)',
    'lvm': 'storage_lvm',
    'gnome+selinux': 'create_hdd_agama_gnome (SELinux is the TW default)',
    'kde+selinux': 'create_hdd_agama_kde (SELinux is the TW default)',
    'textmode+selinux': 'create_hdd_agama_textmode / selinux (SELinux is the TW default)',
}

# Testsuites that test the YaST installer / installation media itself
BLOCKED = {
    'mediacheck': 'Checks DVD media integrity from the linuxrc boot menu – DVD-only feature.',
    'boot_linuxrc': 'Exercises linuxrc boot options of the DVD; agama live ISO has no linuxrc.',
    'rescue_system': 'Boots the DVD "Rescue System" entry – not present on the agama ISO.',
    'external_iso': 'YaST install from an ISO on a second disk (ISO_IN_EXTERNAL_DRIVE).',
    'install_offline': 'Offline install from the full DVD repo (OFFLINE_SUT); agama ISO carries no full repo.',
    'textmode_zypp_medianetwork': 'Tests ZYPP_MEDIANETWORK with the DVD as installation medium.',
    'installer_extended': 'Extended YaST installer UI checks.',
    'yast_no_self_update': 'Tests the YaST installer self-update switch.',
    'remote_ssh_controller': 'YaST remote installation over SSH (linuxrc ssh=1). Agama equivalent would be a new web-UI based test.',
    'remote_ssh_target': 'YaST remote installation over SSH (linuxrc ssh=1).',
    'remote_vnc_controller': 'YaST remote installation over VNC (linuxrc vnc=1).',
    'remote_vnc_target': 'YaST remote installation over VNC (linuxrc vnc=1).',
    'package-dependency': 'Provokes a YaST software-proposal conflict (INSTALLATION_BLOCKED=grub2).',
    'btrfs+warnings': 'Validates YaST expert partitioner warnings.',
    'select_disk': 'YaST guided partitioning "select disk" dialog.',
    'modify_existing_partition': 'YaST expert partitioner editing an existing partition table.',
    'guided_btrfs': 'YaST guided setup dialog flow.',
    'guided_btrfs_textmode': 'YaST guided setup dialog flow (ncurses).',
    'guided_ext4': 'YaST guided setup dialog flow.',
    'guided_ext4_textmode': 'YaST guided setup dialog flow (ncurses).',
    'gnome+import_ssh_keys': 'YaST "import SSH keys from previous installation" feature (no agama equivalent).',
    'gnome+do_not_import_ssh_keys': 'YaST "import SSH keys from previous installation" feature (no agama equivalent).',
    'yast2_firstboot': 'yast2-firstboot configured by AutoYaST.',
    'yast2_firstboot_custom': 'yast2-firstboot configured by AutoYaST.',
}

# Install-flow tests that could be re-implemented as agama unattended (INST_AUTO jsonnet) scenarios
REIMPLEMENT = {
    'gpt': 'agama profile with explicit GPT partition table',
    'nvme': 'agama profile on NVMe machine',
    'xfs': 'agama profile with "filesystem: xfs" root',
    'xfs_textmode': 'agama profile with xfs root, textmode pattern',
    'ext3_textmode': 'agama profile with ext3 root',
    'lvm+RAID1': 'agama profile combining mdRaids + volumeGroups (like RAID*_gpt_uefi on agama)',
    'lvm_thin_provisioning': 'agama profile with thin LVM pool (check agama storage support)',
    'minimalx+btrfs+sephome': 'agama profile with separate /home',
    'minimalx_btrfs_snapper': 'agama profile + snapper checks',
    'rootonly': 'agama profile without "user" section (root only)',
    'install_only': 'create_hdd_agama_* on machines smp_64 / 64bit-multipath',
    'uefi': 'create_hdd_agama_* on machines uefi-usb-4G / 64bit',
    'uefi-os': 'agama install using custom OVMF code/vars',
    'gnome_dual_windows10': 'agama profile installing next to Windows (keep Windows partitions)',
    'kde_dual_windows10': 'agama profile installing next to Windows (keep Windows partitions)',
    'gnome-gdm': 'gnome agama install + gdm checks (NOAUTOLOGIN)',
    'kde-sddm': 'kde agama install + sddm checks (NOAUTOLOGIN)',
    'gnome+apparmor': 'agama profile selecting AppArmor (also gives the apparmor parent image)',
    'kde+apparmor': 'agama profile selecting AppArmor',
    'textmode+apparmor': 'agama profile selecting AppArmor',
    'lxde': 'agama profile with lxde pattern',
    'cryptlvm_with_tpm+pin': 'agama profile with LUKS2 + TPM2 + PIN (extend storage_lvm_fde_tpm; check agama support for PIN)',
    'system_performance': 'agama gnome install; keep snapper rollback part',
    'create_hdd_textmode_100G': 'create_hdd_agama_textmode with HDDSIZEGB=100 (no x86_64 consumer found – verify before porting)',
    'create_hdd_gnome_apparmor': 'new parent create_hdd_agama_gnome_apparmor',
    'create_hdd_textmode_apparmor': 'new parent create_hdd_agama_textmode_apparmor',
}

# Installs done with the YaST upgrade path: agama has no offline upgrade mode
UPGRADE_NOTE = 'Offline upgrade through the YaST installer (UPGRADE=1). Agama has no upgrade mode; zdup-Leap-* on agama is the replacement path.'

CROSS_GROUP = {
    'create_hdd_textmode': 'Also parent for Kernel group jobs (opensuse_tumbleweed_kernel.yaml) – keep on DVD until those move.',
    'create_hdd_textmode_uefi': 'Also parent for install_ltp+opensuse+DVD in the Kernel group – keep on DVD until it moves.',
}


INSTALL_FLOW = ('installation/await_install', 'installation/start_install', 'installation/launch_installation',
                'installation/performing_installation/', 'installation/partitioning')
AGAMA_MACHINE = {'create_hdd_agama_minimalx': '64bit-3G'}


def read_diff(fl):
    only, both = [], []
    for l in open(f'{HERE}/diff-{fl}-vs-agama.txt'):
        if l.startswith('- '):
            only.append(l[2:].strip())
        elif l.startswith('= '):
            both.append(l[2:].strip())
    return only, both


def main():
    sched = json.load(open(f'{HERE}/data/schedules.json'))
    by_test = defaultdict(list)
    for j in sched.values():
        by_test[j['test']].append(j)
    settings_of = {t: js[0]['settings'] for t, js in by_test.items()}

    agama_jobs = json.load(open(f'{HERE}/data/jobs-agama.json'))
    agama_tests, agama_machines = {}, defaultdict(set)
    for j in agama_jobs:
        agama_tests.setdefault(j['settings']['TEST'], j['id'])
        agama_machines[j['settings']['TEST']].add(j['settings']['MACHINE'])

    diff = {fl: read_diff(fl) for fl in ('NET', 'DVD')}
    in_scope = {}
    for fl, (only, both) in diff.items():
        for t in only:
            in_scope.setdefault(t, {'flavors': set(), 'in_agama': False})['flavors'].add(fl)
        for t in both:
            in_scope.setdefault(t, {'flavors': set(), 'in_agama': True})['flavors'].add(fl)
            in_scope[t]['in_agama'] = True

    def parent_of(t):
        s = settings_of.get(t, {})
        p = s.get('START_AFTER_TEST', '').split('@')[0]
        if not p and s.get('PARALLEL_WITH'):
            return parent_of(s['PARALLEL_WITH'].split('@')[0])
        return p

    def chain(t):
        out, seen = [], set()
        p = parent_of(t)
        while p and p not in seen:
            seen.add(p)
            out.append(p)
            p = parent_of(p) if settings_of.get(p, {}).get('BOOT_HDD_IMAGE') == '1' else ''
        return out

    result = []
    for t in sorted(in_scope):
        info = in_scope[t]
        js = by_test.get(t, [])
        s = settings_of.get(t, {})
        modules = sorted({p for j in js for p in j['schedule']})
        f = {
            'await_install': any('installation/await_install' in p for p in modules),
            'autoyast': any('autoyast' in p for p in modules) or 'AUTOYAST' in s or 'autoyast' in t,
            'yast_modules': sorted({p.split('/')[-1][:-3] for p in modules
                                    if 'yast' in p.split('/')[-1] and 'autoyast' not in p}),
            'yast_name': 'yast' in t,
            'boot_hdd': s.get('BOOT_HDD_IMAGE') == '1',
            'upgrade': 'UPGRADE' in s,
            'publishes': 'PUBLISH_HDD_1' in s,
            'apparmor': any('apparmor' in p for p in modules),
            'install_flow': any(m in p for p in modules for m in INSTALL_FLOW),
        }
        ch = chain(t)
        root = ch[-1] if ch else ''
        rec = dict(name=t, flavors=sorted(info['flavors']), in_agama=info['in_agama'],
                   agama_job=agama_tests.get(t),
                   machines=sorted({j['settings'].get('MACHINE', '') for j in js}),
                   jobs=[{'id': j['id'], 'flavor': j['flavor'], 'machine': j['settings'].get('MACHINE'),
                          'result': j['result']} for j in js],
                   parent=parent_of(t), chain=ch, root=root, flags=f,
                   yaml_schedule=s.get('YAML_SCHEDULE', ''), hdd=s.get('HDD_1', ''), n_modules=len(modules),
                   cross_group=CROSS_GROUP.get(t, ''))
        cat, why, how = classify(t, rec, f, root, ch)
        notes = []
        if rec['in_agama']:
            miss = sorted(set(rec['machines']) - agama_machines.get(t, set()))
            if miss:
                notes.append('Machines not covered on agama: ' + ', '.join(miss) + ' (agama runs on ' +
                             ', '.join(sorted(agama_machines.get(t, set()))) + ').')
        target = AGAMA_PARENT.get(root)
        if cat in ('move', 'adapt') and target:
            m = AGAMA_MACHINE.get(target, 'uefi-3G')
            other = [x for x in rec['machines'] if x != m]
            if other:
                notes.append(f'Machine changes {", ".join(other)} → {m} (agama images are only published there).')
        if rec['cross_group']:
            notes.append(rec['cross_group'])
        if t.startswith('bci_'):
            notes.append('Scheduled under the DVD product but runs with FLAVOR=BCI on o3.')
        rec.update(category=cat, reason=why, proposal=how, notes=notes)
        result.append(rec)
    json.dump(result, open(f'{HERE}/data/classification.json', 'w'), indent=1)
    from collections import Counter
    print(Counter(r['category'] for r in result))


def classify(t, rec, f, root, ch):
    agama_parent = AGAMA_PARENT.get(root)
    if rec['in_agama']:
        why = 'Already scheduled on the agama-installer product with the same name.'
        if not f['boot_hdd']:
            why += ' The DVD/NET copy only exercises the YaST installer flow.'
        return 'redundant', why, 'Drop from ' + '/'.join(rec['flavors']) + ' once the agama job is stable (agama job: ' + str(rec['agama_job']) + ').'
    if t in EQUIVALENT:
        extra = (' ' + CROSS_GROUP[t]) if t in CROSS_GROUP else ''
        return 'redundant', f'Agama equivalent exists: {EQUIVALENT[t]}.', \
            'Drop after all its children were moved to the agama parent.' + extra if t.startswith('create_hdd') else \
            f'Drop; coverage provided by {EQUIVALENT[t].split(" ")[0]} on agama.'
    if f['autoyast']:
        return 'blocked', 'Uses AutoYaST (autoyast modules / AUTOYAST setting / name).', \
            'Keep on DVD. An agama counterpart would be a new INST_AUTO jsonnet scenario, not a move.'
    if f['upgrade'] and f['await_install']:
        return 'blocked', UPGRADE_NOTE, 'Keep on DVD/NET while YaST upgrade is supported.'
    if t in BLOCKED:
        return 'blocked', BLOCKED[t], 'Keep on DVD/NET.'
    if t in REIMPLEMENT:
        return 'adapt', 'Installation scenario driven by the YaST installer (await_install / installation/* modules).', \
            'Re-implement on agama: ' + REIMPLEMENT[t] + '.'
    if f['install_flow'] and not f['boot_hdd']:
        return 'adapt', 'Installation scenario driven by the YaST installer.', 'Re-implement with an agama unattended profile.'
    # From here: tests that boot an existing image
    parent_new = next((NEW_PARENT[p] for p in ch if p in NEW_PARENT), None)
    yasty = f['yast_modules'] or f['yast_name'] or 'libyui' in t or any('libyui' in p for p in ch)
    if parent_new:
        if yasty:
            return 'adapt', 'Needs an AppArmor image and runs YaST modules (' + ', '.join(f['yast_modules']) + ').', \
                'Create ' + parent_new + '; keep YaST modules only if yast2 stays installable on TW.'
        return 'move', 'Boots an existing image; only dependency is the AppArmor setup of the parent.', \
            'Re-parent to ' + parent_new + '.'
    if agama_parent:
        path = ' → '.join(reversed(ch))
        how = f'Re-parent to {agama_parent} ({ANCHOR[agama_parent]}), machine uefi-3G'
        if agama_parent == 'create_hdd_agama_minimalx':
            how = f'Re-parent to {agama_parent} ({ANCHOR[agama_parent]})'
        if len(ch) > 1:
            how += f'; move the whole chain ({path})'
        if yasty:
            return 'adapt', 'Boots an existing image, but is YaST-centric: ' + ', '.join(f['yast_modules'] or ['libyui / YaST UI testing']) + \
                '. YaST console modules do run on agama images (see textmode_extra_tests_networking / zdup-Leap-*-gnome on agama).', \
                how + '. Either keep the YaST modules (ensure yast2 packages get installed) or drop them from the schedule.'
        why = 'BOOT_HDD_IMAGE=1, no installation / YaST modules; parent ' + root + ' has an agama counterpart.'
        if f['publishes']:
            why += ' Publishes an image itself – move together with its children.'
        return 'move', why, how + '.'
    if f['boot_hdd'] and not root:
        return 'move', 'BOOT_HDD_IMAGE=1 on a foreign image (' + rec['hdd'] + '); no dependency on the TW installer at all.', \
            'Move as-is; only the product trigger changes.'
    if not f['boot_hdd'] and not root and rec['n_modules'] and not f['await_install']:
        return 'move', 'Runs on a pre-built non-TW image; no dependency on the TW installer.', 'Move as-is (together with its parallel children).'
    return 'review', 'Not classified automatically.', 'Manual review.'


if __name__ == '__main__':
    main()
