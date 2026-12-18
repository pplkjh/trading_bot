"""
sim=12 A/B 매수 후보에 '시장 상태 게이트'를 걸면 나아지는지 다년 검증 (분석 전용, DB 쓰기 없음).

풀: multi_universe.csv 에서 sim=12 실제 매수 조건 재현
  A: a_reject 없음 & a_total >= 110 & ATR <= 8% & gap <= 2%
  B: b_reject 없음 & b_total notna & ATR <= 8% & gap <= 2%
평가: f5 (다음날 시가 -> 5거래일 종가, 절대 수익), stop5 = lo5 <= -5 (손절 도달률)
시장 변수는 모두 신호일(T) 종가까지 알 수 있는 값. 나스닥은 미국 T일(한국 T+1 시가 전에 확정).
"""
import json
import pandas as pd
import numpy as np
import pymysql

u = pd.read_csv('out/multi_universe.csv', dtype={'signal_date': str, 'code': str})
u = u[u.f5.notna() & u.entry_open.notna()].copy()
u['h'] = u.signal_date.str[:4] + 'H' + np.where(u.signal_date.str[4:6].astype(int) > 6, '2', '1')
u['stop5'] = (u.lo5 <= -5).astype(float)

c = pymysql.connect(host='localhost', user='bot', password='qwer1232', db='daily_craw', charset='utf8')
k = pd.read_sql('select date, close from kospi_index order by date', c)
nq = pd.read_sql('select * from nasdaq_index order by date', c)
k['date'] = k.date.astype(str)
k['close'] = k.close.astype(float)
for p in (20, 60, 120):
    k[f'k_ma{p}'] = k.close > k.close.rolling(p).mean()
k['k_r5'] = k.close.pct_change(5) * 100
k['k_r20'] = k.close.pct_change(20) * 100
k['k_r1'] = k.close.pct_change(1) * 100
# KOSPI MA20 기울기 (5일 전 대비)
ma20 = k.close.rolling(20).mean()
k['k_ma20_up'] = ma20 > ma20.shift(5)
K = k.set_index('date')

ncol = [x for x in nq.columns if x != 'date']
nq['date'] = nq.date.astype(str).str.replace('-', '').str[:8]
nclose = 'close' if 'close' in nq.columns else ncol[0]
nq[nclose] = nq[nclose].astype(float)
nq['n_r1'] = nq[nclose].pct_change() * 100
nq['n_ma20'] = nq[nclose] > nq[nclose].rolling(20).mean()
N = nq.set_index('date')[['n_r1', 'n_ma20']]
NQ_INFO = {'rows': len(nq), 'min': nq.date.min(), 'max': nq.date.max(), 'cols': list(nq.columns)}

u = u.join(K[['k_ma20', 'k_ma60', 'k_ma120', 'k_r5', 'k_r20', 'k_r1', 'k_ma20_up']], on='signal_date')
# 나스닥: 미국 T일 (없으면 그 이전 최근 거래일)
nidx = N.index.values
pos = np.searchsorted(nidx, u.signal_date.values, side='right') - 1
u['n_r1'] = np.where(pos >= 0, N.n_r1.values[np.clip(pos, 0, None)], np.nan)
u['n_ma20'] = np.where(pos >= 0, N.n_ma20.values[np.clip(pos, 0, None)], np.nan)
u['n_stale'] = np.where(pos >= 0, [ (pd.Timestamp(s) - pd.Timestamp(nidx[p])).days if p >= 0 else 99
                                     for s, p in zip(u.signal_date, pos)], 99)

base = (u.a_atr_rate <= 0.08) & (u.gap <= 2)
A = u[base & u.a_reject.isna() & (u.a_total >= 110)].copy()
B = u[base & u.b_reject.isna() & u.b_total.notna()].copy()
# 당일 A 후보 수
A['a_cnt'] = A.groupby('signal_date').code.transform('count')
cnt_q = A.drop_duplicates('signal_date').a_cnt.quantile([.5, .8, .9]).to_dict()

HALVES = sorted(u.h.unique())


def split(df, mask, name):
    """mask=True 쪽이 '매수 허용', False 쪽이 '차단'. 반기별 허용-차단 차이."""
    out = {'gate': name, 'n_on': int(mask.sum()), 'n_off': int((~mask).sum()),
           'off_share%': round((~mask).mean() * 100, 1),
           'f5_on': round(df.f5[mask].mean(), 2), 'f5_off': round(df.f5[~mask].mean(), 2),
           'stop_on%': round(df.stop5[mask].mean() * 100, 1), 'stop_off%': round(df.stop5[~mask].mean() * 100, 1)}
    good_f5 = good_stop = valid = 0
    per = {}
    for h in HALVES:
        g = df[df.h == h]
        m = mask[df.h == h]
        if m.sum() < 15 or (~m).sum() < 15:
            per[h] = None
            continue
        valid += 1
        d5 = g.f5[m].mean() - g.f5[~m].mean()
        ds = (g.stop5[~m].mean() - g.stop5[m].mean()) * 100
        good_f5 += d5 > 0
        good_stop += ds > 0
        per[h] = {'n_off': int((~m).sum()), 'f5_on': round(g.f5[m].mean(), 2), 'f5_off': round(g.f5[~m].mean(), 2)}
    out['halves_f5_better'] = f'{good_f5}/{valid}'
    out['halves_stop_better'] = f'{good_stop}/{valid}'
    # 차단 시 전체 평균 f5 (차단분은 0% 로 = 현금)
    out['avg_f5_all'] = round(df.f5.mean(), 2)
    out['per_half'] = per
    return out


def gates(df, with_cnt=False):
    G = [
        ('KOSPI>MA20', df.k_ma20 == True),
        ('KOSPI>MA60', df.k_ma60 == True),
        ('KOSPI>MA120', df.k_ma120 == True),
        ('KOSPI MA20 상승', df.k_ma20_up == True),
        ('KOSPI 5일 > -3%', df.k_r5 > -3),
        ('KOSPI 5일 > 0%', df.k_r5 > 0),
        ('KOSPI 20일 > -5%', df.k_r20 > -5),
        ('KOSPI 20일 > 0%', df.k_r20 > 0),
        ('KOSPI 20일 < +10% (과열 아님)', df.k_r20 < 10),
        ('KOSPI 당일 > -1.5%', df.k_r1 > -1.5),
        ('나스닥 전일 > -1.5%', df.n_r1 > -1.5),
        ('나스닥 전일 > 0%', df.n_r1 > 0),
        ('나스닥>MA20', df.n_ma20 == 1),
    ]
    if with_cnt:
        for q, v in cnt_q.items():
            G.append((f'A후보수 <= {int(v)} (상위 {int(round((1-q)*100))}% 과열일 제외)', df.a_cnt <= v))
    return [split(df, m.fillna(False).astype(bool), n) for n, m in G]


R = {'nasdaq': NQ_INFO,
     'nasdaq_stale_days_A': A.n_stale.describe().round(1).to_dict(),
     'pool': {'A': len(A), 'B': len(B), 'A_f5': round(A.f5.mean(), 2), 'B_f5': round(B.f5.mean(), 2),
              'A_stop%': round(A.stop5.mean() * 100, 1), 'B_stop%': round(B.stop5.mean() * 100, 1)},
     'A_by_half': A.groupby('h').agg(n=('f5', 'size'), f5=('f5', 'mean'), stop=('stop5', 'mean')).round(3).to_dict('index'),
     'B_by_half': B.groupby('h').agg(n=('f5', 'size'), f5=('f5', 'mean'), stop=('stop5', 'mean')).round(3).to_dict('index'),
     'A_cnt_quantiles': cnt_q,
     'A_gates': gates(A, True), 'B_gates': gates(B)}

json.dump(R, open('out/regime_results.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1, default=str)

pd.set_option('display.width', 250)
print('NASDAQ', NQ_INFO, '\nstale', R['nasdaq_stale_days_A'])
print('POOL', R['pool'])
print(pd.DataFrame(R['A_by_half']).T)
for key in ('A_gates', 'B_gates'):
    print('\n==', key)
    print(pd.DataFrame(R[key]).drop(columns='per_half').to_string(index=False))
