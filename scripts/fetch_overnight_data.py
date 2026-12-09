#!/usr/bin/env python3
"""
Daily Market Briefing Quotes Fetcher Helper Script (Indices + US & TW Tickers).
Dynamically loads US and TW stock tickers from tickers.json (Single Source of Truth)
and fetches real stock quotes, volume, and 3 major indices (^IXIC, ^SOX, ^TWII)
using standard Python library (urllib).

High-Performance Hybrid Engine:
- US Tickers: Sina US Quotes Batch API (Zero 429 errors, millisecond response)
- TW Tickers & Major Indices: Yahoo v8 Chart API

Usage:
    python3 scripts/fetch_overnight_data.py --market all --compact --output -
    python3 scripts/fetch_overnight_data.py --market all --output -
    python3 scripts/fetch_overnight_data.py --output overnight_summary.json
"""

import argparse
import concurrent.futures
import datetime
import json
import os
import sys
import time
import urllib.parse
import urllib.request

try:
    from zoneinfo import ZoneInfo
except ImportError:
    ZoneInfo = None

MAJOR_INDICES = [
    {"symbol": "^IXIC", "name": "NASDAQ Composite", "name_cn": "纳斯达克综合指数", "market": "US"},
    {"symbol": "^SOX", "name": "PHLX Semiconductor Index", "name_cn": "费城半导体指数 (SOX)", "market": "US"},
    {"symbol": "^TWII", "name": "TAIEX", "name_cn": "台湾加权指数 (TAIEX)", "market": "TW"},
]


def resolve_timezone(tz_name):
    if ZoneInfo is not None:
        try:
            return ZoneInfo(tz_name), tz_name
        except Exception:
            pass
    if tz_name in ("Asia/Shanghai", "Asia/Chongqing", "PRC", "CST"):
        return datetime.timezone(datetime.timedelta(hours=8)), "UTC+08:00"
    if tz_name.upper() == "UTC":
        return datetime.timezone.utc, "UTC"
    local_tz = datetime.datetime.now().astimezone().tzinfo or datetime.timezone.utc
    return local_tz, str(local_tz)


def parse_args():
    parser = argparse.ArgumentParser(
        description="Fetch daily market quotes, volume & 3 major indices for US & TW AI hardware tickers."
    )
    parser.add_argument(
        "--market",
        choices=["all", "us", "tw"],
        default="all",
        help="Filter by specific market (default: all)",
    )
    parser.add_argument(
        "--output",
        default="overnight_summary.json",
        help="Output JSON filename (use '-' for stdout)",
    )
    parser.add_argument(
        "--registry",
        default="tickers.json",
        help="Path to tickers.json registry file",
    )
    parser.add_argument(
        "--tz",
        default="Asia/Shanghai",
        help="IANA timezone for fetch_date (default: Asia/Shanghai)",
    )
    parser.add_argument(
        "--compact",
        action="store_true",
        help="Emit compact output (concise per-ticker fields, avoids terminal truncation)",
    )
    parser.add_argument(
        "--no-indices",
        action="store_true",
        help="Skip fetching the 3 major market indices (^IXIC, ^SOX, ^TWII)",
    )
    return parser.parse_args()


def load_tickers_from_json(json_path="tickers.json"):
    """Loads US and TW tickers from the Single Source of Truth tickers.json file."""
    if not os.path.exists(json_path):
        script_dir = os.path.dirname(os.path.abspath(__file__))
        json_path = os.path.join(os.path.dirname(script_dir), json_path)

    try:
        with open(json_path, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data.get("tickers", {})
    except Exception as e:
        print(f"[Error] Failed to load tickers registry from {json_path}: {e}", file=sys.stderr)
        return {}


def format_volume_str(vol, market):
    """Formats raw volume numbers into human-readable strings (e.g. 105.67M for US, 1.99万张 for TW)."""
    if not vol:
        return "N/A"
    try:
        vol = float(vol)
        if market == "US":
            if vol >= 1e6:
                return f"{vol / 1e6:.2f}M"
            elif vol >= 1e3:
                return f"{vol / 1e3:.1f}K"
            return str(int(vol))
        elif market == "TW":
            lots = vol / 1000.0
            if lots >= 10000:
                return f"{lots / 10000.0:.2f}万张"
            elif lots >= 1:
                return f"{int(lots)}张"
            return f"{int(vol)}股"
    except Exception:
        pass
    return str(vol)


def fetch_us_quotes_sina_batch(us_tickers):
    """Fetches US quotes via Sina US Batch API (fast, reliable, zero 429 rate limit)."""
    timestamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if not us_tickers:
        return []

    gb_syms = [f"gb_{t['symbol'].lower()}" for t in us_tickers]
    api_url = f"http://hq.sinajs.cn/list={','.join(gb_syms)}"
    headers = {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36",
        "Referer": "https://finance.sina.com.cn",
    }

    quotes_map = {}
    for attempt in range(3):
        try:
            req = urllib.request.Request(api_url, headers=headers)
            with urllib.request.urlopen(req, timeout=8) as response:
                if response.status == 200:
                    text = response.read().decode("gbk", errors="ignore")
                    for line in text.strip().split("\n"):
                        if "=" in line and '"' in line:
                            sym_raw = line.split("=")[0].replace("var hq_str_gb_", "").upper()
                            fields = line.split("=")[1].strip(' ";\n\r').split(",")
                            if len(fields) >= 27:
                                cp = float(fields[1]) if fields[1] else None
                                ch_pct = float(fields[2]) if fields[2] else None
                                vol = float(fields[10]) if fields[10] else None
                                pp = float(fields[26]) if fields[26] else None

                                quotes_map[sym_raw] = {
                                    "close_price": round(cp, 2) if cp else None,
                                    "prev_close": round(pp, 2) if pp else None,
                                    "pct_change_pct": round(ch_pct, 2) if ch_pct is not None else None,
                                    "volume_raw": vol,
                                    "volume_str": format_volume_str(vol, "US"),
                                }
                    break
        except Exception as e:
            if attempt == 2:
                print(f"[Warning] Sina US Batch fetch error: {e}", file=sys.stderr)
            time.sleep(1)

    formatted = []
    for t in us_tickers:
        sym = t["symbol"]
        info = quotes_map.get(sym.upper(), {})
        cp = info.get("close_price")
        pp = info.get("prev_close")
        pct = info.get("pct_change_pct")
        vol_str = info.get("volume_str", "N/A")

        status = "exact_physical_quote" if cp is not None else "api_fetch_failed"
        formatted.append(
            {
                "symbol": sym,
                "full_symbol": t.get("full_symbol", f"{sym}.US"),
                "name": t["name"],
                "name_cn": t.get("name_cn", t["name"]),
                "market": "US",
                "sector": t.get("sector", ""),
                "sector_cn": t.get("sector_cn", ""),
                "close_price": cp,
                "prev_close": pp,
                "pct_change_pct": pct,
                "volume_raw": info.get("volume_raw"),
                "volume_str": vol_str,
                "timestamp": timestamp,
                "source": "Sina US Batch API Engine",
                "status": status,
            }
        )
    return formatted


def fetch_yahoo_v8_chart(yahoo_symbol, timeout=6):
    """Fetches regularMarketPrice, previousClose, and regularMarketVolume from Yahoo v8 Chart API."""
    headers = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)"}
    encoded = urllib.parse.quote(yahoo_symbol, safe="")
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{encoded}?interval=1d"

    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as response:
                if response.status == 200:
                    data = json.loads(response.read().decode("utf-8"))
                    result_list = data.get("chart", {}).get("result", [])
                    if result_list:
                        meta = result_list[0].get("meta", {})
                        close_p = meta.get("regularMarketPrice")
                        prev_p = meta.get("chartPreviousClose") or meta.get("previousClose")
                        raw_vol = meta.get("regularMarketVolume")
                        if close_p is not None and prev_p is not None and prev_p > 0:
                            close_r = round(float(close_p), 2)
                            prev_r = round(float(prev_p), 2)
                            pts_r = round(close_r - prev_r, 2)
                            pct_r = round(((close_r - prev_r) / prev_r) * 100, 2)
                            return close_r, prev_r, pts_r, pct_r, raw_vol, "exact_physical_quote"
        except Exception:
            if attempt < 2:
                time.sleep(0.8)
    return None, None, None, None, None, "api_fetch_failed"


def fetch_single_tw_quote(t):
    """Fetches single TW stock quote using the exact full_symbol from tickers.json."""
    sym = t["symbol"]
    full_sym = t.get("full_symbol", f"{sym}.TW")
    timestamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    close_p, prev_p, _pts, pct_p, raw_vol, status = fetch_yahoo_v8_chart(full_sym)
    vol_str = format_volume_str(raw_vol, "TW") if status == "exact_physical_quote" else "N/A"

    return {
        "symbol": sym,
        "full_symbol": full_sym,
        "name": t["name"],
        "name_cn": t.get("name_cn", t["name"]),
        "market": "TW",
        "sector": t.get("sector", ""),
        "sector_cn": t.get("sector_cn", ""),
        "close_price": close_p,
        "prev_close": prev_p,
        "pct_change_pct": pct_p,
        "volume_raw": raw_vol,
        "volume_str": vol_str,
        "timestamp": timestamp,
        "source": "Yahoo v8 TW Engine",
        "status": status,
    }


def fetch_single_index(idx):
    """Fetches a major market index via Yahoo v8 Chart API."""
    timestamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    close_p, prev_p, pts_p, pct_p, _raw_vol, status = fetch_yahoo_v8_chart(idx["symbol"])
    return {
        "symbol": idx["symbol"],
        "name": idx["name"],
        "name_cn": idx["name_cn"],
        "market": idx["market"],
        "close_price": close_p,
        "prev_close": prev_p,
        "points_change": pts_p,
        "pct_change_pct": pct_p,
        "timestamp": timestamp,
        "source": "Yahoo v8 Index Engine",
        "status": status,
    }


def format_compact_payload(results):
    """Builds a compact, single-read-friendly JSON payload avoiding terminal truncation."""
    def compact_quote(q):
        item = {
            "sym": q["full_symbol"],
            "name_cn": q["name_cn"],
            "name": q["name"],
            "close": q["close_price"],
            "pct": q["pct_change_pct"],
            "vol": q["volume_str"],
        }
        if q["status"] != "exact_physical_quote":
            item["status"] = q["status"]
        return item

    def compact_index(idx):
        item = {
            "sym": idx["symbol"],
            "name_cn": idx["name_cn"],
            "close": idx["close_price"],
            "pts": idx["points_change"],
            "pct": idx["pct_change_pct"],
        }
        if idx["status"] != "exact_physical_quote":
            item["status"] = idx["status"]
        return item

    payload = {
        "fetch_date": results["fetch_date"],
        "timezone": results["timezone"],
        "weekday": results["weekday"],
        "day_of_month": results["day_of_month"],
        "counts": results["counts"],
        "indices": [compact_index(i) for i in results.get("indices", [])],
        "us": [compact_quote(q) for q in results["quotes"]["us"]],
        "tw": [compact_quote(q) for q in results["quotes"]["tw"]],
    }
    # Format each item on one compact line for maximal readability & minimal line count
    lines = ["{"]
    for k in ("fetch_date", "timezone", "weekday", "day_of_month", "counts"):
        lines.append(f'  "{k}": {json.dumps(payload[k], ensure_ascii=False)},')
    for idx_k, k in enumerate(("indices", "us", "tw")):
        comma = "," if idx_k < 2 else ""
        arr = payload[k]
        if not arr:
            lines.append(f'  "{k}": []{comma}')
        else:
            lines.append(f'  "{k}": [')
            for i, row in enumerate(arr):
                row_comma = "," if i < len(arr) - 1 else ""
                lines.append(f"    {json.dumps(row, ensure_ascii=False)}{row_comma}")
            lines.append(f"  ]{comma}")
    lines.append("}")
    return "\n".join(lines)


def main():
    args = parse_args()
    tz, tz_label = resolve_timezone(args.tz)
    now_local = datetime.datetime.now(datetime.timezone.utc).astimezone(tz)

    print(
        f"[{now_local.isoformat()}] Fetching daily market quotes, volume & indices (Market: {args.market})...",
        file=sys.stderr,
    )
    ticker_registry = load_tickers_from_json(args.registry)

    us_tickers = ticker_registry.get("us", []) if args.market in ["all", "us"] else []
    tw_tickers = ticker_registry.get("tw", []) if args.market in ["all", "tw"] else []

    if args.no_indices:
        target_indices = []
    elif args.market == "us":
        target_indices = [i for i in MAJOR_INDICES if i["market"] == "US"]
    elif args.market == "tw":
        target_indices = [i for i in MAJOR_INDICES if i["market"] == "TW"]
    else:
        target_indices = list(MAJOR_INDICES)

    # 1. Fetch US batch, TW quotes (bounded concurrency), and major indices concurrently
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        us_future = pool.submit(fetch_us_quotes_sina_batch, us_tickers)
        idx_futures = [pool.submit(fetch_single_index, idx) for idx in target_indices]
        tw_futures = [pool.submit(fetch_single_tw_quote, t) for t in tw_tickers]

        us_quotes = us_future.result()
        index_quotes = [f.result() for f in idx_futures]
        tw_quotes = [f.result() for f in tw_futures]

    us_exact = sum(1 for q in us_quotes if q["close_price"] is not None)
    tw_exact = sum(1 for q in tw_quotes if q["close_price"] is not None)
    idx_exact = sum(1 for q in index_quotes if q["close_price"] is not None)

    results = {
        "fetch_date": now_local.strftime("%Y-%m-%d"),
        "timezone": tz_label,
        "weekday": now_local.strftime("%A"),
        "day_of_month": now_local.day,
        "market_filter": args.market,
        "status": "success",
        "single_source_of_truth": args.registry,
        "engine": "Hybrid Sina US & Yahoo TW/Index Engine",
        "counts": {
            "indices_total": len(index_quotes),
            "indices_exact_fetched": idx_exact,
            "us_total": len(us_quotes),
            "us_exact_fetched": us_exact,
            "tw_total": len(tw_quotes),
            "tw_exact_fetched": tw_exact,
            "total_quotes": len(us_quotes) + len(tw_quotes),
        },
        "indices": index_quotes,
        "quotes": {
            "us": us_quotes,
            "tw": tw_quotes,
        },
    }

    output_text = (
        format_compact_payload(results)
        if args.compact
        else json.dumps(results, ensure_ascii=False, indent=2)
    )

    if args.output == "-":
        print(output_text)
    else:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(output_text + "\n")
        print(
            f"Successfully processed {idx_exact}/{len(index_quotes)} indices, "
            f"{us_exact}/{len(us_quotes)} US quotes, and {tw_exact}/{len(tw_quotes)} TW quotes.",
            file=sys.stderr,
        )
        print(f"Data summary saved to {args.output}", file=sys.stderr)


if __name__ == "__main__":
    main()
