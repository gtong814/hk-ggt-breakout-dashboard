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
    "9926.HK": "康方生物", "1093.HK": "石藥集團", "1177.HK": "中國生物製藥", "2020.HK": "安踏體育",
    "2331.HK": "李寧", "9992.HK": "泡泡瑪特", "6862.HK": "海底撈", "0291.HK": "華潤啤酒",
    "0697.HK": "首程控股", "3800.HK": "協鑫科技", "0968.HK": "信義光能", "2276.HK": "康耐特光學"
}


def format_yf_ticker(code):
    code_str = str(code).strip().zfill(5)
    return f"{code_str[1:]}.HK" if code_str.startswith("0") else f"{code_str}.HK"


def get_ggt_universe():
    """多層備援獲取港股通名單，徹底避開東方財富 IP 限流導致程式崩潰"""
    # 第 1 層：嘗試從 akshare 獲取最新港股通清單
    try:
        print("嘗試獲取最新港股通成分股清單...")
        df = ak.stock_hk_ggt_components_em()
        df["YF_Ticker"] = df["代码"].apply(format_yf_ticker)
        name_map = dict(zip(df["YF_Ticker"], df["名称"]))
        if len(name_map) > 50:
            with open(CACHE_FILE, "w", encoding="utf-8") as f:
                json.dump(name_map, f, ensure_ascii=False, indent=2)
            print(f"成功從 akshare 獲取 {len(name_map)} 檔港股通標的，並已更新快取。")
            return list(name_map.keys()), name_map
    except Exception as e:
        print(f"東方財富介面受限 ({type(e).__name__})，自動切換至備援名單...")

    # 第 2 層：讀取倉庫本地快取 (ggt_cache.json)
    if os.path.exists(CACHE_FILE):
        try:
            with open(CACHE_FILE, "r", encoding="utf-8") as f:
                name_map = json.load(f)
            if len(name_map) > 0:
                print(f"已載入本地快取名單：共 {len(name_map)} 檔標的。")
                return list(name_map.keys()), name_map
        except Exception:
            pass

    # 第 3 層：使用內建核心港股通活躍清單
    print(f"使用內建核心港股通活躍清單：共 {len(FALLBACK_GGT_STOCKS)} 檔標的。")
    return list(FALLBACK_GGT_STOCKS.keys()), FALLBACK_GGT_STOCKS


def run_scan():
    now_hkt = datetime.now(HKT).strftime("%Y-%m-%d %H:%M:%S HKT")
    tickers, name_map = get_ggt_universe()
    results = []
    scanned_valid = 0

    if tickers:
        # 先下載基準指數 (2800.HK)
        bench_df = yf.download(BENCHMARK_TICKER, period="1y", interval="1d", progress=False)
        if isinstance(bench_df.columns, pd.MultiIndex):
            bench_close = bench_df["Close"][BENCHMARK_TICKER].dropna()
        else:
            bench_close = bench_df["Close"].dropna()

        # 分批下載個股數據（每批 80 檔，避免單次請求過大超時）
        batch_size = 80
        for i in range(0, len(tickers), batch_size):
            batch = tickers[i:i + batch_size]
            try:
                data = yf.download(
                    batch,
                    period="1y",
                    interval="1d",
                    group_by="ticker",
                    threads=True,
                    progress=False
                )
            except Exception:
                continue

            for ticker in batch:
                if ticker == BENCHMARK_TICKER:
                    continue
                try:
                    df = data[ticker].dropna() if len(batch) > 1 else data.dropna()
                    if len(df) < 210:
                        continue

                    # 只要成功下載並具備足夠 200MA 歷史數據，即計入有效掃描總數
                    scanned_valid += 1

                    close = df["Close"]
                    high = df["High"]
                    volume = df["Volume"]

                    curr_close = float(close.iloc[-1])
                    prev_close = float(close.iloc[-2])
                    curr_vol = float(volume.iloc[-1])
                    turnover_hkd = curr_close * curr_vol

                    # 基礎流動性與價格過濾
                    if curr_close < MIN_PRICE or turnover_hkd < MIN_TURNOVER_HKD or curr_close <= prev_close:
                        continue

                    # 1. Stage 2 均線多頭排列與 200MA 斜率
                    ma50 = close.rolling(50).mean()
                    ma150 = close.rolling(150).mean()
                    ma200 = close.rolling(200).mean()

                    c_ma50, c_ma150, c_ma200 = float(ma50.iloc[-1]), float(ma150.iloc[-1]), float(ma200.iloc[-1])
                    ma200_20d_ago = float(ma200.iloc[-21])

                    if not (curr_close > c_ma50 > c_ma150 > c_ma200 and c_ma200 >= ma200_20d_ago):
                        continue

                    # 2. 突破 60 日平台且未過度延伸
                    prior_60d_high = float(high.iloc[-(BREAKOUT_DAYS + 1):-1].max())
                    bias_ma50 = ((curr_close - c_ma50) / c_ma50) * 100
                    if not (curr_close > prior_60d_high and bias_ma50 <= MAX_BIAS_MA50):
                        continue

                    # 3. Mansfield RS > 0
                    aligned = pd.concat([close, bench_close], axis=1, join="inner").dropna()
                    aligned.columns = ["stock", "bench"]
                    if len(aligned) < 60:
                        continue
                    rs_ratio = (aligned["stock"] / aligned["bench"]) * 100
                    rs_ma50 = rs_ratio.rolling(50).mean()
                    mansfield_rs = float(((rs_ratio.iloc[-1] / rs_ma50.iloc[-1]) - 1) * 100)
                    if mansfield_rs <= 0:
                        continue

                    # 4. 量比 (RVOL >= 2.5)
                    avg_vol_20 = float(volume.iloc[-21:-1].mean())
                    if avg_vol_20 <= 0:
                        continue
                    rvol = curr_vol / avg_vol_20
                    if rvol < RVOL_THRESHOLD:
                        continue

                    # 5. MACD 零軸上方動能打開
                    ema12 = close.ewm(span=12, adjust=False).mean()
                    ema26 = close.ewm(span=26, adjust=False).mean()
                    dif = ema12 - ema26
                    dea = dif.ewm(span=9, adjust=False).mean()
                    hist = (dif - dea) * 2

                    if not (float(dif.iloc[-1]) > 0 and float(dea.iloc[-1]) > 0 and float(hist.iloc[-1]) > 0):
                        continue

                    pct_change = ((curr_close - prev_close) / prev_close) * 100

                    results.append({
                        "ticker": ticker,
                        "name": name_map.get(ticker, ""),
                        "price": round(curr_close, 2),
                        "pct_change": round(pct_change, 2),
                        "rvol": round(rvol, 2),
                        "turnover_m": round(turnover_hkd / 1e6, 1),
                        "mansfield_rs": round(mansfield_rs, 2),
                        "bias_ma50": round(bias_ma50, 2),
                        "high_60d": round(prior_60d_high, 2),
                        "ma50": round(c_ma50, 2),
                        "ma200": round(c_ma200, 2)
                    })
                except Exception:
                    continue

    results.sort(key=lambda x: (x["rvol"], x["mansfield_rs"]), reverse=True)

    output = {
        "updated_at": now_hkt,
        "scanned_count": scanned_valid if scanned_valid > 0 else len(tickers),
        "matched_count": len(results),
        "params": {
            "rvol_min": RVOL_THRESHOLD,
            "max_bias_ma50": MAX_BIAS_MA50,
            "breakout_days": BREAKOUT_DAYS
        },
        "stocks": results
    }

    with open("data.json", "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(f"[{now_hkt}] 掃描完成：名單共 {len(tickers)} 檔，有效掃描 {scanned_valid} 檔，符合條件 {len(results)} 檔。")


if __name__ == "__main__":
    run_scan()
