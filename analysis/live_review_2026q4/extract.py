"""1단계: 실전 모의투자(sim=11, jackbot6_imi1) 원천 데이터 추출 → data/*.csv

수집 대상
  trades.csv          all_item_db 전체 (청산+보유)
  signal_features.csv 매수 신호일(직전 거래일) daily_buy_list 지표
  paths.csv           거래별 일봉 경로 (매수 60영업일 전 ~ 매도 30영업일 후)
  index.csv           KOSPI/KOSDAQ 종가
  events.csv          로그 이벤트 (매수주문/스킵/매도시그널/매도주문/체결)
  monitor.csv, intraday.csv, today_profit.csv
"""
import sys, os, re, glob
from datetime import datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)

import pandas as pd
import pymysql
from library.cf import db_ip, db_port, db_id, db_passwd, imi1_db_name

DATA = os.path.join(HERE, 'data')
LOG_DIR = os.path.join(ROOT, 'log')
PERIOD_FROM, PERIOD_TO = '20260901', '20261130'


def conn(db):
    return pymysql.connect(host=db_ip, port=int(db_port), user=db_id, passwd=db_passwd,
                           db=db, charset='utf8', cursorclass=pymysql.cursors.DictCursor)


def q(db, sql, args=None):
    with conn(db) as c, c.cursor() as cur:
        cur.execute(sql, args or ())
        return pd.DataFrame(cur.fetchall())


def save(df, name):
    df.to_csv(os.path.join(DATA, name), index=False, encoding='utf-8-sig')
    print(f'  {name}: {len(df)} rows')


def extract_tables():
    t = q(imi1_db_name, "SELECT * FROM all_item_db ORDER BY buy_date, code")
    t.insert(0, 'trade_id', range(1, len(t) + 1))
    save(t, 'trades.csv')
    save(q(imi1_db_name, "SELECT * FROM realtime_position_monitor"), 'monitor.csv')
    save(q(imi1_db_name, "SELECT * FROM intraday_tracker"), 'intraday.csv')
    save(q(imi1_db_name, "SELECT * FROM today_profit_list"), 'today_profit.csv')
    return t


def dbl_dates():
    d = q('information_schema',
          "SELECT TABLE_NAME AS tn FROM TABLES WHERE TABLE_SCHEMA='daily_buy_list' "
          "AND TABLE_NAME REGEXP '^[0-9]{8}$' ORDER BY TABLE_NAME")
    return d['tn'].tolist()


def extract_signal_features(trades, dates):
    rows = []
    for _, tr in trades.iterrows():
        bd = str(tr['buy_date'])[:8]
        prev = [d for d in dates if d < bd]
        if not prev:
            continue
        sd = prev[-1]
        df = q('daily_buy_list', f"SELECT * FROM `{sd}` WHERE code=%s", (tr['code'],))
        if df.empty:
            rows.append({'trade_id': tr['trade_id'], 'signal_date': sd, 'found': 0})
            continue
        r = df.iloc[0].to_dict()
        r = {f'sig_{k}': v for k, v in r.items()}
        r.update({'trade_id': tr['trade_id'], 'signal_date': sd, 'found': 1})
        rows.append(r)
    save(pd.DataFrame(rows), 'signal_features.csv')


def extract_paths(trades, dates):
    out = []
    for _, tr in trades.iterrows():
        bd = str(tr['buy_date'])[:8]
        sd = str(tr['sell_date'])[:8] if str(tr['sell_date']) not in ('0', 'None', '') else PERIOD_TO
        i0 = max(0, len([d for d in dates if d < bd]) - 60)
        i1 = min(len(dates) - 1, len([d for d in dates if d <= sd]) + 30)
        lo, hi = dates[i0], dates[i1] if dates[i1] > sd else '20991231'
        try:
            df = q('daily_craw',
                   f"SELECT date, open, high, low, close, volume, clo5, clo20, clo60 "
                   f"FROM `{tr['code_name']}` WHERE code=%s AND date BETWEEN %s AND %s ORDER BY date",
                   (tr['code'], lo, hi))
        except Exception as e:
            print(f'    path miss {tr["code_name"]}: {e}')
            continue
        if df.empty:
            continue
        df.insert(0, 'trade_id', tr['trade_id'])
        out.append(df)
    save(pd.concat(out, ignore_index=True), 'paths.csv')


def extract_index():
    k = q('daily_craw', "SELECT date, close AS kospi FROM kospi_index WHERE date >= '20260301'")
    d = q('daily_craw', "SELECT date, close AS kosdaq FROM kosdaq_index WHERE date >= '20260301'")
    save(k.merge(d, on='date', how='outer').sort_values('date'), 'index.csv')


RE_TS = r'(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})'
PATTERNS = {
    'buy_order': re.compile(RE_TS + r'.*🛒 매수 주문: (.+?)\((\w+)\)\[(\w*)\] 현재가=([\d.]+) 목표가=([\d.]+) 수량=(\d+)'),
    'buy_skip': re.compile(RE_TS + r'.*⛔ 매수 스킵 \(가격 범위 초과\): (.+?)\((\w+)\)\[(\w*)\] 목표가=([\d.]+) 현재가=([\d.]+) 허용범위=\[([\d.]+)~([\d.]+)\]'),
    'buy_zero': re.compile(RE_TS + r'.*매수 불가 — 현재가\(([\d.]+)\).*: (.+?)\((\w+)\)'),
    'sell_signal': re.compile(RE_TS + r'.*📉 매도시그널: (.+?)\((\w+)\) \[(\w*)\] (\S+)\s+수익: ([-+\d.]+)%'),
    'sell_order': re.compile(RE_TS + r'.*(?:💔 손절 매도|💰 익절 매도): (.+?)\((\w+)\) ([-\d.]+)% \[(.+?)\] - ([\d.]+)주'),
    'buy_fill': re.compile(RE_TS + r'.*매수 (?:부분 )?체결 \((\S+)\): (\w+)'),
    'sell_cooldown': re.compile(RE_TS + r'.*매도 쿨다운 시작 \((\w+)\)'),
    'unfilled': re.compile(RE_TS + r'.*미체결 대기 중 \((\w+)\): (\d+)주'),
}


def extract_events():
    rows = []
    files = sorted(glob.glob(os.path.join(LOG_DIR, 'jackbot.log.2026*')))
    files = [f for f in files if PERIOD_FROM <= f[-8:] <= '20261203']
    for f in files:
        with open(f, encoding='utf-8', errors='replace') as fh:
            for line in fh:
                for kind, rx in PATTERNS.items():
                    m = rx.search(line)
                    if m:
                        rows.append({'kind': kind, 'ts': m.group(1), 'g': '|'.join(m.groups()[1:])})
                        break
    ev = pd.DataFrame(rows)
    save(ev, 'events.csv')
    print('   ', ev['kind'].value_counts().to_dict())


if __name__ == '__main__':
    os.makedirs(DATA, exist_ok=True)
    print('[1] tables'); trades = extract_tables()
    dates = dbl_dates()
    print('[2] signal features'); extract_signal_features(trades, dates)
    print('[3] daily paths'); extract_paths(trades, dates)
    print('[4] index'); extract_index()
    print('[5] log events'); extract_events()
