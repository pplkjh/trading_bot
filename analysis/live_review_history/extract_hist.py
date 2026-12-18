"""1단계: 과거 실전 모의 기간 원천 데이터 추출 → data/<period>/*.csv

P1 = sim=3 (HybridV2)        jackbot3_imi1  2026-03-09 ~ 05-26
P2 = sim=6 (BreakoutV3+RevV3) jackbot4_imi1  2026-05-27 ~ 08-31
P3 = sim=11 (현행)            jackbot6_imi1  — live_review_2026q4/data 재사용

로그는 2026-08-18 이후만 남아 있어 P1/P2는 DB 기록만 쓴다.
"""
import sys, os
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'analysis', 'live_review_2026q4'))

import pandas as pd
import extract as X   # q(), dbl_dates(), extract_signal_features 로직 재사용

PERIODS = {'P1': ('jackbot3_imi1', '20260830'), 'P2': ('jackbot4_imi1', '20260930')}


def run(pid, db, path_to):
    d = os.path.join(HERE, 'data', pid)
    os.makedirs(d, exist_ok=True)
    X.DATA = d
    X.PERIOD_TO = path_to
    t = X.q(db, "SELECT * FROM all_item_db ORDER BY buy_date, code")
    t.insert(0, 'trade_id', range(1, len(t) + 1))
    X.save(t, 'trades.csv')
    X.save(X.q(db, "SELECT * FROM realtime_position_monitor"), 'monitor.csv')
    X.save(X.q(db, "SELECT * FROM today_profit_list"), 'today_profit.csv')
    dates = X.dbl_dates()
    X.extract_signal_features(t, dates)
    X.extract_paths(t, dates)


if __name__ == '__main__':
    for pid, (db, to) in PERIODS.items():
        print('==', pid, db)
        run(pid, db, to)
    os.makedirs(os.path.join(HERE, 'data'), exist_ok=True)
    k = X.q('daily_craw', "SELECT date, close AS kospi FROM kospi_index WHERE date >= '20251201'")
    q = X.q('daily_craw', "SELECT date, close AS kosdaq FROM kosdaq_index WHERE date >= '20251201'")
    k.merge(q, on='date', how='outer').sort_values('date').to_csv(
        os.path.join(HERE, 'data', 'index.csv'), index=False, encoding='utf-8-sig')
    print('index saved')
