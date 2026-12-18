# -*- coding: utf-8 -*-
"""익절(수익) 종목의 공통 특징 · 흐름 · 매도 인사이트 (실전 모의 1,268건, 읽기 전용)

승자 정의 2가지
  win  : 실제 매도 결과 ret_net > 0 (매도 규칙 영향 포함)
  nat  : 규칙과 무관한 '주가 자체' 결과 — 매수 다음날부터 10거래일 안에 고가가 +5%에 먼저 닿으면 1,
         저가가 -5%에 먼저 닿으면 0 (같은 날 둘 다면 0, 보수적), 둘 다 없으면 10일째 종가 부호
일관성: P1(sim3) / P2(sim6) / P3(sim11) 세 기간 모두 같은 방향일 때만 채택
출력: out/tp/*.csv, 콘솔(out/tp_review.log 로 리다이렉트)
"""
import os
import numpy as np
import pandas as pd
import pymysql

pd.set_option('display.width', 240)
pd.set_option('display.max_columns', 40)
OUT = 'out/tp'
os.makedirs(OUT, exist_ok=True)
COST = 0.25
PER = ('P1', 'P2', 'P3')

t = pd.read_csv('out/deep/trades_enriched.csv', dtype={'code': str})
t['bd'] = t.buy_date.astype(str).str[:8]
c = pymysql.connect(host='localhost', user='bot', password='qwer1232', db='daily_craw', charset='utf8')
paths = {}
for name in t.code_name.unique():
    try:
        df = pd.read_sql(f"SELECT date, open, high, low, close, volume FROM `{name}` WHERE date >= '20250101' ORDER BY date", c)
    except Exception:
        continue
    df['date'] = df.date.astype(str).str[:8]
    paths[name] = df.drop_duplicates('date').set_index('date').astype(float)

PATH, VOL = {}, {}
keep = []
for r in t.itertuples():
    p = paths.get(r.code_name)
    if p is None or r.bd not in p.index:
        keep.append(False); continue
    q = p[p.index >= r.bd].iloc[:21]
    if len(q) < 2 or not (q.close.pct_change().abs().fillna(0) <= 0.31).all():
        keep.append(False); continue
    PATH[r.Index] = (q[['open', 'high', 'low', 'close']].values / float(r.purchase_price) - 1) * 100
    i0 = p.index.get_loc(r.bd)
    v20 = p.volume.iloc[max(0, i0 - 20):i0].mean()
    VOL[r.Index] = q.volume.values / v20 if v20 > 0 else None
    keep.append(True)
t['ok'] = keep
print('사용 거래', int(t.ok.sum()), '/', len(t))
t = t[t.ok].copy()
t['win'] = (t.ret_net > 0).astype(int)


def nat_label(a, up=5.0, dn=-5.0, H=10):
    for k in range(1, min(len(a), H + 1)):
        o, h, lo, cl = a[k]
        if lo <= dn:
            return 0
        if h >= up:
            return 1
    return int(a[min(len(a) - 1, H)][3] > 0)


def peak_info(a, H=10):
    seg = a[1:H + 1]
    if len(seg) == 0:
        return np.nan, np.nan, np.nan
    kpk = int(np.argmax(seg[:, 1]))
    mae_before = float(seg[:kpk + 1, 2].min())
    return float(seg[:, 1].max()), kpk + 1, mae_before


t['nat'] = [nat_label(PATH[i]) for i in t.index]
pk = [peak_info(PATH[i]) for i in t.index]
t['mfe10'] = [x[0] for x in pk]
t['peak_day'] = [x[1] for x in pk]
t['mae_before_peak'] = [x[2] for x in pk]
t['d0c'] = [PATH[i][0][3] for i in t.index]                      # 매수일 종가 vs 체결가
t['d1c'] = [PATH[i][1][3] if len(PATH[i]) > 1 else np.nan for i in t.index]
t['d1h'] = [PATH[i][1][1] if len(PATH[i]) > 1 else np.nan for i in t.index]
t['d1l'] = [PATH[i][1][2] if len(PATH[i]) > 1 else np.nan for i in t.index]
t['d2c'] = [PATH[i][2][3] if len(PATH[i]) > 2 else np.nan for i in t.index]
t['d3c'] = [PATH[i][3][3] if len(PATH[i]) > 3 else np.nan for i in t.index]
t['d0vol'] = [VOL[i][0] if VOL[i] is not None else np.nan for i in t.index]   # 매수일 거래량 / 직전20일 평균
t['d1vol'] = [VOL[i][1] if VOL[i] is not None and len(VOL[i]) > 1 else np.nan for i in t.index]
t['grp'] = np.where(t.strat.str.endswith('-B'), 'B형', np.where(t.strat.str.endswith('-E') | t.strat.str.endswith('-D'), '기타', 'A형'))

# ───────────────────────── T1 개요 ─────────────────────────
print('\n=== T1. 개요 ===')
g = t.groupby('strat').agg(n=('win', 'size'), 익절률=('win', 'mean'), 평균=('ret_net', 'mean'),
                           주가승률_nat=('nat', 'mean'), mfe10=('mfe10', 'mean'))
print(g.round(3).to_string())
print('\n승자(win=1) 매도 사유:')
print(t[t.win == 1].exit_kind.value_counts().to_string())
print('\nnat 승자 중 실제 결과 (주가는 +5% 먼저 갔는데 실제로는?):')
print(t[t.nat == 1].groupby('period').agg(n=('win', 'size'), 실제익절률=('win', 'mean'), 실제평균=('ret_net', 'mean'),
                                          mfe10=('mfe10', 'mean')).round(2).to_string())
print('\nnat 패자 중 실제 결과:')
print(t[t.nat == 0].groupby('period').agg(n=('win', 'size'), 실제익절률=('win', 'mean'), 실제평균=('ret_net', 'mean')).round(2).to_string())

# ───────────────────────── T2 매수 시점 특징 ─────────────────────────
FEATS = ['sig_d1', 'sig_rsi', 'sig_adx', 'sig_bbw', 'sig_mfi', 'sig_inst', 'sig_foreign', 'sig_atr_pct',
         'sig_vol_ratio', 'sig_ma20_dist', 'sig_ma60_dist', 'sig_ma120_dist', 'sig_turnover_m', 'sig_bb_pos',
         'sig_cmf', 'sig_macd_hist', 'sig_close', 'entry_gap', 'buyday_open_vs_entry', 'pre_r5', 'pre_r20',
         'pre_r60', 'pre_dd_from_high60', 'pre_ma20_slope', 'pre_ma60_slope', 'mkt_kosdaq_r5', 'mkt_kosdaq_r20',
         'mkt_kospi_r5', 'mkt_kospi_r20', 'buy_hhmm', 'composite_score', 'nth_entry', 'days_since_last_exit']
for f in FEATS:
    t[f] = pd.to_numeric(t[f], errors='coerce')


def auc(x, y):
    m = x.notna() & y.notna()
    x, y = x[m], y[m]
    n1, n0 = int((y == 1).sum()), int((y == 0).sum())
    if n1 < 15 or n0 < 15:
        return np.nan
    r = x.rank()
    return (r[y == 1].sum() - n1 * (n1 + 1) / 2) / (n1 * n0)


def feat_table(df, label):
    rows = []
    for f in FEATS:
        d = {'feat': f, 'all': auc(df[f], df[label])}
        for P in PER:
            d[P] = auc(df.loc[df.period == P, f], df.loc[df.period == P, label])
        v = [d[P] for P in PER if d[P] == d[P]]
        d['n_per'] = len(v)
        d['consistent'] = len(v) >= 3 and (all(x > 0.53 for x in v) or all(x < 0.47 for x in v))
        d['med_win'] = df.loc[df[label] == 1, f].median()
        d['med_lose'] = df.loc[df[label] == 0, f].median()
        rows.append(d)
    R = pd.DataFrame(rows)
    R['strength'] = (R['all'] - 0.5).abs()
    return R.sort_values('strength', ascending=False)


print('\n=== T2. 매수 시점 특징: 승자 vs 패자 (AUC>0.5 = 값이 클수록 승자) ===')
for label in ('nat', 'win'):
    R = feat_table(t, label)
    R.to_csv(f'{OUT}/t2_feat_{label}.csv', index=False, encoding='utf-8-sig')
    print(f'\n-- 라벨 {label} : 3기간 일관(consistent) 항목')
    print(R[R.consistent].round(3).to_string(index=False))
    print(f'-- 라벨 {label} : 전체 상위 12')
    print(R.head(12).round(3).to_string(index=False))
for grp in ('A형', 'B형'):
    sub = t[t.grp == grp]
    R = feat_table(sub, 'nat')
    R.to_csv(f'{OUT}/t2_feat_nat_{grp}.csv', index=False, encoding='utf-8-sig')
    print(f'\n-- {grp} (nat) 일관 항목')
    print(R[R.consistent].round(3).to_string(index=False))

# ───────────────────────── T3 매수 후 흐름 ─────────────────────────
print('\n=== T3. 매수 후 흐름 ===')


def cond(df, col, bins, labels):
    df = df.copy()
    df['_b'] = pd.cut(df[col], bins=bins, labels=labels)
    out = df.groupby(['_b', 'period']).agg(n=('nat', 'size'), nat=('nat', 'mean'), win=('win', 'mean'),
                                           ret=('ret_net', 'mean'), mfe10=('mfe10', 'mean')).round(2)
    return out.unstack('period')


print('\n-- 매수일 종가 vs 체결가 (d0c) 구간별')
x = cond(t, 'd0c', [-99, -3, -1, 0, 1, 3, 99], ['<-3', '-3~-1', '-1~0', '0~1', '1~3', '>3'])
print(x.to_string()); x.to_csv(f'{OUT}/t3_d0c.csv', encoding='utf-8-sig')
print('\n-- 다음날 종가 vs 체결가 (d1c) 구간별')
x = cond(t, 'd1c', [-99, -5, -2, 0, 2, 5, 99], ['<-5', '-5~-2', '-2~0', '0~2', '2~5', '>5'])
print(x.to_string()); x.to_csv(f'{OUT}/t3_d1c.csv', encoding='utf-8-sig')
print('\n-- 매수일 거래량 배수 (d0vol = 당일/직전20일) 구간별')
x = cond(t, 'd0vol', [0, 0.8, 1.2, 2, 4, 1e9], ['<0.8', '0.8~1.2', '1.2~2', '2~4', '>4'])
print(x.to_string()); x.to_csv(f'{OUT}/t3_d0vol.csv', encoding='utf-8-sig')

W = t[t.nat == 1]
print('\n-- nat 승자: 고점 도달일 분포 (매수 다음날=1)')
print(W.groupby('period').peak_day.describe().round(2).to_string())
print(pd.crosstab(W.peak_day.clip(upper=8), W.period, normalize='columns').round(3).to_string())
print('\n-- nat 승자: 고점 전 최대 하락(mae_before_peak) 분포')
print(W.groupby('period').mae_before_peak.describe(percentiles=[.1, .25, .5, .75, .9]).round(2).to_string())
print('\n-- 승자 vs 패자 첫 3일 흐름 평균 (체결가 대비 %)')
print(t.groupby(['period', 'nat'])[['d0c', 'd1h', 'd1l', 'd1c', 'd2c', 'd3c']].mean().round(2).to_string())

# ───────────────────────── T4 매도 인사이트 ─────────────────────────
print('\n=== T4. 매도 인사이트 ===')
t['giveback'] = t.mfe - t.ret
for th in (3, 5, 8):
    s = t[t.mfe >= th]
    print(f'장중 +{th}% 이상 갔던 거래 {len(s)}건 → 손실 마감 {(s.ret_net <= 0).mean():.1%}, 평균 실현 {s.ret_net.mean():.2f}%, '
          f'평균 반납 {s.giveback.mean():.2f}%p')
print('\n-- 기간별: 장중 +5% 이상 갔다가 손실 마감 비율')
s = t[t.mfe >= 5]
print(s.groupby('period').agg(n=('ret_net', 'size'), 손실마감=('ret_net', lambda v: (v <= 0).mean()),
                               실현=('ret_net', 'mean'), mfe=('mfe', 'mean')).round(3).to_string())


def sim(a, sl=-8.0, act=3.0, trail=5.0, tp=None, td=20, confirm=None, be=None):
    """일봉 근사 시뮬. 매수일(행0)은 종가만. confirm=(k, x): k일째 종가 < x% 면 그 종가에 청산.
    trail: 최고가가 +act% 넘은 뒤 최고가 대비 -trail% 하락 시 청산. be: +be% 도달 후 손절선을 0%로."""
    peak = max(0.0, a[0][3])
    stop = sl
    for k in range(1, min(len(a), td + 1)):
        o, h, lo, cl = a[k]
        tstop = peak - trail if (trail is not None and peak >= act) else -1e9
        s = max(stop, tstop)
        if o <= s:
            return o
        if tp is not None and o >= tp:
            return o
        if lo <= s:
            return s
        if tp is not None and h >= tp:
            return tp
        peak = max(peak, h)
        if be is not None and peak >= be:
            stop = max(stop, 0.0)
        if confirm is not None and k == confirm[0] and cl < confirm[1]:
            return cl
        if k == td:
            return cl
    return a[-1][3]


RULES = {
    '기준: SL-8 / +3%후 고점-5% / 20일': dict(),
    '기준 + 1일째 종가<0 청산': dict(confirm=(1, 0.0)),
    '기준 + 1일째 종가<-2 청산': dict(confirm=(1, -2.0)),
    '기준 + 2일째 종가<0 청산': dict(confirm=(2, 0.0)),
    '기준 + 3일째 종가<0 청산': dict(confirm=(3, 0.0)),
    '기준 + 3일째 종가<+2 청산': dict(confirm=(3, 2.0)),
    '기준 + 5일째 종가<0 청산': dict(confirm=(5, 0.0)),
    '기준 + 본전스톱(+3%후)': dict(be=3.0),
    '기준 + 본전스톱(+5%후)': dict(be=5.0),
    '트레일 3% (+3%후)': dict(trail=3.0),
    '트레일 3% (+5%후)': dict(act=5.0, trail=3.0),
    '트레일 7% (+5%후)': dict(act=5.0, trail=7.0),
    '익절 +6 고정': dict(trail=None, tp=6.0),
    '익절 +10 고정': dict(trail=None, tp=10.0),
    'SL-5 기준': dict(sl=-5.0),
    'SL-5 + 3일째<0 청산': dict(sl=-5.0, confirm=(3, 0.0)),
    'SL-8 + 1일째<0 + 본전(+3%후)': dict(confirm=(1, 0.0), be=3.0),
}
rows = []
for name, kw in RULES.items():
    r = pd.Series([sim(PATH[i], **kw) for i in t.index], index=t.index) - COST
    d = {'rule': name, 'avg': r.mean(), 'win': (r > 0).mean()}
    for P in PER:
        d[P] = r[t.period == P].mean()
    for grp in ('A형', 'B형'):
        d[grp] = r[t.grp == grp].mean()
    mm = r.groupby(t.bd.str[:6]).mean()
    d['월+'] = f'{int((mm > 0).sum())}/{len(mm)}'
    rows.append(d)
R = pd.DataFrame(rows)
act = {'rule': '실제 결과', 'avg': t.ret_net.mean(), 'win': t.win.mean(),
       **{P: t.ret_net[t.period == P].mean() for P in PER}, **{g_: t.ret_net[t.grp == g_].mean() for g_ in ('A형', 'B형')}}
R = pd.concat([pd.DataFrame([act]), R], ignore_index=True)
R.to_csv(f'{OUT}/t4_rules.csv', index=False, encoding='utf-8-sig')
print(R.round(2).to_string(index=False))

# ───────────────────────── T5 체결/슬리피지 ─────────────────────────
print('\n=== T5. 매도 신호 대비 실제 체결 ===')
t['sell_signal_ret'] = pd.to_numeric(t.sell_signal_ret, errors='coerce')
s = t[t.sell_signal_ret.notna()]
s = s.assign(slip=s.ret - s.sell_signal_ret)
print(s.groupby(['period', 'exit_kind']).slip.agg(['count', 'mean', 'median']).round(2).to_string())

t.to_csv(f'{OUT}/trades_tp.csv', index=False, encoding='utf-8-sig')
print('\n완료')
