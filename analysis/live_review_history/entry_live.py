"""
실전 모의 매수 기록만으로: 매수 시점 조건 중 무엇이 결과를 가르나 (분석 전용)

대상: 청산 거래 중 체결가 정상(out/_price_chk.csv chk=='in')
결과 지표 (매도 규칙과 무관한 것 우선):
  xfwd5 : 체결가 -> 5거래일 종가, 같은 기간 KOSDAQ 대비 초과 (build_hist 산출)
  fwd5  : 체결가 -> 5거래일 종가 절대
  ret_net: 실제 실현 (참고)
일관성: 각 변수 3분위(전체 기준 경계) 상단-하단 차이가 P1/P2/P3 및 월별로 같은 부호인지
"""
import json
import numpy as np
import pandas as pd

t = pd.read_csv('out/trades_all.csv', dtype={'code': str})
t = t[t.closed.astype(str).isin(['True', '1'])].copy()
t = t.merge(pd.read_csv('out/_price_chk.csv'), on=['period', 'trade_id'], how='left')
t = t[t.chk == 'in'].copy()
t['m'] = t.buy_date.astype(str).str[:6]
t['buy_min'] = t.buy_hhmm.astype(float) // 100 * 60 + t.buy_hhmm.astype(float) % 100

FEATS = ['buy_min', 'entry_gap', 'sig_d1', 'sig_rsi', 'sig_adx', 'sig_bbw', 'sig_mfi', 'sig_atr_pct',
         'sig_vol_ratio', 'sig_ma20_dist', 'sig_ma60_dist', 'sig_ma120_dist', 'sig_turnover_m', 'sig_bb_pos',
         'sig_cmf', 'sig_macd_hist', 'sig_inst', 'sig_foreign',
         'pre_r5', 'pre_r20', 'pre_r60', 'pre_dd_from_high60', 'pre_ma20_slope', 'pre_ma60_slope',
         'mkt_kosdaq_r5', 'mkt_kosdaq_r20', 'mkt_kospi_r5', 'mkt_kospi_r20',
         'days_since_last_exit', 'composite_score', 'buyday_open_vs_entry']
FEATS = [f for f in FEATS if f in t.columns]
YS = ['xfwd5', 'fwd5', 'ret_net']

rows = []
for f in FEATS:
    x = pd.to_numeric(t[f], errors='coerce')
    ok = x.notna()
    if ok.sum() < 300 or x[ok].nunique() < 3:
        continue
    q = pd.qcut(x[ok].rank(method='first'), 3, labels=['lo', 'mid', 'hi'])
    d = t[ok].assign(q=q.values)
    r = {'feat': f, 'n': int(ok.sum()),
         'lo_edge': round(x[ok].quantile(1 / 3), 2), 'hi_edge': round(x[ok].quantile(2 / 3), 2)}
    for y in YS:
        g = d.groupby('q', observed=True)[y].mean()
        r[f'{y}_lo'] = round(g.get('lo', np.nan), 2)
        r[f'{y}_mid'] = round(g.get('mid', np.nan), 2)
        r[f'{y}_hi'] = round(g.get('hi', np.nan), 2)
    # 일관성 (xfwd5 기준, 상단-하단 부호)
    sgn_all = np.sign(r['xfwd5_hi'] - r['xfwd5_lo'])
    per = {}
    for P in ('P1', 'P2', 'P3'):
        g = d[d.period == P].groupby('q', observed=True).xfwd5.mean()
        per[P] = round(g.get('hi', np.nan) - g.get('lo', np.nan), 2)
    mm = d.groupby(['m', 'q'], observed=True).xfwd5.mean().unstack()
    mdiff = (mm.get('hi') - mm.get('lo')).dropna()
    r.update({f'd_{P}': v for P, v in per.items()})
    r['periods_same'] = int(sum(np.sign(v) == sgn_all for v in per.values() if v == v))
    r['months_same'] = f'{int((np.sign(mdiff) == sgn_all).sum())}/{len(mdiff)}'
    # 실현 손익 기준 부호도 같은지
    r['ret_same_dir'] = bool(np.sign(r['ret_net_hi'] - r['ret_net_lo']) == sgn_all)
    rows.append(r)

R = pd.DataFrame(rows)
R['score'] = R.periods_same * 10 + R.months_same.str.split('/').str[0].astype(int)
R = R.sort_values('score', ascending=False)
R.to_csv('out/entry_live.csv', index=False, encoding='utf-8-sig')
pd.set_option('display.width', 260)
print('n trades', len(t), t.groupby('period').size().to_dict())
print(R[['feat', 'n', 'lo_edge', 'hi_edge', 'xfwd5_lo', 'xfwd5_mid', 'xfwd5_hi', 'ret_net_lo', 'ret_net_mid', 'ret_net_hi',
         'd_P1', 'd_P2', 'd_P3', 'periods_same', 'months_same', 'ret_same_dir']].to_string(index=False))
