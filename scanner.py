import json
import os
import warnings
from datetime import datetime, timezone, timedelta
import akshare as ak
import yfinance as yf
import pandas as pd

warnings.filterwarnings("ignore")

# ================= 策略參數設定 =================
MIN_PRICE = 1.50
MIN_TURNOVER_HKD = 3e7
RVOL_THRESHOLD = 2.5
MAX_BIAS_MA50 = 12.0
BREAKOUT_DAYS = 60
BENCHMARK_TICKER = "2800.HK"
CACHE_FILE = "ggt_cache.json"

HKT = timezone(timedelta(hours=8))

# 備用核心港股通活躍清單（當東方財富限流且無本地快取時自動啟用）
FALLBACK_GGT_STOCKS = {
    "0700.HK": "騰訊控股", "9988.HK": "阿里巴巴-W", "3690.HK": "美團-W", "1810.HK": "小米集團-W",
    "0981.HK": "中芯國際", "1347.HK": "華虹半導體", "9888.HK": "百度集團-SW", "9618.HK": "京東集團-SW",
    "1024.HK": "快手-W", "9868.HK": "小鵬汽車-W", "2015.HK": "理想汽車-W", "9866.HK": "蔚來-SW",
    "1211.HK": "比亞迪股份", "0175.HK": "吉利汽車", "2382.HK": "舜宇光學科技", "0285.HK": "比亞迪電子",
    "0020.HK": "商湯-W", "9880.HK": "優必選", "9660.HK": "地平線機器人-W", "2533.HK": "黑芝麻智能",
    "9698.HK": "萬國數據-SW", "1686.HK": "新意網集團", "0522.HK": "ASMPT", "0268.HK": "金蝶國際",
    "0772.HK": "閱文集團", "0992.HK": "聯想集團", "0763.HK": "中興通訊", "0941.HK": "中國移動",
    "0728.HK": "中國電信", "0762.HK": "中國聯通", "0883.HK": "中國海洋石油", "0857.HK": "中國石油股份",
    "1088.HK": "中國神華", "2899.HK": "紫金礦業", "3993.HK": "洛陽鉬業", "0388.HK": "香港交易所",
    "1299.HK": "友邦保險", "2318.HK": "中國平安", "2628.HK": "中國人壽", "0939.HK": "建設銀行",
    "1398.HK": "工商銀行", "3988.HK": "中國銀行", "3968.HK": "招商銀行", "1658.HK": "郵儲銀行",
    "6160.HK": "百濟神州", "1801.HK": "信達生物", "2269.HK": "藥明生物", "2359.HK": "藥明康德",
    "9926.HK":
