"""
실전 모의 매수 1,334건(실제 체결가)에 매도 규칙을 바꿔 적용했다면? (분석 전용, DB 쓰기 없음)

경로: daily_craw 일봉 (매수일 포함 이후 25거래일)
  - 매수일: 매수 시각 이후 고/저를 알 수 없으므로 매수일은 종가만 사용 (손절/익절 판정 안 함)
  - 다음날부터: 시가가 이미 손절선 아래면 시가 체결, 장중 저가<=손절선이면 손절가 체결
    같은 날 익절·손절 둘 다 닿으면 손절 우선 (보수적)
  - 시간청산: N거래일째 종가
비용: 왕복 0.25%p 차감 (build_hist COST 와 동일하게 맞춤)
일관성: 기간 P1/P2/P3 + 월별
"""
import itertools
import json
import numpy as np
import pandas as pd
import pymysql

COST = 0.25
t = pd.read_csv('out/trades_all.csv', dtype={'code': str, 'buy_dt': str})
t = t[t.closed.astype(str).isin(['True', '1'])].copy()
t['bd'] = t.buy_date.astype(str).str[:8]
t['m'] = t.bd.str[:6]

c = pymysql.connect(host='localhost', user='bot', password='qwer1232', db='daily_craw', charset='utf8')
paths = {}
for name in t.code_name.unique():
    try:
        df = pd.read_sql(f"SELECT date, open, high, low, close FROM `{name}` WHERE date >= '20260301' ORDER BY date", c)
    except Exception:
        continue
    df['date'] = df.date.astype(str)
    paths[name] = df.drop_duplicates('date').set_index('date').astype(float)

# 체결가가 매수일 일봉 고저 범위 밖(수정주가/손상) → 제외, 이후 25일 내 일간 ±31% 초과 이상 경로 → 제외
chk = pd.read_csv('out/_price_chk.csv')
t = t.merge(chk, on=['period', 'trade_id'], how='left')
def _sane(row):
    p = paths.get(row.code_name)
    if p is None:
        return False
    p = p[p.index >= row.bd].iloc[:26]
    return bool((p.close.pct_change().abs().fillna(0) <= 0.31).all())
t['sane'] = [r.chk == 'in' and _sane(r) for r in t.itertuples()]
print('excluded', int((~t.sane).sum()), 'of', len(t))
t = t[t.sane].reset_index(drop=True)
import os
if os.environ.get('CALM'):
    _f = lambda c: pd.to_numeric(t[c], errors='coerce')
    t = t[(_f('sig_vol_ratio') < 1.8) & (_f('pre_r5') < 12.7) & (_f('sig_atr_pct') < 6.8)].reset_index(drop=True)
    print('CALM subset', len(t))
atr = t.sig_atr_pct.astype(float)  # 신호일 ATR% (실전 기록)


# 거래별 경로를 체결가 대비 % 배열로 한 번만 계산 (행 0 = 매수일)
PATH = {}
for r in t.itertuples():
    p = paths[r.code_name]
    p = p[p.index >= r.bd].iloc[:21]
    PATH[r.Index] = (p[['open', 'high', 'low', 'close']].values / float(r.purchase_price) - 1) * 100


def run(row, sl, tp, tdays):
    a = PATH.get(row.Index)
    if a is None or len(a) < 2:
        return np.nan
    for k in range(1, min(len(a), tdays + 1)):
        o, h, lo, cl = a[k]
        if sl is not None and o <= sl:
            return o
        if tp is not None and o >= tp:
            return o
        if sl is not None and lo <= sl:
            return sl
        if tp is not None and h >= tp:
            return tp
        if k == tdays:
            return cl
    return a[-1][3]  # 데이터 끝 (11월 말 매수) → 마지막 종가


SLS = [-3, -4, -5, -6, -8, -10, 'atr1', 'atr1.5', 'atr2', None]
TPS = [4, 6, 8, 10, 15, None]
TDS = [1, 2, 3, 5, 10, 20]
rows = []
for sl, tp, td in itertools.product(SLS, TPS, TDS):
    if isinstance(sl, str):
        mult = float(sl[3:])
        r = [run(row, -mult * a if a == a else -5, tp, td) for row, a in zip(t.itertuples(), atr)]
    else:
        r = [run(row, sl, tp, td) for row in t.itertuples()]
    s = pd.Series(r, index=t.index) - COST
    d = {'sl': str(sl), 'tp': str(tp), 'td': td, 'n': int(s.notna().sum()), 'avg': s.mean(),
         'win': (s > 0).mean()}
    for P in ('P1', 'P2', 'P3'):
        d[P] = s[t.period == P].mean()
    mm = s.groupby(t.m).mean()
    d['months_pos'] = f'{int((mm > 0).sum())}/{len(mm)}'
    d['_mm'] = mm.round(2).to_dict()
    rows.append(d)

R = pd.DataFrame(rows)
actual = t.ret_net
base = {'avg': actual.mean(), **{P: actual[t.period == P].mean() for P in ('P1', 'P2', 'P3')},
        'months': actual.groupby(t.m).mean().round(2).to_dict(), 'coverage': R.n.max() / len(t)}
R.to_csv('out/exit_grid%s.csv' % ('_calm' if os.environ.get('CALM') else ''), index=False, encoding='utf-8-sig')
json.dump({'actual': base}, open('out/exit_grid_actual.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1, default=str)
pd.set_option('display.width', 220)
print('ACTUAL', {k: (round(v, 2) if isinstance(v, float) else v) for k, v in base.items()})
R['allP'] = (R[['P1', 'P2', 'P3']] > 0).sum(axis=1)
print(R.drop(columns='_mm').sort_values('avg', ascending=False).head(25).round(2).to_string(index=False))
print('\n-- 시간청산만 (손절/익절 없음)')
print(R[(R.sl == 'None') & (R.tp == 'None')].drop(columns='_mm').round(2).to_string(index=False))
