# -*- coding: utf-8 -*-
"""tp_review 후속: (a) k일째 종가에 팔았을 때 vs 계속 보유 (b) +5% 도달 종목의 도달 전 최대 하락"""
import numpy as np, pandas as pd
exec(open('tp_review.py', encoding='utf-8').read().split('# ───────────────────────── T1')[0])
src = open('tp_review.py', encoding='utf-8').read()
exec(src[src.index('def sim('):src.index('RULES = {')])
t['grp'] = np.where(t.strat.str.endswith('-B'), 'B형', 'A형')
COSTH = 0.25
print('\n=== (a) k일째 종가 시점: 지금 팔기 vs 계속 보유(SL-8 / +3%후 고점-5% / 20일 근사) ===')
print('값 = 계속 보유 결과 - 지금 판 결과 (%p, 음수면 파는 게 나음)')
for k in (0, 1, 2, 3):
    rows = []
    for i in t.index:
        a = PATH[i]
        if len(a) <= k + 1:
            continue
        ck = a[k][3]
        # k일째까지 이미 청산됐으면 제외: 근사적으로 k일까지 저가가 -8 미만 또는 트레일 발동 여부 체크
        pre = sim(a[:k + 1], td=99)
        if k > 0 and any(a[j][2] <= -8 for j in range(1, k + 1)):
            continue
        hold = sim(a)
        rows.append((i, ck, hold - ck))
    d = pd.DataFrame(rows, columns=['i', 'ck', 'diff']).set_index('i')
    d['period'] = t.loc[d.index, 'period']; d['grp'] = t.loc[d.index, 'grp']
    d['bin'] = pd.cut(d.ck, [-99, -5, -3, -1, 0, 1, 3, 5, 99], labels=['<-5', '-5~-3', '-3~-1', '-1~0', '0~1', '1~3', '3~5', '>5'])
    x = d.groupby(['bin', 'period'])['diff'].agg(['count', 'mean']).round(2).unstack('period')
    print(f'\n-- {k}일째 종가 구간별 (0 = 매수일 종가)')
    print(x.to_string())
    y = d.groupby(['bin', 'grp'])['diff'].mean().round(2).unstack('grp')
    print(y.to_string())

print('\n=== (b) 10거래일 안에 +5% 이상 닿은 종목: 처음 +5% 닿기 전 최대 하락 ===')
rows = []
for i in t.index:
    a = PATH[i][1:11]
    hit = np.where(a[:, 1] >= 5)[0]
    if len(hit) == 0:
        continue
    j = hit[0]
    rows.append((i, float(a[:j + 1, 2].min()), j + 1))
d = pd.DataFrame(rows, columns=['i', 'dip', 'day']).set_index('i')
d['period'] = t.loc[d.index, 'period']
print('대상', len(d), '/', len(t))
print(d.groupby('period').dip.describe(percentiles=[.1, .25, .5, .75, .9]).round(2).to_string())
for th in (-3, -5, -8):
    print(f'도달 전 {th}% 아래로 빠졌던 비율:', (d.dip <= th).groupby(d.period).mean().round(3).to_dict())
print('\n전체 거래 중 10일 내 저가 -5% 이하 찍은 뒤 +5% 회복 비율:')
r = []
for i in t.index:
    a = PATH[i][1:11]
    lo = np.where(a[:, 2] <= -5)[0]
    if len(lo) == 0: continue
    j = lo[0]
    r.append((t.loc[i, 'period'], bool((a[j:, 1] >= 5).any()), bool((a[j:, 1] >= 0).any())))
r = pd.DataFrame(r, columns=['period', 'rec5', 'rec0'])
print(r.groupby('period').agg(n=('rec5', 'size'), 회복5=('rec5', 'mean'), 본전회복=('rec0', 'mean')).round(3).to_string())
