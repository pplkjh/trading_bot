"""7단계: 전략별 항목 분석 — out/universe.csv + trades_enriched.csv → out/components.json, 콘솔 표

평가 기준(매도 규칙과 무관한 매수 방향성):
  f2   = 신호 다음날 시가 매수 → 2거래일째 종가 수익률(%)  (실전 신호 수명 ≈ 2일)
  f2x  = f2 − 같은 신호일 같은 모집단 평균  (그날 시장 효과 제거)
  hi3/lo3 = 3거래일 내 최고/최저
  IC   = 신호일별 Spearman(항목, f2) 평균, t = IC평균/표준편차×√일수 (날짜 묶음 효과 반영)
실제 매수 건은 실현수익률(ret)과 실제 진입가 기준 d2 를 함께 본다.
"""
import os, json
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, 'out')

B_ITEMS = [  # (컬럼, 상위항목, 이름, 만점)
    ('b_bfs', 'A RSI신호', 'RSI 바닥실패스윙(BFS)', 25),
    ('b_div', 'A RSI신호', 'RSI 강세 다이버전스', 8),
    ('b_x9', 'A RSI신호', 'RSI9/14 골든크로스', 32),
    ('b_roe', 'B 재무', 'ROE', 20),
    ('b_pbr', 'B 재무', 'PBR', 12),
    ('b_per', 'B 재무', 'PER', 5),
    ('b_credit', 'B 재무', '신용비율', 3),
    ('b_ma120', 'C 장기추세', '종가/MA120', 28),
    ('b_rsi50', 'C 장기추세', 'RSI 50선 접근', 27),
    ('b_bbtouch', 'D BB사이클', '최근10일 BB하단 터치', 6),
    ('b_bbpos', 'D BB사이클', 'BB 내 위치 0.30~0.55', 4),
    ('b_vol', 'E 거래량·MACD', '거래량 vol5/vol20', 8),
    ('b_macd', 'E 거래량·MACD', 'MACD 전환', 7),
    ('b_recov', 'F 회복모멘텀', 'RSI 저점 후 일평균 상승', 15),
    ('b_inst', 'G 수급', '기관 순매수 적을수록 가점', 12),
    ('b_foreign', 'G 수급', '외국인 순매수 적을수록 가점', 8),
    ('b_nasdaq', 'H 나스닥', '나스닥 5일 수익률 보너스', 15),
    ('b_pen_atr', '감점', 'ATR/종가>8% 감점', -10),
]
B_GROUPS = [('b_score_a', 'A RSI신호', 65), ('b_score_b', 'B 재무', 40), ('b_score_c', 'C 장기추세', 55),
            ('b_score_d', 'D BB사이클', 10), ('b_score_e', 'E 거래량·MACD', 15), ('b_score_f', 'F 회복모멘텀', 15),
            ('b_score_g', 'G 수급', 20), ('b_score_h', 'H 나스닥', 15), ('b_score_penalty', '감점', -10)]
A_CONDS = [  # (컬럼, 이름, 통과조건)
    ('a_vol_ratio', '거래량비 > 1.5', lambda v: v >= 1.5),
    ('a_atr_rate', 'ATR/종가 > 2%', lambda v: v >= 0.02),
    ('a_bbw', 'BB폭 > 0.05', lambda v: v >= 0.05),
    ('a_bbpos', 'BB위치 < 0.65', lambda v: v < 0.65),
    ('a_rsi', 'RSI < 55', lambda v: v < 55),
    ('a_mfi', 'MFI > 30', lambda v: v > 30),
    ('a_kijun_gap', '종가 > 기준선', lambda v: v > 0),
    ('a_di_gap', '+DI > -DI', lambda v: v > 0),
]


def ic_stats(df, col, y='f2', min_n=8):
    ics = []
    for _, g in df.groupby('signal_date'):
        g = g[[col, y]].dropna()
        if len(g) >= min_n and g[col].nunique() > 1 and g[y].nunique() > 1:
            ics.append(g[col].rank().corr(g[y].rank()))
    ics = np.array([x for x in ics if x == x])
    if len(ics) < 5:
        return None, None, len(ics)
    return round(ics.mean(), 3), round(ics.mean() / (ics.std(ddof=1) + 1e-9) * np.sqrt(len(ics)), 2), len(ics)


def level_table(df, col, bins=None, y_cols=('f2', 'f2x', 'hi3', 'lo3')):
    x = df[[col, *y_cols]].dropna(subset=[col, 'f2'])
    if bins is not None:
        x = x.assign(lv=pd.qcut(x[col], bins, duplicates='drop').astype(str))
    else:
        x = x.assign(lv=x[col].round(1))
    out = []
    for lv, g in x.groupby('lv', sort=True):
        out.append({'level': str(lv), 'n': len(g), 'f2': round(g.f2.mean(), 2), 'f2x': round(g.f2x.mean(), 2),
                    'win': round((g.f2 > 0).mean() * 100, 1), 'hi3': round(g.hi3.mean(), 2), 'lo3': round(g.lo3.mean(), 2)})
    return out


def coarse(df, col):
    """이산값이 많으면 점수 구간 3~4개로 묶는다"""
    nun = df[col].dropna().round(1).nunique()
    return None if nun <= 6 else 4


def main():
    u = pd.read_csv(os.path.join(OUT, 'universe.csv'), dtype={'code': str, 'signal_date': str})
    tr = pd.read_csv(os.path.join(OUT, 'trades_enriched.csv'), dtype={'code': str, 'signal_date': str})
    fc = pd.read_csv(os.path.join(OUT, 'fwd_curve.csv'))[['trade_id', 'd2']]
    tr = tr.merge(fc, on='trade_id', how='left')
    u = u[u.f2.notna()].copy()
    rep = {'n_rows': len(u), 'n_dates': int(u.signal_date.nunique())}

    # ── 0. 재현 검증 ───────────────────────────────────────────
    m = u[u.trade_id.notna()].merge(tr[['trade_id', 'strategy_type', 'composite_score', 'score_a', 'score_b', 'score_c',
                                        'score_d', 'score_e', 'score_f', 'score_g', 'score_penalty']], on='trade_id')
    mb = m[m.strategy_type == 'B']
    val = {'matched_trades': len(m), 'matched_B': len(mb), 'matched_A': int((m.strategy_type == 'A').sum()),
           'pick_agree': round((m.pick == m.strategy_type).mean() * 100, 1)}
    for k in ('a', 'b', 'c', 'd', 'e', 'f', 'g', 'penalty'):
        val[f'score_{k}_eq'] = round((np.isclose(mb[f'b_score_{k}'], mb[f'score_{k}'], atol=0.6)).mean() * 100, 1)
    val['total_eq_pm1'] = round((abs(mb.b_total - mb.composite_score) <= 1.01).mean() * 100, 1)
    # 세부항목 합 == 그룹점수 (분해 정확성)
    bok = u[u.b_ok == 1]
    chk = {
        'A': bok.b_bfs + bok.b_div + bok.b_x9 - bok.b_score_a,
        'C': bok.b_ma120 + bok.b_rsi50 - bok.b_score_c,
        'D': bok.b_bbtouch + bok.b_bbpos - bok.b_score_d,
        'E': bok.b_vol + bok.b_macd - bok.b_score_e,
        'G': (bok.b_inst + bok.b_foreign).clip(upper=20) - bok.b_score_g,
        'B': bok.b_fund_raw.clip(-40, 40) - bok.b_score_b,
    }
    val['decomp_ok'] = {k: round((v.abs() < 0.05).mean() * 100, 1) for k, v in chk.items()}
    rep['validation'] = val
    print('VALIDATION', json.dumps(val, ensure_ascii=False))

    # ── 1. B 모집단 ───────────────────────────────────────────
    # PB  = B로 채점된 전체(auto_reject 통과), QB = 실전 매수 자격(B 채택 & ≥100)
    PB = u[u.b_ok == 1].copy()
    PB['f2x'] = PB.f2 - PB.groupby('signal_date').f2.transform('mean')
    QB = PB[(PB.pick == 'B') & (PB.qualified == 1)].copy()
    QB['f2x'] = QB.f2 - QB.groupby('signal_date').f2.transform('mean')
    TB = tr[(tr.strategy_type == 'B') & tr.closed & (tr.sell_price > 0)].merge(
        u[['trade_id', 'b_bfs', 'b_div', 'b_x9', 'b_roe', 'b_pbr', 'b_per', 'b_credit', 'b_ma120', 'b_rsi50', 'b_bbtouch',
           'b_bbpos', 'b_vol', 'b_macd', 'b_recov', 'b_inst', 'b_foreign', 'b_nasdaq', 'b_pen_atr']
          + [c for c, _, _ in B_GROUPS]].dropna(subset=['trade_id']),
        on='trade_id', how='left')
    rep['pop'] = {'PB': len(PB), 'QB': len(QB), 'TB': len(TB), 'TB_itemized': int(TB.b_x9.notna().sum()),
                  'PB_f2': round(PB.f2.mean(), 2), 'QB_f2': round(QB.f2.mean(), 2)}
    print('POP', rep['pop'])

    # B 총점 구간
    PB['tb'] = pd.cut(PB.b_total, [-99, 60, 80, 100, 120, 140, 999], right=False)
    rep['b_total_bins'] = [{'level': str(k), 'n': len(g), 'f2': round(g.f2.mean(), 2), 'f2x': round(g.f2x.mean(), 2),
                            'win': round((g.f2 > 0).mean() * 100, 1)} for k, g in PB.groupby('tb') if len(g)]
    rep['b_total_ic'] = {'PB': ic_stats(PB, 'b_total'), 'QB': ic_stats(QB, 'b_total')}

    def item_block(col, label, grp, mx):
        r = {'col': col, 'group': grp, 'name': label, 'max': mx}
        r['ic_PB'], r['t_PB'], r['days_PB'] = ic_stats(PB, col)
        r['ic_QB'], r['t_QB'], r['days_QB'] = ic_stats(QB, col)
        r['levels_PB'] = level_table(PB, col, coarse(PB, col))
        r['levels_QB'] = level_table(QB, col, coarse(QB, col))
        t = TB[[col, 'ret', 'd2']].dropna(subset=[col])
        if len(t) > 10:
            r['rho_trade_ret'] = round(t[col].rank().corr(t.ret.rank()), 3)
            r['rho_trade_d2'] = round(t[col].rank().corr(t.d2.rank()), 3)
            lv = []
            tt = t.assign(lv=pd.qcut(t[col], 3, duplicates='drop').astype(str) if t[col].round(1).nunique() > 6 else t[col].round(1))
            for k, g in tt.groupby('lv'):
                lv.append({'level': str(k), 'n': len(g), 'ret': round(g.ret.mean(), 2), 'win': round((g.ret > 0).mean() * 100, 1),
                           'd2': round(g.d2.mean(), 2)})
            r['levels_trade'] = lv
        # 이 항목이 실제로 총점을 얼마나 흔드는가 (QB 내 표준편차)
        r['sd_points_QB'] = round(QB[col].std(), 2) if col in QB else None
        r['mean_points_QB'] = round(QB[col].mean(), 2) if col in QB else None
        return r

    rep['b_groups'] = [item_block(c, n, n, mx) for c, n, mx in B_GROUPS]
    rep['b_items'] = [item_block(c, n, g, mx) for c, g, n, mx in B_ITEMS]
    # 원값 기준(점수로 뭉개지기 전) 보조 지표
    raw = [('v_bbpos', 'BB 위치(원값)'), ('v_vol5_20', 'vol5/vol20(원값)'), ('v_c_ma120_ratio', '종가/MA120(원값)'),
           ('v_inst_r', '기관 순매수/거래량'), ('v_for_r', '외국인 순매수/거래량'), ('v_roe', 'ROE'), ('v_pbr', 'PBR'),
           ('v_per', 'PER'), ('row_rsi14', 'RSI14'), ('a_atr_rate', 'ATR/종가'), ('row_d1_diff_rate', '신호일 등락률'),
           ('a_mfi', 'MFI'), ('a_adx', 'ADX'), ('gap', '익일 시가 갭')]
    rep['b_raw'] = []
    for c, n in raw:
        if c in PB:
            r = {'col': c, 'name': n}
            r['ic_PB'], r['t_PB'], r['days_PB'] = ic_stats(PB, c)
            r['ic_QB'], r['t_QB'], r['days_QB'] = ic_stats(QB, c)
            r['levels_QB'] = level_table(QB, c, 4)
            rep['b_raw'].append(r)

    print('\nB ITEMS  (IC=신호일별 순위상관 평균, t>|2| 유의)')
    for r in rep['b_groups'] + rep['b_items']:
        print(f"  {r['group'][:10]:10s} {r['name'][:22]:22s} PB ic={r['ic_PB']} t={r['t_PB']}  QB ic={r['ic_QB']} t={r['t_QB']}"
              f"  trade rho={r.get('rho_trade_ret')}  meanpt={r['mean_points_QB']}")
    print('\nB RAW')
    for r in rep['b_raw']:
        print(f"  {r['name'][:20]:20s} PB ic={r['ic_PB']} t={r['t_PB']}  QB ic={r['ic_QB']} t={r['t_QB']}")

    # B 탈락 사유 분포 (게이트)
    rej = u[(u.b_ok == 0)].b_reject.fillna('').str.replace(r'[\d.]+', '#', regex=True).str[:30]
    rep['b_reject_top'] = rej.value_counts().head(8).to_dict()

    # ── 2. A 필수조건 ─────────────────────────────────────────
    PA = u.copy()
    PA['regime_ok'] = ~PA.nasdaq_regime.isin(['BEAR', 'OVERHEAT'])
    for c, _, fn in A_CONDS:
        PA['p_' + c] = PA[c].apply(lambda v: bool(fn(v)) if pd.notna(v) else False)
    pcols = ['p_' + c for c, _, _ in A_CONDS] + ['regime_ok']
    PA['n_pass'] = PA[pcols].sum(axis=1)
    PA['f2x'] = PA.f2 - PA.groupby('signal_date').f2.transform('mean')
    rep['a_pop'] = {'all_pass': int((PA.n_pass == len(pcols)).sum()), 'a_ok_code': int(PA.a_ok.sum()),
                    'f2_all_pass': round(PA[PA.n_pass == len(pcols)].f2.mean(), 2),
                    'f2_universe': round(PA.f2.mean(), 2)}
    rep['a_npass'] = [{'n_pass': int(k), 'n': len(g), 'f2': round(g.f2.mean(), 2), 'f2x': round(g.f2x.mean(), 2),
                       'win': round((g.f2 > 0).mean() * 100, 1)} for k, g in PA.groupby('n_pass')]
    loo = []
    for pc, name in [('p_' + c, n) for c, n, _ in A_CONDS] + [('regime_ok', '나스닥 BEAR/과열 아님')]:
        others = [x for x in pcols if x != pc]
        base = PA[PA[others].all(axis=1)]
        p, fl = base[base[pc]], base[~base[pc]]
        loo.append({'cond': name, 'n_pass': len(p), 'n_fail': len(fl),
                    'f2_pass': round(p.f2.mean(), 2) if len(p) else None, 'f2_fail': round(fl.f2.mean(), 2) if len(fl) else None,
                    'f2x_pass': round(p.f2x.mean(), 2) if len(p) else None, 'f2x_fail': round(fl.f2x.mean(), 2) if len(fl) else None,
                    'win_pass': round((p.f2 > 0).mean() * 100, 1) if len(p) else None,
                    'win_fail': round((fl.f2 > 0).mean() * 100, 1) if len(fl) else None})
    rep['a_loo'] = loo
    # A 통과군 내부: 각 원값 구간
    AP = PA[PA.n_pass == len(pcols)].copy()
    rep['a_within'] = []
    for c, n, _ in A_CONDS + [('a_adx', 'ADX', None), ('a_d1', '신호일 등락률', None), ('gap', '익일 갭', None)]:
        x = AP[[c, 'f2', 'f2x', 'hi3', 'lo3']].dropna()
        if len(x) >= 12:
            rep['a_within'].append({'name': n, 'rho': round(x[c].rank().corr(x.f2.rank()), 3),
                                    'levels': level_table(AP, c, 3)})
    # 실제 A 매수 건
    TA = tr[(tr.strategy_type == 'A') & tr.closed & (tr.sell_price > 0)].merge(
        u[['trade_id'] + [c for c, _, _ in A_CONDS] + ['a_adx', 'nasdaq_5d']].dropna(subset=['trade_id']), on='trade_id', how='left')
    rep['a_trades'] = []
    for c, n, _ in A_CONDS + [('a_adx', 'ADX', None), ('nasdaq_5d', '나스닥 5일', None)]:
        t = TA[[c, 'ret', 'd2']].dropna()
        if len(t) >= 9:
            tt = t.assign(lv=pd.qcut(t[c], 3, duplicates='drop').astype(str))
            rep['a_trades'].append({'name': n, 'n': len(t), 'rho_ret': round(t[c].rank().corr(t.ret.rank()), 3),
                                    'levels': [{'level': k, 'n': len(g), 'ret': round(g.ret.mean(), 2),
                                                'win': round((g.ret > 0).mean() * 100, 1), 'd2': round(g.d2.mean(), 2)}
                                               for k, g in tt.groupby('lv')]})
    print('\nA POP', rep['a_pop'])
    print('A n_pass', pd.DataFrame(rep['a_npass']).to_string(index=False))
    print('A leave-one-out\n', pd.DataFrame(loo).to_string(index=False))
    for r in rep['a_within']:
        print('  A within', r['name'], r['rho'], [(l['level'], l['n'], l['f2']) for l in r['levels']])
    for r in rep['a_trades']:
        print('  A trade', r['name'], r['n'], r['rho_ret'], [(l['level'], l['n'], l['ret']) for l in r['levels']])

    with open(os.path.join(OUT, 'components.json'), 'w', encoding='utf-8') as fh:
        json.dump(rep, fh, ensure_ascii=False, default=lambda o: None if o != o else (float(o) if isinstance(o, (np.floating, np.integer)) else str(o)))
    print('\ncomponents.json written')


if __name__ == '__main__':
    main()
