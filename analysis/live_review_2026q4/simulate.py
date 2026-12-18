"""3단계: 매도 규칙 반사실 시뮬레이션 (실제 매수 건 고정, 일봉 경로로 매도만 교체)

가정 (보수적)
  - 진입: 실제 체결가, 매수일은 종가만 관측 (체결 전 고저가 섞이므로)
  - 익일부터: 시가 갭 → 저가 → 고가 순으로 판정, 손절/트레일링을 익절보다 먼저 (비관적)
  - 트레일링 기준 최고가는 전일까지의 고가 (당일 고가는 판정 후 갱신)
  - 데이터 끝까지 미청산 → 마지막 종가로 평가 (censored 표시)
  - 장중 급등락(분 단위)에 의한 실전 트레일링 조기청산은 재현 불가 → 실전 대비 차이가 곧 '장중 노이즈 비용'
"""
import os, itertools
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
DATA, OUT = os.path.join(HERE, 'data'), os.path.join(HERE, 'out')
COST = 0.25


def simulate(entry, bars, sl=None, act=None, dist=None, tp=None, tmax=None, ma20_exit=False, floor=None):
    """bars: 매수일부터의 DataFrame(open, high, low, close, clo20). 반환 (ret%, days, reason, censored)"""
    if len(bars) == 0:
        return np.nan, 0, 'nodata', True
    o, h, l, c, m20 = (bars[k].to_numpy(float) for k in ('open', 'high', 'low', 'close', 'clo20'))
    slp = entry * (1 + sl / 100) if sl is not None else None
    tpp = entry * (1 + tp / 100) if tp is not None else None
    hi = max(entry, c[0])
    if slp is not None and c[0] <= slp:
        return (c[0] / entry - 1) * 100, 0, 'SL', False
    for d in range(1, len(bars)):
        stop = None
        if act is not None and hi >= entry * (1 + act / 100):
            stop = hi * (1 - dist / 100)
            if floor is not None:
                stop = max(stop, entry * (1 + floor / 100))
        lv = max(x for x in (slp, stop) if x is not None) if (slp or stop) else None
        if lv is not None:
            if o[d] <= lv:
                return (o[d] / entry - 1) * 100, d, 'SL' if lv == slp else 'TRAIL', False
            if l[d] <= lv:
                return (lv / entry - 1) * 100, d, 'SL' if lv == slp else 'TRAIL', False
        if tpp is not None:
            if o[d] >= tpp:
                return (o[d] / entry - 1) * 100, d, 'TP', False
            if h[d] >= tpp:
                return (tpp / entry - 1) * 100, d, 'TP', False
        if ma20_exit and m20[d] > 0 and c[d] > m20[d]:
            return (c[d] / entry - 1) * 100, d, 'MA20', False
        if tmax is not None and d >= tmax:
            return (c[d] / entry - 1) * 100, d, 'TIME', False
        hi = max(hi, h[d])
    return (c[-1] / entry - 1) * 100, len(bars) - 1, 'END', True


def stats(r):
    r = np.asarray(r, float)
    r = r[~np.isnan(r)]
    w, lo = r[r > 0], r[r <= 0]
    return {'n': len(r), 'avg': r.mean(), 'med': np.median(r), 'win': (r > 0).mean() * 100,
            'pf': w.sum() / -lo.sum() if lo.sum() < 0 else np.nan, 'avg_net': r.mean() - COST,
            'p10': np.percentile(r, 10), 'worst': r.min()}


def main():
    d = pd.read_csv(os.path.join(OUT, 'trades_enriched.csv'),
                    dtype={'code': str, 'buy_date': str, 'sell_date': str})
    p = pd.read_csv(os.path.join(DATA, 'paths.csv'), dtype={'date': str})
    d = d[d.strategy_type.isin(['A', 'B']) & d.closed & (d.sell_price > 0)].copy()
    d['half'] = np.where(d.buy_date < '20261016', 'H1(9/1~10/15)', 'H2(10/16~11/30)')
    bars_by = {}
    for tid, g in p.groupby('trade_id'):
        bars_by[tid] = g.sort_values('date').reset_index(drop=True)

    def bars_of(tr):
        g = bars_by.get(tr.trade_id)
        if g is None:
            return None
        g = g[g.date >= tr.buy_date[:8]].reset_index(drop=True)
        return g if len(g) and g.date.iloc[0] == tr.buy_date[:8] else None

    rules = {'LIVE(실제)': None,
             'BT_B: SL-8 / 20일선 청산 / 30일': dict(sl=-8, ma20_exit=True, tmax=30),
             'BT_B5: SL-5 / 20일선 청산 / 30일': dict(sl=-5, ma20_exit=True, tmax=30),
             'BT_A: TP+6 / SL-5 / 20일': dict(sl=-5, tp=6, tmax=20),
             '익일 종가 청산': dict(tmax=1), '3일 보유': dict(tmax=3), '5일 보유': dict(tmax=5), '10일 보유': dict(tmax=10),
             '실전규칙 일봉판(SL-5,트레일3/3,floor1,45일)': dict(sl=-5, act=3, dist=3, floor=1, tmax=45),
             '실전규칙 일봉판(SL-8,트레일3/3,floor1,30일)': dict(sl=-8, act=3, dist=3, floor=1, tmax=30)}
    grid = []
    for sl, act, dist, tp, tmax in itertools.product([-3, -4, -5, -7, -10, None], [3, 5, 8, None], [3, 5, 8],
                                                      [None, 5, 8, 12], [2, 3, 5, 10, 20]):
        if act is None and dist != 3:
            continue
        grid.append((f'SL{sl}|T{act}/{dist}|TP{tp}|D{tmax}', dict(sl=sl, act=act, dist=dist, tp=tp, tmax=tmax)))

    results = []
    for name, kw in list(rules.items()) + grid:
        rets = []
        for _, tr in d.iterrows():
            if kw is None:
                rets.append((tr.trade_id, tr.strategy_type, tr.half, tr.ret, 'LIVE', False))
                continue
            b = bars_of(tr)
            if b is None:
                continue
            r, days, why, cens = simulate(tr.purchase_price, b, **kw)
            rets.append((tr.trade_id, tr.strategy_type, tr.half, r, why, cens))
        df = pd.DataFrame(rets, columns=['trade_id', 'st', 'half', 'ret', 'why', 'cens'])
        for st in ('B', 'A'):
            x = df[df.st == st]
            row = {'rule': name, 'st': st, 'is_grid': name not in rules, **stats(x.ret),
                   'cens': x.cens.mean() * 100}
            for h in ('H1(9/1~10/15)', 'H2(10/16~11/30)'):
                s = stats(x[x.half == h].ret)
                row[f'{h[:2]}_avg'] = s['avg']
                row[f'{h[:2]}_n'] = s['n']
            row['why'] = x.why.value_counts().to_dict()
            results.append(row)
        if name in rules and kw is not None:
            df.to_csv(os.path.join(OUT, f'sim_{list(rules).index(name):02d}.csv'), index=False, encoding='utf-8-sig')
    res = pd.DataFrame(results)
    res.to_csv(os.path.join(OUT, 'sim_results.csv'), index=False, encoding='utf-8-sig')
    pd.set_option('display.width', 250)
    cols = ['rule', 'n', 'avg', 'med', 'win', 'pf', 'avg_net', 'p10', 'worst', 'H1_avg', 'H2_avg', 'cens']
    for st in ('B', 'A'):
        print(f'===== {st}: 기준 규칙 =====')
        print(res[(res.st == st) & ~res.is_grid][cols].round(2).to_string(index=False))
        g = res[(res.st == st) & res.is_grid]
        g = g[(g.H1_avg > 0) | True]
        g['robust'] = g[['H1_avg', 'H2_avg']].min(axis=1)
        print(f'===== {st}: 그리드 상위 15 (두 반기 중 나쁜 쪽 기준) =====')
        print(g.sort_values('robust', ascending=False)[cols + ['robust']].head(15).round(2).to_string(index=False))


if __name__ == '__main__':
    main()
