"""2단계: 거래별 통합 테이블 생성 → out/trades_enriched.csv

거래 1건 = all_item_db 1행. 원화 손익은 부분체결/부분매도로 왜곡되어 있으므로
모든 성과 비교는 수익률(%)과 '정규화 손익'(포지션 100만원 가정, 비용 차감)으로 한다.
"""
import os
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
DATA, OUT = os.path.join(HERE, 'data'), os.path.join(HERE, 'out')

COST_PCT = 0.25          # 왕복 수수료+세금 근사 (%p)
UNIT = 1_000_000
CFG_SWITCH = '202610281600'  # 이 시각 이후 bot_config(-8% SL 등)가 실전 매도에 반영됨


def load():
    rd = lambda f, **k: pd.read_csv(os.path.join(DATA, f), **k)
    t = rd('trades.csv', dtype={'code': str, 'buy_date': str, 'sell_date': str})
    sig = rd('signal_features.csv', dtype={'sig_code': str, 'signal_date': str})
    p = rd('paths.csv', dtype={'date': str})
    idx = rd('index.csv', dtype={'date': str})
    ev = rd('events.csv')
    return t, sig, p, idx, ev


def index_regime(idx):
    idx = idx.dropna(subset=['kosdaq']).drop_duplicates('date').sort_values('date').copy()
    for k in ('kospi', 'kosdaq'):
        s = idx[k].astype(float)
        idx[f'{k}_ma20'] = s.rolling(20).mean()
        idx[f'{k}_r5'] = s.pct_change(5) * 100
        idx[f'{k}_r20'] = s.pct_change(20) * 100
    return idx.set_index('date')


def path_metrics(tr, path):
    """일봉 경로 지표. 매수일 고저는 체결 전 가격이 섞이므로 MFE/MAE는 매수 익일부터 + 매수일 종가."""
    e = tr['purchase_price']
    bday, sday = tr['buy_date'][:8], tr['sell_date'][:8]
    is_open = tr['sell_date'] == '0'
    p = path.sort_values('date').reset_index(drop=True)
    dates = p['date'].tolist()
    if bday not in dates:
        return {}
    ib = dates.index(bday)
    is_ = dates.index(sday) if (not is_open and sday in dates) else len(dates) - 1
    hold = p.iloc[ib:is_ + 1]
    after_buy = p.iloc[ib + 1:is_ + 1]
    hi = max([hold.iloc[0]['close']] + after_buy['high'].tolist())
    lo = min([hold.iloc[0]['close']] + after_buy['low'].tolist())
    r = {
        'hold_tdays': is_ - ib,
        'mfe': (hi / e - 1) * 100,
        'mae': (lo / e - 1) * 100,
        'buyday_close_ret': (hold.iloc[0]['close'] / e - 1) * 100,
        'buyday_high_ret': (hold.iloc[0]['high'] / e - 1) * 100,
        'buyday_low_ret': (hold.iloc[0]['low'] / e - 1) * 100,
        'buyday_open_vs_entry': (e / hold.iloc[0]['open'] - 1) * 100,
        'ma20_at_buy': hold.iloc[0]['clo20'],
    }
    pre = p.iloc[:ib]
    if len(pre) >= 20:
        c = pre['close'].astype(float)
        r['pre_r5'] = (c.iloc[-1] / c.iloc[-6] - 1) * 100
        r['pre_r20'] = (c.iloc[-1] / c.iloc[-21] - 1) * 100
        r['pre_r60'] = (c.iloc[-1] / c.iloc[0] - 1) * 100 if len(pre) >= 55 else np.nan
        r['pre_dd_from_high60'] = (c.iloc[-1] / pre['high'].max() - 1) * 100
        r['pre_ma20_slope'] = (pre['clo20'].iloc[-1] / pre['clo20'].iloc[-6] - 1) * 100 if pre['clo20'].iloc[-6] else np.nan
        r['pre_ma60_slope'] = (pre['clo60'].iloc[-1] / pre['clo60'].iloc[-11] - 1) * 100 if len(pre) > 11 and pre['clo60'].iloc[-11] else np.nan
    if not is_open and tr['sell_price'] > 0:
        x = tr['sell_price']
        post = p.iloc[is_ + 1:]
        for n in (1, 5, 10, 20):
            if len(post) >= n:
                r[f'post_c{n}'] = (post.iloc[n - 1]['close'] / x - 1) * 100
                r[f'post_hi{n}'] = (post.iloc[:n]['high'].max() / x - 1) * 100
                r[f'post_lo{n}'] = (post.iloc[:n]['low'].min() / x - 1) * 100
                r[f'entry_post_c{n}'] = (post.iloc[n - 1]['close'] / e - 1) * 100
    return r


def log_orders(ev):
    bo = ev[ev.kind == 'buy_order'].copy()
    g = bo.g.str.split('|', expand=True)
    bo['code'], bo['stype'] = g[1], g[2]
    bo['px_now'], bo['px_target'], bo['qty'] = g[3].astype(float), g[4].astype(float), g[5].astype(int)
    bo['ts'] = pd.to_datetime(bo.ts)
    so = ev[ev.kind == 'sell_order'].copy()
    g = so.g.str.split('|', expand=True)
    so['code'], so['log_ret'], so['reason'], so['qty'] = g[1], g[2].astype(float), g[3], g[4].astype(float)
    so['ts'] = pd.to_datetime(so.ts)
    return bo, so


def main():
    t, sig, paths, idx, ev = load()
    reg = index_regime(idx)
    bo, so = log_orders(ev)
    sig = sig.set_index('trade_id')
    rows = []
    for _, tr in t.iterrows():
        r = tr.to_dict()
        r['closed'] = tr['sell_date'] != '0'
        r['buy_dt'] = pd.to_datetime(tr['buy_date'][:12], format='%Y%m%d%H%M')
        r['sell_dt'] = pd.to_datetime(tr['sell_date'][:12], format='%Y%m%d%H%M') if r['closed'] else pd.NaT
        r['hold_minutes'] = (r['sell_dt'] - r['buy_dt']).total_seconds() / 60 if r['closed'] else np.nan
        r['same_day'] = r['closed'] and tr['sell_date'][:8] == tr['buy_date'][:8]
        r['cfg_era'] = 'SL-8(10/28~)' if tr['buy_date'] >= CFG_SWITCH[:12] else 'SL-5(~10/28)'
        r['exit_kind'] = (str(tr['exit_reason']).split('_')[1].split('(')[0]
                          if isinstance(tr['exit_reason'], str) and '_' in tr['exit_reason'] else 'unknown')
        r['ret'] = tr['sell_rate'] if r['closed'] else tr['rate']
        r['ret_net'] = r['ret'] - COST_PCT
        r['pnl_norm'] = r['ret_net'] / 100 * UNIT
        nm = str(tr['code_name'])
        r['is_spac'] = '스팩' in nm
        r['is_pref'] = nm.endswith('우') or nm.endswith('우B') or '우(' in nm
        if tr['trade_id'] in sig.index and sig.loc[tr['trade_id'], 'found'] == 1:
            s = sig.loc[tr['trade_id']]
            sc = float(s['sig_close'])
            r['signal_date'] = s['signal_date']
            r['sig_close'] = sc
            r['entry_gap'] = (tr['purchase_price'] / sc - 1) * 100
            r['sig_d1'] = s['sig_d1_diff_rate']
            r['sig_rsi'] = s['sig_rsi14']
            r['sig_atr_pct'] = s['sig_atr14'] / sc * 100 if sc else np.nan
            r['sig_adx'] = s['sig_adx']
            r['sig_bbw'] = s['sig_bb_bandwidth']
            r['sig_vol_ratio'] = s['sig_vol5'] / s['sig_vol20'] if s['sig_vol20'] else np.nan
            r['sig_ma20_dist'] = (sc / s['sig_clo20'] - 1) * 100 if s['sig_clo20'] else np.nan
            r['sig_ma60_dist'] = (sc / s['sig_clo60'] - 1) * 100 if s['sig_clo60'] else np.nan
            r['sig_ma120_dist'] = (sc / s['sig_clo120'] - 1) * 100 if s['sig_clo120'] else np.nan
            r['sig_mfi'] = s['sig_mfi14']
            r['sig_cmf'] = s['sig_cmf20']
            r['sig_turnover_m'] = s['sig_close'] * s['sig_vol20'] / 1e6
            r['sig_inst'] = s['sig_inst_net_buy']
            r['sig_foreign'] = s['sig_foreign_net_buy']
            r['sig_candle'] = s['sig_candle_pattern_score']
            r['sig_macd_hist'] = s['sig_macd_histogram']
            r['sig_bb_pos'] = ((sc - s['sig_bb_lower']) / (s['sig_bb_upper'] - s['sig_bb_lower'])
                               if s['sig_bb_upper'] != s['sig_bb_lower'] else np.nan)
            if s['signal_date'] in reg.index:
                g = reg.loc[s['signal_date']]
                r['mkt_kosdaq_r5'] = g['kosdaq_r5']
                r['mkt_kosdaq_r20'] = g['kosdaq_r20']
                r['mkt_kosdaq_above_ma20'] = g['kosdaq'] > g['kosdaq_ma20']
                r['mkt_kospi_r5'] = g['kospi_r5']
                r['mkt_kospi_above_ma20'] = g['kospi'] > g['kospi_ma20']
        b = bo[(bo.code == tr['code']) & (bo.ts.dt.strftime('%Y%m%d') == tr['buy_date'][:8])]
        if len(b):
            r['order_qty'] = int(b.iloc[0]['qty'])
            r['order_px'] = b.iloc[0]['px_now']
            r['order_n'] = len(b)
            r['fill_ratio'] = (tr['holding_amount'] / r['order_qty']) if r['order_qty'] else np.nan
        if r['closed']:
            s_ = so[(so.code == tr['code']) & (so.ts >= r['buy_dt']) & (so.ts <= r['sell_dt'] + pd.Timedelta(hours=1))]
            r['sell_orders_n'] = len(s_)
            r['sell_signal_ret'] = s_.iloc[0]['log_ret'] if len(s_) else np.nan
        pm = path_metrics(r | {'buy_date': tr['buy_date'], 'sell_date': tr['sell_date']},
                          paths[paths.trade_id == tr['trade_id']])
        r.update(pm)
        rows.append(r)
    df = pd.DataFrame(rows)
    prev = df.sort_values('buy_dt').groupby('code')
    df['nth_entry'] = prev.cumcount().reindex(df.index) + 1
    last_exit = {}
    gaps, last_kind = [], []
    for _, r in df.sort_values('buy_dt').iterrows():
        le = last_exit.get(r['code'])
        gaps.append((r['trade_id'], (r['buy_dt'] - le[0]).days if le else np.nan, le[1] if le else None))
        if r['closed']:
            last_exit[r['code']] = (r['sell_dt'], r['exit_kind'])
    gm = pd.DataFrame(gaps, columns=['trade_id', 'days_since_last_exit', 'last_exit_kind'])
    df = df.merge(gm, on='trade_id')
    df.to_csv(os.path.join(OUT, 'trades_enriched.csv'), index=False, encoding='utf-8-sig')
    print('enriched', df.shape, 'closed', df.closed.sum())


if __name__ == '__main__':
    main()
