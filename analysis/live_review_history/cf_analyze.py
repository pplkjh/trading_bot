"""5단계: 반사실 결과 분석 → out/cf_results.json, out/cf_results.txt

기간(진입일 기준): P1 ~5/26, P2 5/27~8/31, P3 9/1~
평가: f2 = 신호 다음날 시가 매수 → 2거래일째 종가, f5 동일 5거래일
      x = 같은 날 그 전략 후보 풀 평균을 뺀 값 (시장·풀 효과 제거)
항목 분석: 전략별 score_* 원점수의 날짜별 순위상관(IC) 평균, t, 월별 부호
실제 매수: 각 DB에 저장된 score_* 와 실현수익(ret)·fwd5 의 순위상관
"""
import os, json
import numpy as np
import pandas as pd
from scipy.stats import spearmanr

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, 'out')

u = pd.read_csv(os.path.join(OUT, 'cf_universe.csv'), dtype={'code': str, 'signal_date': str, 'entry_date': str}, low_memory=False)
u = u[u.f2.notna()].copy()
ed = u.entry_date.fillna(u.signal_date).astype(str).str[:8]
u['period'] = np.where(ed <= '20260526', 'P1', np.where(ed <= '20260831', 'P2', 'P3'))
u['month'] = ed.str[:6]

ITEMS = {
    'S3': {'score_a': 'A 모멘텀(50)', 'score_b': 'B 평균회귀(20)', 'score_c': 'C 추세강도(50)', 'score_d': 'D 거래량·수급(40)',
           'score_e': 'E 시장상대강도(30)', 'score_f': 'F 주봉추세(10)', 'score_penalty': '감점'},
    'S6A': {'score_a': 'a 셋업품질(50)', 'score_b': 'b BB돌파·MA정렬(60)', 'score_c': 'c ADX 초입(10)', 'score_d': 'd MACD 전환(30)',
            'score_e': 'e RSI50 돌파(30)', 'score_f': 'f BB 활성도(20)', 'score_g': 'g 기관·외국인(20)', 'score_penalty': '감점'},
    'SB': {'score_a': 'A RSI 신호(65)', 'score_b': 'B 재무(40)', 'score_c': 'C 장기추세(55)', 'score_d': 'D BB 사이클(10)',
           'score_e': 'E 거래량·MACD(15)', 'score_f': 'F 회복 모멘텀(15)', 'score_g': 'G 수급(20)', 'score_penalty': '감점(ATR)'},
}


def daily_ic(df, col, y='f2'):
    vals = []
    for _, g in df.groupby('signal_date'):
        g = g[[col, y]].dropna()
        if len(g) >= 8 and g[col].nunique() > 1:
            vals.append(spearmanr(g[col], g[y]).correlation)
    v = pd.Series(vals).dropna()
    if len(v) < 5:
        return None, None, len(v)
    return round(v.mean(), 3), round(v.mean() / (v.std() / np.sqrt(len(v))), 2), len(v)


def pool(tag):
    """전략별 채점 풀과 컬럼 접두사"""
    if tag == 'S3':
        d = u[(u.in_s3 == 1) & u.s3_total.notna()].copy(); pre = 's3_'
        d['tot'], d['q'] = d.s3_total, d.s3_q_lo
    elif tag == 'S6A':
        d = u[(u.in_ab == 1) & u.s6_a_total.notna()].copy(); pre = 's6_'
        d['tot'] = d.s6_a_total; d['q'] = ((d.s6_pick == 'A') & (d.s6_total >= 110)).astype(int)
    elif tag == 'S6B':
        d = u[(u.in_ab == 1) & u.s6_b_total.notna()].copy(); pre = 's6_'
        d['tot'] = d.s6_b_total; d['q'] = ((d.s6_pick == 'B') & (d.s6_total >= 110)).astype(int)
    elif tag == 'S11B':
        d = u[(u.in_ab == 1) & u.s11_b_total.notna()].copy(); pre = 's11_'
        d['tot'] = d.s11_b_total; d['q'] = ((d.s11_pick == 'B') & (d.s11_total >= 100)).astype(int)
    elif tag == 'S11A':
        d = u[(u.in_ab == 1) & u.s11_a_total.notna()].copy(); pre = 's11_'
        d['tot'] = d.s11_a_total; d['q'] = ((d.s11_pick == 'A') & (d.s11_total >= 5)).astype(int)
    for y in ('f2', 'f5'):
        d[y + 'x'] = d[y] - d.groupby('signal_date')[y].transform('mean')
    # 전체 후보(합집합) 평균 대비도 같이
    for y in ('f2', 'f5'):
        d[y + 'u'] = d[y] - d.signal_date.map(u.groupby('signal_date')[y].mean())
    return d, pre


def sel_stats(g):
    return {'n': int(len(g)), 'days': int(g.signal_date.nunique()), 'f2': round(g.f2.mean(), 2), 'f5': round(g.f5.mean(), 2),
            'f2x': round(g.f2x.mean(), 2), 'f5x': round(g.f5x.mean(), 2), 'f5u': round(g.f5u.mean(), 2),
            'win5': round((g.f5 > 0).mean() * 100, 1), 'lo3': round(g.lo3.mean(), 2), 'hi3': round(g.hi3.mean(), 2)}


R = {'selection': {}, 'selection_month': {}, 'total_ic': {}, 'items': {}, 'b_threshold': {}, 'trades_items': {}}
for tag in ('S3', 'S6A', 'S6B', 'S11A', 'S11B'):
    d, pre = pool(tag)
    for p, g in d.groupby('period'):
        q = g[g.q == 1]
        R['selection'][f'{tag}|{p}'] = {'pool': sel_stats(g), 'picked': sel_stats(q) if len(q) else None}
        R['total_ic'][f'{tag}|{p}'] = daily_ic(g, 'tot', 'f5')
    for m, g in d.groupby('month'):
        q = g[g.q == 1]
        if len(q):
            R['selection_month'][f'{tag}|{m}'] = sel_stats(q)
    key = 'S3' if tag == 'S3' else 'S6A' if tag in ('S6A',) else 'SB' if tag in ('S6B', 'S11B') else None
    if key and tag in ('S3', 'S6A', 'S6B'):
        # 항목은 '그 전략이 채택된 행'에만 저장되어 있다(best 결과) → A/B 각자 채택 행만
        dd = d if tag == 'S3' else d[d.s6_pick == ('A' if tag == 'S6A' else 'B')]
        for col, nm in ITEMS[key].items():
            c = pre + col
            if c not in dd:
                continue
            row = {'name': nm, 'mean': round(dd[c].mean(), 2), 'nunique': int(dd[c].nunique())}
            for p, g in dd.groupby('period'):
                row[p] = daily_ic(g, c, 'f5')
            months = []
            for m, g in dd.groupby('month'):
                ic = daily_ic(g, c, 'f5')[0]
                months.append((m, ic))
            row['months'] = months
            row['all'] = daily_ic(dd, c, 'f5')
            R['items'][f'{tag}|{col}'] = row

# B 기준선: 같은 B 코드(V3 원점수)로 기준 90/95/100/110/120
d, _ = pool('S6B')
d = d[d.s6_pick == 'B']
for th in (80, 90, 95, 100, 110, 120, 130):
    for p, g in d.groupby('period'):
        q = g[g.tot >= th]
        R['b_threshold'][f'{th}|{p}'] = sel_stats(q) if len(q) else None

# 실제 매수의 저장 점수 vs 결과
T = pd.read_csv(os.path.join(OUT, 'trades_all.csv'), dtype={'code': str}, low_memory=False)
for (p, s), g in T.groupby(['period', 'strategy']):
    if len(g) < 25:
        continue
    key = 'S3' if s == 'H' else ('S6A' if (p == 'P2' and s == 'A') else 'SB' if s == 'B' else None)
    if not key:
        continue
    for col, nm in ITEMS[key].items():
        if col not in g or g[col].nunique() < 2:
            continue
        out = {'name': nm, 'n': int(g[col].notna().sum()), 'mean': round(g[col].mean(), 2)}
        for y in ('ret', 'fwd5', 'xfwd5'):
            h = g[[col, y]].dropna()
            out[y] = round(spearmanr(h[col], h[y]).correlation, 3) if len(h) > 10 else None
        # 상/하위 절반 비교 (실현)
        med = g[col].median()
        hi, lo = g[g[col] > med], g[g[col] <= med]
        out['hi_ret'], out['lo_ret'] = round(hi.ret.mean(), 2), round(lo.ret.mean(), 2)
        R['trades_items'][f'{p}|{s}|{col}'] = out
    h = g[['composite_score', 'ret', 'fwd5']].dropna()
    R['trades_items'][f'{p}|{s}|composite'] = {'n': len(h), 'ret': round(spearmanr(h.composite_score, h.ret).correlation, 3),
                                                'fwd5': round(spearmanr(h.composite_score, h.fwd5).correlation, 3)}

json.dump(R, open(os.path.join(OUT, 'cf_results.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1, default=str)
with open(os.path.join(OUT, 'cf_results.txt'), 'w', encoding='utf-8') as f:
    for k, v in R.items():
        f.write(f'\n##### {k}\n')
        for kk, vv in v.items():
            f.write(f'{kk}: {vv}\n')
print('ok')
