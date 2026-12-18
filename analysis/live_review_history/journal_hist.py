"""3단계: 기간·전략·버전·월별 성과 비교 → out/journal.json, out/journal.txt

ret     : 실제 실현수익률(그 기간의 매도 규칙 포함)
fwdN    : 매수가 → N거래일 뒤 종가 (매도 규칙 무관, 매수 품질 비교용)
xfwdN   : fwdN − 같은 기간 KOSDAQ 수익률 (시장 효과 제거)
"""
import os, json
import numpy as np
import pandas as pd
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, 'out')

idx = pd.read_csv(os.path.join(HERE, 'data', 'index.csv'), dtype={'date': str}).dropna().drop_duplicates('date').sort_values('date')
idx = idx[idx.date.str.len() == 8].reset_index(drop=True)
ID = idx.date.tolist()
KQ = idx.kosdaq.astype(float).tolist()
KS = idx.kospi.astype(float).tolist()


def kq_fwd(bd, n, series=KQ):
    """매수일 전일 종가 → 매수일+n 종가 (매수가는 장중이므로 근사)"""
    if bd not in ID:
        return np.nan
    i = ID.index(bd)
    if i + n >= len(ID) or i == 0:
        return np.nan
    return (series[i + n] / series[i - 1] - 1) * 100


T = pd.concat([pd.read_csv(os.path.join(OUT, f'trades_{p}.csv'), dtype={'code': str, 'buy_date': str, 'sell_date': str},
                           low_memory=False) for p in ('P1', 'P2', 'P3')], ignore_index=True)
T['bd'] = T.buy_date.str[:8]
T['month'] = T.bd.str[:6]
for n in (2, 5, 10):
    T[f'kq{n}'] = [kq_fwd(b, n) for b in T.bd]
    T[f'xfwd{n}'] = T[f'fwd{n}'] - T[f'kq{n}']
T['hold_tdays'] = T['hold_tdays']
T.to_csv(os.path.join(OUT, 'trades_all.csv'), index=False, encoding='utf-8-sig')


def stats(g):
    c = g[g.closed == True]
    r = c.ret
    gain, loss = r[r > 0].sum(), -r[r < 0].sum()
    return {
        'n': int(len(g)), 'closed': int(len(c)),
        'win': round((r > 0).mean() * 100, 1) if len(c) else None,
        'avg': round(r.mean(), 2) if len(c) else None,
        'med': round(r.median(), 2) if len(c) else None,
        'pf': round(gain / loss, 2) if loss > 0 else None,
        'pnl_k': int(c.pnl_norm.sum() / 1000) if len(c) else 0,
        'hold': round(c.hold_tdays.mean(), 1) if len(c) else None,
        'mfe': round(c.mfe.mean(), 2) if 'mfe' in c and len(c) else None,
        'mae': round(c.mae.mean(), 2) if 'mae' in c and len(c) else None,
        'fwd2': round(g.fwd2.mean(), 2), 'fwd5': round(g.fwd5.mean(), 2), 'fwd10': round(g.fwd10.mean(), 2),
        'xfwd2': round(g.xfwd2.mean(), 2), 'xfwd5': round(g.xfwd5.mean(), 2), 'xfwd10': round(g.xfwd10.mean(), 2),
        'fwd5_win': round((g.fwd5 > 0).mean() * 100, 1),
    }


def period_index(p):
    g = T[T.period == p]
    a, b = g.bd.min(), g.bd.max()
    ia, ib = ID.index(a), ID.index(b) if b in ID else len(ID) - 1
    return {'from': a, 'to': b, 'kospi': round((KS[ib] / KS[ia - 1] - 1) * 100, 1),
            'kosdaq': round((KQ[ib] / KQ[ia - 1] - 1) * 100, 1), 'days': ib - ia + 1}


R = {'period': {}, 'period_strategy': {}, 'version': {}, 'month': {}, 'exit': {}, 'hhmm': {}, 'atr': {}, 'hold': {}}
for p, g in T.groupby('period'):
    R['period'][p] = stats(g) | period_index(p)
    R['period'][p]['trades_per_day'] = round(len(g) / R['period'][p]['days'], 2)
for (p, s), g in T.groupby(['period', 'strategy']):
    R['period_strategy'][f'{p}|{s}'] = stats(g)
for (p, v, s), g in T.groupby(['period', 'ver', 'strategy']):
    R['version'][f'{p}|{v}|{s}'] = stats(g)
for (p, m, s), g in T.groupby(['period', 'month', 'strategy']):
    R['month'][f'{p}|{m}|{s}'] = stats(g) | {'kosdaq_m': round(g.kq5.mean(), 2)}
for (p, s, e), g in T[T.closed == True].groupby(['period', 'strategy', 'exit_kind']):
    R['exit'][f'{p}|{s}|{e}'] = {'n': len(g), 'avg': round(g.ret.mean(), 2), 'hold': round(g.hold_tdays.mean(), 1)}
T['hh'] = pd.cut(T.buy_hhmm, [0, 930, 1000, 1100, 1300, 1600], labels=['~09:30', '09:30~10', '10~11', '11~13', '13~'], right=False)
for (p, s, h), g in T.groupby(['period', 'strategy', 'hh']):
    if len(g):
        R['hhmm'][f'{p}|{s}|{h}'] = stats(g)
T['atrb'] = pd.cut(T.sig_atr_pct, [0, 3, 4.4, 6, 8, 100], labels=['<3', '3~4.4', '4.4~6', '6~8', '8+'])
for (p, s, h), g in T.groupby(['period', 'strategy', 'atrb']):
    if len(g):
        R['atr'][f'{p}|{s}|{h}'] = stats(g)
T['holdb'] = pd.cut(T.hold_tdays, [-1, 0, 2, 5, 15, 999], labels=['당일', '1~2일', '3~5일', '6~15일', '16일+'])
for (p, s, h), g in T[T.closed == True].groupby(['period', 'strategy', 'holdb']):
    if len(g):
        R['hold'][f'{p}|{s}|{h}'] = {'n': len(g), 'avg': round(g.ret.mean(), 2), 'win': round((g.ret > 0).mean() * 100, 1)}

json.dump(R, open(os.path.join(OUT, 'journal.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1, default=str)
with open(os.path.join(OUT, 'journal.txt'), 'w', encoding='utf-8') as f:
    for k, v in R.items():
        f.write(f'\n##### {k}\n')
        for kk, vv in v.items():
            f.write(f'{kk}: {vv}\n')
print('ok')
