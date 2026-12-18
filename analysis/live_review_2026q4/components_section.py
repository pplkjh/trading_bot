"""9단계: 항목 분석 결과 → 보고서 HTML 조각 (out/components_section.html)
입력: out/components.json, out/nasdaq_gate.json, out/universe.csv, out/trades_enriched.csv
"""
import os, json, html
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, 'out')
R = json.load(open(os.path.join(OUT, 'components.json'), encoding='utf-8'))
NG = json.load(open(os.path.join(OUT, 'nasdaq_gate.json'), encoding='utf-8'))
u = pd.read_csv(os.path.join(OUT, 'universe.csv'), dtype={'code': str, 'signal_date': str}, low_memory=False)
tr = pd.read_csv(os.path.join(OUT, 'trades_enriched.csv'), dtype={'code': str})


def sg(v, d=2, suf=''):
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return '<td class="num muted">–</td>'
    cls = 'up' if v > 0 else 'down' if v < 0 else ''
    return f'<td class="num {cls}">{v:+.{d}f}{suf}</td>'


def esc(s):
    return html.escape(str(s))


def _f(x, kind):
    if abs(x) < 0.001:
        x = 0.0
    if kind == 'pct':
        return f'{x * 100:.1f}'
    if kind == 'pts':
        return f'{x:.1f}'.rstrip('0').rstrip('.')
    return f'{x:.2f}'.rstrip('0').rstrip('.')


def lab(level, kind='pts'):
    """pandas 구간 문자열 → 읽기 쉬운 표기. kind: pts(점수) / pct(비율→%) / num"""
    s = str(level).strip()
    suf = {'pts': '점', 'pct': '%', 'num': ''}[kind]
    if s.startswith('('):
        lo, hi = (float(v) for v in s.strip('(]').split(','))
        if kind == 'pts' and lo < 0 and lo > -0.01:
            lo = 0.0
        return f'{_f(lo, kind)}~{_f(hi, kind)}{suf}'
    try:
        return f'{_f(float(s), kind)}{suf}'
    except ValueError:
        return s


def lkey(level):
    s = str(level).strip()
    try:
        return float(s.strip('(]').split(',')[0])
    except ValueError:
        return 0.0


def mini(cap, head, rows):
    th = ''.join(f'<th>{h}</th>' for h in head)
    return (f"<div><div class='cap'>{cap}</div><div class='tbl'><table class='mini'>"
            f"<thead><tr>{th}</tr></thead><tbody>{''.join(rows)}</tbody></table></div></div>")


# 판정 (QB 등급표 + 실제 매수 + 월별 일관성을 함께 보고 사람이 내린 결론)
VERDICT = {
    'b_bfs': ('발동 거의 없음', '매수 자격 종목 평균 1.6점/25점. 대부분 0점이라 효과를 판단할 수 없다.', ''),
    'b_div': ('약한 플러스', '다이버전스가 있는 126건이 초과 +0.61%p. 다만 10월 15건(+5.25%p)이 대부분을 만들었다.', 'good'),
    'b_x9': ('변별력 없음', '매수 자격 종목의 87%가 32점 만점. 점수만 올리고 종목을 가르지 못한다. B 채점 전체 후보에서는 오히려 역방향(t=-2.3).', 'bad'),
    'b_roe': ('역방향', 'ROE 15% 초과(20점) 130건이 2일 -1.70%, 승률 31%로 최하위. 실제 매수도 -2.07%. 적자(-15점) 종목이 가장 좋았다. 9·10월 같은 방향, 11월은 차이 없음.', 'bad'),
    'b_pbr': ('일관성 없음', '구간별 순서가 뒤섞여 있다. PBR 2.5 이상(0점) 57건만 -3.23%로 나빴다.', ''),
    'b_per': ('관계 없음', '', ''),
    'b_credit': ('관계 없음', '0점(신용 3~5%) 24건이 나빴으나 표본이 작다.', ''),
    'b_ma120': ('약함', '자격 종목의 54%가 0점(종가가 120일선의 85% 미만). 구간별로 일정한 순서가 없다.', ''),
    'b_rsi50': ('관계 없음', '', ''),
    'b_bbtouch': ('변별력 없음', '자격 종목의 92%가 만점. 터치가 없던 52건이 오히려 +1.83%였다.', 'bad'),
    'b_bbpos': ('유일하게 일관된 플러스', 'BB 위치 0.40~0.56 구간이 9·10·11월 모두 초과수익 플러스(전체 +1.23%p vs -0.40%p). 그런데 배점은 4점뿐이다.', 'good'),
    'b_vol': ('역방향', '거래량 급증(8점) 종목이 더 나빴다(초과 -0.47%p vs +0.44%p, 원값 순위상관 t=-2.9). 10·11월 같은 방향, 9월은 반대.', 'bad'),
    'b_macd': ('플러스', 'MACD 전환(7점) 340건 -0.08% vs 0점 273건 -1.67%. 실제 매수도 -0.83% vs -1.73%, 승률 55% vs 39%. 10월에 강하고 11월은 차이 없음.', 'good'),
    'b_recov': ('역방향 경향', '실제 매수에서 0점 +0.76% → 15점 -1.82%로 점수가 높을수록 나빴다. 전체 후보에서는 약하고 9월은 반대.', 'bad'),
    'b_inst': ('판단 불가', '자격 종목의 31%가 기관 순매수 정확히 0(데이터 공백 추정)인데 만점 12점을 받는다.', ''),
    'b_foreign': ('약한 역방향', '전체 후보 기준 t=-2.1. 매수 건에서는 반대라 결론을 내기 어렵다.', ''),
    'b_nasdaq': ('데이터 고정', '나스닥 지수 수집이 6/12에 멈춰 모든 종목이 5점. 아래 별도 설명.', 'bad'),
    'b_pen_atr': ('방향 맞음', 'ATR/종가 8% 초과 감점(-10) 종목이 실제로 나빴다(초과 -0.85%p vs +0.23%p, 전체 후보 t=+3.7).', 'good'),
}

pop = R['pop']
val = R['validation']
parts = []
parts.append(f'''
<section>
  <h2>전략별 항목 분석</h2>
  <p>복합점수 하나로 보면 각 항목의 효과가 서로 상쇄되어 보이지 않는다. 그래서 A·B 전략의 점수를 항목 단위로 쪼개고, 항목 안의 세부 조건까지 분리해 각각이 실제 수익과 어떤 관계였는지 봤다.</p>
  <p>매수한 종목만 보면 B {pop['TB']}건, A 31건이라 표본이 작다. 그래서 9/1~11/30의 매 신호일마다 실전과 같은 사전필터로 후보 약 300개를 뽑고, <strong>실전 코드(ReversalStrategyV4, BreakoutStrategyV6)로 다시 채점</strong>했다. 신호일 {R['n_dates']}일, {R['n_rows']:,}행이다. B로 채점된 후보는 {pop['PB']:,}건, 실전 매수 자격(B 채택·100점 이상)은 {pop['QB']}건이며 이 중 실제로 산 것이 약 40%다.</p>
  <div class="kpis">
    <div class="kpi"><span>항목 점수 일치(a~f, 감점)</span><b class="num">97~99.6%</b></div>
    <div class="kpi"><span>총점 ±1점 일치</span><b class="num">{val['total_eq_pm1']}%</b></div>
    <div class="kpi"><span>A/B 판정 일치</span><b class="num">{val['pick_agree']}%</b></div>
    <div class="kpi"><span>세부 조건 합 = 항목 점수</span><b class="num">100%</b></div>
  </div>
  <p class="note">재현 검증: 실제 매수 {val['matched_trades']}건을 실전 DB(all_item_db)에 저장된 점수와 비교했다. 수급 항목(g)만 일치율이 {val['score_g_eq']}%인데, 실전 DB에 score_g가 항상 0으로 저장되기 때문이다(총점에는 반영됨). 평가 기준은 매도 규칙과 무관하게 <b>신호 다음날 시가 매수 → 2거래일째 종가 수익률(2일 수익)</b>이고, 같은 날 후보 평균을 뺀 값을 <b>초과</b>로 표시했다. 순위상관은 날짜별로 계산한 뒤 평균했고, |t| 2 이상이면 우연으로 보기 어렵다.</p>
''')

# B 총점 구간
rows = ''.join(f"<tr><td>{esc(b['level'].replace('[-99, 60)', '60 미만').replace(', 999)', ' 이상').replace('[', '').replace(')', '').replace(', ', '~'))}</td>"
               f"<td class='num'>{b['n']}</td>{sg(b['f2'], 2, '%')}{sg(b['f2x'], 2, '%p')}<td class='num'>{b['win']}%</td></tr>"
               for b in R['b_total_bins'])
ic_pb, ic_qb = R['b_total_ic']['PB'], R['b_total_ic']['QB']
parts.append(f'''
  <h3>B 전략 총점: 100점 기준선은 의미가 없었다</h3>
  <div class="two">
    <div class="tbl"><table>
      <thead><tr><th>B 총점</th><th>후보</th><th>2일 수익</th><th>초과</th><th>승률</th></tr></thead>
      <tbody>{rows}</tbody></table></div>
    <div style="display:grid;gap:10px;align-content:start">
      <p>60점 미만부터 140점 이상까지 2일 수익은 모두 마이너스이고, 초과수익도 구간별 순서가 없다. 총점의 날짜별 순위상관은 B 채점 후보 전체 {ic_pb[0]}(t={ic_pb[1]}), 매수 자격 종목 {ic_qb[0]}(t={ic_qb[1]})로 0에 가깝다.</p>
      <p class="note">140점 이상 52건만 초과 +1.19%p였지만 승률은 32.7%로 가장 낮다. 몇 종목의 급등이 평균을 끌어올린 것이다.</p>
    </div>
  </div>
''')

# B 항목 그룹 표
gname = {'b_score_a': 'A RSI 신호', 'b_score_b': 'B 재무', 'b_score_c': 'C 장기추세', 'b_score_d': 'D BB 사이클',
         'b_score_e': 'E 거래량·MACD', 'b_score_f': 'F 회복 모멘텀', 'b_score_g': 'G 수급', 'b_score_h': 'H 나스닥',
         'b_score_penalty': '감점(ATR)'}
grows = ''
for g in R['b_groups']:
    grows += (f"<tr><td>{gname[g['col']]}</td><td class='num'>{g['max']}</td><td class='num'>{g['mean_points_QB']}</td>"
              f"{sg(g['ic_QB'], 3)}<td class='num'>{'' if g['t_QB'] is None else g['t_QB']}</td>"
              f"{sg(g['ic_PB'], 3)}<td class='num'>{'' if g['t_PB'] is None else g['t_PB']}</td>"
              f"{sg(g.get('rho_trade_ret'), 3)}</tr>")
parts.append(f'''
  <h3>B 전략 항목 9개</h3>
  <div class="tbl"><table>
    <thead><tr><th class="l">항목</th><th>만점</th><th>자격 종목 평균점수</th><th>순위상관(자격)</th><th>t</th><th>순위상관(B 후보 전체)</th><th>t</th><th>실제 매수 수익률 상관</th></tr></thead>
    <tbody>{grows}</tbody></table></div>
  <p class="note">항목 단위로 봐도 의미 있게 예측한 것은 감점(ATR 8% 초과)뿐이다. 가장 큰 RSI 신호(65점)는 B 후보 전체에서 오히려 역방향이고, 재무(40점)는 실제 매수 수익률과 -0.18로 가장 나쁜 관계였다.</p>
''')

# 세부 조건 표
cards = ''
for it in R['b_items']:
    v = VERDICT.get(it['col'], ('', '', ''))
    qb = {lab(l['level']): l for l in it['levels_QB']}
    trd = {lab(l['level']): l for l in it.get('levels_trade', [])}
    order = sorted(set(qb) | set(trd),
                   key=lambda k: lkey(next(l['level'] for l in it['levels_QB'] + it.get('levels_trade', []) if lab(l['level']) == k)))
    rws = []
    for k in order:
        a, b = qb.get(k), trd.get(k)
        rws.append(f"<tr><td>{esc(k)}</td>"
                   + (f"<td class='num'>{a['n']}</td>{sg(a['f2x'], 2)}" if a else "<td class='num muted'>–</td><td class='num muted'>–</td>")
                   + (f"<td class='num'>{b['n']}</td>{sg(b['ret'], 2)}" if b else "<td class='num muted'>–</td><td class='num muted'>–</td>")
                   + "</tr>")
    tbl = (f"<div class='tbl'><table class='mini'><thead><tr><th>점수</th><th>자격 후보</th><th>초과(%p)</th>"
           f"<th>실제 매수</th><th>실현(%)</th></tr></thead><tbody>{''.join(rws)}</tbody></table></div>")
    cards += (f"<div class='card {v[2]}'><div class='card-h'><span class='grp'>{esc(it['group'])}</span>"
              f"<b>{esc(it['name'])}</b><span class='tag {v[2]}'>{esc(v[0])}</span></div>"
              f"<div class='meta2'>만점 {it['max']}점 · 자격 종목 평균 {it['mean_points_QB']}점</div>{tbl}"
              + (f"<p>{esc(v[1])}</p>" if v[1] else '') + "</div>")
parts.append(f'''
  <h3>B 전략 세부 조건 18개</h3>
  <p>조건마다 점수 구간별로 두 가지를 나란히 놓았다. 왼쪽은 실전 매수 자격 {pop['QB']}건의 후보 수와 초과수익(같은 날 평균 대비 2일 수익, %p), 오른쪽은 실제 매수 건수와 실현수익률(%)이다. 판정은 두 결과와 9·10·11월 각각의 방향이 같은지를 함께 보고 내렸다. 테두리 위 빨강은 플러스, 파랑은 문제 있음.</p>
  <div class="cards">{cards}</div>
''')

# 구조 문제
q = u[(u.qualified == 1) & (u.pick == 'B') & u.f2.notna()].copy()
q['f2x'] = q.f2 - q.groupby('signal_date').f2.transform('mean')
q['fund_dep'] = (q.b_total - q.b_score_b) < 100
t = tr[(tr.strategy_type == 'B') & tr.closed & (tr.sell_price > 0)].merge(q[['trade_id', 'fund_dep']].dropna(), on='trade_id')
fd = {k: (len(g), g.f2.mean(), g.f2x.mean()) for k, g in q.groupby('fund_dep')}
ft = {k: (len(g), g.ret.mean(), (g.ret > 0).mean() * 100) for k, g in t.groupby('fund_dep')}
parts.append(f'''
  <h3>점수 체계의 구조 문제</h3>
  <div class="cards">
    <div class="card bad"><h4>재무 점수가 기준선을 사실상 낮춤</h4>
      <div><div class="lab">근거</div><p>100점 기준선은 재무 점수가 0인 백테스트에서 정한 값이다(과거 재무 데이터가 없어 백테스트에서는 이 항목이 0). 실전에서는 재무 점수가 0~40점 더해져 매수 자격 종목 평균이 19.6점 올라갔다. 자격 종목의 <b>{q.fund_dep.mean() * 100:.0f}%</b>는 재무 점수가 없었다면 100점 미만이었다.</p></div>
      <div class="tbl"><table class="mini"><thead><tr><th>구분</th><th>후보</th><th>2일 수익</th><th>실제 매수</th><th>실현</th><th>승률</th></tr></thead><tbody>
        <tr><td>재무 덕분에 통과</td><td class="num">{fd[True][0]}</td>{sg(fd[True][1], 2, '%')}<td class="num">{ft[True][0]}</td>{sg(ft[True][1], 2, '%')}<td class="num">{ft[True][2]:.0f}%</td></tr>
        <tr><td>재무 없이도 통과</td><td class="num">{fd[False][0]}</td>{sg(fd[False][1], 2, '%')}<td class="num">{ft[False][0]}</td>{sg(ft[False][1], 2, '%')}<td class="num">{ft[False][2]:.0f}%</td></tr>
      </tbody></table></div></div>
    <div class="card bad"><h4>포화된 항목</h4>
      <div><div class="lab">근거</div><p>RSI9/14 크로스(32점)는 자격 종목의 87%, BB 하단 터치(6점)는 92%가 만점이다. 사전 필터와 자동 탈락 조건이 이미 같은 상태를 걸러서, 이 항목들은 모든 후보에 거의 같은 점수를 준다.</p></div>
      <div><div class="lab">결과</div><p>합계 38점이 사실상 고정 가산점이라 100점 기준선의 의미를 흐린다.</p></div></div>
    <div class="card bad"><h4>나스닥 데이터 6/12 이후 정지</h4>
      <div><div class="lab">근거</div><p>daily_craw.nasdaq_index·sox_index의 마지막 날짜가 2026-06-12다. 수집 함수 collect_nasdaq_index()는 6/16 커밋에서 추가됐지만 어디에서도 호출되지 않는다. 그래서 9~11월 내내 nasdaq_5d_ret=+1.14%, nasdaq_1d_ret=+0.75%로 고정됐다.</p></div>
      <div><div class="lab">결과</div><p>A·B의 나스닥 하락장(BEAR) 게이트가 한 번도 작동하지 않았고, H 항목은 모든 종목에 5점이 들어갔다.</p></div></div>
    <div class="card"><h4>점수 기록 누락</h4>
      <div><div class="lab">근거</div><p>all_item_db의 score_g는 항상 0이고 score_h 컬럼은 없다. 총점(composite_score)에는 둘 다 들어간다.</p></div>
      <div><div class="lab">결과</div><p>DB만으로는 총점을 항목별로 나눌 수 없다. 이번 분석은 재채점으로 복원했다.</p></div></div>
    <div class="card"><h4>기관 순매수 0 = 만점</h4>
      <div><div class="lab">근거</div><p>B 채점 후보의 30%가 inst_net_buy 정확히 0이다. 코드는 0 이하를 '기관 외면'으로 보고 12점 만점을 준다.</p></div>
      <div><div class="lab">결과</div><p>데이터가 비어 있는 종목이 가산점을 받는다.</p></div></div>
  </div>
''')

# 월별 안정성
q['m'] = q.signal_date.str[4:6]
tests = [('BB 위치 0.40~0.56', lambda d: d.v_bbpos.between(.40, .56)),
         ('RSI 다이버전스 있음', lambda d: d.b_div > 0),
         ('MACD 전환 7점', lambda d: d.b_macd == 7),
         ('재무 없으면 100점 미만', lambda d: d.fund_dep),
         ('ROE 만점(>15%)', lambda d: d.b_roe == 20),
         ('거래량 급증 8점', lambda d: d.b_vol == 8),
         ('회복 속도 만점 15점', lambda d: d.b_recov == 15),
         ('ATR 8% 초과 감점', lambda d: d.b_pen_atr < 0),
         ('익일 시가 갭 +0.6% 초과', lambda d: d.gap > 0.6)]
srows = ''
for name, fn in tests:
    cells = ''
    signs = []
    for m in ('09', '10', '11'):
        g = q[q.m == m]
        a, b = g[fn(g)].f2x, g[~fn(g)].f2x
        d = a.mean() - b.mean()
        signs.append(np.sign(d))
        cells += sg(round(d, 2), 2, '%p').replace('</td>', f" <span class='muted'>({len(a)})</span></td>")
    a, b = q[fn(q)].f2x, q[~fn(q)].f2x
    allv = a.mean() - b.mean()
    cons = '3/3' if len(set(signs)) == 1 else '2/3'
    srows += f"<tr><td class='l'>{name}</td>{cells}{sg(round(allv, 2), 2, '%p')}<td class='num'>{cons}</td></tr>"
parts.append(f'''
  <h3>월별로 같은 방향이었나</h3>
  <div class="tbl"><table>
    <thead><tr><th class="l">조건 (해당 vs 나머지, 초과수익 차이)</th><th>9월</th><th>10월</th><th>11월</th><th>전체</th><th>같은 방향</th></tr></thead>
    <tbody>{srows}</tbody></table></div>
  <p class="note">괄호는 해당 후보 수. 세 달 모두 같은 방향인 것은 BB 위치 0.40~0.56 하나다. 나머지는 한 달이 반대이거나 거의 0이어서, 이번 3개월만으로 배점을 바꾸면 과적합이 된다. 2023~2026 백테스트 후보에서 같은 표를 다시 만들어야 한다(재무 항목은 sf_ 데이터가 있는 2026-04 이후만 가능).</p>
''')

# A 전략
loo = R['a_loo']
lrows = ''.join(
    f"<tr><td class='l'>{esc(x['cond'])}</td><td class='num'>{x['n_pass']}</td><td class='num'>{x['n_fail']}</td>"
    f"{sg(x['f2x_pass'], 2, '%p')}{sg(x['f2x_fail'], 2, '%p')}<td class='num'>{'' if x['win_pass'] is None else x['win_pass']}</td>"
    f"<td class='num'>{'' if x['win_fail'] is None else x['win_fail']}</td></tr>" for x in loo)
aw = {r['name']: r for r in R['a_within']}
at = {r['name']: r for r in R['a_trades']}


def acard(title, key, kind, note):
    w, t = aw[key], at[key]
    r1 = [f"<tr><td>{esc(lab(l['level'], kind))}</td><td class='num'>{l['n']}</td>{sg(l['f2'], 2, '%')}<td class='num'>{l['win']:.0f}%</td></tr>"
          for l in sorted(w['levels'], key=lambda l: lkey(l['level']))]
    r2 = [f"<tr><td>{esc(lab(l['level'], kind))}</td><td class='num'>{l['n']}</td>{sg(l['ret'], 2, '%')}<td class='num'>{l['win']:.0f}%</td></tr>"
          for l in sorted(t['levels'], key=lambda l: lkey(l['level']))]
    return (f"<div class='card'><div class='card-h'><b>{title}</b></div>"
            f"<div class='meta2'>순위상관: 후보 <span class='num {'up' if w['rho'] > 0 else 'down'}'>{w['rho']:+.3f}</span> · "
            f"실제 매수 <span class='num {'up' if t['rho_ret'] > 0 else 'down'}'>{t['rho_ret']:+.3f}</span></div>"
            + "<div class='minis'>"
            + mini('9개 통과 후보 %d건' % ap['all_pass'], ['구간', '건수', '2일 수익', '승률'], r1)
            + mini('실제 매수 %d건' % t['n'], ['구간', '건수', '실현', '승률'], r2) + "</div>"
            + (f"<p>{note}</p>" if note else '') + "</div>")


ap = R['a_pop']
parts.append(f'''
  <h3>A 전략 필수조건 9개</h3>
  <p>A(BreakoutV6)는 점수가 없고 9개 조건을 모두 통과하면 산다. DB의 score_a~e는 항상 1(통과 표시)이라 조건별 원값을 다시 계산했다. 9개를 모두 통과한 후보는 3개월간 {ap['all_pass']}건으로 2일 수익 {ap['f2_all_pass']:+.2f}%(후보 전체 {ap['f2_universe']:+.2f}%)였고, 같은 날 후보 평균 대비로는 차이가 없었다.</p>
  <div class="tbl"><table>
    <thead><tr><th class="l">조건 (나머지 8개는 통과한 후보 중)</th><th>통과</th><th>탈락</th><th>통과 초과</th><th>탈락 초과</th><th>통과 승률</th><th>탈락 승률</th></tr></thead>
    <tbody>{lrows}</tbody></table></div>
  <p class="note">조건 하나만 빼보는 방식이다. 이 조건이 없었다면 들어왔을 종목(탈락)이 통과 종목보다 나빴다면 그 조건은 쓸모가 있다. 결과적으로 같은 날 대비 초과수익 차이가 의미 있게 난 조건이 없다. BB위치 &lt; 0.65 조건은 오히려 걸러낸 212건(+0.78%p)이 남긴 종목(-0.09%p)보다 나았다. ATR·BB폭·나스닥 조건은 다른 조건을 통과하면 자동으로 통과해 탈락 사례가 없었다(나스닥은 데이터 고정 때문).</p>
  <h3>9개 통과 후보 안에서 조건 값의 크기별 결과</h3>
  <p>통과한 후보만 조건 값 기준으로 3등분해서, 값이 클수록 좋았는지 봤다. 후보와 실제 매수는 각자 3등분해서 구간 경계가 조금 다르다.</p>
  <div class="cards">
    {acard('종가가 기준선(일목 기준선) 위로 얼마나 떨어져 있나', '종가 > 기준선', 'pct', '')}
    {acard('거래량비 (당일 거래량 ÷ 평균)', '거래량비 > 1.5', 'num', '')}
    {acard('BB 폭', 'BB폭 > 0.05', 'num', '')}
    {acard('ATR/종가', 'ATR/종가 > 2%', 'pct', '')}
  </div>
  <p class="note">두 가지가 후보 전체와 실제 매수에서 같은 방향이었다. 종가가 기준선 바로 위(1% 이내)인 종목이 가장 좋고 멀어질수록 나빴다(순위상관 -0.33). 거래량비는 1.5~1.8배 구간이 가장 좋고 그 이상은 나빴다. B에서도 거래량 급증 종목이 나빴으므로 '거래량이 클수록 좋다'는 가정은 이번 기간 두 전략 모두에서 틀렸다. 다만 구간당 9~27건이라 참고 수준이다.</p>
''')

# 나스닥 게이트 반사실
br = {(r['strategy'], r['regime']): r for r in NG['by_regime']}
ge = NG['gate_effect']
nrows = ''
for st in ('A', 'B'):
    for rg, lab in (('BULL', '강세'), ('NEUTRAL', '중립'), ('BEAR', '하락 → 차단')):
        r = br[(st, rg)]
        nrows += (f"<tr><td>{st}</td><td class='l'>{lab}</td><td class='num'>{NG['regime_days'].get(rg, 0)}</td><td class='num'>{r['univ_n']}</td>"
                  f"{sg(r['univ_f2'], 2, '%')}<td class='num'>{r['trade_n']}</td>{sg(r['trade_ret'], 2, '%')}"
                  f"<td class='num'>{'' if r['trade_win'] is None else r['trade_win']}</td></tr>")
parts.append(f'''
  <h3>나스닥 게이트가 살아 있었다면</h3>
  <p>실제 나스닥 종가(Yahoo ^IXIC, 분석용으로만 읽음)를 실전과 같은 규칙으로 넣어 날짜별 시장 상태를 다시 판정했다. 60개 신호일 중 하락장(BEAR)이 14일, 강세가 5일, 중립이 41일, 과열은 없었다.</p>
  <div class="tbl"><table>
    <thead><tr><th>전략</th><th class="l">나스닥 상태</th><th>신호일</th><th>자격 후보</th><th>2일 수익</th><th>실제 매수</th><th>실현 평균</th><th>승률</th></tr></thead>
    <tbody>{nrows}</tbody></table></div>
  <p class="note">게이트가 작동했다면 실제 매수 {ge['all_n']}건 중 {ge['blocked_n']}건이 막혔다. 그런데 막혔을 매수의 평균은 {ge['blocked_ret']:+.2f}%로 남은 매수({ge['kept_ret']:+.2f}%)보다 나았다. 거래 수가 줄어 정규화 손실은 {ge['all_norm_k']:,}천원에서 {ge['kept_norm_k']:,}천원으로 줄지만, 거래당 성과는 오히려 나빠진다. 날짜별 나스닥 5일 수익률과 그날 B 자격 종목 수익의 상관도 {NG['ts_corr_n5_bf2']}로 거의 없다. 게이트가 작동하지 않은 것은 고쳐야 할 결함이지만 이번 손실의 원인은 아니다.</p>
</section>
''')

with open(os.path.join(OUT, 'components_section.html'), 'w', encoding='utf-8') as fh:
    fh.write(''.join(parts))
print('components_section.html written')
