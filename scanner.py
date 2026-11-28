import json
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

HKT = timezone(timedelta(hours=8))

def get_ggt_universe():
    """獲取港股通成分股並做初步流動性過濾"""
    try:
        df = ak.stock_hk_ggt_components_em()
    except Exception:
        df = ak.stock_hk_spot_em()

    df["最新价"] = pd.to_numeric(df["最新价"], errors="coerce")
    df["成交额"] = pd.to_numeric(df["成交额"], errors="coerce")
    df["涨跌幅"] = pd.to_numeric(df["涨跌幅"], errors="coerce")

    filtered = df[
        (df["最新价"] >= MIN_PRICE) &
        (df["成交额"] >= MIN_TURNOVER_HKD) &
        (df["涨跌幅"] > 0)
    ].copy()

    def format_yf_ticker(code):
        code_str = str(code).strip().zfill(5)
        return f"{code_str[1:]}.HK" if code_str.startswith("0") else f"{code_str}.HK"

    filtered["YF_Ticker"] = filtered["代码"].apply(format_yf_ticker)
    name_map = dict(zip(filtered["YF_Ticker"], filtered["名称"]))
    return filtered["YF_Ticker"].tolist(), name_map

def run_scan():
    now_hkt = datetime.now(HKT).strftime("%Y-%m-%d %H:%M:%S HKT")
    tickers, name_map = get_ggt_universe()
    results = []

    if tickers:
        all_symbols = list(set(tickers + [BENCHMARK_TICKER]))
        data = yf.download(
            all_symbols,
            period="1y",
            interval="1d",
            group_by="ticker",
            threads=True,
            progress=False
        )

        bench_close = data[BENCHMARK_TICKER]["Close"].dropna()

        for ticker in tickers:
            if ticker == BENCHMARK_TICKER:
                continue
            try:
                df = data[ticker].dropna()
                if len(df) < 210:
                    continue

                close = df["Close"]
                high = df["High"]
                volume = df["Volume"]

                curr_close = float(close.iloc[-1])
                prev_close = float(close.iloc[-2])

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
                curr_vol = float(volume.iloc[-1])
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
                    "turnover_m": round((curr_close * curr_vol) / 1e6, 1),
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
        "scanned_count": len(tickers),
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

    print(f"[{now_hkt}] 掃描完成：共掃描 {len(tickers)} 檔，符合條件 {len(results)} 檔。")

if __name__ == "__main__":
    run_scan()
