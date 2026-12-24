import akshare as ak
import pandas as pd
import json
import os

JSON_PATH = "data/indicator.json"
SYMBOLS = {
    "cyb": "sz399006",
    "zhdh": "sh000922"
}

def fetch_daily(code):
    """多容错：打印列，兼容列名漂移，优先新浪指数接口"""
    try:
        df = ak.index_zh_daily_sina(symbol=code)
        print(f"【{code}】原始列：{list(df.columns)}")
        # 兼容：date / 日期 两种情况
        if "date" in df.columns:
            df["trade_date"] = pd.to_datetime(df["date"])
        elif "日期" in df.columns:
            df["trade_date"] = pd.to_datetime(df["日期"])
        else:
            raise ValueError(f"找不到日期列，列列表：{list(df.columns)}")

        # 兼容 close / 收盘
        if "close" in df.columns:
            price_series = df.set_index("trade_date")["close"]
        elif "收盘" in df.columns:
            price_series = df.set_index("trade_date")["收盘"]
        else:
            raise ValueError(f"找不到收盘列，列列表：{list(df.columns)}")
        return price_series
    except Exception as e:
        print(f"新浪源失败 {code}: {e}，尝试备选东财接口")
        try:
            df = ak.stock_zh_index_daily_em(symbol=code.replace("sz","").replace("sh",""))
            print(f"【{code} 备选】原始列：{list(df.columns)}")
            df["trade_date"] = pd.to_datetime(df["date"])
            price_series = df.set_index("trade_date")["close"]
            return price_series
        except Exception as e2:
            raise RuntimeError(f"全部数据源失败 {code}: {e}, {e2}")

df_list = []
for name, code in SYMBOLS.items():
    s = fetch_daily(code)
    s.name = name
    df_list.append(s)

df = pd.concat(df_list, axis=1).dropna()
df["ratio"] = df["cyb"] / df["zhdh"]
# 全历史百分位；如果你想要滚动百分位（比如20年）后面再改
df["percentile"] = df["ratio"].rank(pct=True)

out = []
for dt, row in df.iterrows():
    out.append({
        "date": dt.strftime("%Y-%m-%d"),
        "ratio": float(row["ratio"]),
        "percentile": float(row["percentile"])
    })

os.makedirs(os.path.dirname(JSON_PATH), exist_ok=True)
with open(JSON_PATH, "w", encoding="utf-8") as f:
    json.dump(out, f, ensure_ascii=False, indent=2)

print(f"✅ 成功写入，共 {len(out)} 行，文件：{JSON_PATH}")
