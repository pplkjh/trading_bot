# -*- coding: utf-8 -*-
"""tp_followup 에서 나온 후보 규칙 검증: 조기 익절(k일째 종가 >= x) / 매수일 종가 손절"""
import numpy as np, pandas as pd
exec(open('tp_review.py', encoding='utf-8').read().split('# ───────────────────────── T1')[0])
t['grp'] = np.where(t.strat.str.endswith('-B'), 'B형', 'A형')

def sim2(a, sl=-8.0, act=3.0, trail=5.0, td=20, d0cut=None, early=None, confirm=None):
    if d0cut is not None and a[0][3] <= d0cut:
        return a[0][3]
    peak = max(0.0, a[0][3])
    for k in range(1, min(len(a), td + 1)):
        o, h, lo, cl = a[k]
        tstop = peak - trail if (trail is not None and peak >= act) else -1e9
        s = max(sl, tstop)
        if o <= s: return o
        if lo <= s: return s
        peak = max(peak, h)
        if early is not None and k in early[0] and cl >= early[1]:
            return cl
        if confirm is not None and k == confirm[0] and cl < confirm[1]:
            return cl
        if k == td: return cl
    return a[-1][3]

R = {
 '기준(SL-8,+3%후 -5%,20일)': {},
 '매수일 종가<=-3 청산': dict(d0cut=-3),
 '2일째 종가>=+5 익절': dict(early=((2,), 5)),
 '3일째 종가>=+5 익절': dict(early=((3,), 5)),
 '2~3일째 종가>=+5 익절': dict(early=((2, 3), 5)),
 '1~3일째 종가>=+5 익절': dict(early=((1, 2, 3), 5)),
 '1~5일째 종가>=+5 익절': dict(early=((1, 2, 3, 4, 5), 5)),
 '1~3일째 종가>=+3 익절': dict(early=((1, 2, 3), 3)),
 '1~3일째 종가>=+8 익절': dict(early=((1, 2, 3), 8)),
 '매수일<=-3 청산 + 1~3일째>=+5 익절': dict(d0cut=-3, early=((1, 2, 3), 5)),
 '매수일<=-3 + 1~3일째>=+5 + 1일째<0 청산': dict(d0cut=-3, early=((1, 2, 3), 5), confirm=(1, 0)),
 'SL-5 + 매수일<=-3 + 1~3일째>=+5': dict(sl=-5, d0cut=-3, early=((1, 2, 3), 5)),
}
rows = []
for n, kw in R.items():
    r = pd.Series([sim2(PATH[i], **kw) for i in t.index], index=t.index) - COST
    d = {'rule': n, 'avg': r.mean(), 'win': (r > 0).mean()}
    for P in PER: d[P] = r[t.period == P].mean()
    for g in ('A형', 'B형'): d[g] = r[t.grp == g].mean()
    for P in PER:
        for g in ('A형', 'B형'):
            m = (t.period == P) & (t.grp == g)
            if m.sum() >= 30: d[f'{P}{g[0]}'] = r[m].mean()
    mm = r.groupby(t.bd.str[:6]).mean(); d['월+'] = f'{int((mm > 0).sum())}/{len(mm)}'
    rows.append(d)
X = pd.DataFrame(rows)
b = X.iloc[0]
for c in [c for c in X.columns if c not in ('rule', 'win', '월+')]:
    X['Δ' + c] = X[c] - b[c] if c == 'avg' else X[c] - b[c]
print(X[['rule', 'avg', 'win', 'P1', 'P2', 'P3', 'A형', 'B형', '월+']].round(2).to_string(index=False))
print('\n기준 대비 개선폭(%p) — 세부 칸별')
cols = [c for c in X.columns if c.startswith('Δ')]
print(X[['rule'] + cols].round(2).to_string(index=False))
X.to_csv('out/tp/t6_rules2.csv', index=False, encoding='utf-8-sig')
