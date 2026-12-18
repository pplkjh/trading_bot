"""
나스닥 게이트/점수를 실전 기록에 적용했다면? (분석 전용)
신호일 daily_buy_list 테이블의 nasdaq_5d_ret / nasdaq_1d_ret (재연동·백필 후 값 = 실전 트레이더가 읽는 값)
regime: hybrid_strategy_v4._classify_nasdaq_regime 그대로
  BEAR: 5d<-3% or 1d<-1.5% (A·B 중단) / OVERHEAT: 5d>+10% (A 중단) / BULL: 5d>=2% & 1d>0 / NEUTRAL
대상: (1) 실제 매수 거래 1,268건  (2) 같은 날 후보 풀 cf_universe 전략별 선택 종목
"""
import sys
import os
import numpy as np
import pandas as pd
import pymysql

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from library.hybrid_strategy_v4 import _classify_nasdaq_regime  # noqa: E402

pd.set_option('display.width', 250)
c = pymysql.connect(host='localhost', user='bot', password='qwer1232', db='daily_buy_list', charset='utf8')
cur = c.cursor()
cur.execute("SELECT table_name AS tn FROM information_schema.tables WHERE table_schema='daily_buy_list' "
            "AND table_name BETWEEN '20260301' AND '20261130' AND table_name REGEXP '^[0-9]{8}$'")
dates = sorted(r[0] for r in cur.fetchall())
rows = []
for d in dates:
    try:
        cur.execute(f"SELECT nasdaq_5d_ret, nasdaq_1d_ret FROM `{d}` WHERE nasdaq_5d_ret IS NOT NULL LIMIT 1")
        r = cur.fetchone()
    except Exception:
        r = None
    rows.append({'signal_date': d, 'n5': float(r[0]) if r else np.nan, 'n1': float(r[1]) if r else np.nan})
N = pd.DataFrame(rows)
N['regime'] = [_classify_nasdaq_regime(a if a == a else None, b if b == b else None) for a, b in zip(N.n5, N.n1)]
N['per'] = np.select([N.signal_date <= '20260522', N.signal_date <= '20260826'], ['P1', 'P2'], 'P3')
print('신호일 regime 분포 (기간별)')
print(pd.crosstab(N.per, N.regime))
print('데이터 없는 날:', int(N.n5.isna().sum()))

# ---------------- (1) 실제 거래
t = pd.read_csv('out/deep/trades_enriched.csv', dtype={'code': str})
t['signal_date'] = pd.to_numeric(t.signal_date, errors='coerce').astype('Int64').astype(str)
t = t.merge(N[['signal_date', 'n5', 'n1', 'regime']], on='signal_date', how='left')
print('\n(1) 실제 매수 거래 — 신호일 나스닥 상태별 (거래 수 / 실현 / 5일수익)')
g = t.groupby(['strat', 'regime']).agg(n=('ret_net', 'size'), ret=('ret_net', 'mean'), fwd5=('fwd5', 'mean')).round(2)
print(g.unstack().to_string())
for st in ['P1-H', 'P2-A', 'P2-B', 'P3-A', 'P3-B']:
    d = t[t.strat == st]
    blockAB = d.regime == 'BEAR'
    blockA = d.regime.isin(['BEAR', 'OVERHEAT']) if st.endswith('A') or st == 'P1-H' else blockAB
    print(f'{st}: 게이트로 막혔을 거래 {int(blockA.sum())}/{len(d)}  막힌 쪽 실현 {d[blockA].ret_net.mean():+.2f} / 5일 {d[blockA].fwd5.mean():+.2f}'
          f'  |  남은 쪽 실현 {d[~blockA].ret_net.mean():+.2f} / 5일 {d[~blockA].fwd5.mean():+.2f}'
          f'  |  손익 합계 변화 {-d[blockA].pnl_norm.sum() / 1e4:+.0f}만')
t['n1q'] = pd.cut(t.n1 * 100, [-99, -1.5, -0.5, 0.5, 99])
t['n5q'] = pd.cut(t.n5 * 100, [-99, -3, 0, 2, 5, 99])
print('\n나스닥 전일 등락 구간별 (전체 거래)')
print(t.groupby(['n1q', 'per' if 'per' in t else 'period'], observed=True).agg(n=('ret_net', 'size'), ret=('ret_net', 'mean'), fwd5=('fwd5', 'mean')).round(2).unstack().to_string())
print('\n나스닥 5일 등락 구간별 (전체 거래)')
print(t.groupby(['n5q', 'period'], observed=True).agg(n=('ret_net', 'size'), ret=('ret_net', 'mean'), fwd5=('fwd5', 'mean')).round(2).unstack().to_string())

# ---------------- (2) 같은 날 후보 풀
u = pd.read_csv('out/cf_universe.csv', dtype={'signal_date': str, 'code': str})
u = u[u.f5.notna() & u.entry_open.notna()].merge(N[['signal_date', 'n5', 'n1', 'regime', 'per']], on='signal_date', how='left')
u['day_f5'] = u.groupby('signal_date').f5.transform('mean')
u['f5u'] = u.f5 - u.day_f5
u['m'] = u.signal_date.str[:6]
PICKS = {'sim6 A': (u.s6_q == 1) & (u.s6_pick == 'A'), 'sim6 B': (u.s6_q == 1) & (u.s6_pick == 'B'),
         'sim11 B': (u.s11_q == 1) & (u.s11_pick == 'B'), '전체 후보 풀': pd.Series(True, index=u.index)}
print('\n(2) 같은 날 후보 — 전략별 선택 종목 5일 수익(절대) by 나스닥 상태, 기간별')
for name, m in PICKS.items():
    d = u[m]
    tb = d.groupby(['regime', 'per']).f5.agg(['size', 'mean']).round(2).unstack()
    print(f'\n[{name}]')
    print(tb.to_string())
    # 월별 일관성: BEAR 날 vs 나머지
    mm = d.groupby(['m', d.regime == 'BEAR']).f5.mean().unstack()
    if True in mm and False in mm:
        diff = (mm[False] - mm[True]).dropna()
        print(f'  BEAR 차단 시 월별 (나머지 - BEAR) > 0 인 달: {int((diff > 0).sum())}/{len(diff)}  평균 {diff.mean():+.2f}')
    if name.endswith('A'):
        mm = d.groupby(['m', d.regime == 'OVERHEAT']).f5.mean().unstack()
        if True in mm and False in mm:
            diff = (mm[False] - mm[True]).dropna()
            print(f'  OVERHEAT 차단 월별 >0: {int((diff > 0).sum())}/{len(diff)}  평균 {diff.mean():+.2f}')

# 나스닥 1일 등락 단독 (후보 풀 전체, 월별 일관성)
u['n1_neg'] = u.n1 < -0.005
mm = u.groupby(['m', 'n1_neg']).f5.mean().unstack()
diff = (mm[False] - mm[True]).dropna()
print(f'\n후보 풀 전체: 나스닥 전일 -0.5% 이하인 날 vs 나머지, (나머지 - 하락일) >0 인 달 {int((diff > 0).sum())}/{len(diff)}  평균 {diff.mean():+.2f}')
print(diff.round(2).to_dict())
N.to_csv('out/deep/nasdaq_by_date.csv', index=False)
