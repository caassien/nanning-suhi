"""多源数据整合：按 grid_id (+ date) 合并，统计匹配情况。

输出:
  data/integrated.parquet   整合后的宽表（若 parquet 不可用则落 csv）
  docs/integration_report.json  匹配统计

关键设计：
  - 静态源（landcover / dem）按 grid_id 一对多 -> 多对一
  - 动态源（modis / weather / air / landsat）按 grid_id + date
  - MODIS 有 platform 维度，是样本的主骨架
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd

from common import DATA, DOCS


def load(name):
    p = DATA / f"{name}.csv"
    if not p.exists():
        print(f"  [跳过] {name}.csv 不存在")
        return None
    df = pd.read_csv(p)
    print(f"  [读入] {name}: {len(df)} 行 x {len(df.columns)} 列")
    return df


def main():
    print("=" * 78)
    print("多源数据整合")
    print("=" * 78)

    modis = load("modis_lst")
    if modis is None:
        raise SystemExit("缺少 modis_lst.csv，这是主骨架表，必须先采集")

    stats = {"base": {"source": "modis_lst", "rows": len(modis)}}

    # 主骨架：MODIS。按 (grid_id, date, platform) 去重
    before = len(modis)
    modis = modis.drop_duplicates(subset=["grid_id", "date", "platform"])
    stats["base"]["duplicates_removed"] = before - len(modis)
    print(f"  MODIS 去重: {before} -> {len(modis)}")

    merged = modis.copy()
    merge_log = []

    # 静态源：按 grid_id
    for name, how in [("landcover", "static"), ("dem", "static")]:
        df = load(name)
        if df is None:
            continue
        n_before = len(merged)
        merged = merged.merge(df, on="grid_id", how="left", suffixes=("", f"_{name}"))
        matched = merged[merged.columns[0]].notna().sum()
        unmatched = merged[df.columns[1:]].isna().all(axis=1).sum()
        merge_log.append({
            "source": name,
            "join_keys": ["grid_id"],
            "rows_before": n_before,
            "rows_after": len(merged),
            "row_inflation": len(merged) - n_before,
            "unmatched_rows": int(unmatched),
        })
        print(f"  合并 {name}: {n_before} -> {len(merged)} 行，"
              f"未匹配 {int(unmatched)}")

    # 动态源：按 grid_id + date
    for name in ["weather", "air_quality", "landsat"]:
        df = load(name)
        if df is None:
            continue
        cols = [c for c in df.columns if c not in ("lon", "lat")]
        sub = df[cols].drop_duplicates(subset=["grid_id", "date"])

        # 气象/空气是按抽样点采集的（为了控制请求量），格点集合比主表稀疏。
        # 若直接按 grid_id 合并，绝大多数主表样本会匹配不上。
        # 处理方式：先按 grid_id 精确匹配；未匹配的部分用"同日最近采样点"补。
        n_before = len(merged)
        probe_src = next((c for c in sub.columns
                          if c not in ("grid_id", "date")), None)

        merged = merged.merge(sub, on=["grid_id", "date"], how="left",
                              suffixes=("", f"_{name}"))
        exact_miss = int(merged[probe_src].isna().sum()) if probe_src else 0
        filled = 0

        if exact_miss and exact_miss > 0.5 * len(merged):
            # 完全匹配不上：该源是稀疏抽样，改用经纬度就近匹配
            coord_src = df.drop_duplicates("grid_id")[["grid_id", "lon", "lat"]]
            src_pts = coord_src.to_dict("records")
            # 主表每个格点的坐标
            main_pts = (merged[["grid_id", "lon", "lat"]]
                        .drop_duplicates("grid_id").to_dict("records"))
            nearest = {}
            for mp in main_pts:
                best, bd = None, 1e9
                for sp in src_pts:
                    d = (mp["lon"] - sp["lon"]) ** 2 + (mp["lat"] - sp["lat"]) ** 2
                    if d < bd:
                        bd, best = d, sp["grid_id"]
                nearest[mp["grid_id"]] = best
            mapping = pd.Series(nearest, name="src_grid")
            work = merged.drop(columns=[c for c in sub.columns
                                        if c not in ("grid_id", "date")])
            work["src_grid"] = work["grid_id"].map(mapping)
            add = sub.rename(columns={"grid_id": "src_grid"})
            merged = work.merge(add, on=["src_grid", "date"], how="left")
            merged = merged.drop(columns=["src_grid"])
            filled = int(merged[probe_src].notna().sum()) if probe_src else 0
            unmatched = int(merged[probe_src].isna().sum()) if probe_src else 0
            print(f"  {name}: 精确匹配 0 条，改用经纬度就近匹配，填充 {filled} 条")
        else:
            unmatched = exact_miss
        merge_log.append({
            "source": name,
            "join_keys": ["grid_id", "date"],
            "rows_before": n_before,
            "rows_after": len(merged),
            "row_inflation": len(merged) - n_before,
            "unmatched_rows": unmatched,
        })
        print(f"  合并 {name}: {n_before} -> {len(merged)} 行，"
              f"未匹配 {unmatched}（按 {probe_src} 判定）")

    stats["merges"] = merge_log
    stats["final"] = {
        "rows": len(merged),
        "columns": len(merged.columns),
        "fields": list(merged.columns),
    }

    # 检查合并后是否重复生成样本
    key = ["grid_id", "date", "platform"]
    dup = int(merged.duplicated(subset=key).sum())
    stats["final"]["duplicate_key_rows"] = dup
    print(f"\n合并后总行数 {len(merged)}，按 {key} 重复 {dup} 条")

    # 一条整合样本的溯源：取目标列与各源字段都非空的第一条
    lst_col = "lst_day_c" if "lst_day_c" in merged.columns else "lst_night_c"
    probe_cols = [c for c in ["elev_mean", "lc_built_frac", "temperature_2m_max"]
                  if c in merged.columns]
    ok = merged.dropna(subset=[lst_col] + probe_cols)
    if len(ok):
        sample = ok.iloc[0]
        stats["sample_trace"] = {
            "grid_id": sample["grid_id"],
            "date": str(sample["date"]),
            "platform": sample.get("platform"),
            "values": {c: (None if pd.isna(sample[c]) else
                           (sample[c].item() if hasattr(sample[c], "item")
                            else sample[c]))
                       for c in merged.columns},
        }
        print(f"\n溯源样本: {sample['grid_id']} / {sample['date']} / "
              f"{sample.get('platform')}")

    # 落盘
    out_parquet = DATA / "integrated.parquet"
    try:
        merged.to_parquet(out_parquet, index=False)
        print(f"写入 {out_parquet}")
        stats["output"] = str(out_parquet)
    except Exception as exc:  # noqa: BLE001
        out_csv = DATA / "integrated.csv"
        merged.to_csv(out_csv, index=False)
        print(f"parquet 不可用（{type(exc).__name__}），改存 {out_csv}")
        stats["output"] = str(out_csv)

    rep = DOCS / "integration_report.json"
    rep.write_text(json.dumps(stats, ensure_ascii=False, indent=2,
                              default=str), encoding="utf-8")
    print(f"整合报告写入 {rep}")


if __name__ == "__main__":
    main()