"""
simul_num=12 전략 (buy_list_num=25) — 실전 모의투자 9개월 기록(2026-03~11) 정밀 검토 반영

근거: analysis/live_review_history/deep_review.py · entry_live.py · out/deep/
  - 같은 날 같은 후보 비교에서 sim6 A(BreakoutV3)만 후보 평균 대비 꾸준히 우위
    → A = BreakoutStrategyV3 그대로 (총점 110). sim11 A(BreakoutV6)는 폐기
  - B(ReversalV3) 점수 중 '거래량·MACD(score_e)', '회복속도(score_f)'는 3기간 모두 역방향
    → 두 항목을 감점으로 전환 (원점수만큼 빼서 부호 반전), 합격선 77
       (지난 9개월 후보에서 기존 110점과 같은 합격 비율이 되도록 맞춘 값)
  - 공통 제외 (실전 3기간 모두 손실): 5일 +15% 급등 직후 / 거래량 5일÷20일 ≥ 1.8 / ATR ≥ 6.8%
  - 시가 갭 상승 > +2% 매수 제외는 트레이더(open_api.trade)에서, 09:05 이전 매수 금지는 trader_advanced 에서 처리
  - 나스닥 게이트: BEAR(5일<-3% 또는 1일<-1.5%) A·B 중단 / OVERHEAT(5일>+10%) A 중단
    nasdaq_index 를 직접 읽는다 (날짜 테이블 컬럼은 하루 늦은 값). 데이터가 오래되면 경고만 하고 매매는 계속
"""
import datetime

from library.hybrid_strategy_v3 import BreakoutStrategyV3, ReversalStrategyV3
from library.hybrid_strategy_v4 import _classify_nasdaq_regime

A_MIN_SCORE = 110      # BreakoutV3 총점 하한 (sim=6과 동일)
B_MIN_SCORE = 77       # ReversalV12 총점 하한
VOL_RATIO_MAX = 1.8    # vol5/vol20 이 이 값 이상이면 제외
RUN5_MAX = 15.0        # 신호일 직전 5거래일 상승률(%) 이 이 값 이상이면 제외
ATR_PCT_MAX = 6.8      # ATR14/close(%) 가 이 값 이상이면 제외
NASDAQ_STALE_DAYS = 4  # nasdaq_index 마지막 날짜가 이보다 오래되면 경고 (게이트는 NEUTRAL 처리)


class BreakoutStrategyV12(BreakoutStrategyV3):
    """A — BreakoutStrategyV3 와 동일 (점수 변경 없음)"""


class ReversalStrategyV12(ReversalStrategyV3):
    """B — ReversalStrategyV3 + 역방향 항목 감점 전환
    score_e(거래량·MACD) → -score_e, score_f(회복속도) → -score_f
    """

    def calculate_total_score(self, row: dict, df_120, market_data=None, fundamental_data=None) -> dict:
        r = super().calculate_total_score(row, df_120, market_data, fundamental_data)
        if r.get('auto_reject'):
            return r
        se = float(r.get('score_e') or 0)
        sf = float(r.get('score_f') or 0)
        r['score_e'] = round(-se, 2)
        r['score_f'] = round(-sf, 2)
        r['total'] = round(float(r['total']) - 2 * se - 2 * sf, 2)
        return r


def common_exclude(row: dict, df_120) -> str:
    """A·B 공통 제외 사유. 통과하면 '' 반환."""
    try:
        vol5, vol20 = float(row.get('vol5') or 0), float(row.get('vol20') or 0)
        if vol20 > 0 and vol5 / vol20 >= VOL_RATIO_MAX:
            return f'거래량 급증 {vol5 / vol20:.2f}배'
    except (TypeError, ValueError):
        pass
    try:
        close, atr = float(row.get('close') or 0), float(row.get('atr14') or 0)
        if close > 0 and atr / close * 100 >= ATR_PCT_MAX:
            return f'ATR {atr / close * 100:.1f}%'
    except (TypeError, ValueError):
        pass
    try:
        if df_120 is not None and len(df_120) >= 6:
            c = df_120['close'].astype(float).values
            run5 = (c[-1] / c[-6] - 1) * 100
            if run5 >= RUN5_MAX:
                return f'5일 급등 +{run5:.1f}%'
    except Exception:
        pass
    return ''


def nasdaq_regime(engine_daily_craw, upto_date=None, today=None):
    """nasdaq_index 에서 직접 계산한 나스닥 상태.
    upto_date: 이 날짜(YYYYMMDD) 이하 데이터만 사용 (None = 가장 최근까지)
    Returns: dict(regime, n5, n1, last_date, lag_days, stale)
      데이터 없음/오래됨 → regime='NEUTRAL', stale=True (매매는 막지 않음)
    """
    out = {'regime': 'NEUTRAL', 'n5': None, 'n1': None, 'last_date': None, 'lag_days': None, 'stale': True}
    try:
        cond = f"WHERE date <= '{upto_date}' " if upto_date else ''
        rows = engine_daily_craw.execute(
            f"SELECT date, close FROM nasdaq_index {cond}ORDER BY date DESC LIMIT 6").fetchall()
    except Exception:
        return out
    if len(rows) < 6:
        return out
    closes = [float(r[1]) for r in rows]          # 최근 → 과거
    last = str(rows[0][0])[:8]
    ref = today or datetime.datetime.now().strftime('%Y%m%d')
    lag = (datetime.datetime.strptime(ref, '%Y%m%d') - datetime.datetime.strptime(last, '%Y%m%d')).days
    n1 = closes[0] / closes[1] - 1
    n5 = closes[0] / closes[5] - 1
    out.update({'n5': n5, 'n1': n1, 'last_date': last, 'lag_days': lag, 'stale': lag > NASDAQ_STALE_DAYS})
    out['regime'] = 'NEUTRAL' if out['stale'] else _classify_nasdaq_regime(n5, n1)
    return out
