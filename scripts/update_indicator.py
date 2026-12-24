import akshare as ak
import pandas as pd
import json
import os

JSON_PATH = "data/indicator.json"
# 指数代码：创业板指 399006，中证红利 000922
SYMBOLS = {
    "cyb": "399006",
    "zhdh": "000922"
}

def fetch_daily(code):
    # 使用新版 akshare 新浪指数接口
    df = ak.index_zh_daily_sina(symbol=code)
    df = df[["date", "close"]].copy()
    df["date"] = pd.to_datetime(df["date"])
    df = df.set_index("date")["close"]
    return df

df_list = []
for name, code in SYMBOLS.items():
    s = fetch_daily(code)
    s.name = name
    df_list.append(s)

df = pd.concat(df_list, axis=1).dropna()
df["ratio"] = df["cyb"] / df["zhdh"]
# 全历史百分位
df["percentile"] = df["ratio"].rank(pct=True)

out = []
for dt, row in df.iterrows():
    out.append({
        "date": dt.strftime("%Y-%m-%d"),
        "ratio": float(row["ratio"]),
        "percentile": float(row["percentile"])
    })

with open(JSON_PATH, "w", encoding="utf-8") as f:
    json.dump(out, f, ensure_ascii=False, indent=2)

print(f"完成，共 {len(out)} 条记录写入 {JSON_PATH}")
