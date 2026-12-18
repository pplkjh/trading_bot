# -*- coding: utf-8 -*-
"""E 후보(baseline_v2 스크린) 의 사후 주가 흐름을 시장 게이트 상태별로 비교 (읽기 전용).
py37_32 환경에서 실행: ValueStrategyE.screen 을 그대로 사용.
출력: out/e_gate_cands.csv, 콘솔 요약
"""
import os, sys, logging
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..')))
logging.disable(logging.CRITICAL)
import pandas as pd
import numpy as np
from sqlalchemy import create_engine
from library.value_strategy_e import ValueStrategyE

URI = 'mysql+pymysql://bot:qwer1232@localhost:3306/'
dbl = create_engine(URI + 'daily_buy_list?charset=utf8', execution_options={'no_parameters': True})
craw = create_engine(URI + 'daily_craw?charset=utf8')
OUT = os.path.join(os.path.dirname(__file__), 'out')
SKIP = {'20231004', '20261104'}

dates = sorted(r[0] for r in dbl.execute(
    "SELECT TABLE_NAME FROM information_schema.tables WHERE table_schema='daily_buy_list' "
    "AND TABLE_NAME REGEXP '^20[0-9]{6}$' AND TABLE_NAME >= '20240101'"))
dates = [d for d in dates if d not in SKIP]

k = pd.read_sql("SELECT date, close FROM kospi_index ORDER BY date", craw)
k['date'] = k.date.astype(str).str[:8]
k = k.drop_duplicates('date').set_index('date').close.astype(float)
kma = {p: k.rolling(p).mean() for p in (20, 60, 120)}
kma20_up = kma[20] > kma[20].shift(5)

scr = ValueStrategyE()
rows = []
for i, d in enumerate(dates):
    try:
        cs = scr.screen(date_str=d, engine_dbl=dbl)
    except Exception:
        continue
    for c in cs:
        if isinstance(c, dict):
            rows.append({'date': d, 'code': c.get('code'), 'code_name': c.get('code_name')})
    if i % 50 == 0:
        print(d, len(rows), flush=True)

cand = pd.DataFrame(rows)
paths = {}
def path(name):
    if name not in paths:
        try:
            x = pd.read_sql(f"SELECT date, open, high, low, close FROM `{name}` ORDER BY date", craw)
            x['date'] = x.date.astype(str).str[:8]
            paths[name] = x.drop_duplicates('date').set_index('date').astype(float)
        except Exception:
            paths[name] = None
    return paths[name]

out = []
for r in cand.itertuples():
    p = path(r.code_name)
    if p is None or r.date not in p.index:
        continue
    idx = p.index.get_loc(r.date)
    if idx + 1 >= len(p):
        continue
    ent = p.open.iloc[idx + 1]
    if ent <= 0:
        continue
    rec = {'date': r.date, 'code_name': r.code_name}
    for h in (5, 10, 20, 40):
        j = idx + h
        rec[f'f{h}'] = (p.close.iloc[j] / ent - 1) * 100 if j < len(p) else np.nan
    # 실전 E 매도 근사: -20% 손절 또는 종가 MA60 이탈, 최대 60거래일
    ma60 = p.close.rolling(60).mean()
    ex = np.nan
    for j in range(idx + 1, min(idx + 61, len(p))):
        if p.low.iloc[j] <= ent * 0.8:
            ex = -20.0; break
        if j > idx + 1 and p.close.iloc[j] < ma60.iloc[j]:
            ex = (p.close.iloc[j] / ent - 1) * 100; break
    else:
        j = min(idx + 60, len(p) - 1)
        ex = (p.close.iloc[j] / ent - 1) * 100 if j > idx else np.nan
    rec['exit_ret'] = ex
    for pp in (20, 60, 120):
        m = kma[pp].get(r.date, np.nan)
        rec[f'g{pp}'] = bool(k.get(r.date, np.nan) >= m) if not np.isnan(m) else np.nan
    rec['g20up'] = bool(kma20_up.get(r.date, False))
    out.append(rec)

df = pd.DataFrame(out)
df.to_csv(os.path.join(OUT, 'e_gate_cands.csv'), index=False, encoding='utf-8-sig')
df['year'] = df.date.str[:4]
df['half'] = df.date.str[:4] + np.where(df.date.str[4:6] <= '06', 'H1', 'H2')

def summ(g):
    return pd.Series({'n': len(g), 'days': g.date.nunique(),
                      'f10': g.f10.mean(), 'f20': g.f20.mean(), 'f40': g.f40.mean(),
                      'exit': g.exit_ret.mean(), 'win': (g.exit_ret > 0).mean() * 100})

pd.set_option('display.width', 200)
print('\n== 전체 ==')
print(summ(df).round(2).to_string())
for gc in ('g120', 'g60', 'g20', 'g20up'):
    print(f'\n== 게이트 {gc} (True=열림) × 반기 ==')
    print(df.groupby(['half', gc]).apply(summ).round(2).to_string())
    print(df.groupby(gc).apply(summ).round(2).to_string())
