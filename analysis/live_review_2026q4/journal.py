"""4단계: 거래 일지(진단 태그) + 보고서 데이터 → out/journal.csv, out/report_data.json"""
import os, json
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, 'out')
ATR_MIN = 4.36


def tags(r):
    t = []
    hm = r['buy_date'][8:12]
    if hm < '0900':
        t.append('유령기록')
    elif hm >= '0930':
        t.append('늦은진입')
    if pd.notna(r['sig_atr_pct']) and r['sig_atr_pct'] < ATR_MIN and r['strategy_type'] in ('A', 'B'):
        t.append('저변동')
    ek, ret = r['exit_kind'], r['ret']
    if ek == '하드SL':
        if r['hold_minutes'] <= 60 and ret <= -8:
            t.append('손절유예중급락')
        elif r['sell_date'][8:12] <= '0920' and r['sell_date'][:8] != r['buy_date'][:8] and ret <= -6.5:
            t.append('갭하락손절')
        if r['hold_tdays'] >= 3:
            t.append('장기보유후손절')
    if ek == '트레일링':
        if r['hold_minutes'] < 30:
            t.append('장초반트레일링')
        if ret < 1:
            t.append('보장선하회')
    if r.get('sell_orders_n', 0) and r['sell_orders_n'] > 2:
        t.append('분할매도지연')
    if r['strategy_type'] == 'E' and str(r['exit_reason']).startswith('A_'):
        t.append('E가A로직청산')
    if r['strategy_type'] == 'D' and '20261104' >= str(r['sell_date'])[:8] >= '20261028':
        t.append('D매도체크중단기간')
    if r['sell_price'] == 0 and r['closed']:
        t.append('청산가0기록')
    return t


def main():
    d = pd.read_csv(os.path.join(OUT, 'trades_enriched.csv'), dtype={'code': str, 'buy_date': str, 'sell_date': str})
    f = pd.read_csv(os.path.join(OUT, 'fwd_curve.csv'), dtype={'code': str})[['trade_id'] + [f'd{k}' for k in range(11)]]
    d = d.merge(f, on='trade_id', how='left')
    d['tags'] = d.apply(tags, axis=1)
    d['filter_ok'] = (d.buy_date.str[8:12].between('0900', '0929')) & (d.sig_atr_pct >= ATR_MIN)
    keep = ['trade_id', 'code', 'code_name', 'strategy_type', 'composite_score', 'score_a', 'score_b', 'score_c',
            'score_d', 'score_e', 'score_f', 'score_penalty', 'buy_date', 'sell_date', 'purchase_price', 'sell_price',
            'ret', 'exit_reason', 'exit_kind', 'hold_tdays', 'hold_minutes', 'mfe', 'mae', 'sig_rsi', 'sig_atr_pct',
            'sig_d1', 'sig_ma20_dist', 'sig_bb_pos', 'sig_mfi', 'pre_r20', 'entry_gap', 'mkt_kosdaq_r20',
            'd0', 'd1', 'd2', 'd5', 'post_c5', 'post_c20', 'sell_orders_n', 'closed', 'filter_ok', 'tags']
    j = d[keep].copy()
    j['tags'] = j['tags'].apply(lambda x: ', '.join(x))
    j.to_csv(os.path.join(OUT, 'journal.csv'), index=False, encoding='utf-8-sig')

    c = d[d.closed & (d.sell_price > 0)]
    tag_rows = []
    for tg in ['늦은진입', '저변동', '손절유예중급락', '갭하락손절', '장기보유후손절', '장초반트레일링', '보장선하회',
               '분할매도지연', '유령기록', 'E가A로직청산', 'D매도체크중단기간']:
        x = c[c.tags.apply(lambda t: tg in t)]
        if len(x):
            tag_rows.append({'tag': tg, 'n': len(x), 'avg': round(x.ret.mean(), 2), 'win': round((x.ret > 0).mean() * 100, 1),
                             'sum_norm_k': round((x.ret.sum() - 0.25 * len(x)) * 10, 0)})
    print(pd.DataFrame(tag_rows).to_string(index=False))

    rows = json.loads(j.replace({np.nan: None}).to_json(orient='records', force_ascii=False))
    idx = pd.read_csv(os.path.join(HERE, 'data', 'index.csv'), dtype={'date': str}).dropna(subset=['kosdaq']) \
        .drop_duplicates('date').sort_values('date')
    idx = idx[(idx.date >= '20260801') & (idx.date <= '20261130')]
    b = d[d.strategy_type == 'B']
    curve = {k: [round(v, 2) for v in b[m][[f'd{i}' for i in range(11)]].mean()] for k, m in
             {'all': b.ret == b.ret, 'ok': b.filter_ok, 'rest': ~b.filter_ok}.items()}
    rep = {'journal': rows, 'tags': tag_rows,
           'index': {'date': idx.date.tolist(), 'kospi': (idx.kospi / idx.kospi.iloc[0] * 100).round(2).tolist(),
                     'kosdaq': (idx.kosdaq / idx.kosdaq.iloc[0] * 100).round(2).tolist()},
           'curve': curve}
    with open(os.path.join(OUT, 'report_data.json'), 'w', encoding='utf-8') as fh:
        json.dump(rep, fh, ensure_ascii=False)
    print('journal', len(j))


if __name__ == '__main__':
    main()
