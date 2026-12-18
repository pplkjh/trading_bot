
import math
import pymysql
import datetime
from sqlalchemy import create_engine
import pandas as pd
from io import StringIO

pymysql.install_as_MySQLdb()
from library import cf
from PyQt5.QtCore import *


def _krx_cache_table(url):
    """KRX URL → 이전 수집 결과가 저장된 daily_buy_list 테이블명."""
    if 'searchType=05' in url:
        return 'stock_insincerity'
    if 'searchType=01' in url:
        return 'stock_managing'
    if 'konexMkt' in url:
        return 'stock_konex'
    if 'stockMkt' in url:
        return 'stock_kospi'
    if 'kosdaqMkt' in url:
        return 'stock_kosdaq'
    return 'stock_item_all'


def _read_html_krx(url):
    """KRX kind 사이트 HTML 파싱 — requests로 HTTP→HTTPS 리다이렉트 처리.
    KRX 점검(error.html 응답) 등으로 실패하면 3회 재시도 후
    daily_buy_list 에 저장된 직전 종목 목록으로 대체 (수집기 중단 방지)."""
    import time
    import logging
    import requests
    last_err = None
    for attempt in range(3):
        try:
            resp = requests.get(url, verify=False, timeout=30,
                                headers={'User-Agent': 'Mozilla/5.0'})
            resp.encoding = 'euc-kr'
            if 'error.html' in resp.url:
                raise RuntimeError('KRX 오류 페이지 응답 (점검 중일 수 있음)')
            df = pd.read_html(StringIO(resp.text), header=0)[0]
            if '종목코드' not in df.columns:
                raise RuntimeError('종목코드 컬럼 없음')
            return df
        except Exception as e:
            last_err = e
            time.sleep(3 * (attempt + 1))

    table = _krx_cache_table(url)
    engine = create_engine(
        "mysql+mysqldb://" + cf.db_id + ":" + cf.db_passwd + "@" + cf.db_ip + ":" + cf.db_port
        + "/" + cf.real_daily_buy_list_db_name, encoding='utf-8')
    df = pd.read_sql("SELECT code_name AS 회사명, code AS 종목코드 FROM `{}`".format(table), engine)
    msg = "⚠️ KRX 종목목록 수신 실패({}) → DB 저장분 {} {}개로 대체".format(last_err, table, len(df))
    logging.getLogger().warning(msg)
    print(msg)
    return df


class daily_craw_config():
    def __init__(self, db_name, daily_craw_db_name, daily_buy_list_db_name):
        # db_name 0 인 경우는 simul 일때! 종목 데이터 가져오는 함수만 사용하기위해서
        if db_name != 0:
            self.db_name = db_name
            self.daily_craw_db_name = daily_craw_db_name

            self.daily_buy_list_db_name = daily_buy_list_db_name

            self.engine = create_engine(
                "mysql+mysqldb://" + cf.db_id + ":" + cf.db_passwd + "@" + cf.db_ip + ":" + cf.db_port + "/daily_craw",
                encoding='utf-8')
            self.daily_craw_db_con = self.engine.connect()

            self.get_item()
            # self.date_rows_setting()
            self.variable_setting()
            # print("db name 0아니다!!!!!!!!!!!!!!!!!!!!!!")
        else:
            pass
            # print("db name 0!!!!!!!!!!!!!!!!!!!")

    # 업데이트가 금일 제대로 끝났는지 확인
    def variable_setting(self):

        self.market_start_time = QTime(9, 0, 0)
        # self.market_start_time = QTime(15, 11, 0)
        self.market_end_time = QTime(15, 31, 0)
        # self.market_end_time = QTime(23, 12, 0)

        self.today = datetime.datetime.today().strftime("%Y%m%d")
        self.today_detail = datetime.datetime.today().strftime("%Y%m%d%H%M")
        # self.today_detail_seconds = datetime.datetime.today().strftime("%H / %M / %S")

    def market_time_check(self):
        # print("market_time_check!!!")
        self.current_time = QTime.currentTime()
        if self.current_time > self.market_start_time and self.current_time < self.market_end_time:
            return True
        else:
            print("end!!!")
            return False

    # 불성실공시법인 가져오는 함수
    def get_item_insincerity(self):
        print("get_item_insincerity!!")

        self.code_df_insincerity = _read_html_krx('http://kind.krx.co.kr/corpgeneral/corpList.do?method=download&searchType=05')
        # print(self.code_df_insincerity)

        # 6자리 만들고 앞에 0을 붙인다.
        self.code_df_insincerity.종목코드 = self.code_df_insincerity.종목코드.astype(str).str.zfill(6)

        # 우리가 필요한 것은 회사명과 종목코드이기 때문에 필요없는 column들은 제외해준다.
        self.code_df_insincerity = self.code_df_insincerity[['회사명', '종목코드']]

        # 한글로된 컬럼명을 영어로 바꿔준다.
        self.code_df_insincerity = self.code_df_insincerity.rename(columns={'회사명': 'code_name', '종목코드': 'code'})

    # 관리 종목을 가져오는 함수
    def get_item_managing(self):
        print("get_item_managing!!")
        self.code_df_managing = _read_html_krx('http://kind.krx.co.kr/corpgeneral/corpList.do?method=download&searchType=01')

        # 6자리 만들고 앞에 0을 붙인다.strPath --> str(unicode(strPath))
        self.code_df_managing.종목코드 = self.code_df_managing.종목코드.astype(str).str.zfill(6)

        # 우리가 필요한 것은 회사명과 종목코드이기 때문에 필요없는 column들은 제외해준다.
        self.code_df_managing = self.code_df_managing[['회사명', '종목코드']]

        # 한글로된 컬럼명을 영어로 바꿔준다.
        self.code_df_managing = self.code_df_managing.rename(columns={'회사명': 'code_name', '종목코드': 'code'})

    # 코넥스 종목을 가져오는 함수
    def get_item_konex(self):
        print("get_item_konex!!")
        self.code_df_konex = _read_html_krx('http://kind.krx.co.kr/corpgeneral/corpList.do?method=download&searchType=13&marketType=konexMkt')

        # 6자리 만들고 앞에 0을 붙인다.
        self.code_df_konex.종목코드 = self.code_df_konex.종목코드.astype(str).str.zfill(6)

        # 우리가 필요한 것은 회사명과 종목코드이기 때문에 필요없는 column들은 제외해준다.
        self.code_df_konex = self.code_df_konex[['회사명', '종목코드']]

        # 한글로된 컬럼명을 영어로 바꿔준다.
        self.code_df_konex = self.code_df_konex.rename(columns={'회사명': 'code_name', '종목코드': 'code'})

    # 코스피 종목을 가져오는 함수
    def get_item_kospi(self):
        print("get_item_kospi!!")
        self.code_df_kospi = _read_html_krx('http://kind.krx.co.kr/corpgeneral/corpList.do?method=download&searchType=13&marketType=stockMkt')

        # 6자리 만들고 앞에 0을 붙인다.
        self.code_df_kospi.종목코드 = self.code_df_kospi.종목코드.astype(str).str.zfill(6)

        # 우리가 필요한 것은 회사명과 종목코드이기 때문에 필요없는 column들은 제외해준다.
        self.code_df_kospi = self.code_df_kospi[['회사명', '종목코드']]

        # 한글로된 컬럼명을 영어로 바꿔준다.
        self.code_df_kospi = self.code_df_kospi.rename(columns={'회사명': 'code_name', '종목코드': 'code'})

    # 코스닥 종목을 가져오는 함수
    def get_item_kosdaq(self):
        print("get_item_kosdaq!!")
        self.code_df_kosdaq = _read_html_krx('http://kind.krx.co.kr/corpgeneral/corpList.do?method=download&searchType=13&marketType=kosdaqMkt')

        # 6자리 만들고 앞에 0을 붙인다.
        self.code_df_kosdaq.종목코드 = self.code_df_kosdaq.종목코드.astype(str).str.zfill(6)

        # 우리가 필요한 것은 회사명과 종목코드이기 때문에 필요없는 column들은 제외해준다.
        self.code_df_kosdaq = self.code_df_kosdaq[['회사명', '종목코드']]

        # 한글로된 컬럼명을 영어로 바꿔준다.
        self.code_df_kosdaq = self.code_df_kosdaq.rename(columns={'회사명': 'code_name', '종목코드': 'code'})

    # 코스피, 코스닥, 코넥스 모든 정보를 가져오는 함수
    def get_item(self):
        # print("get_item!!")
        self.code_df = _read_html_krx('http://kind.krx.co.kr/corpgeneral/corpList.do?method=download&searchType=13')

        # 6자리 만들고 앞에 0을 붙인다.
        self.code_df.종목코드 = self.code_df.종목코드.astype(str).str.zfill(6)

        # 우리가 필요한 것은 회사명과 종목코드이기 때문에 필요없는 column들은 제외해준다.
        self.code_df = self.code_df[['회사명', '종목코드']]

        # 한글로된 컬럼명을 영어로 바꿔준다.
        self.code_df = self.code_df.rename(columns={'회사명': 'code_name', '종목코드': 'code'})

    def change_format(self, data):
        strip_data = data.replace('.', '')

        return strip_data

if __name__ == "__main__":
    daily_craw_config = daily_craw_config()

