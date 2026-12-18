"""4단계: 반사실 재채점 — 3/6~11/27 매 신호일, 세 전략을 각자의 실전 규칙으로 다시 돌린다 → out/cf_universe.csv

S3  = sim=3  HybridStrategyV2 (현재 파일 = 3/25 이후 실전과 동일), buy_list 21
      후보: 5개 조건 개수 정렬 상위 200 (동점 순서는 MySQL 임의 → 완전 재현 불가)
      점수: v2 total + DART ROE 보너스(최대 15), 기준 120
S6  = sim=6  BreakoutV3 + ReversalV3 @ae273b2 (6/16~8/26 실전 코드), buy_list 22
      후보: d1>=1.5 & vol5>vol20*1.2 상위150 ∪ 25<=rsi<=54 하위150
      재무: 신호일 이전 최신 sf_ (roe/pbr/per/credit), 시장: KOSPI 최근 20일
      A/B 둘 다 계산 → 탈락 아닌 것 중 total 큰 쪽, 기준 A110/B110 (5/27~6/15는 A100/B90 — 원점수 저장)
S11 = sim=11 BreakoutV6 + ReversalV4 (현행), 후보 S6과 동일, A 전조건 통과 / B>=100

이후 수익률: 신호 다음 거래일 시가 진입 (live_review_2026q4/components.forward 동일)
"""
import sys, os, time
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(HERE, 'vendor'))
sys.path.insert(0, os.path.join(ROOT, 'analysis', 'live_review_2026q4'))
sys.path.insert(0, ROOT)

import pandas as pd
import components as CMP          # q, conn, PRE_SQL, f, forward 재사용
from library.hybrid_strategy_v2 import HybridStrategyV2
from library.hybrid_strategy_v4 import ReversalStrategyV4
from library.hybrid_strategy_v5 import BreakoutStrategyV6
import hsv3_ae273b2 as V3

OUT = os.path.join(HERE, 'out')
SIG_FROM, SIG_TO = os.environ.get('CF_FROM', '20260305'), os.environ.get('CF_TO', '20261127')
HIST_FROM = '20250701'
KEYS = ('score_a', 'score_b', 'score_c', 'score_d', 'score_e', 'score_f', 'score_g', 'score_h', 'score_penalty')

S3_SQL = """
SELECT a.* FROM `{d}` a
WHERE NOT EXISTS (SELECT null FROM stock_konex b WHERE a.code=b.code)
AND a.close > 0 AND a.close < 1000000 AND a.volume > 0 AND a.vol20 > 0
ORDER BY ((CASE WHEN a.adx > 20 THEN 1 ELSE 0 END) + (CASE WHEN a.clo5 > a.clo20 THEN 1 ELSE 0 END) +
          (CASE WHEN a.rsi14 BETWEEN 30 AND 55 THEN 1 ELSE 0 END) + (CASE WHEN a.macd > a.macd_signal THEN 1 ELSE 0 END) +
          (CASE WHEN a.cmf20 > 0 THEN 1 ELSE 0 END)) DESC
LIMIT 200
"""

C_DBL, C_CRAW = CMP.C_DBL, CMP.C_CRAW

# 2026-12-04 InnoDB 페이지 손상으로 확인된 테이블 — 읽으면 서버가 다시 죽을 수 있어 건너뛴다
BAD_CRAW = {'롯데정밀화학', '동우팜투테이블', '솔리드', '삼양패키징', '케이이엠텍'}
BAD_DATES = {'20170928', '20201217', '20231004', '20261104'}
USE_DART = False   # daily_buy_list.dart 손상 → S3 ROE 보너스 미적용 (s3_total은 보너스 없는 값, s3_q_lo는 기준 105로 보정한 근사)
_hist = {}


def hist(code, name):
    k = (code, name)
    if name in BAD_CRAW:
        return pd.DataFrame()
    if k not in _hist:
        try:
            df = pd.DataFrame(CMP.q(C_CRAW, f"SELECT * FROM `{name}` WHERE code=%s AND date >= %s ORDER BY date", (code, HIST_FROM)))
            if len(df):
                df['date'] = df['date'].astype(str)
                for col in ('open', 'high', 'low', 'close', 'volume'):
                    df[col] = pd.to_numeric(df[col], errors='coerce')
            _hist[k] = df
        except Exception:
            _hist[k] = pd.DataFrame()
    return _hist[k]


_dart = {}


def dart(sd):
    if not USE_DART:
        return {}
    y, m = int(sd[:4]), int(sd[4:6])
    by = str(y - 2 if m <= 3 else y - 1)
    if by not in _dart:
        fd = {}
        for r in CMP.q(C_DBL, "SELECT code, account_nm, thstrm_amount FROM dart WHERE bsns_year=%s AND fs_nm='재무제표' "
                              "AND account_nm IN ('매출액','수익(매출액)','영업이익','영업이익(손실)','당기순이익','당기순이익(손실)','자본총계')", (by,)):
            c, a = r['code'], r['account_nm']
            amt = float(r['thstrm_amount']) / 1e8 if r['thstrm_amount'] else 0.0
            d = fd.setdefault(c, {})
            if '매출액' in a or '수익' in a: d['sales'] = amt
            elif '영업이익' in a: d['operating_profit'] = amt
            elif '당기순이익' in a: d['net_profit'] = amt
            elif a == '자본총계': d['total_equity'] = amt
        for d in fd.values():
            eq, npf = d.get('total_equity', 0), d.get('net_profit', 0)
            d['roe'] = (npf / eq * 100) if eq else 0.0
        _dart[by] = fd
    return _dart[by]


def main():
    t0 = time.time()
    dates = [r['tn'] for r in CMP.q(C_DBL, "SELECT TABLE_NAME AS tn FROM information_schema.TABLES WHERE TABLE_SCHEMA='daily_buy_list' "
                                          "AND TABLE_NAME REGEXP '^[0-9]{8}$' AND TABLE_NAME >= '20260201' ORDER BY TABLE_NAME")]
    sig_dates = [d for d in dates if SIG_FROM <= d <= SIG_TO and d not in BAD_DATES]
    sf = [r['tn'] for r in CMP.q(C_DBL, "SELECT TABLE_NAME AS tn FROM information_schema.TABLES WHERE TABLE_SCHEMA='daily_buy_list' "
                                       "AND TABLE_NAME LIKE 'sf_2%%' ORDER BY TABLE_NAME")]
    kospi = pd.DataFrame(CMP.q(C_CRAW, "SELECT date, close FROM kospi_index WHERE date >= '20251001' ORDER BY date"))
    kospi['date'] = kospi['date'].astype(str)
    kospi = kospi.drop_duplicates('date')
    S3, A6, B6, A11, B11 = HybridStrategyV2(), V3.BreakoutStrategyV3(), V3.ReversalStrategyV3(), BreakoutStrategyV6(), ReversalStrategyV4()
    days = os.path.join(OUT, 'cf_days')
    os.makedirs(days, exist_ok=True)
    for di, sd in enumerate(sig_dates):
        if os.path.exists(os.path.join(days, f'{sd}.csv')):
            continue
        rows = []
        mk = kospi[kospi.date <= sd].close.tail(20).astype(float).reset_index(drop=True)
        mk = mk if len(mk) >= 20 else None
        sft = [s for s in sf if s <= f'sf_{sd}']
        fund, extra = {}, {}
        if sft:
            for r in CMP.q(C_DBL, f"SELECT code, roe, pbr, per, credit_rate, foreign_rate, high_250_rate FROM `{sft[-1]}`"):
                c = str(r['code']).zfill(6)
                fund[c] = {k: r[k] for k in ('roe', 'pbr', 'per', 'credit_rate')}
                extra[c] = {k: r[k] for k in ('foreign_rate', 'credit_rate', 'high_250_rate')}
        dfund = dart(sd)
        pool = {}
        for r in CMP.q(C_DBL, CMP.PRE_SQL.format(d=sd)):
            pool[str(r['code']).zfill(6)] = (r, {'in_ab': 1})
        for r in CMP.q(C_DBL, S3_SQL.format(d=sd)):
            c = str(r['code']).zfill(6)
            pool.setdefault(c, (r, {}))[1]['in_s3'] = 1
        for code, (row, flg) in pool.items():
            name = row['code_name']
            h = hist(code, name)
            if h.empty:
                continue
            df = h[h.date <= sd].tail(120).reset_index(drop=True)
            if len(df) < 2:
                continue
            rec = {'signal_date': sd, 'code': code, 'code_name': name, 'in_ab': flg.get('in_ab', 0), 'in_s3': flg.get('in_s3', 0)}
            for k in ('d1_diff_rate', 'rsi14', 'close', 'atr14', 'adx', 'vol5', 'vol20', 'bb_upper', 'bb_lower', 'clo20', 'clo60'):
                rec['row_' + k] = CMP.f(row.get(k))
            if flg.get('in_s3'):
                rd = dict(row); rd.update(extra.get(code, {}))
                try:
                    r3 = S3.calculate_total_score(rd, df, None, mk)
                    tot = r3['total']
                    fdd = dfund.get(code)
                    bonus = 0
                    if fdd and tot >= 0:
                        roe = fdd.get('roe', 0) or 0
                        bonus = 15 if roe >= 15 else int((roe - 5) / 10 * 15) if roe >= 5 else 0
                    rec['s3_total'] = tot + bonus
                    rec['s3_roe_bonus'] = bonus
                    for k in KEYS:
                        if k in r3: rec['s3_' + k] = r3[k]
                    rec['s3_q'] = int(tot + bonus >= 120)
                    rec['s3_q_lo'] = int(tot >= 105)
                except Exception as e:
                    rec['s3_err'] = str(e)[:60]
            if flg.get('in_ab'):
                fd = fund.get(code)
                for tag, SA, SB, mdat in (('s6', A6, B6, mk), ('s11', A11, B11, None)):
                    try:
                        ra = SA.calculate_total_score(dict(row), df, mdat, fd)
                        rb = SB.calculate_total_score(dict(row), df, mdat, fd)
                    except Exception as e:
                        rec[tag + '_err'] = str(e)[:60]
                        continue
                    rec[tag + '_a_total'] = None if ra['auto_reject'] else ra['total']
                    rec[tag + '_b_total'] = None if rb['auto_reject'] else rb['total']
                    best = None
                    if not ra['auto_reject']: best = ('A', ra['total'], ra)
                    if not rb['auto_reject'] and (best is None or rb['total'] > best[1]): best = ('B', rb['total'], rb)
                    rec[tag + '_pick'] = best[0] if best else ''
                    rec[tag + '_total'] = best[1] if best else None
                    if best:
                        for k in KEYS:
                            rec[f'{tag}_{k}'] = best[2].get(k)
                    if tag == 's6':
                        rec['s6_q'] = int(bool(best) and best[1] >= 110)
                        rec['s6_q_early'] = int(bool(best) and best[1] >= (100 if best[0] == 'A' else 90))
                    else:
                        rec['s11_q'] = int(bool(best) and ((best[0] == 'A' and best[1] >= 5) or (best[0] == 'B' and best[1] >= 100)))
            rec.update(CMP.forward(h, sd))
            rows.append(rec)
        pd.DataFrame(rows).to_csv(os.path.join(days, f'{sd}.csv'), index=False, encoding='utf-8-sig')
        print(f'[{di + 1}/{len(sig_dates)}] {sd} pool={len(pool)} rows={len(rows)} cache={len(_hist)} {time.time() - t0:.0f}s', flush=True)
    u = pd.concat([pd.read_csv(os.path.join(days, f'{d}.csv'), dtype={'code': str, 'signal_date': str}, low_memory=False)
                   for d in sig_dates if os.path.exists(os.path.join(days, f'{d}.csv'))], ignore_index=True)
    u.to_csv(os.path.join(OUT, 'cf_universe.csv'), index=False, encoding='utf-8-sig')
    print('done', u.shape)


if __name__ == '__main__':
    main()
