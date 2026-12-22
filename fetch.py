#!/usr/bin/env python3
"""盘后抓 A股板块成分 + 龙虎榜 + 涨停/炸板池，输出 JSON 到 data/YYYY-MM-DD/。
数据源：东方财富公开接口。单项失败不拖垮全部，meta.json 记录每项状态。"""
import json, os, sys, time, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

CST = timezone(timedelta(hours=8))
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0.0.0 Safari/537.36"
EM_UT = "7eea3edcaed734bea9cb1952f7529531"  # 东财公开行情页 ut 参数，非密钥

def get_json(url, referer="https://quote.eastmoney.com/", retries=3):
    last = None
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Referer": referer, "Accept": "*/*"})
            with urllib.request.urlopen(req, timeout=25) as r:
                return json.loads(r.read().decode("utf-8", "replace"))
        except Exception as e:
            last = e; time.sleep(1.5 * (i + 1))
    raise RuntimeError(f"{type(last).__name__}: {last}")

def clist(fs, fields, pz=600):
    """东财 clist 分页拉全量。"""
    out, pn = [], 1
    while True:
        q = urllib.parse.urlencode({"pn": pn, "pz": pz, "po": 1, "np": 1, "fltt": 2, "invt": 2,
                                    "fid": "f3", "fs": fs, "fields": fields, "ut": EM_UT})
        d = get_json(f"https://push2.eastmoney.com/api/qt/clist/get?{q}")
        data = (d or {}).get("data") or {}
        diff = data.get("diff") or []
        if isinstance(diff, dict): diff = list(diff.values())
        out += diff
        if len(out) >= (data.get("total") or 0) or not diff: break
        pn += 1
    return out

def fetch_sectors():
    boards = []
    for kind, t in (("industry", 2), ("concept", 3)):
        for b in clist(f"m:90+t:{t}", "f12,f14,f3,f62,f104,f105,f128,f140"):
            boards.append({"code": b.get("f12"), "name": b.get("f14"), "kind": kind,
                           "pct": b.get("f3"), "main_net": b.get("f62"),
                           "up": b.get("f104"), "down": b.get("f105"),
                           "leader": b.get("f140"), "leader_code": b.get("f128")})
    def members(b):
        try:
            rows = clist(f"b:{b['code']}", "f12,f14,f2,f3,f62", pz=600)
            b["members"] = [{"code": r.get("f12"), "name": r.get("f14"), "price": r.get("f2"),
                             "pct": r.get("f3"), "main_net": r.get("f62")} for r in rows]
        except Exception as e:
            b["members"] = []; b["members_error"] = str(e)
        return b
    with ThreadPoolExecutor(max_workers=8) as ex:
        boards = list(ex.map(members, boards))
    return boards

def datacenter(report, date, page_size=500):
    out, pn = [], 1
    while True:
        q = urllib.parse.urlencode({"reportName": report, "columns": "ALL",
            "filter": f"(TRADE_DATE='{date}')", "pageNumber": pn, "pageSize": page_size,
            "sortColumns": "SECURITY_CODE", "sortTypes": "1"})
        d = get_json(f"https://datacenter-web.eastmoney.com/api/data/v1/get?{q}",
                     referer="https://data.eastmoney.com/")
        res = (d or {}).get("result") or {}
        out += res.get("data") or []
        if pn >= (res.get("pages") or 1): break
        pn += 1
    return out

def fetch_lhb(date):
    return {"stocks": datacenter("RPT_DAILYBILLBOARD_DETAILSNEW", date),
            "buy_seats": datacenter("RPT_BILLBOARD_DAILYDETAILSBUY", date),
            "sell_seats": datacenter("RPT_BILLBOARD_DAILYDETAILSSELL", date)}

def fetch_pools(date_compact):
    out = {}
    for kind, key in (("ZT", "limit_up"), ("ZB", "broken")):
        q = urllib.parse.urlencode({"ut": EM_UT, "dpt": "wz.ztzt", "Pageindex": 0,
            "pagesize": 10000, "sort": "fbt:asc", "date": date_compact})
        d = get_json(f"https://push2ex.eastmoney.com/getTopic{kind}Pool?{q}")
        data = (d or {}).get("data") or {}
        out[key] = data.get("pool") or []
        out[key + "_qdate"] = data.get("qdate")
    if not out["limit_up"]:
        raise RuntimeError(f"limit_up pool empty (rc={(d or {}).get('rc')}), 接口可能被拦或非交易日")
    return out

def main():
    now = datetime.now(CST)
    date = sys.argv[1] if len(sys.argv) > 1 else now.strftime("%Y-%m-%d")
    outdir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", date)
    os.makedirs(outdir, exist_ok=True)
    meta = {"date": date, "fetched_at": now.isoformat(), "source": "eastmoney public APIs", "items": {}}
    jobs = [("sectors", fetch_sectors, lambda v: {"boards": len(v),
                "members_total": sum(len(b["members"]) for b in v)}),
            ("lhb", lambda: fetch_lhb(date), lambda v: {k: len(x) for k, x in v.items()}),
            ("pools", lambda: fetch_pools(date.replace("-", "")),
                lambda v: {"limit_up": len(v["limit_up"]), "broken": len(v["broken"]),
                           "qdate": v.get("limit_up_qdate")})]
    ok = 0
    for name, fn, stat in jobs:
        try:
            val = fn()
            with open(os.path.join(outdir, name + ".json"), "w", encoding="utf-8") as f:
                json.dump(val, f, ensure_ascii=False)
            meta["items"][name] = {"ok": True, **stat(val)}; ok += 1
        except Exception as e:
            meta["items"][name] = {"ok": False, "error": str(e)}
        print(name, meta["items"][name], flush=True)
    with open(os.path.join(outdir, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
    # latest 指针
    with open(os.path.join(os.path.dirname(outdir), "latest.json"), "w", encoding="utf-8") as f:
        json.dump({"date": date, "fetched_at": meta["fetched_at"]}, f)
    print("OK items:", ok, "/3")
    return 0 if ok else 1

if __name__ == "__main__":
    sys.exit(main())
