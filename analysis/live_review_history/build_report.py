"""6단계: journal.json + cf_results.json → out/report.html"""
import os, json, html
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, 'out')
J = json.load(open(os.path.join(OUT, 'journal.json'), encoding='utf-8'))
C = json.load(open(os.path.join(OUT, 'cf_results.json'), encoding='utf-8'))
E = html.escape
MONTHS = ['202603', '202604', '202605', '202606', '202607', '202608', '202609', '202610', '202611']


def n(v, d=2, suf='', sign=True):
    if v is None or v != v:
        return '<td class="num mu">–</td>'
    cls = 'up' if v > 0 else 'dn' if v < 0 else ''
    s = f'{v:+.{d}f}' if sign else f'{v:.{d}f}'
    return f'<td class="num {cls}">{s}{suf}</td>'


def plain(v, d=0, suf=''):
    return '<td class="num">–</td>' if v is None else f'<td class="num">{v:,.{d}f}{suf}</td>'


# ── 1. 실전 성과 ──
PNAME = {'P1': '3/9~5/22 · sim=3', 'P2': '5/27~8/26 · sim=6', 'P3': '9/1~11/30 · sim=11'}
SNAME = {'H': 'HybridV2', 'A': 'A', 'B': 'B', 'D': 'D(수동 성격)', 'E': 'E'}
live = ''
for p in ('P1', 'P2', 'P3'):
    pr = J['period'][p]
    live += (f"<tr class='tot'><td>{PNAME[p]}</td><td>전체</td>{plain(pr['n'])}{plain(pr['win'], 1, '%')}{n(pr['avg'], 2, '%')}"
             f"{plain(pr['pf'], 2)}{n(pr['pnl_k'] / 100, 1, '', True).replace('</td>', '만</td>')}{n(pr['xfwd5'], 2, '%p')}"
             f"<td class='num'>{pr['kospi']:+.0f}% / {pr['kosdaq']:+.0f}%</td></tr>")
    for k, v in J['period_strategy'].items():
        pp, s = k.split('|')
        if pp != p or s == 'H' or v['n'] < 20:
            continue
        live += (f"<tr><td></td><td>{SNAME[s]}</td>{plain(v['n'])}{plain(v['win'], 1, '%')}{n(v['avg'], 2, '%')}"
                 f"{plain(v['pf'], 2)}{n(v['pnl_k'] / 100, 1).replace('</td>', '만</td>')}{n(v['xfwd5'], 2, '%p')}<td></td></tr>")

# ── 2. 버전별 ──
ver = ''
for k, v in J['version'].items():
    p, vn, s = k.split('|')
    if v['n'] < 20:
        continue
    ver += (f"<tr><td>{E(PNAME[p].split(' · ')[1])}</td><td>{E(vn)}</td><td>{SNAME[s]}</td>{plain(v['n'])}"
            f"{plain(v['win'], 1, '%')}{n(v['avg'], 2, '%')}{plain(v['pf'], 2)}{n(v['xfwd5'], 2, '%p')}</tr>")

# ── 3. 반사실 선택 ──
TN = {'S3': 'sim=3 HybridV2 (120점, ROE 가점 근사)', 'S6A': 'sim=6 A BreakoutV3 (110점)', 'S6B': 'sim=6 B ReversalV3 (110점)',
      'S11A': 'sim=11 A BreakoutV6 (9조건)', 'S11B': 'sim=11 B ReversalV4 (100점)'}
cf = ''
for t in TN:
    cells = ''
    for p in ('P1', 'P2', 'P3'):
        s = C['selection'].get(f'{t}|{p}', {}).get('picked')
        ic = C['total_ic'].get(f'{t}|{p}') or [None, None, 0]
        if not s:
            cells += '<td class="num mu">–</td>' * 3
            continue
        cells += f"<td class='num'>{s['n']:,}</td>" + n(s['f5x'], 2) + n(ic[1], 1) if ic[1] is not None else \
            f"<td class='num'>{s['n']:,}</td>" + n(s['f5x'], 2) + '<td class="num mu">–</td>'
    cf += f"<tr><td>{E(TN[t])}</td>{cells}</tr>"

# ── 4. 월별 ──
mon = ''
for t in TN:
    cells = ''
    for m in MONTHS:
        s = C['selection_month'].get(f'{t}|{m}')
        if not s:
            cells += '<td class="hm" style="--v:0">–</td>'
            continue
        v = max(-3, min(3, s['f5x']))
        cells += f"<td class='hm' style='--v:{v / 3:.2f}' title='{s['n']}건'>{s['f5x']:+.1f}<small>{s['n']}</small></td>"
    mon += f"<tr><th>{E(TN[t].split(' (')[0])}</th>{cells}</tr>"

# ── 5. 항목 히트맵 ──
VERD = {}
for k, v in C['items'].items():
    ms = [x[1] for x in v['months']]
    pos = sum(1 for x in ms if x and x > 0); neg = sum(1 for x in ms if x and x < 0)
    t = v['all'][1] or 0
    if t >= 2 and pos >= 7: VERD[k] = ('일관된 플러스', 'g')
    elif t <= -2 and neg >= 7: VERD[k] = ('일관된 역방향', 'b')
    elif abs(t) >= 2: VERD[k] = ('기간 따라 다름', '')
    else: VERD[k] = ('효과 없음', '')
GT = {'S3': 'sim=3 HybridV2', 'S6A': 'sim=6 A BreakoutV3', 'S6B': 'B ReversalV3 = 현행 B와 같은 코드'}
items = ''
for g, gt in GT.items():
    items += f"<tr class='grp'><th colspan='14'>{E(gt)}</th></tr>"
    for k, v in C['items'].items():
        if not k.startswith(g + '|'):
            continue
        cells = ''
        md = dict(v['months'])
        for m in MONTHS:
            ic = md.get(m)
            if ic is None:
                cells += '<td class="hm" style="--v:0">·</td>'
            else:
                cells += f"<td class='hm' style='--v:{max(-1, min(1, ic / 0.15)):.2f}'>{ic * 100:+.0f}</td>"
        vd = VERD[k]
        a = v['all']
        items += (f"<tr><th>{E(v['name'])}</th>{cells}<td class='num'>{a[0]:+.3f}</td><td class='num'>{a[1]:+.1f}</td>"
                  f"<td><span class='pill {vd[1]}'>{vd[0]}</span></td></tr>")

# ── 6. B 기준선 ──
bt = ''
for th in (80, 90, 95, 100, 110, 120, 130):
    cells = ''
    for p in ('P1', 'P2', 'P3'):
        s = C['b_threshold'].get(f'{th}|{p}')
        cells += (f"<td class='num'>{s['n']:,}</td>" + n(s['f5x'], 2) + plain(s['win5'], 0, '%')) if s else '<td></td>' * 3
    mark = ' class="cur"' if th in (95, 110) else ''
    bt += f"<tr{mark}><td>{th}점 이상{' · sim=6' if th == 110 else ' · sim=11 실효' if th == 95 else ''}</td>{cells}</tr>"

page = open(os.path.join(HERE, 'report_template.html'), encoding='utf-8').read()
for k, v in {'LIVE': live, 'VER': ver, 'CF': cf, 'MON': mon, 'ITEMS': items, 'BT': bt}.items():
    page = page.replace(f'<!--{k}-->', v)
open(os.path.join(OUT, 'report.html'), 'w', encoding='utf-8').write(page)
print('report.html', len(page))
