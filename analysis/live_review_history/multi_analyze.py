"""8단계: 다년(2023-01~2026-11) 항목 검증 → out/multi_results.json / .txt

반기(H) 8개 구간별로 같은 방향인지 본다. 평가: f2/f5 (다음날 시가 → 2/5거래일 종가),
x = 같은 날 같은 전략 후보 평균 차감. IC = 날짜별 스피어만 평균, t = 평균/표준오차.
"""
import os, json
import numpy as np
import pandas as pd
from scipy.stats import spearmanr

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, 'out')
u = pd.read_csv(os.path.join(OUT, 'multi_universe.csv'), dtype={'code': str, 'signal_date': str}, low_memory=False)
u = u[u.f5.notna() & u.entry_open.notna()].copy()
u['half'] = u.signal_date.str[:4] + np.where(u.signal_date.str[4:6].astype(int) <= 6, 'H1', 'H2')
u['atr_pct'] = u.row_atr14 / u.row_close * 100
HALVES = sorted(u.half.unique())


def ic(df, col, y):
    v = []
    for _, g in df.groupby('signal_date'):
        g = g[[col, y]].dropna()
        if len(g) >= 8 and g[col].nunique() > 1:
            v.append(spearmanr(g[col], g[y]).correlation)
    v = pd.Series(v).dropna()
    if len(v) < 5:
        return None
    return [round(v.mean(), 3), round(v.mean() / (v.std() / np.sqrt(len(v))), 2), len(v)]


def by_half(df, col, y='f5'):
    out = {h: ic(g, col, y) for h, g in df.groupby('half')}
    allv = ic(df, col, y)
    signs = [np.sign(v[0]) for v in out.values() if v]
    return {'all': allv, 'halves': out, 'pos': int(sum(s > 0 for s in signs)), 'neg': int(sum(s < 0 for s in signs))}


def demean(df, cols=('f2', 'f5', 'hi3', 'lo3')):
    df = df.copy()
    for c in cols:
        df[c + 'x'] = df[c] - df.groupby('signal_date')[c].transform('mean')
    return df


R = {}
# ── B ──
B = demean(u[u.b_total.notna()])
R['B_n'] = len(B)
B_ITEMS = ['b_total', 'b_score_a', 'b_score_b', 'b_score_c', 'b_score_d', 'b_score_e', 'b_score_f', 'b_score_g', 'b_score_penalty',
           'b_bfs', 'b_div', 'b_x9', 'b_ma120', 'b_rsi50', 'b_bbtouch', 'b_bbpos', 'b_vol', 'b_macd', 'b_recov', 'b_inst', 'b_foreign',
           'b_pen_atr', 'b_fund_raw', 'v_bbpos', 'v_vol5_20', 'atr_pct', 'row_d1_diff_rate', 'row_rsi14', 'gap']
R['B_items'] = {c: {'f5': by_half(B, c, 'f5'), 'f2': by_half(B, c, 'f2'), 'mean': round(B[c].mean(), 2), 'nuniq': int(B[c].nunique())}
                for c in B_ITEMS if c in B}


def buckets(df, col, edges, labels, ys=('f2x', 'f5x', 'hi3', 'lo3', 'f5')):
    df = df.copy()
    df['bk'] = pd.cut(df[col], edges, labels=labels)
    res = {}
    for (h, b), g in df.groupby(['half', 'bk'], observed=True):
        res.setdefault(str(b), {})[h] = {'n': len(g), **{y: round(g[y].mean(), 2) for y in ys}}
    for b, g in df.groupby('bk', observed=True):
        res.setdefault(str(b), {})['ALL'] = {'n': len(g), **{y: round(g[y].mean(), 2) for y in ys},
                                             'win5': round((g.f5 > 0).mean() * 100, 1)}
    return res


ATR_E, ATR_L = [0, 3, 4, 5, 6, 7, 8, 10, 100], ['<3', '3-4', '4-5', '5-6', '6-7', '7-8', '8-10', '10+']
R['B_atr'] = buckets(B, 'atr_pct', ATR_E, ATR_L)
R['B_bbpos'] = buckets(B, 'v_bbpos', [-9, .2, .3, .4, .5, .56, .65, 9], ['<.2', '.2-.3', '.3-.4', '.4-.5', '.5-.56', '.56-.65', '.65+'])
R['B_gap'] = buckets(B, 'gap', [-99, -2, -0.5, 0.5, 2, 99], ['<-2', '-2~-0.5', '±0.5', '0.5~2', '2+'])
# 기준선 (재무 0인 2026-04 이전과 이후 분리)
BQ = {}
for th in (80, 90, 95, 100, 110, 120):
    for h, g in B.groupby('half'):
        q = g[g.b_total >= th]
        BQ.setdefault(str(th), {})[h] = {'n': len(q), 'f5x': round(q.f5x.mean(), 2), 'f5': round(q.f5.mean(), 2)} if len(q) else None
R['B_threshold'] = BQ
# 신호 수명: B 자격(≥95) 종목의 f0..f10 평균 (후보 평균 차감 전/후)
curve = {}
for h, g in B.groupby('half'):
    q = g[g.b_total >= 95]
    curve[h] = [round(q[f'f{k}'].mean(), 2) for k in range(11) if f'f{k}' in q]
    curve[h + '_pool'] = [round(g[f'f{k}'].mean(), 2) for k in range(11) if f'f{k}' in g]
R['B_curve'] = curve

# ── A (BreakoutV3) ──
A = demean(u[u.a_total.notna()])
R['A_n'] = len(A)
A_ITEMS = ['a_total', 'a_score_a', 'a_score_b', 'a_score_c', 'a_score_d', 'a_score_e', 'a_score_f', 'a_score_g', 'a_score_penalty',
           'atr_pct', 'a_vol_ratio', 'a_kijun_gap', 'a_bbpos', 'a_rsi', 'a_mfi', 'a_adx', 'a_d1', 'gap']
R['A_items'] = {c: {'f5': by_half(A, c, 'f5'), 'f2': by_half(A, c, 'f2'), 'mean': round(A[c].mean(), 2)} for c in A_ITEMS if c in A}
R['A_atr'] = buckets(A, 'atr_pct', ATR_E, ATR_L)
AQ = {}
for th in (90, 100, 110, 120, 130):
    for h, g in A.groupby('half'):
        q = g[g.a_total >= th]
        AQ.setdefault(str(th), {})[h] = {'n': len(q), 'f5x': round(q.f5x.mean(), 2), 'f5': round(q.f5.mean(), 2)} if len(q) else None
R['A_threshold'] = AQ
R['A_gap'] = buckets(A, 'gap', [-99, -2, -0.5, 0.5, 2, 99], ['<-2', '-2~-0.5', '±0.5', '0.5~2', '2+'])

json.dump(R, open(os.path.join(OUT, 'multi_results.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1, default=str)
print('ok', R['B_n'], R['A_n'], HALVES)
