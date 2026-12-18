"""2단계: 기간별 거래 통합 테이블 → out/trades_<P>.csv  (P3는 live_review_2026q4 결과를 같은 형식으로 변환)

모든 비교는 수익률(%)·정규화 손익(포지션 100만원, 왕복비용 0.25%p 차감)으로 한다.
버전 구간(ver)은 git 커밋 날짜 기준으로 실전 코드가 바뀐 시점이다.
"""
import sys, os
import numpy as np
import pandas as pd
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
Q4 = os.path.join(ROOT, 'analysis', 'live_review_2026q4')
sys.path.insert(0, ROOT); sys.path.insert(0, Q4)
import build as B
import extract as X

OUT = os.path.join(HERE, 'out')
COST, UNIT = 0.25, 1_000_000

# (시작 buy_date, 라벨) — 커밋 날짜 기준. 장중 커밋은 다음 거래일부터 반영으로 본다.
VERSIONS = {
    'P1': [('20260301', 'v2 min120 (3/9~3/25)'), ('20260326', 'v2 min120+신규지표 (3/26~4/15)'),
           ('20260416', 'v2 ADX동적매도 (4/16~5/22)')],
    'P2': [('20260501', 'v3.2 (5/27~5/31)'), ('20260601', 'v3.3+매도통합 (6/1~6/15)'),
           ('20260616', 'B재무·g역방향 (6/16~7/7)'), ('20260708', '트레일 3% (7/8~8/26)')],
    'P3': [('20260801', 'sim11 (9/1~10/27)'), ('20261028', 'sim11 SL-8 (10/28~)')],
}


def exit_kind(s):
    s = str(s) if isinstance(s, str) else ''
    if not s or s == 'nan':
        return '기록없음'
    for k, lab in (('SL', '손절'), ('손절', '손절'), ('트레일', '트레일링'), ('시간', '시간청산'), ('보유기간', '시간청산'),
                   ('ATR 목표', 'ATR목표익절'), ('ATR 손절', '손절'), ('익절', '익절'), ('수동', '수동'), ('RSI', 'RSI청산')):
        if k in s:
            return lab
    return '기타:' + s[:12]


SPLIT_K = [0.05, 0.1, 0.2, 0.25, 1 / 3, 0.5, 2, 3, 4, 5, 10, 20]


def adjust_path(p, bd, entry):
    """daily_craw는 수정주가라 매수 이후 액면분할·병합이 있으면 과거 가격이 k배로 바뀌어 있다.
    매수일 시가/매수가가 ±25% 넘게 벌어지면 가장 가까운 분할 비율 k로 경로 전체를 나눈다."""
    p = p.sort_values('date').copy()
    row = p[p.date == bd]
    if row.empty or not entry:
        return p, 1.0
    r = float(row.iloc[0]['open']) / entry
    if 0.75 <= r <= 1.33:
        return p, 1.0
    k = min(SPLIT_K, key=lambda x: abs(np.log(r / x)))
    if abs(np.log(r / k)) > 0.2:
        k = r
    for c in ('open', 'high', 'low', 'close', 'clo5', 'clo20', 'clo60'):
        if c in p:
            p[c] = p[c] / k
    return p, k


def fwd_returns(p, bd, entry):
    out = {}
    ds = p['date'].tolist()
    if bd in ds:
        i = ds.index(bd)
        for n in (1, 2, 3, 5, 10):
            if i + n < len(ds):
                out[f'fwd{n}'] = (p.iloc[i + n]['close'] / entry - 1) * 100
    return out


def ver_of(pid, bd):
    lab = VERSIONS[pid][0][1]
    for start, l in VERSIONS[pid]:
        if bd >= start:
            lab = l
    return lab


def fix_paths(pid, t, paths):
    """code_name='0' 거래는 시그널일 테이블의 종목명으로 경로를 다시 받는다."""
    sig = pd.read_csv(os.path.join(HERE, 'data', pid, 'signal_features.csv'), dtype={'signal_date': str})
    miss = t[~t.trade_id.isin(paths.trade_id.unique())]
    add = []
    for _, tr in miss.iterrows():
        s = sig[sig.trade_id == tr.trade_id]
        nm = s.iloc[0].get('sig_code_name') if len(s) else None
        if not isinstance(nm, str):
            continue
        df = X.q('daily_craw', f"SELECT date, open, high, low, close, volume, clo5, clo20, clo60 FROM `{nm}` "
                               f"WHERE code=%s AND date>=%s ORDER BY date", (tr.code, '20260101'))
        df.insert(0, 'trade_id', tr.trade_id)
        add.append(df)
        t.loc[t.trade_id == tr.trade_id, 'code_name'] = nm
    print(f'  path 복구 {len(add)}/{len(miss)}')
    return pd.concat([paths] + add, ignore_index=True) if add else paths


def enrich(pid):
    d = os.path.join(HERE, 'data', pid)
    t = pd.read_csv(os.path.join(d, 'trades.csv'), dtype={'code': str, 'buy_date': str, 'sell_date': str})
    sig = pd.read_csv(os.path.join(d, 'signal_features.csv'), dtype={'signal_date': str}).set_index('trade_id')
    paths = pd.read_csv(os.path.join(d, 'paths.csv'), dtype={'date': str})
    paths['date'] = paths['date'].astype(str)
    paths = fix_paths(pid, t, paths)
    reg = B.index_regime(pd.read_csv(os.path.join(HERE, 'data', 'index.csv'), dtype={'date': str}))
    rows = []
    for _, tr in t.iterrows():
        r = tr.to_dict()
        r['period'] = pid
        r['closed'] = tr['sell_date'] != '0' and float(tr['sell_price'] or 0) > 0
        r['buy_dt'] = pd.to_datetime(tr['buy_date'][:12], format='%Y%m%d%H%M')
        r['sell_dt'] = pd.to_datetime(tr['sell_date'][:12], format='%Y%m%d%H%M') if r['closed'] else pd.NaT
        r['buy_hhmm'] = int(tr['buy_date'][8:12]) if len(tr['buy_date']) >= 12 else np.nan
        r['same_day'] = r['closed'] and tr['sell_date'][:8] == tr['buy_date'][:8]
        r['ver'] = ver_of(pid, tr['buy_date'][:8])
        r['strategy'] = tr.get('strategy_type') if pid != 'P1' else 'H'
        r['exit_kind'] = exit_kind(tr.get('exit_reason'))
        r['ret'] = tr['sell_rate'] if r['closed'] else np.nan
        r['ret_net'] = r['ret'] - COST
        r['pnl_norm'] = r['ret_net'] / 100 * UNIT
        nm = str(r['code_name'])
        r['is_spac'] = '스팩' in nm
        if tr['trade_id'] in sig.index and sig.loc[tr['trade_id'], 'found'] == 1:
            s = sig.loc[tr['trade_id']]
            sc = float(s['sig_close'])
            r['signal_date'] = s['signal_date']
            r['entry_gap'] = (tr['purchase_price'] / sc - 1) * 100
            for k_out, k_in in (('sig_d1', 'sig_d1_diff_rate'), ('sig_rsi', 'sig_rsi14'), ('sig_adx', 'sig_adx'),
                                ('sig_bbw', 'sig_bb_bandwidth'), ('sig_mfi', 'sig_mfi14'), ('sig_inst', 'sig_inst_net_buy'),
                                ('sig_foreign', 'sig_foreign_net_buy')):
                r[k_out] = s.get(k_in, np.nan)
            r['sig_atr_pct'] = s['sig_atr14'] / sc * 100 if sc else np.nan
            r['sig_vol_ratio'] = s['sig_vol5'] / s['sig_vol20'] if s['sig_vol20'] else np.nan
            r['sig_ma20_dist'] = (sc / s['sig_clo20'] - 1) * 100 if s['sig_clo20'] else np.nan
            r['sig_ma120_dist'] = (sc / s['sig_clo120'] - 1) * 100 if s.get('sig_clo120') else np.nan
            r['sig_turnover_m'] = sc * s['sig_vol20'] / 1e6
            r['sig_bb_pos'] = ((sc - s['sig_bb_lower']) / (s['sig_bb_upper'] - s['sig_bb_lower'])
                               if s['sig_bb_upper'] != s['sig_bb_lower'] else np.nan)
            if s['signal_date'] in reg.index:
                g = reg.loc[s['signal_date']]
                r['mkt_kosdaq_r20'] = g['kosdaq_r20']
                r['mkt_kospi_r20'] = g['kospi_r20']
                r['mkt_kosdaq_above_ma20'] = g['kosdaq'] > g['kosdaq_ma20']
        sd = tr['sell_date'] if r['closed'] else '0'
        p, k = adjust_path(paths[paths.trade_id == tr['trade_id']], tr['buy_date'][:8], tr['purchase_price'])
        r['split_k'] = k
        r.update(B.path_metrics(r | {'buy_date': tr['buy_date'], 'sell_date': sd}, p))
        r.update(fwd_returns(p, tr['buy_date'][:8], tr['purchase_price']))   # 매도 규칙 무관 비교용
        rows.append(r)
    df = pd.DataFrame(rows)
    df.to_csv(os.path.join(OUT, f'trades_{pid}.csv'), index=False, encoding='utf-8-sig')
    print(pid, df.shape, 'closed', df.closed.sum())
    return df


def convert_p3():
    """P3 = sim11 결과(trades_enriched + paths)를 같은 컬럼으로 맞춘다."""
    t = pd.read_csv(os.path.join(Q4, 'out', 'trades_enriched.csv'), dtype={'code': str, 'buy_date': str, 'sell_date': str})
    paths = pd.read_csv(os.path.join(Q4, 'data', 'paths.csv'), dtype={'date': str})
    t['period'] = 'P3'
    t['closed'] = t['closed'] & (t['sell_price'] > 0)
    t['ret'] = np.where(t['closed'], t['sell_rate'], np.nan)
    t['ret_net'] = t['ret'] - COST
    t['pnl_norm'] = t['ret_net'] / 100 * UNIT
    t['buy_hhmm'] = t['buy_date'].str[8:12].astype(int)
    t['ver'] = [ver_of('P3', b[:8]) for b in t.buy_date]
    t['strategy'] = t['strategy_type']
    t['exit_kind'] = t['exit_reason'].map(exit_kind)
    rows = []
    for _, tr in t.iterrows():
        p, k = adjust_path(paths[paths.trade_id == tr.trade_id], tr['buy_date'][:8], tr['purchase_price'])
        sd = tr['sell_date'] if tr['closed'] else '0'
        r = {'split_k': k} | B.path_metrics(tr.to_dict() | {'sell_date': sd}, p) | fwd_returns(p, tr['buy_date'][:8], tr['purchase_price'])
        rows.append(r)
    pm = pd.DataFrame(rows, index=t.index)
    t = t.drop(columns=[c for c in pm.columns if c in t.columns]).join(pm)
    t.to_csv(os.path.join(OUT, 'trades_P3.csv'), index=False, encoding='utf-8-sig')
    print('P3', t.shape, 'closed', t.closed.sum())


if __name__ == '__main__':
    os.makedirs(OUT, exist_ok=True)
    enrich('P1'); enrich('P2'); convert_p3()
