"""8단계: 나스닥 게이트 반사실 — 실제 나스닥 값이 들어갔다면 어떤 날이 막혔을지
입력: data/nasdaq_actual.csv (Yahoo ^IXIC, 분석용 사본), out/universe.csv, out/trades_enriched.csv
규칙: library/daily_buy_list._get_nasdaq_vals 와 동일 (신호일보다 앞선 최신 미국 거래일),
      hybrid_strategy_v4._classify_nasdaq_regime / _score_nasdaq_context 그대로 사용
"""
import sys, os, json, bisect
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
import pandas as pd
from library.hybrid_strategy_v4 import _classify_nasdaq_regime, _score_nasdaq_context

OUT = os.path.join(HERE, 'out')
nq = pd.read_csv(os.path.join(HERE, 'data', 'nasdaq_actual.csv'), dtype={'date': str}).sort_values('date')
nq['n1'] = nq.close.pct_change(1)
nq['n5'] = nq.close.pct_change(5)
dates = nq.date.tolist()


def lookup(sd):
    i = bisect.bisect_left(dates, sd) - 1
    return (nq.n1.iloc[i], nq.n5.iloc[i], dates[i]) if i >= 0 else (None, None, None)


u = pd.read_csv(os.path.join(OUT, 'universe.csv'), dtype={'code': str, 'signal_date': str}, low_memory=False)
tr = pd.read_csv(os.path.join(OUT, 'trades_enriched.csv'), dtype={'code': str, 'signal_date': str})
sig = sorted(u.signal_date.unique())
cal = []
for sd in sig:
    n1, n5, us = lookup(sd)
    cal.append({'signal_date': sd, 'us_date': us, 'n1': round(n1 * 100, 2), 'n5': round(n5 * 100, 2),
                'regime': _classify_nasdaq_regime(n5, n1), 'h_pts': _score_nasdaq_context({'nasdaq_5d_ret': n5})})
cal = pd.DataFrame(cal)
print(cal.regime.value_counts().to_dict())

q = u[(u.qualified == 1) & u.f2.notna()].merge(cal, on='signal_date')
# 실제 매수 건
t = tr[tr.strategy_type.isin(['A', 'B']) & tr.closed & (tr.sell_price > 0)].merge(cal, on='signal_date', how='left')
res = {'calendar': cal.to_dict('records'), 'regime_days': cal.regime.value_counts().to_dict()}
rows = []
for st in ('A', 'B'):
    for rg in ('BULL', 'NEUTRAL', 'BEAR', 'OVERHEAT'):
        x = q[(q.pick == st) & (q.regime == rg)]
        y = t[(t.strategy_type == st) & (t.regime == rg)]
        blocked = (rg == 'BEAR') or (st == 'A' and rg == 'OVERHEAT')
        rows.append({'strategy': st, 'regime': rg, 'blocked': blocked,
                     'univ_n': len(x), 'univ_f2': round(x.f2.mean(), 2) if len(x) else None,
                     'univ_win': round((x.f2 > 0).mean() * 100, 1) if len(x) else None,
                     'trade_n': len(y), 'trade_ret': round(y.ret.mean(), 2) if len(y) else None,
                     'trade_win': round((y.ret > 0).mean() * 100, 1) if len(y) else None,
                     'trade_sum_norm_k': round((y.ret.sum() - 0.25 * len(y)) * 10, 0) if len(y) else None})
res['by_regime'] = rows
print(pd.DataFrame(rows).to_string(index=False))
# 게이트 적용 시 실제 매수 건 성과
keep = t[~((t.regime == 'BEAR') | ((t.strategy_type == 'A') & (t.regime == 'OVERHEAT')))]
res['gate_effect'] = {'all_n': len(t), 'all_ret': round(t.ret.mean(), 2), 'all_win': round((t.ret > 0).mean() * 100, 1),
                      'kept_n': len(keep), 'kept_ret': round(keep.ret.mean(), 2), 'kept_win': round((keep.ret > 0).mean() * 100, 1),
                      'blocked_n': len(t) - len(keep), 'blocked_ret': round(t.drop(keep.index).ret.mean(), 2),
                      'all_norm_k': round((t.ret.sum() - .25 * len(t)) * 10), 'kept_norm_k': round((keep.ret.sum() - .25 * len(keep)) * 10)}
print(res['gate_effect'])
# 날짜별: 나스닥 5일 vs 그날 B 자격 종목 평균 f2 (시계열 상관)
dd = q[q.pick == 'B'].groupby('signal_date').f2.mean().rename('b_f2').reset_index().merge(cal, on='signal_date')
res['ts_corr_n5_bf2'] = round(dd.n5.corr(dd.b_f2, method='spearman'), 3)
res['ts_corr_n1_bf2'] = round(dd.n1.corr(dd.b_f2, method='spearman'), 3)
res['ts_days'] = len(dd)
print('ts corr n5', res['ts_corr_n5_bf2'], 'n1', res['ts_corr_n1_bf2'], 'days', len(dd))
with open(os.path.join(OUT, 'nasdaq_gate.json'), 'w', encoding='utf-8') as fh:
    json.dump(res, fh, ensure_ascii=False, default=lambda o: None if o != o else float(o))
