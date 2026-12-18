"""6단계: 항목별 분석용 데이터 — 신호일마다 실전(buy_list_num=24)과 같은 후보군을 실전 코드로 재채점하고
B 전략 세부 항목 / A 전략 필수조건 원값으로 분해한 뒤, 이후 가격 흐름을 붙인다.

출력
  out/universe.csv   신호일 × 후보 종목 (A/B 판정, 세부 항목, 이후 수익률, 실제 매수 여부)

실전과 동일하게 맞춘 것
  - 후보 사전필터 SQL (d1>=1.5 & vol5>vol20*1.2 상위150  ∪  25<=rsi14<=54 하위150)
  - df_120 = daily_craw 해당 종목 date<=신호일 최근 120행 (LIMIT 120 → MA120 10일전 비교는 항상 미적용)
  - 재무 = 신호일 이전 최신 sf_ 테이블
  - A/B 둘 다 계산 후 total 높은 쪽 채택, A는 전조건 통과(total=5), B는 total>=100
이후 수익률 기준: 신호 다음 거래일 시가 매수 (실전은 장 시작 직후 매수가 대부분)
"""
import sys, os, time
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)

import numpy as np
import pandas as pd
import pymysql
from library.cf import db_ip, db_port, db_id, db_passwd
from library.hybrid_strategy_v3 import _calc_rsi_series, _calc_rsi9_series, _calc_bb_lower_series
from library.hybrid_strategy_v4 import ReversalStrategyV4, _score_nasdaq_context, _classify_nasdaq_regime
from library.hybrid_strategy_v5 import BreakoutStrategyV6, _vol_ratio, _atr_rate, _bb_position

OUT = os.path.join(HERE, 'out')
BUY_FROM, BUY_TO = '20260901', '20261130'


def conn(db):
    return pymysql.connect(host=db_ip, port=int(db_port), user=db_id, passwd=db_passwd,
                           db=db, charset='utf8', cursorclass=pymysql.cursors.DictCursor)


C_DBL, C_CRAW = conn('daily_buy_list'), conn('daily_craw')


def q(c, sql, args=None):
    with c.cursor() as cur:
        cur.execute(sql, args or ())
        return cur.fetchall()


PRE_SQL = """
(SELECT a.* FROM `{d}` a WHERE NOT EXISTS (SELECT null FROM stock_konex b WHERE a.code=b.code)
 AND a.close > 0 AND a.close < 1000000 AND a.volume > 0 AND a.vol20 > 0
 AND a.d1_diff_rate >= 1.5 AND a.vol5 > a.vol20 * 1.2 ORDER BY a.d1_diff_rate DESC LIMIT 150)
UNION
(SELECT a.* FROM `{d}` a WHERE NOT EXISTS (SELECT null FROM stock_konex b WHERE a.code=b.code)
 AND a.close > 0 AND a.close < 1000000 AND a.volume > 0 AND a.vol20 > 0
 AND a.rsi14 <= 54 AND a.rsi14 >= 25 ORDER BY a.rsi14 ASC LIMIT 150)
"""

_hist = {}


def hist(code, name):
    k = (code, name)
    if k not in _hist:
        try:
            rows = q(C_CRAW, f"SELECT * FROM `{name}` WHERE code=%s AND date >= '20260101' ORDER BY date", (code,))
            df = pd.DataFrame(rows)
            if len(df):
                df['date'] = df['date'].astype(str)
                for col in ('open', 'high', 'low', 'close', 'volume'):
                    df[col] = pd.to_numeric(df[col], errors='coerce')
            _hist[k] = df
        except Exception:
            _hist[k] = pd.DataFrame()
    return _hist[k]


def f(x, default=None):
    try:
        v = float(x)
        return v if v == v else default
    except (TypeError, ValueError):
        return default


# ── B 세부 항목 분해 (hybrid_strategy_v3.ReversalStrategyV3 로직 그대로 분리) ─────────
def b_items(S, row, df, rs, r9, fd):
    it = {}
    it['b_bfs'] = S._bfs_score(rs)
    it['b_div'] = S._divergence_score(rs, df)
    it['b_x9'] = S._rsi9_cross_score(rs, r9)
    # C 장기추세: MA120 / RSI50 접근
    ma = 0.0
    close_s = df['close'].reset_index(drop=True)
    if len(df) >= 120:
        m120 = float(close_s.iloc[-120:].mean()); cn = f(row.get('close'), 0)
        if cn > 0 and m120 > 0:
            r = cn / m120
            if r >= 1.0:
                ma = (28 if float(close_s.iloc[-130:-10].mean()) <= m120 else 21) if len(close_s) >= 130 else 21
            elif r >= 0.95: ma = 11
            elif r >= 0.85: ma = 4
        it['v_c_ma120_ratio'] = cn / m120 if m120 else None
    it['b_ma120'] = ma
    rsi_now = f(row.get('rsi14') or 30, 30)
    it['b_rsi50'] = 27 if rsi_now >= 45 else 16 if rsi_now >= 38 else 8 if rsi_now >= 30 else 3
    # B 재무 (ROE / PBR / PER / 신용)
    roe = pbr = per = cr = 0.0
    if fd is not None:
        v = f(fd.get('roe') or 0)
        if v is not None: roe = 20 if v > 15 else 15 if v > 10 else 8 if v > 5 else 3 if v > 0 else -15
        v = f(fd.get('pbr') or 0)
        if v is not None: pbr = -10 if v < 0 else 12 if v < .5 else 9 if v < 1 else 5 if v < 1.5 else 2 if v < 2.5 else 0
        v = f(fd.get('per') or 0)
        if v is not None: per = -10 if v < 0 else 5 if 5 <= v <= 12 else 2 if v <= 20 else 0
        v = f(fd.get('credit_rate') or 0)
        if v is not None: cr = 3 if v < 1 else 1 if v < 3 else -5 if v >= 5 else 0
        it['v_roe'], it['v_pbr'], it['v_per'], it['v_credit'] = (f(fd.get(k)) for k in ('roe', 'pbr', 'per', 'credit_rate'))
    it.update(b_roe=roe, b_pbr=pbr, b_per=per, b_credit=cr, b_fund_raw=roe + pbr + per + cr)
    # D BB 사이클: 하단 터치 / 현재 위치
    touch = 0.0
    if len(df) >= 25:
        bl = _calc_bb_lower_series(df)
        if bl is not None:
            rc, rl, rb = df['close'].iloc[-11:-1].values, df['low'].iloc[-11:-1].values, bl.iloc[-11:-1].values
            if any((rc[k] <= rb[k] or rl[k] <= rb[k]) for k in range(len(rc)) if rb[k] == rb[k]):
                touch = 6.0
    it['b_bbtouch'] = touch
    pos_pt, bu, bl_ = 0.0, f(row.get('bb_upper'), 0), f(row.get('bb_lower'), 0)
    if bu - bl_ > 0:
        pos = (f(row.get('close'), 0) - bl_) / (bu - bl_)
        it['v_bbpos'] = pos
        pos_pt = 4.0 if .30 <= pos <= .55 else 4 * (.65 - pos) / .10 if .55 < pos <= .65 else 0.0
    it['b_bbpos'] = pos_pt
    # E 거래량 / MACD
    v5, v20 = f(row.get('vol5'), 0), f(row.get('vol20') or 1, 1)
    vr = v5 / v20 if v20 > 0 else 0
    it['v_vol5_20'] = vr
    it['b_vol'] = 8 if vr >= 1.5 else 5 if vr >= 1.2 else 2 if vr >= 1.0 else 0
    h, m, s = f(row.get('macd_histogram') or 0, 0), f(row.get('macd') or 0, 0), f(row.get('macd_signal') or 0, 0)
    it['b_macd'] = 7 if (h > 0 and m > s) else 4 if (h > 0 or m > s) else 0
    it['b_recov'] = S._score_recovery_momentum(rs)
    # G 수급: 기관 / 외국인
    inst_pt = for_pt = 0.0
    vol = f(row.get('volume'), 0)
    if vol > 0:
        inst = row.get('inst_net_buy')
        if inst is not None:
            r = float(inst) / vol; it['v_inst_r'] = r
            inst_pt = 12.0 if r <= 0 else max(0.0, 12 * (1 - r / .05))
        fo = row.get('foreign_net_buy')
        if fo is not None:
            r = float(fo) / vol; it['v_for_r'] = r
            for_pt = 8.0 if r <= 0 else max(0.0, 8 * (1 - r / .03))
    it['b_inst'], it['b_foreign'] = inst_pt, for_pt
    it['b_nasdaq'] = _score_nasdaq_context(row)
    it['b_pen_atr'] = S._penalty(row)
    return it


def a_values(row):
    cl, kj = f(row.get('close'), 0), f(row.get('ichimoku_kijun'), 0)
    return {'a_vol_ratio': _vol_ratio(row), 'a_atr_rate': _atr_rate(row), 'a_bbw': f(row.get('bb_bandwidth')),
            'a_bbpos': _bb_position(row), 'a_rsi': f(row.get('rsi14')), 'a_mfi': f(row.get('mfi14')),
            'a_kijun_gap': (cl / kj - 1) if kj > 0 else None,
            'a_di_gap': (f(row.get('plus_di'), 0) - f(row.get('minus_di'), 0)),
            'a_adx': f(row.get('adx')), 'a_d1': f(row.get('d1_diff_rate')),
            'nasdaq_5d': f(row.get('nasdaq_5d_ret')), 'nasdaq_1d': f(row.get('nasdaq_1d_ret')),
            'nasdaq_regime': _classify_nasdaq_regime(row.get('nasdaq_5d_ret'), row.get('nasdaq_1d_ret'))}


def forward(h, sd):
    """신호일 sd 이후: 다음날 시가 진입 기준 경로"""
    fut = h[h.date > sd].head(11)
    if fut.empty or not fut.open.iloc[0] or fut.open.iloc[0] <= 0:
        return {}
    e = float(fut.open.iloc[0]); out = {'entry_date': fut.date.iloc[0], 'entry_open': e}
    sc = float(h[h.date <= sd].close.iloc[-1])
    out['gap'] = (e / sc - 1) * 100
    for k in range(min(11, len(fut))):
        out[f'f{k}'] = (float(fut.close.iloc[k]) / e - 1) * 100
    for n in (1, 3, 5):
        w = fut.head(n)
        out[f'hi{n}'] = (float(w.high.max()) / e - 1) * 100
        out[f'lo{n}'] = (float(w.low.min()) / e - 1) * 100
    return out


def main():
    t0 = time.time()
    dates = [r['tn'] for r in q(C_DBL, "SELECT TABLE_NAME AS tn FROM information_schema.TABLES "
                                       "WHERE TABLE_SCHEMA='daily_buy_list' AND TABLE_NAME REGEXP '^[0-9]{8}$' "
                                       "AND TABLE_NAME >= '20260801' ORDER BY TABLE_NAME")]
    sig_dates = [d for i, d in enumerate(dates[:-1]) if BUY_FROM <= dates[i + 1] <= BUY_TO]
    sf = [r['tn'] for r in q(C_DBL, "SELECT TABLE_NAME AS tn FROM information_schema.TABLES "
                                    "WHERE TABLE_SCHEMA='daily_buy_list' AND TABLE_NAME LIKE 'sf_2%%' ORDER BY TABLE_NAME")]
    tr = pd.read_csv(os.path.join(OUT, 'trades_enriched.csv'), dtype={'code': str, 'signal_date': str})
    bought = {(r.code.zfill(6), str(r.signal_date)): (r.trade_id, r.strategy_type) for r in tr.itertuples()
              if r.strategy_type in ('A', 'B') and pd.notna(r.signal_date)}
    SA, SB = BreakoutStrategyV6(), ReversalStrategyV4()
    rows = []
    for di, sd in enumerate(sig_dates):
        sft = [s for s in sf if s <= f'sf_{sd}']
        fund = {}
        if sft:
            for r in q(C_DBL, f"SELECT code, roe, pbr, per, credit_rate FROM `{sft[-1]}`"):
                fund[str(r['code']).zfill(6)] = r
        cands = q(C_DBL, PRE_SQL.format(d=sd))
        for row in cands:
            code, name = str(row['code']).zfill(6), row['code_name']
            h = hist(code, name)
            if h.empty:
                continue
            df = h[h.date <= sd].tail(120).reset_index(drop=True)
            if len(df) < 2:
                continue
            fd = fund.get(code)
            ra = SA.calculate_total_score(row, df, None, fd)
            rb = SB.calculate_total_score(row, df, None, fd)
            rec = {'signal_date': sd, 'code': code, 'code_name': name,
                   'a_ok': int(not ra['auto_reject']), 'a_reject': ra['reject_reason'],
                   'b_ok': int(not rb['auto_reject']), 'b_reject': rb['reject_reason'],
                   'b_total': rb['total'] if not rb['auto_reject'] else None}
            for k in ('score_a', 'score_b', 'score_c', 'score_d', 'score_e', 'score_f', 'score_g', 'score_h', 'score_penalty'):
                rec['b_' + k] = rb[k] if not rb['auto_reject'] else None
            # 실전 채택 로직: 통과한 것 중 total 큰 쪽
            best = None
            if not ra['auto_reject']: best = ('A', ra['total'])
            if not rb['auto_reject'] and (best is None or rb['total'] > best[1]): best = ('B', rb['total'])
            rec['pick'] = best[0] if best else ''
            rec['qualified'] = int(bool(best) and ((best[0] == 'A' and best[1] >= 5) or (best[0] == 'B' and best[1] >= 100)))
            rec.update(a_values(row))
            for k in ('d1_diff_rate', 'rsi14', 'close', 'atr14', 'mfi14', 'adx'):
                rec['row_' + k] = f(row.get(k))
            if not rb['auto_reject']:
                rs, r9 = (_calc_rsi_series(df), _calc_rsi9_series(df)) if len(df) >= 30 else (None, None)
                rec.update(b_items(SB, row, df, rs, r9, fd))
            rec.update(forward(h, sd))
            tid = bought.get((code, sd))
            rec['trade_id'], rec['bought_as'] = (tid if tid else (None, ''))
            rows.append(rec)
        print(f'[{di + 1}/{len(sig_dates)}] {sd} cands={len(cands)} rows={len(rows)} cache={len(_hist)} '
              f'{time.time() - t0:.0f}s', flush=True)
    u = pd.DataFrame(rows)
    u.to_csv(os.path.join(OUT, 'universe.csv'), index=False, encoding='utf-8-sig')
    print('universe', u.shape, 'qualified', int(u.qualified.sum()), 'bought matched', int(u.trade_id.notna().sum()))


if __name__ == '__main__':
    main()
