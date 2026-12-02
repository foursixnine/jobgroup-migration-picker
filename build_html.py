#!/usr/bin/env python3
"""Render docs/index.html from data/classification.json (and the generated YAML snippet)."""
import collections
import html
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
O3 = 'https://openqa.opensuse.org'
BUILD = '20261014'
OVERVIEW = f'{O3}/tests/overview?distri=opensuse&version=Tumbleweed&build={BUILD}&groupid=1&flavor=DVD&flavor=NET'

CATS = {
    'move': ('Good candidates', 'Move to agama-installer', 'Boot an existing HDD (BOOT_HDD_IMAGE=1) and do not depend on the installer. Re-parent to an agama image.'),
    'adapt': ('Needs adaptation', 'Movable with a new schedule', 'Not movable as-is: they exercise the YaST installer flow or YaST modules. The goal can be reached on agama with a new INST_AUTO profile or by re-validating the YaST module on an agama image.'),
    'redundant': ('Redundant', 'Already covered on agama', 'Same name already on agama, or an equivalent agama scenario exists (create_hdd_agama_*, storage_*). Drop from DVD/NET.'),
    'blocked': ('Cannot be moved', 'Keep on DVD/NET', 'They test YaST-installer-only features: AutoYaST, linuxrc, offline upgrades, media check, remote install, firstboot...'),
}
ORDER = ['move', 'adapt', 'redundant', 'blocked']

e = html.escape


def target_of(r):
    m = re.search(r'create_hdd_agama_\w+', r['proposal'])
    return m.group(0) if m else 'as-is (own image / foreign host)'


def family(name):
    if name.startswith('bci_'):
        return 'BCI'
    if 'container' in name:
        return 'containers'
    return ''


def group_key(r):
    c = r['category']
    if c == 'move':
        f = family(r['name'])
        t = target_of(r)
        return f'{t} · {f}' if f else t
    return r['reason'].split('. ')[0].rstrip('.')


def job_links(r):
    out = []
    for j in r['jobs']:
        res = j['result'] or 'none'
        out.append(f'<a class="job" data-result="{e(res)}" href="{O3}/tests/{j["id"]}" '
                   f'title="{e(j["flavor"])} @ {e(j["machine"])}: {e(res)}">{j["id"]}</a>')
    if r.get('agama_job'):
        out.append(f'<a class="job" data-result="agama" href="{O3}/tests/{r["agama_job"]}" title="agama job">agama {r["agama_job"]}</a>')
    return ' '.join(out)


def row(r):
    chips = ''.join(f'<span class="chip" data-flavor="{e(f)}">{e(f)}</span>' for f in r['flavors'])
    flags = []
    fl = r['flags']
    if fl['boot_hdd']:
        flags.append('BOOT_HDD_IMAGE')
    if fl['await_install']:
        flags.append('await_install')
    if fl['autoyast']:
        flags.append('autoyast')
    if fl['yast_modules']:
        flags.append('yast: ' + ', '.join(fl['yast_modules'][:4]) + ('…' if len(fl['yast_modules']) > 4 else ''))
    if fl['upgrade']:
        flags.append('upgrade')
    if fl['publishes']:
        flags.append('publishes HDD')
    if fl['apparmor']:
        flags.append('apparmor')
    flag_html = ''.join(f'<span class="flag">{e(f)}</span>' for f in flags)
    chain = ' → '.join(e(x) for x in reversed(r['chain'])) if r['chain'] else '—'
    notes = ''.join(f'<li>{e(n)}</li>' for n in r['notes'])
    if r['cross_group']:
        notes += f'<li>{e(r["cross_group"])}</li>'
    notes_html = f'<ul class="notes">{notes}</ul>' if notes else ''
    search = ' '.join([r['name'], *r['flavors'], *r['machines'], r['reason'], r['proposal'], *fl['yast_modules']]).lower()
    return f'''<tr data-search="{e(search)}">
<th scope="row"><code>{e(r["name"])}</code><div class="chips">{chips}</div></th>
<td><span class="mono">{e(", ".join(r["machines"]))}</span><div class="sub">parent: {chain}</div></td>
<td>{flag_html}</td>
<td>{e(r["reason"])}</td>
<td>{e(r["proposal"])}{notes_html}</td>
<td class="jobs">{job_links(r)}</td>
</tr>'''


def table(rows):
    return f'''<div class="table-wrap" tabindex="0" role="region" aria-label="testsuites">
<table>
<thead><tr><th scope="col">Testsuite</th><th scope="col">Machines / parent</th><th scope="col">Signals</th><th scope="col">Why</th><th scope="col">Proposal</th><th scope="col">Jobs ({BUILD})</th></tr></thead>
<tbody>
{"".join(row(r) for r in rows)}
</tbody></table></div>'''


def section(cat, recs):
    title, sub, desc = CATS[cat]
    groups = collections.OrderedDict()
    for r in sorted(recs, key=lambda r: (group_key(r), r['name'])):
        groups.setdefault(group_key(r), []).append(r)
    groups = sorted(groups.items(), key=lambda kv: -len(kv[1]))
    parts = []
    for g, rs in groups:
        parts.append(f'''<details class="group" {"open" if len(rs) <= 6 else ""}>
<summary><span class="g-title">{e(g)}</span> <span class="count">{len(rs)}</span></summary>
{table(rs)}
</details>''')
    return f'''<section id="{cat}" class="category full-width" data-cat="{cat}">
<div class="cat-head">
<p class="eyebrow">{e(sub)}</p>
<h2>{e(title)} <span class="count big">{len(recs)}</span></h2>
<p class="lede">{e(desc)}</p>
</div>
{"".join(parts)}
</section>'''


def main():
    recs = json.load(open(os.path.join(HERE, 'data', 'classification.json')))
    by = collections.defaultdict(list)
    for r in recs:
        by[r['category']].append(r)
    total = len(recs)
    jobs = sum(len(r['jobs']) for r in recs)
    snippet = open(os.path.join(HERE, 'proposed-agama-scenarios.yaml')).read()
    move_targets = collections.Counter(target_of(r) for r in by['move'])
    flav = collections.Counter(f for r in recs for f in r['flavors'])

    stat_cards = ''.join(f'''<a class="stat" data-cat="{c}" href="#{c}">
<span class="stat-num">{len(by[c])}</span>
<span class="stat-label">{e(CATS[c][0])}</span>
<span class="stat-bar" style="--pct:{len(by[c]) / total * 100:.1f}%"></span>
</a>''' for c in ORDER)

    target_rows = ''.join(f'<li><code>{e(t)}</code> <span class="count">{n}</span></li>' for t, n in move_targets.most_common())

    page = f'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<title>Tumbleweed DVD/NET → agama-installer: migration proposal</title>
<style>
{CSS}
</style>
</head>
<body>
<a class="skip" href="#main">Skip to content</a>
<header class="hero content-grid">
<div>
<p class="eyebrow">openQA · opensuse_tumbleweed.yaml · build {BUILD} · x86_64</p>
<h1>Moving testsuites from DVD/NET to <span class="accent">agama-installer</span></h1>
<p class="lede">{total} testsuites ({flav["DVD"]} on DVD, {flav["NET"]} on NET; BCI runs as FLAVOR=BCI under DVD) were classified using
<code>testsuite-diff</code>, the job group template and the module schedules of {jobs} jobs from
<a href="{OVERVIEW}">build {BUILD} on o3</a>.</p>
<nav class="stats" aria-label="summary">{stat_cards}</nav>
</div>
</header>

<main id="main" class="content-grid">

<section class="prose">
<h2>How the classification works</h2>
<ol class="steps">
<li><strong>Diff.</strong> <code>./testsuite-diff -all</code> of NET and DVD vs <code>opensuse-Tumbleweed-agama-installer-x86_64</code>
(<a href="diff-NET-vs-agama.txt">NET</a>, <a href="diff-DVD-vs-agama.txt">DVD</a>): 34+153 testsuites only on NET/DVD, 8+50 present in both.</li>
<li><strong>Schedules.</strong> For every job of build {BUILD} (DVD, NET, BCI and agama for comparison), the
<code>scheduling …</code> lines of <code>autoinst-log.txt</code> were collected (<code>data/logs/</code>).</li>
<li><strong>Signals.</strong> Each testsuite is flagged with <code>installation/await_install</code>, autoyast modules/settings/name,
YaST modules (<code>yast2_*</code>), <code>BOOT_HDD_IMAGE=1</code>, upgrade, HDD publishing and the full <code>START_AFTER_TEST</code> chain to the root image.</li>
<li><strong>Rules</strong> (in order): already on agama or equivalent → <em>redundant</em>; AutoYaST, offline upgrade or YaST-installer-only feature → <em>cannot move</em>;
installer flow or YaST modules → <em>needs adaptation</em>; boots an HDD whose root image has an agama counterpart → <em>good candidate</em>.</li>
</ol>
<div class="callout">
<p><strong>Evidence that YaST modules work on agama images:</strong> agama already runs
<code>yast2_lan_device_settings</code> (textmode_extra_tests_networking) and <code>yast2_i</code>, <code>yast2_lan</code>, <code>yast2_bootloader</code>
(<code>zdup-Leap-*</code>). That is why tests using YaST modules are listed as <em>needs adaptation</em>, not <em>cannot move</em>.</p>
</div>
</section>

<section class="prose" id="plan">
<h2>Proposed migration plan</h2>
<div class="phases">
<article class="phase" data-cat="redundant"><span class="phase-n">1</span><h3>Drop duplicates</h3>
<p>Remove {len(by["redundant"])} redundant testsuites from DVD/NET after checking that the agama equivalent is green. SELinux is the TW default, so the <code>+selinux</code> variants match the plain agama images.</p></article>
<article class="phase" data-cat="move"><span class="phase-n">2</span><h3>Bulk move</h3>
<p>Re-parent {len(by["move"])} HDD-booting testsuites. Use the generated <a href="proposed-agama-scenarios.yaml">YAML snippet</a> and remove the same entries from DVD/NET in the <em>same</em> change.</p></article>
<article class="phase" data-cat="adapt"><span class="phase-n">3</span><h3>Adapt</h3>
<p>{len(by["adapt"])} testsuites need a new agama jsonnet profile (partitioning, filesystem, DE, AppArmor…) or re-validation of their YaST modules on an agama image.</p></article>
<article class="phase" data-cat="blocked"><span class="phase-n">4</span><h3>Keep</h3>
<p>{len(by["blocked"])} testsuites test YaST-installer-only features and stay on DVD/NET for as long as that installer ships.</p></article>
</div>
</section>

<section class="prose" id="prereq">
<h2>Prerequisites &amp; caveats</h2>
<div class="cards">
<article class="card"><h3>Target parents for the moves</h3><ul class="targets">{target_rows}</ul>
<p class="sub">New anchors <code>*agama_xfce_recycled_testsuite</code> and <code>*agama_minimalx_recycled_testsuite</code> are needed (the parents exist already).</p></article>
<article class="card"><h3>AppArmor images</h3><p>The user requirement allows an AppArmor setup step. Proposed new parents
<code>create_hdd_agama_textmode_apparmor</code> and <code>create_hdd_agama_gnome_apparmor</code> need new
<code>agama_auto/opensuse/apparmor.jsonnet</code> / <code>gnome_apparmor.jsonnet</code> profiles (e.g. <code>software.patterns: ['apparmor']</code>
and <code>security=apparmor</code>). Upstream only ships <code>default</code>, <code>gnome</code>, <code>kde</code>, <code>xfce</code>, <code>basic_desktop</code> and <code>raid*</code>, so this needs to be written and verified.</p></article>
<article class="card"><h3>Cross-group consumers</h3><p>DVD <code>create_hdd_textmode</code> and <code>create_hdd_textmode_uefi</code> are consumed by
<code>opensuse_tumbleweed_kernel.yaml</code> and the development groups. Keep them until those groups move too.</p></article>
<article class="card"><h3>Asset name clashes</h3><p>Moved publishers (<code>create_swtpm_hdd*</code>, <code>security_build_nested_hdd</code>, <code>create_hdd_gnome_wicked</code>)
publish the same HDD names. If they are also left on DVD, the names clash within one BUILD.</p></article>
<article class="card"><h3>Machines change</h3><p><code>uefi</code>/<code>64bit</code>/<code>64bit_virtio</code> → <code>uefi-3G</code>
(<code>64bit-3G</code> for minimalx children). On agama, GNOME/KDE lose <code>64bit</code>, <code>Laptop_64</code>, <code>USBboot_64</code> coverage, and RAID loses <code>uefi</code>.</p></article>
<article class="card"><h3>RAM</h3><p>The agama textmode anchor sets <code>+QEMURAM: 1536</code>. The snippet re-adds a higher <code>+QEMURAM</code> where a test needed more (BCI, openscap, swtpm…).</p></article>
</div>
</section>

<div class="toolbar full-width" role="search">
<label for="filter">Filter testsuites</label>
<input id="filter" type="search" placeholder="e.g. container, yast2_, apparmor, 64bit" autocomplete="off">
<output id="filter-count" for="filter" aria-live="polite"></output>
</div>

{"".join(section(c, by[c]) for c in ORDER)}

<section class="prose" id="yaml">
<h2>Generated YAML</h2>
<p>Generated by <code>make_snippet.py</code>. A full copy of the job group with the moves applied is in
<a href="data/opensuse_tumbleweed.proposed.yaml"><code>data/opensuse_tumbleweed.proposed.yaml</code></a>.
It loads with PyYAML and <code>testsuite-diff</code> (<a href="diff-agama-before-vs-after.txt">agama before → after</a>: +118 = 116 moves + 2 AppArmor parents;
remaining <a href="diff-NET-vs-agama.proposed.txt">NET</a> / <a href="diff-DVD-vs-agama.proposed.txt">DVD</a> diffs).
The snippet below references anchors defined at the top of the job group, so it is not standalone YAML.</p>
<details class="group code">
<summary><span class="g-title">proposed-agama-scenarios.yaml</span> <span class="count">{snippet.count(chr(10))} lines</span></summary>
<pre><code>{e(snippet)}</code></pre>
</details>
</section>

</main>
<footer class="content-grid"><p>Generated by <code>docs/build_html.py</code> from <code>docs/data/classification.json</code>.
Regenerate with: <code>analyze.py → classify.py → make_snippet.py → build_html.py</code>.</p></footer>
<script>
{JS}
</script>
</body>
</html>
'''
    open(os.path.join(HERE, 'index.html'), 'w').write(page)
    print('wrote index.html', len(page), 'bytes')


CSS = r'''
@layer reset, tokens, base, layout, components;

@layer reset {
  *, *::before, *::after { box-sizing: border-box; }
  * { margin: 0; min-inline-size: 0; }
  html { -webkit-text-size-adjust: none; text-size-adjust: none; scrollbar-gutter: stable; }
  body { min-block-size: 100svh; line-height: 1.55; -webkit-font-smoothing: antialiased; }
  img, svg { display: block; max-inline-size: 100%; }
  input, button { font: inherit; }
  h1, h2, h3 { text-wrap: balance; line-height: 1.15; }
  p, li { text-wrap: pretty; }
}

@layer tokens {
  :root {
    color-scheme: light dark;
    --bg: light-dark(oklch(98.5% 0 none), oklch(17% 0.01 260));
    --surface: light-dark(oklch(100% 0 none), oklch(21% 0.012 260));
    --surface-2: light-dark(oklch(96% 0.005 260), oklch(25% 0.014 260));
    --text: light-dark(oklch(22% 0.01 260), oklch(93% 0.005 260));
    --muted: light-dark(oklch(48% 0.01 260), oklch(70% 0.01 260));
    --border: light-dark(oklch(90% 0.005 260), oklch(32% 0.012 260));
    --brand: light-dark(oklch(52% 0.13 150), oklch(75% 0.15 150));
    --move: light-dark(oklch(52% 0.14 150), oklch(76% 0.15 150));
    --adapt: light-dark(oklch(58% 0.14 70), oklch(80% 0.14 75));
    --redundant: light-dark(oklch(52% 0.12 250), oklch(75% 0.11 250));
    --blocked: light-dark(oklch(54% 0.18 25), oklch(72% 0.15 25));
    --radius: 0.75rem;
    --space: clamp(1rem, 0.8rem + 1vw, 1.5rem);
    --step-0: clamp(0.95rem, 0.9rem + 0.2vw, 1.05rem);
    --step-1: clamp(1.15rem, 1rem + 0.6vw, 1.4rem);
    --step-2: clamp(1.4rem, 1.1rem + 1.2vw, 2rem);
    --step-3: clamp(1.9rem, 1.3rem + 2.6vw, 3.2rem);
    --font: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
    --mono: ui-monospace, "SF Mono", "JetBrains Mono", Menlo, monospace;
    --shadow: 0 1px 2px oklch(0% 0 none / 0.06), 0 4px 16px oklch(0% 0 none / 0.06);
    interpolate-size: allow-keywords;
  }
  [data-cat="move"] { --c: var(--move); }
  [data-cat="adapt"] { --c: var(--adapt); }
  [data-cat="redundant"] { --c: var(--redundant); }
  [data-cat="blocked"] { --c: var(--blocked); }
}

@layer base {
  body { background: var(--bg); color: var(--text); font-family: var(--font); font-size: var(--step-0); }
  h1 { font-size: var(--step-3); letter-spacing: -0.02em; }
  h2 { font-size: var(--step-2); margin-block-end: 0.6em; }
  h3 { font-size: var(--step-1); margin-block-end: 0.4em; }
  p + p, p + ul, ul + p { margin-block-start: 0.75em; }
  a { color: var(--brand); text-underline-offset: 0.2em; text-decoration-thickness: 1px; }
  code, .mono { font-family: var(--mono); font-size: 0.88em; }
  :not(pre) > code { background: var(--surface-2); padding: 0.1em 0.35em; border-radius: 0.3em; overflow-wrap: anywhere; }
  :focus-visible { outline: 2px solid var(--brand); outline-offset: 2px; border-radius: 0.25rem; }
  .skip { position: absolute; inset-inline-start: 1rem; inset-block-start: -10rem; background: var(--surface); padding: 0.5rem 1rem; z-index: 10; }
  .skip:focus-visible { inset-block-start: 1rem; }
}

@layer layout {
  .content-grid {
    --pad: clamp(1rem, 4vw, 3rem);
    --content: 72rem;
    --breakout: 10rem;
    display: grid;
    grid-template-columns:
      [full-start] minmax(var(--pad), 1fr)
      [breakout-start] minmax(0, var(--breakout))
      [content-start] min(100% - var(--pad) * 2, var(--content)) [content-end]
      minmax(0, var(--breakout)) [breakout-end]
      minmax(var(--pad), 1fr) [full-end];
    row-gap: calc(var(--space) * 2);
  }
  .content-grid > * { grid-column: content; }
  .content-grid > .full-width { grid-column: breakout; }
  main { padding-block: calc(var(--space) * 2); }
}

@layer components {
  .hero {
    padding-block: calc(var(--space) * 3) calc(var(--space) * 2);
    background:
      radial-gradient(60rem 30rem at 85% -10%, color-mix(in oklch, var(--brand) 22%, transparent), transparent 70%),
      radial-gradient(40rem 20rem at 0% 110%, color-mix(in oklch, var(--redundant) 16%, transparent), transparent 70%);
    border-block-end: 1px solid var(--border);
  }
  .hero h1 { margin-block: 0.3em 0.5em; max-inline-size: 22ch; }
  .accent { color: var(--brand); }
  .eyebrow { text-transform: uppercase; letter-spacing: 0.08em; font-size: 0.78rem; color: var(--muted); font-weight: 600; }
  .lede { color: var(--muted); max-inline-size: 70ch; font-size: var(--step-0); }
  .sub { color: var(--muted); font-size: 0.85em; }

  .stats { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 13rem), 1fr)); gap: var(--space); margin-block-start: calc(var(--space) * 1.5); }
  .stat {
    display: grid; gap: 0.25rem; padding: var(--space); text-decoration: none; color: var(--text);
    background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius); box-shadow: var(--shadow);
    border-block-start: 4px solid var(--c);
  }
  .stat-num { font-size: var(--step-3); font-weight: 700; color: var(--c); font-variant-numeric: tabular-nums; line-height: 1; }
  .stat-label { font-weight: 600; }
  .stat-bar { block-size: 0.35rem; border-radius: 1rem; background: linear-gradient(to right, var(--c) var(--pct), color-mix(in oklch, var(--c) 15%, transparent) var(--pct)); }
  .stat:active { transform: translateY(1px); }

  .prose { max-inline-size: 80ch; }
  .steps { padding-inline-start: 1.25rem; display: grid; gap: 0.6rem; }
  .callout { margin-block-start: var(--space); padding: var(--space); border-radius: var(--radius); background: color-mix(in oklch, var(--brand) 9%, var(--surface)); border-inline-start: 4px solid var(--brand); }

  #plan, #prereq, #yaml { max-inline-size: none; }
  .phases { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 15rem), 1fr)); gap: var(--space); counter-reset: phase; }
  .phase { position: relative; padding: var(--space); padding-block-start: calc(var(--space) * 2.2); background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius); }
  .phase-n { position: absolute; inset-block-start: var(--space); inset-inline-start: var(--space); inline-size: 1.8rem; block-size: 1.8rem; display: grid; place-items: center; border-radius: 50%; background: var(--c); color: var(--bg); font-weight: 700; font-size: 0.9rem; }
  .phase h3 { margin-block-start: 0.2em; }
  .cards { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 20rem), 1fr)); gap: var(--space); }
  .card { padding: var(--space); background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius); }
  .targets { list-style: none; padding: 0; display: grid; gap: 0.35rem; margin-block-end: 0.75em; }
  .targets li { display: flex; justify-content: space-between; gap: 0.5rem; align-items: baseline; }

  .count { display: inline-block; min-inline-size: 1.8em; padding: 0.05em 0.5em; border-radius: 1em; text-align: center; font-size: 0.8rem; font-weight: 600; font-variant-numeric: tabular-nums; background: color-mix(in oklch, var(--c, var(--brand)) 16%, transparent); color: var(--c, var(--brand)); }
  .count.big { font-size: 1rem; vertical-align: middle; }

  .toolbar {
    position: sticky; inset-block-start: 0; z-index: 5;
    display: flex; flex-wrap: wrap; gap: 0.75rem; align-items: center;
    padding: 0.75rem var(--space); border: 1px solid var(--border); border-radius: var(--radius);
    background: color-mix(in oklch, var(--surface) 88%, transparent); backdrop-filter: blur(8px);
  }
  .toolbar label { font-weight: 600; }
  .toolbar input { flex: 1 1 16rem; padding: 0.5rem 0.75rem; border: 1px solid var(--border); border-radius: 0.5rem; background: var(--bg); color: var(--text); }
  .toolbar output { color: var(--muted); font-variant-numeric: tabular-nums; }

  .category { scroll-margin-block-start: 5rem; }
  .cat-head { padding-inline-start: var(--space); border-inline-start: 5px solid var(--c); margin-block-end: var(--space); }
  .cat-head h2 { margin-block: 0.2em 0.3em; }
  .cat-head .eyebrow { color: var(--c); }

  .group { background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius); margin-block-end: 0.75rem; overflow: clip; }
  .group > summary { cursor: pointer; padding: 0.8rem var(--space); display: flex; gap: 0.75rem; align-items: center; font-weight: 600; list-style: none; }
  .group > summary::-webkit-details-marker { display: none; }
  .group > summary::before { content: ""; inline-size: 0.5rem; block-size: 0.5rem; border-inline-end: 2px solid currentColor; border-block-end: 2px solid currentColor; rotate: -45deg; flex: none; }
  .group[open] > summary::before { rotate: 45deg; }
  .group > summary:active { background: var(--surface-2); }
  .g-title { overflow-wrap: anywhere; }
  .group::details-content { block-size: 0; overflow: clip; }
  .group[open]::details-content { block-size: auto; }

  .table-wrap { overflow-x: auto; border-block-start: 1px solid var(--border); }
  table { inline-size: 100%; border-collapse: collapse; font-size: 0.9rem; }
  th, td { text-align: start; vertical-align: top; padding: 0.65rem 0.75rem; border-block-end: 1px solid var(--border); overflow-wrap: anywhere; }
  thead th { position: sticky; inset-block-start: 0; background: var(--surface-2); font-size: 0.78rem; text-transform: uppercase; letter-spacing: 0.05em; color: var(--muted); white-space: nowrap; }
  tbody th { font-weight: 500; min-inline-size: 12rem; }
  tbody th code { font-weight: 600; background: none; padding: 0; }
  td:nth-child(3) { min-inline-size: 10rem; }
  td:nth-child(4), td:nth-child(5) { min-inline-size: 16rem; }
  tbody tr:last-child > * { border-block-end: 0; }
  tr[hidden] { display: none; }

  .chips { display: flex; gap: 0.25rem; margin-block-start: 0.3rem; flex-wrap: wrap; }
  .chip, .flag { display: inline-block; font-size: 0.72rem; padding: 0.05em 0.5em; border-radius: 1em; font-weight: 600; white-space: nowrap; }
  .chip { background: var(--surface-2); color: var(--muted); border: 1px solid var(--border); }
  .chip[data-flavor="NET"] { color: var(--redundant); border-color: color-mix(in oklch, var(--redundant) 40%, transparent); }
  .chip[data-flavor="DVD"] { color: var(--brand); border-color: color-mix(in oklch, var(--brand) 40%, transparent); }
  .flag { margin: 0 0.2rem 0.2rem 0; background: color-mix(in oklch, var(--c) 12%, transparent); color: var(--text); white-space: normal; overflow-wrap: normal; }
  .notes { margin-block-start: 0.4rem; padding-inline-start: 1rem; color: var(--muted); font-size: 0.85em; }
  .jobs { font-variant-numeric: tabular-nums; min-inline-size: 7rem; }
  .job { display: inline-block; font-family: var(--mono); font-size: 0.78rem; padding: 0.05em 0.4em; margin: 0 0.15rem 0.2rem 0; border-radius: 0.3rem; text-decoration: none; border: 1px solid var(--border); --r: var(--muted); color: var(--r); }
  .job[data-result="passed"] { --r: var(--move); }
  .job[data-result="softfailed"] { --r: var(--adapt); }
  .job[data-result="failed"], .job[data-result="incomplete"] { --r: var(--blocked); }
  .job[data-result="agama"] { --r: var(--redundant); }
  .job { background: color-mix(in oklch, var(--r) 8%, transparent); }

  pre { overflow-x: auto; padding: var(--space); background: var(--surface-2); font-size: 0.8rem; line-height: 1.45; max-block-size: 70svh; border-block-start: 1px solid var(--border); }
  footer { padding-block: calc(var(--space) * 2); border-block-start: 1px solid var(--border); color: var(--muted); font-size: 0.85rem; }

  @media (hover: hover) and (pointer: fine) {
    .stat:hover { border-color: var(--c); box-shadow: 0 6px 24px color-mix(in oklch, var(--c) 22%, transparent); }
    .group > summary:hover { background: var(--surface-2); }
    tbody tr:hover { background: color-mix(in oklch, var(--c) 5%, transparent); }
    .job:hover { border-color: var(--r); }
  }

  @media (prefers-reduced-motion: no-preference) {
    .stat { transition: box-shadow 200ms ease-out, border-color 200ms ease-out, transform 100ms ease-out; }
    .group > summary::before { transition: rotate 200ms ease-out; }
    .group::details-content { transition: block-size 250ms ease-out, content-visibility 250ms allow-discrete; }
    html { scroll-behavior: smooth; }
  }

  @media print {
    .toolbar, .skip { display: none; }
    .group::details-content { block-size: auto; }
  }
}
'''

JS = r'''
(() => {
  const input = document.getElementById('filter');
  const out = document.getElementById('filter-count');
  const rows = [...document.querySelectorAll('tbody tr[data-search]')];
  const groups = [...document.querySelectorAll('.category .group')];
  const initial = new Map(groups.map(g => [g, g.open]));
  const apply = () => {
    const q = input.value.trim().toLowerCase();
    let shown = 0;
    for (const r of rows) {
      const hit = !q || q.split(/\s+/).every(t => r.dataset.search.includes(t));
      r.hidden = !hit;
      shown += hit;
    }
    for (const g of groups) {
      const any = g.querySelector('tbody tr:not([hidden])');
      g.hidden = !any;
      g.open = q ? !!any : initial.get(g);
    }
    out.value = q ? `${shown} of ${rows.length} testsuites` : `${rows.length} testsuites`;
  };
  input.addEventListener('input', apply);
  apply();
})();
'''

if __name__ == '__main__':
    main()
