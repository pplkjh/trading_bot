"""7단계: 2023-01 ~ 2026-11 다년 항목 검증용 재채점 → out/multi_days/<sd>.csv, out/multi_universe.csv

보고서 제안 5·6·7·13 검증용. 신호일마다 sim=6/11 사전필터 후보(PRE_SQL)를
  A = BreakoutStrategyV3 (@ae273b2, 6/16 이후 실전 코드)
  B = ReversalStrategyV3 (@ae273b2 = 현행 ReversalV4에서 나스닥 부분을 뺀 것)
로 채점하고, B는 세부 조건 18개(components.b_items)까지 분해한다.
재무(sf_)는 2026-04 이후만 존재 → 그 전 B 재무 = 0 (백테스트와 동일 조건).
이후 수익: 다음날 시가 진입 f0..f10, hi/lo 1·3·5일 (components.forward)
손상 테이블은 cf_runner 와 같은 목록으로 건너뛴다.
"""
import sys, os, time
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(HERE, 'vendor'))
sys.path.insert(0, os.path.join(ROOT, 'analysis', 'live_review_2026q4'))
sys.path.insert(0, ROOT)

import pandas as pd
import components as CMP
import hsv3_ae273b2 as V3
from library.hybrid_strategy_v3 import _calc_rsi_series, _calc_rsi9_series

OUT = os.path.join(HERE, 'out')
SIG_FROM, SIG_TO = os.environ.get('MR_FROM', '20230102'), os.environ.get('MR_TO', '20261127')
HIST_FROM = '20220601'
BAD_CRAW = {'롯데정밀화학', '동우팜투테이블', '솔리드', '삼양패키징', '케이이엠텍'}
BAD_DATES = {'20170928', '20201217', '20231004', '20261104'}
KEYS = ('score_a', 'score_b', 'score_c', 'score_d', 'score_e', 'score_f', 'score_g', 'score_penalty')
C_DBL, C_CRAW = CMP.C_DBL, CMP.C_CRAW
_hist = {}


def hist(code, name):
    if name in BAD_CRAW:
        return pd.DataFrame()
    k = (code, name)
    if k not in _hist:
        try:
            df = pd.DataFrame(CMP.q(C_CRAW, f"SELECT date, open, high, low, close, volume FROM `{name}` "
                                            f"WHERE code=%s AND date >= %s ORDER BY date", (code, HIST_FROM)))
            if len(df):
                df['date'] = df['date'].astype(str)
                for col in ('open', 'high', 'low', 'close', 'volume'):
                    df[col] = pd.to_numeric(df[col], errors='coerce')
            _hist[k] = df
        except Exception:
            _hist[k] = pd.DataFrame()
    return _hist[k]


def main():
    t0 = time.time()
    dates = [r['tn'] for r in CMP.q(C_DBL, "SELECT TABLE_NAME AS tn FROM information_schema.TABLES WHERE TABLE_SCHEMA='daily_buy_list' "
                                          "AND TABLE_NAME REGEXP '^[0-9]{8}$' AND TABLE_NAME >= '20221201' ORDER BY TABLE_NAME")]
    sig_dates = [d for d in dates if SIG_FROM <= d <= SIG_TO and d not in BAD_DATES]
    sf = [r['tn'] for r in CMP.q(C_DBL, "SELECT TABLE_NAME AS tn FROM information_schema.TABLES WHERE TABLE_SCHEMA='daily_buy_list' "
                                       "AND TABLE_NAME LIKE 'sf_2%%' ORDER BY TABLE_NAME")]
    kospi = pd.DataFrame(CMP.q(C_CRAW, "SELECT date, close FROM kospi_index WHERE date >= '20221001' ORDER BY date"))
    kospi['date'] = kospi['date'].astype(str)
    kospi = kospi.drop_duplicates('date')
    A, B = V3.BreakoutStrategyV3(), V3.ReversalStrategyV3()
    days = os.path.join(OUT, 'multi_days')
    os.makedirs(days, exist_ok=True)
    for di, sd in enumerate(sig_dates):
        fp = os.path.join(days, f'{sd}.csv')
        if os.path.exists(fp):
            continue
        mk = kospi[kospi.date <= sd].close.tail(20).astype(float).reset_index(drop=True)
        mk = mk if len(mk) >= 20 else None
        fund = {}
        sft = [s for s in sf if s <= f'sf_{sd}']
        if sft:
            for r in CMP.q(C_DBL, f"SELECT code, roe, pbr, per, credit_rate FROM `{sft[-1]}`"):
                fund[str(r['code']).zfill(6)] = r
        rows = []
        for row in CMP.q(C_DBL, CMP.PRE_SQL.format(d=sd)):
            code, name = str(row['code']).zfill(6), row['code_name']
            h = hist(code, name)
            if h.empty:
                continue
            df = h[h.date <= sd].tail(120).reset_index(drop=True)
            if len(df) < 30:
                continue
            fd = fund.get(code)
            try:
                ra = A.calculate_total_score(dict(row), df, mk, fd)
                rb = B.calculate_total_score(dict(row), df, mk, fd)
            except Exception:
                continue
            rec = {'signal_date': sd, 'code': code, 'code_name': name,
                   'a_total': None if ra['auto_reject'] else ra['total'], 'a_reject': ra.get('reject_reason', ''),
                   'b_total': None if rb['auto_reject'] else rb['total'], 'b_reject': rb.get('reject_reason', '')}
            for k in KEYS:
                rec['a_' + k] = None if ra['auto_reject'] else ra.get(k)
                rec['b_' + k] = None if rb['auto_reject'] else rb.get(k)
            if not rb['auto_reject']:
                rs, r9 = _calc_rsi_series(df), _calc_rsi9_series(df)
                try:
                    rec.update(CMP.b_items(B, row, df, rs, r9, fd))
                except Exception:
                    pass
            rec.update(CMP.a_values(row))
            for k in ('d1_diff_rate', 'rsi14', 'close', 'atr14', 'mfi14', 'adx', 'bb_bandwidth', 'vol5', 'vol20'):
                rec['row_' + k] = CMP.f(row.get(k))
            rec.update(CMP.forward(h, sd))
            rows.append(rec)
        pd.DataFrame(rows).to_csv(fp, index=False, encoding='utf-8-sig')
        if di % 10 == 0:
            print(f'[{di + 1}/{len(sig_dates)}] {sd} rows={len(rows)} cache={len(_hist)} {time.time() - t0:.0f}s', flush=True)
    u = pd.concat([pd.read_csv(os.path.join(days, f'{d}.csv'), dtype={'code': str, 'signal_date': str}, low_memory=False)
                   for d in sig_dates if os.path.exists(os.path.join(days, f'{d}.csv'))], ignore_index=True)
    u.to_csv(os.path.join(OUT, 'multi_universe.csv'), index=False, encoding='utf-8-sig')
    print('done', u.shape)


if __name__ == '__main__':
    main()
