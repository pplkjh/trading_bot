"""
실전 모의 3기간 전수 정밀 검토 — 매수 후보 선정 중심 (분석 전용, DB 쓰기 없음)

P1 = sim=3  HybridV2           jackbot3_imi1  2026-03-09~05-22
P2 = sim=6  BreakoutV3+ReversalV3 jackbot4_imi1 2026-05-27~08-26
P3 = sim=11 BreakoutV6+ReversalV4(+E,D) jackbot6_imi1 2026-09-01~11-30

S1 실제 성과 (기간·전략·월)               -> out/deep/s1_*.csv
S2 같은 날 같은 후보 안에서 전략별 선택력 (cf_universe 반사실, 9개월 전부)  -> s2_*.csv
S3 실제 매수 종목 프로필 vs 그날 후보 풀   -> s3_*.csv
S4 매수 후 10거래일 주가 흐름 유형         -> s4_*.csv
S5 점수 항목별 예측력 (풀 내 순위상관, 월별 부호) -> s5_*.csv
S6 손실 유형 종목이 가진 공통 특징 (필터 부족분) -> s6_*.csv
"""
import os
import numpy as np
import pandas as pd
import pymysql

OUT = 'out/deep'
os.makedirs(OUT, exist_ok=True)
pd.set_option('display.width', 260)
pd.set_option('display.max_columns', 40)
pd.set_option('display.max_rows', 200)


def P(title):
    print('\n' + '=' * 100 + '\n' + title + '\n' + '=' * 100)


# ---------------------------------------------------------------- 데이터
t = pd.read_csv('out/trades_all.csv', dtype={'code': str})
t = t[t.closed.astype(str).isin(['True', '1'])].merge(pd.read_csv('out/_price_chk.csv'), on=['period', 'trade_id'])
t = t[t.chk == 'in'].copy().reset_index(drop=True)
t['m'] = t.buy_date.astype(str).str[:6]
t['bd'] = t.buy_date.astype(str).str[:8]
t['strat'] = t.period + '-' + t.strategy.astype(str)
num = lambda c: pd.to_numeric(t[c], errors='coerce')
for c in ['ret_net', 'fwd5', 'xfwd5', 'kq5', 'pnl_norm', 'sig_vol_ratio', 'pre_r5', 'sig_atr_pct']:
    t[c] = num(c)
SNAME = {'P1-H': 'sim3 (HybridV2)', 'P2-A': 'sim6 A (BreakoutV3)', 'P2-B': 'sim6 B (ReversalV3)',
         'P3-A': 'sim11 A (BreakoutV6)', 'P3-B': 'sim11 B (ReversalV4)', 'P2-D': 'sim6 D', 'P3-D': 'sim11 D', 'P3-E': 'sim11 E'}
MAIN = ['P1-H', 'P2-A', 'P2-B', 'P3-A', 'P3-B']


def pf(x):
    g, l = x[x > 0].sum(), -x[x < 0].sum()
    return round(g / l, 2) if l > 0 else np.nan


# ================================================================ S1
P('S1. 실제 성과 — 기간·전략별 (체결가 정상 거래만, 비용 0.25%p 차감)')
s1 = t.groupby('strat').agg(n=('ret_net', 'size'), win=('ret_net', lambda x: (x > 0).mean() * 100),
                            avg=('ret_net', 'mean'), med=('ret_net', 'median'), pf=('ret_net', pf),
                            pnl_만=('pnl_norm', lambda x: x.sum() / 1e4), fwd5=('fwd5', 'mean'),
                            kosdaq5=('kq5', 'mean'), xfwd5=('xfwd5', 'mean'),
                            hold=('hold_tdays', lambda x: pd.to_numeric(x, errors='coerce').mean())).round(2)
s1.insert(0, 'name', s1.index.map(SNAME))
print(s1.to_string())
s1.to_csv(f'{OUT}/s1_by_strategy.csv', encoding='utf-8-sig')
s1p = t.groupby('period').agg(n=('ret_net', 'size'), win=('ret_net', lambda x: (x > 0).mean() * 100),
                              avg=('ret_net', 'mean'), pf=('ret_net', pf), pnl_만=('pnl_norm', lambda x: x.sum() / 1e4),
                              fwd5=('fwd5', 'mean'), kosdaq5=('kq5', 'mean'), xfwd5=('xfwd5', 'mean')).round(2)
print(s1p.to_string())
s1m = t.groupby(['m', 'strat']).agg(n=('ret_net', 'size'), avg=('ret_net', 'mean'), fwd5=('fwd5', 'mean'),
                                    kosdaq5=('kq5', 'mean'), xfwd5=('xfwd5', 'mean')).round(2)
print(s1m.to_string())
s1m.to_csv(f'{OUT}/s1_by_month.csv', encoding='utf-8-sig')
# 매도 유형
s1e = t.groupby(['strat', 'exit_kind']).ret_net.agg(['size', 'mean']).round(2).unstack()
print(s1e.to_string())

# 시장 지수 (기간별 변화)
c = pymysql.connect(host='localhost', user='bot', password='qwer1232', db='daily_craw', charset='utf8')
kx = pd.read_sql("select date, close from kospi_index where date >= '20260301' order by date", c)
kx['date'] = kx.date.astype(str)
kx = kx.set_index('date').close.astype(float)
for p_, (a, b) in {'P1': ('20260309', '20260522'), 'P2': ('20260527', '20260826'), 'P3': ('20260901', '20261130')}.items():
    s = kx[(kx.index >= a) & (kx.index <= b)]
    print(f'KOSPI {p_}: {s.iloc[0]:.0f} -> {s.iloc[-1]:.0f} ({(s.iloc[-1] / s.iloc[0] - 1) * 100:+.1f}%), '
          f'max dd {((s / s.cummax()) - 1).min() * 100:.1f}%')

# ================================================================ S2
P('S2. 같은 날·같은 후보 풀 안에서 전략별 선택력 (cf_universe, 신호 다음날 시가 진입, 수량 제한 없음)')
u = pd.read_csv('out/cf_universe.csv', dtype={'signal_date': str, 'code': str})
u = u[u.f5.notna() & u.entry_open.notna()].copy()
u['m'] = u.signal_date.str[:6]
u['per'] = np.select([u.signal_date <= '20260522', u.signal_date <= '20260826'], ['P1', 'P2'], 'P3')
u['day_f5'] = u.groupby('signal_date').f5.transform('mean')    # 그날 전체 후보 풀 평균
u['f5u'] = u.f5 - u.day_f5
u['stop5'] = (u.lo5 <= -5).astype(float)
PICKS = {
    'sim3 (기준105 근사)': u.s3_q_lo == 1,
    'sim6 A': (u.s6_q == 1) & (u.s6_pick == 'A'),
    'sim6 B': (u.s6_q == 1) & (u.s6_pick == 'B'),
    'sim11 A': (u.s11_q == 1) & (u.s11_pick == 'A'),
    'sim11 B': (u.s11_q == 1) & (u.s11_pick == 'B'),
    '전체 후보 풀': pd.Series(True, index=u.index),
}
rows = []
for name, m in PICKS.items():
    d = u[m]
    for per in ('P1', 'P2', 'P3', 'ALL'):
        dd = d if per == 'ALL' else d[d.per == per]
        if len(dd) == 0:
            continue
        rows.append({'pick': name, 'per': per, 'n': len(dd), 'days': dd.signal_date.nunique(),
                     'f2': dd.f2.mean(), 'f5': dd.f5.mean(), 'f5_vs_pool': dd.f5u.mean(), 'win5%': (dd.f5 > 0).mean() * 100,
                     'stop5%': dd.stop5.mean() * 100, 'hi5': dd.hi5.mean(), 'lo5': dd.lo5.mean()})
s2 = pd.DataFrame(rows).round(2)
print(s2.to_string(index=False))
s2.to_csv(f'{OUT}/s2_selection.csv', index=False, encoding='utf-8-sig')
rows = []
for name, m in PICKS.items():
    g = u[m].groupby('m').agg(n=('f5', 'size'), f5=('f5', 'mean'), f5u=('f5u', 'mean'))
    for mm, r in g.iterrows():
        rows.append({'pick': name, 'm': mm, 'n': r.n, 'f5': round(r.f5, 2), 'f5_vs_pool': round(r.f5u, 2)})
s2m = pd.DataFrame(rows).pivot(index='m', columns='pick', values='f5_vs_pool')
print('\n월별: 그날 후보 풀 대비 5일 초과수익 (%p)')
print(s2m.round(2).to_string())
print('플러스 월 수:', (s2m > 0).sum().to_dict())
pd.DataFrame(rows).to_csv(f'{OUT}/s2_selection_month.csv', index=False, encoding='utf-8-sig')

# ================================================================ S3
P('S3. 실제 매수 종목 프로필 (중앙값) vs 그날 후보 풀')
PROF = ['sig_d1', 'sig_vol_ratio', 'pre_r5', 'pre_r20', 'pre_r60', 'pre_dd_from_high60', 'sig_ma20_dist',
        'sig_ma120_dist', 'pre_ma20_slope', 'pre_ma60_slope', 'sig_rsi', 'sig_bb_pos', 'sig_atr_pct', 'sig_adx',
        'sig_turnover_m', 'entry_gap', 'buy_hhmm']
for c_ in PROF:
    t[c_] = num(c_)
s3 = t[t.strat.isin(MAIN)].groupby('strat')[PROF].median().round(2).T
s3.columns = [SNAME[x] for x in s3.columns]
# 후보 풀 (같은 기간) 근사 지표
u['vol_ratio'] = u.row_vol5 / u.row_vol20
u['atr_pct'] = u.row_atr14 / u.row_close * 100
u['bb_pos'] = (u.row_close - u.row_bb_lower) / (u.row_bb_upper - u.row_bb_lower)
u['ma20_dist'] = (u.row_close / u.row_clo20 - 1) * 100
pool = pd.DataFrame({'pool P1': u[u.per == 'P1'][['row_d1_diff_rate', 'vol_ratio', 'row_rsi14', 'bb_pos', 'atr_pct', 'row_adx', 'ma20_dist', 'gap']].median(),
                     'pool P2': u[u.per == 'P2'][['row_d1_diff_rate', 'vol_ratio', 'row_rsi14', 'bb_pos', 'atr_pct', 'row_adx', 'ma20_dist', 'gap']].median(),
                     'pool P3': u[u.per == 'P3'][['row_d1_diff_rate', 'vol_ratio', 'row_rsi14', 'bb_pos', 'atr_pct', 'row_adx', 'ma20_dist', 'gap']].median()})
pool.index = ['sig_d1', 'sig_vol_ratio', 'sig_rsi', 'sig_bb_pos', 'sig_atr_pct', 'sig_adx', 'sig_ma20_dist', 'entry_gap']
s3 = s3.join(pool.round(2))
print(s3.to_string())
s3.to_csv(f'{OUT}/s3_profile.csv', encoding='utf-8-sig')


# 종목 상태 라벨 (매수 직전)
def state(r):
    if r.pre_r5 >= 15:
        return '①단기 급등 직후 (5일 +15%↑)'
    if r.pre_dd_from_high60 <= -25 and r.pre_ma60_slope < 0:
        return '②장기 하락 추세 중 (60일 고점 -25%↓, MA60 하락)'
    if r.pre_r20 >= 15 and r.pre_ma60_slope > 0:
        return '③상승 추세 진행 중 (20일 +15%↑)'
    if abs(r.pre_r20) < 7 and abs(r.pre_ma20_slope) < 2:
        return '④횡보 (20일 ±7% 이내)'
    if r.pre_r20 <= -10:
        return '⑤단기 급락 후 (20일 -10%↓)'
    return '⑥기타'


t['state'] = t.apply(state, axis=1)
s3s = t[t.strat.isin(MAIN)].groupby(['state', 'strat']).agg(n=('ret_net', 'size'), avg=('ret_net', 'mean'),
                                                             fwd5=('fwd5', 'mean')).round(2).unstack()
print('\n매수 직전 종목 상태별 건수 / 실현 / 5일수익')
print(s3s.to_string())
s3s.to_csv(f'{OUT}/s3_state.csv', encoding='utf-8-sig')

# ================================================================ S4
P('S4. 매수 후 10거래일 주가 흐름 유형 (체결가 기준, daily_craw 일봉)')
paths = {}
for name in t.code_name.unique():
    try:
        df = pd.read_sql(f"SELECT date, open, high, low, close FROM `{name}` WHERE date >= '20260301' ORDER BY date", c)
    except Exception:
        continue
    df['date'] = df.date.astype(str)
    paths[name] = df.drop_duplicates('date').set_index('date').astype(float)
feat = []
for r in t.itertuples():
    p = paths.get(r.code_name)
    if p is None:
        feat.append([np.nan] * 8)
        continue
    p = p[p.index >= r.bd].iloc[:11]
    e = float(r.purchase_price)
    a = (p.values / e - 1) * 100
    if len(a) < 6:
        feat.append([np.nan] * 8)
        continue
    c0 = a[0, 3]
    c1 = a[1, 3]
    c5 = a[5, 3]
    c10 = a[min(10, len(a) - 1), 3]
    hi3 = a[1:4, 1].max()
    lo3 = a[1:4, 2].min()
    hi10 = a[1:, 1].max()
    lo10 = a[1:, 2].min()
    feat.append([c0, c1, c5, c10, hi3, lo3, hi10, lo10])
F = pd.DataFrame(feat, columns=['c0', 'c1', 'c5', 'c10', 'hi3', 'lo3', 'hi10', 'lo10'])
t = pd.concat([t, F], axis=1)


def pattern(r):
    if np.isnan(r.c5):
        return np.nan
    if r.c0 <= -3 and r.hi3 < 2:
        return 'a.매수 당일부터 하락, 반등 없음'
    if r.hi3 >= 4 and r.c5 < 0:
        return 'b.초반 반짝 상승 후 하락'
    if r.c5 <= -5:
        return 'c.서서히 하락 (5일 -5%↓)'
    if r.c5 >= 4 and r.c10 >= r.c5:
        return 'e.꾸준한 상승 (5일 +4%↑, 10일 더 상승)'
    if r.c5 >= 4:
        return 'd.상승 후 일부 반납'
    return 'f.횡보 (5일 -5~+4%)'


t['pattern'] = t.apply(pattern, axis=1)
s4 = t[t.strat.isin(MAIN)].groupby(['pattern', 'strat']).size().unstack().fillna(0)
s4pct = (s4 / s4.sum() * 100).round(1)
s4pct.columns = [SNAME[x] for x in s4pct.columns]
print('흐름 유형 비율(%)')
print(s4pct.to_string())
print('\n유형별 실제 실현 수익(%)')
print(t[t.strat.isin(MAIN)].groupby(['pattern', 'strat']).ret_net.mean().round(2).unstack().to_string())
print('\n유형별 실제 매도 방식 비율(%) — 전체')
print((pd.crosstab(t.pattern, t.exit_kind, normalize='index') * 100).round(0).to_string())
s4pct.to_csv(f'{OUT}/s4_pattern.csv', encoding='utf-8-sig')
print('\n매수 당일(체결가→종가) 평균 / 1일 / 5일 / 10일 종가, 3일 내 최고·최저')
print(t[t.strat.isin(MAIN)].groupby('strat')[['c0', 'c1', 'c5', 'c10', 'hi3', 'lo3', 'hi10', 'lo10']].mean().round(2).to_string())

# ================================================================ S5
P('S5. 점수 항목별 예측력 — 그날 후보 풀 안 순위상관(f5) 월별 부호 (cf_universe)')


def ic_month(df, col):
    res = {}
    for mm, g in df.groupby('m'):
        if g[col].nunique() < 3 or len(g) < 30:
            continue
        res[mm] = g[col].rank().corr(g.f5u.rank())
    s = pd.Series(res)
    return s


ITEMS = {
    'sim3': (u.in_s3 == 1, [x for x in u.columns if x.startswith('s3_score_')] + ['s3_total']),
    'sim6 A': ((u.s6_pick == 'A'), [f's6_score_{k}' for k in 'abcdefg'] + ['s6_score_penalty', 's6_a_total']),
    'sim6 B': ((u.s6_pick == 'B'), [f's6_score_{k}' for k in 'abcdefgh'] + ['s6_score_penalty', 's6_b_total']),
    'sim11 B': ((u.s11_pick == 'B'), [f's11_score_{k}' for k in 'abcdefgh'] + ['s11_score_penalty', 's11_b_total']),
}
rows = []
for sname, (mask, cols) in ITEMS.items():
    d = u[mask]
    for col in cols:
        if col not in d or d[col].nunique() < 3:
            continue
        s = ic_month(d, col)
        if len(s) == 0:
            continue
        rows.append({'strategy': sname, 'item': col, 'n': int(d[col].notna().sum()), 'mean_score': round(d[col].mean(), 1),
                     'ic_avg': round(s.mean(), 3), 'months_pos': f'{int((s > 0).sum())}/{len(s)}',
                     'P1': round(s[s.index <= '202605'].mean(), 3), 'P2': round(s[(s.index >= '202606') & (s.index <= '202608')].mean(), 3),
                     'P3': round(s[s.index >= '202609'].mean(), 3)})
s5 = pd.DataFrame(rows)
print(s5.to_string(index=False))
s5.to_csv(f'{OUT}/s5_items.csv', index=False, encoding='utf-8-sig')

# 실제 매수 종목 안에서 (기록된 점수 항목 vs 5일 수익 / 실현)
print('\n실제 매수 종목 안: 점수 항목 vs 5일수익 순위상관')
rows = []
for st in MAIN:
    d = t[t.strat == st]
    for col in ['composite_score', 'score_a', 'score_b', 'score_c', 'score_d', 'score_e', 'score_f', 'score_g', 'score_penalty']:
        x = pd.to_numeric(d[col], errors='coerce')
        if x.nunique() < 3:
            continue
        rows.append({'strat': SNAME[st], 'item': col, 'ic_fwd5': round(x.rank().corr(d.fwd5.rank()), 3),
                     'ic_ret': round(x.rank().corr(d.ret_net.rank()), 3), 'n': int(x.notna().sum())})
print(pd.DataFrame(rows).to_string(index=False))

# ================================================================ S6
P('S6. 손실 유형(a·b·c) vs 상승 유형(d·e) 종목의 매수 직전 특징 차이 — 전략별')
t['bad'] = t.pattern.str[0].isin(['a', 'b', 'c'])
t['good'] = t.pattern.str[0].isin(['d', 'e'])
FE = ['sig_d1', 'sig_vol_ratio', 'pre_r5', 'pre_r20', 'pre_r60', 'pre_dd_from_high60', 'sig_ma20_dist', 'sig_ma120_dist',
      'pre_ma20_slope', 'pre_ma60_slope', 'sig_rsi', 'sig_bb_pos', 'sig_atr_pct', 'sig_adx', 'sig_mfi', 'sig_bbw',
      'sig_turnover_m', 'entry_gap', 'buy_hhmm', 'buyday_open_vs_entry', 'sig_inst', 'sig_foreign']
for c_ in FE:
    t[c_] = num(c_)
rows = []
for st in MAIN:
    d = t[t.strat == st]
    for fcol in FE:
        b, g = d[d.bad][fcol], d[d.good][fcol]
        if b.notna().sum() < 8 or g.notna().sum() < 8:
            continue
        # 효과 크기: 중앙값 차이 / 전체 IQR
        iqr = d[fcol].quantile(.75) - d[fcol].quantile(.25)
        rows.append({'strat': st, 'feat': fcol, 'bad_med': round(b.median(), 2), 'good_med': round(g.median(), 2),
                     'effect': round((b.median() - g.median()) / iqr, 2) if iqr else np.nan,
                     'n_bad': int(b.notna().sum()), 'n_good': int(g.notna().sum())})
s6 = pd.DataFrame(rows)
s6p = s6.pivot(index='feat', columns='strat', values='effect')
_cols = [x for x in MAIN if x in s6p.columns]
s6p['same_sign'] = s6p[_cols].apply(lambda r: int(max((r.dropna() > 0).sum(), (r.dropna() < 0).sum())), axis=1)
s6p['n_strat'] = s6p[_cols].notna().sum(axis=1)
print('효과 크기 = (손실유형 중앙값 - 상승유형 중앙값) / IQR.  +면 손실 종목이 더 높음')
print(s6p.sort_values(['same_sign'], ascending=False).round(2).to_string())
s6.to_csv(f'{OUT}/s6_bad_vs_good.csv', index=False, encoding='utf-8-sig')
t.to_csv(f'{OUT}/trades_enriched.csv', index=False, encoding='utf-8-sig')
