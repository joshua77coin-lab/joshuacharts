"""
创业板指 / 中证红利相对强弱数据更新脚本

输出：data/indicator.json
字段：date, cyb_close, dz_close, ratio, percentile

数据源：
1. 腾讯行情接口 ak.index_zh_daily_tx（主数据源，已验证两个指数均有完整数据）
2. 新浪行情接口 ak.index_zh_daily_sina（备用；写入前仍会做新鲜度校验）

设计原则：
- 任一指数失败、日期无法对齐、数据过旧时，不覆盖已有 JSON；
- 先写临时文件，再原子替换，避免 GitHub Actions 中途失败留下半截 JSON；
- 百分位使用全历史平均排名，和 pandas rank(method="average", pct=True) 一致。
"""

import json
import os
from datetime import datetime, timedelta, timezone

import akshare as ak
import pandas as pd

JSON_PATH = os.environ.get("INDICATOR_JSON_PATH", "data/indicator.json")

# 创业板指：sz399006；中证红利：sh000922
SYMBOLS = {
    "cyb": {
        "tx": "sz399006",
        "sina": "sz399006",
        "name": "创业板指",
    },
    "zhdh": {
        "tx": "sh000922",
        "sina": "sh000922",
        "name": "中证红利",
    },
}

# A 股最长假期通常不超过 10 个自然日；保留一定冗余。
MAX_DATA_AGE_DAYS = 15
MIN_COMMON_ROWS = 1000
BEIJING_TZ = timezone(timedelta(hours=8))


def normalize_daily(df: pd.DataFrame, source: str, code: str) -> pd.Series:
    """统一不同接口的日期、收盘价列，并返回按日期索引的 close 序列。"""
    if df is None or len(df) == 0:
        raise RuntimeError(f"{source} {code} 返回空数据")

    columns = [str(c) for c in df.columns]

    if "date" in columns:
        date_col = "date"
    elif "日期" in columns:
        date_col = "日期"
    else:
        raise RuntimeError(f"{source} {code} 找不到日期列，实际列：{columns}")

    if "close" in columns:
        close_col = "close"
    elif "收盘" in columns:
        close_col = "收盘"
    else:
        raise RuntimeError(f"{source} {code} 找不到收盘列，实际列：{columns}")

    out = df[[date_col, close_col]].copy()
    out.columns = ["date", "close"]
    out["date"] = pd.to_datetime(out["date"], errors="coerce")
    out["close"] = pd.to_numeric(out["close"], errors="coerce")

    out = out.dropna(subset=["date", "close"])
    out = out[out["close"] > 0]
    out = out.drop_duplicates(subset=["date"], keep="last")
    out = out.sort_values("date")

    if len(out) < MIN_COMMON_ROWS:
        raise RuntimeError(
            f"{source} {code} 有效数据仅 {len(out)} 行，少于 {MIN_COMMON_ROWS} 行"
        )

    return out.set_index("date")["close"].rename(code)


def fetch_from_tencent(code_tx: str, code_sina: str, name: str) -> pd.Series:
    """优先使用腾讯接口。"""
    try:
        print(f"[{name}] 使用腾讯接口：{code_tx}")
        df = ak.index_zh_daily_tx(symbol=code_tx)
        series = normalize_daily(df, "腾讯", code_tx)
        print(
            f"[{name}] 腾讯成功：{len(series)} 行，"
            f"{series.index.min().date()} ~ {series.index.max().date()}"
        )
        return series
    except Exception as exc:
        print(f"[{name}] 腾讯接口失败：{type(exc).__name__}: {exc}")

    print(f"[{name}] 尝试新浪备用接口：{code_sina}")
    df = ak.index_zh_daily_sina(symbol=code_sina)
    series = normalize_daily(df, "新浪", code_sina)
    print(
        f"[{name}] 新浪返回：{len(series)} 行，"
        f"{series.index.min().date()} ~ {series.index.max().date()}"
    )
    return series


def validate_freshness(latest_date: pd.Timestamp) -> None:
    now_beijing = datetime.now(BEIJING_TZ)
    latest_beijing = latest_date.tz_localize(BEIJING_TZ) if latest_date.tzinfo is None else latest_date.tz_convert(BEIJING_TZ)
    age_days = (now_beijing - latest_beijing).days

    print(f"最新数据日期：{latest_date.date()}，距当前约 {age_days} 个自然日")

    if age_days > MAX_DATA_AGE_DAYS:
        raise RuntimeError(
            f"数据日期过旧：最新为 {latest_date.date()}，距今 {age_days} 天，"
            f"超过阈值 {MAX_DATA_AGE_DAYS} 天。为避免旧数据覆盖，本次不写入 JSON。"
        )


def build_records() -> list[dict]:
    series_list = []

    for key, cfg in SYMBOLS.items():
        close = fetch_from_tencent(cfg["tx"], cfg["sina"], cfg["name"])
        close.name = key
        series_list.append(close)

    df = pd.concat(series_list, axis=1, join="inner").dropna()
    df = df.sort_index()

    if len(df) < MIN_COMMON_ROWS:
        raise RuntimeError(f"两个指数对齐后仅 {len(df)} 行，数据量异常")

    if not {"cyb", "zhdh"}.issubset(df.columns):
        raise RuntimeError(f"对齐后字段异常：{list(df.columns)}")

    df["ratio"] = df["cyb"] / df["zhdh"]

    if not df["ratio"].between(0.01, 100).all():
        bad = df.loc[~df["ratio"].between(0.01, 100), ["cyb", "zhdh", "ratio"]]
        raise RuntimeError(f"比值出现异常数量级，请检查指数代码或单位：\n{bad.tail()}")

    # 全历史百分位：平均排名 / 总样本数。
    df["percentile"] = df["ratio"].rank(method="average", pct=True)

    validate_freshness(df.index.max())

    records = []
    for dt, row in df.iterrows():
        records.append(
            {
                "date": dt.strftime("%Y-%m-%d"),
                "cyb_close": float(row["cyb"]),
                "dz_close": float(row["zhdh"]),
                "ratio": float(row["ratio"]),
                "percentile": float(row["percentile"]),
            }
        )

    print(
        f"对齐完成：{len(records)} 个共同交易日，"
        f"{records[0]['date']} ~ {records[-1]['date']}，"
        f"最新比值 {records[-1]['ratio']:.6f}，"
        f"最新分位 {records[-1]['percentile']:.4f}"
    )
    return records


def write_json_atomic(records: list[dict]) -> None:
    directory = os.path.dirname(JSON_PATH)
    if directory:
        os.makedirs(directory, exist_ok=True)

    tmp_path = JSON_PATH + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(records, f, ensure_ascii=False, indent=2)
        f.write("\n")

    os.replace(tmp_path, JSON_PATH)
    print(f"已原子写入 {len(records)} 条记录到 {JSON_PATH}")


def main() -> int:
    try:
        records = build_records()
        write_json_atomic(records)
        return 0
    except Exception as exc:
        print("=" * 72)
        print("数据更新失败，保留原有 indicator.json，不写入空数据或陈旧数据。")
        print(f"错误类型：{type(exc).__name__}")
        print(f"错误信息：{exc}")
        print("=" * 72)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
#（注：内容由AI生成）
