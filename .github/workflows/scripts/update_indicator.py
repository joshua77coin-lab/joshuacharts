import akshare as ak
import pandas as pd
import json
from pathlib import Path

DATA_PATH = Path("data/indicator.json")

# 指数：创业板指 399006，中证红利 000922
symbols = {
    "cyb": "399006",
    "zhgh": "000922"
}

def fetch_daily(code):
    df = ak.stock_zh_index_daily(symbol=code)
    df = df[["date", "close"]].copy()
    df["date"] = pd.to_datetime(df["date"])
    return df

def main():
    df_cyb = fetch_daily(symbols["cyb"])
    df_zhgh = fetch_daily(symbols["zhgh"])
    df = pd.merge(df_cyb, df_zhgh, on="date", suffixes=("_cyb", "_zhgh"))
    df = df.sort_values("date").reset_index(drop=True)
    df["ratio"] = df["close_cyb"] / df["close_zhgh"]

    # 分位计算
    df["pct_all"] = df["ratio"].rank(pct=True)
    df["pct_5y"] = df["ratio"].rolling(250 * 5).rank(pct=True)
    df["pct_1y"] = df["ratio"].rolling(250).rank(pct=True)

    out = []
    for _, row in df.iterrows():
        out.append({
            "date": row["date"].strftime("%Y-%m-%d"),
            "cyb": float(row["close_cyb"]),
            "zhgh": float(row["close_zhgh"]),
            "ratio": float(row["ratio"]),
            "pct_all": float(row["pct_all"]),
            "pct_5y": float(row["pct_5y"]),
            "pct_1y": float(row["pct_1y"])
        })
    DATA_PATH.parent.mkdir(exist_ok=True)
    with DATA_PATH.open("w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)

if __name__ == "__main__":
    main()
