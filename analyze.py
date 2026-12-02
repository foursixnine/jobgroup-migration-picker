#!/usr/bin/env python3
"""Collect schedule facts for TW DVD/NET x86_64 jobs (build from data/overview.json)."""
import json, re, os
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
jobs = json.load(open(f'{HERE}/data/jobs.json'))
KEYS = ['BOOT_HDD_IMAGE', 'START_AFTER_TEST', 'HDD_1', 'PUBLISH_HDD_1', 'YAML_SCHEDULE', 'AUTOYAST',
        'UPGRADE', 'ZDUP', 'INSTALLONLY', 'PARALLEL_WITH', 'DESKTOP', 'MACHINE', 'INST_AUTO',
        'APPARMOR', 'SECURITY_TEST', 'TEST_SUITE_NAME', 'ISO', 'ISO_1', 'ISO_2', 'NUMDISKS', 'HDD_2',
        'LIVECD', 'ENCRYPT', 'LVM', 'RAIDLEVEL', 'DUALBOOT', 'FLAVOR', 'EXTRATEST', 'YAML_TEST_DATA']
out = {}
for j in jobs:
    s = j['settings']
    sched = []
    for line in open(f"{HERE}/data/logs/{j['id']}.sched"):
        m = re.search(r'scheduling (\S+) (tests/\S+?\.pm)', line)
        if m:
            sched.append(m.group(2))
    out[j['id']] = dict(id=j['id'], test=s['TEST'], flavor=s['FLAVOR'], result=j['result'],
                        settings={k: s[k] for k in KEYS if k in s}, schedule=sched)
json.dump(out, open(f'{HERE}/data/schedules.json', 'w'), indent=1)
print(len(out))
