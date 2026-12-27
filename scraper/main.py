"""每天執行一次：抓 8 個網站 → 判斷門檻 → 記錄第一次看到的日期 → 輸出網頁用的資料。

用法：
    python scraper/main.py                       # 全部網站
    python scraper/main.py --sites jobu,macauhr  # 只跑指定網站
    python scraper/main.py --max-details 20      # 每個網站最多讀 20 則新詳細頁（測試用）
"""
import argparse
import hashlib
import importlib
import json
import os
import re
import sys
import threading
import time
import traceback
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

from common import Http, num, refine_type, salary_text  # noqa: E402
from requirements import EDU_LEVELS, LANGS, parse, requirement_lines  # noqa: E402

SITES = ["jobu", "macauhr", "sendcv", "macaujobfinder", "hellojobs", "jobwonders", "job853", "jobscall"]
STATE_PATH = os.path.join(ROOT, "data", "state.json")
OUT_DIR = os.path.join(ROOT, "site", "data")
MACAU = timezone(timedelta(hours=8))

KEEP_INACTIVE_DAYS = 2      # 網站上消失超過這天數，就不再顯示
FORGET_JOB_DAYS = 30        # 消失超過這天數，從記錄刪掉詳細資料（但「看過」的記錄永久保留）
MAX_DETAIL_FAILS = 3
REAPPEAR_DAYS = 30          # 同公司同職稱下架超過這天數又出現，算新招聘（一直掛著的頑固招聘照樣沿用舊日期）

lock = threading.Lock()


def today():
    return datetime.now(MACAU).strftime("%Y-%m-%d")


def days_between(a, b):
    return (datetime.strptime(b, "%Y-%m-%d") - datetime.strptime(a, "%Y-%m-%d")).days


# ---------- 去重用的 key ----------
STRIP = re.compile(
    r"一人有限公司|股份有限公司|有限公司|有限責任公司|股份|company|limited|ltd\.?|co\.?|inc\.?|"
    r"[(（]\s*澳門\s*[)）]|[(（]\s*macau\s*[)）]|macau branch|澳門分行",
    re.I,
)


def norm(s):
    s = STRIP.sub("", (s or "").lower())
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]", "", s)


def make_key(source, company, title):
    c, t = norm(company), norm(title)
    if not c or c.startswith("某"):
        return f"{source}|{c}|{t}"  # 匿名公司：只在同一網站內合併
    return f"{c}|{t}"


def short_hash(s):
    return hashlib.sha1(s.encode("utf-8")).hexdigest()[:12]


# ---------- 狀態檔 ----------
def load_state():
    if os.path.exists(STATE_PATH):
        with open(STATE_PATH, encoding="utf-8") as f:
            st = json.load(f)
    else:
        st = {}
    st.setdefault("keys", {})
    st.setdefault("jobs", {})
    st.setdefault("pending", {})
    st.setdefault("sites", {})
    if "klast" not in st:
        # 每個「公司＋職稱」最後一次在網站上看到的日子。舊資料沒有，從現有招聘推算
        st["klast"] = {}
        for job in st["jobs"].values():
            k = job.get("key")
            if k and job.get("last", "") > st["klast"].get(k, ""):
                st["klast"][k] = job["last"]
        for k, first in st["keys"].items():
            st["klast"].setdefault(k, first)
    return st


def dump_lines(obj, f, indent=""):
    """一個項目一行，方便 git 只記錄有變動的行。"""
    items = sorted(obj.items())
    f.write("{\n")
    for i, (k, v) in enumerate(items):
        f.write(f"{indent} {json.dumps(k, ensure_ascii=False)}: {json.dumps(v, ensure_ascii=False, sort_keys=True)}")
        f.write(",\n" if i < len(items) - 1 else "\n")
    f.write(indent + "}")


def save_state(st):
    os.makedirs(os.path.dirname(STATE_PATH), exist_ok=True)
    tmp = STATE_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write("{\n")
        names = ["keys", "klast", "jobs", "pending", "sites"]
        for i, name in enumerate(names):
            f.write(f' "{name}": ')
            dump_lines(st[name], f, " ")
            f.write(",\n" if i < len(names) - 1 else "\n")
        f.write("}\n")
    os.replace(tmp, STATE_PATH)


# ---------- 一則招聘整理成要存的格式 ----------
def finalize(st, site, rec, day):
    uid = f"{site}:{rec['id']}"
    text = rec.get("text") or ""
    multi = bool(rec.get("multi"))
    no_text = bool(rec.get("no_text")) or (not text.strip() and not rec.get("fields"))
    req = {} if (multi or no_text) else parse(text, rec.get("fields"))
    key = make_key(site, rec.get("company"), rec.get("title"))
    discovered = st["pending"].pop(uid, {}).get("found", day)
    first = st["keys"].get(key)
    last = st["klast"].get(key)
    if first is None or discovered < first or (last and days_between(last, discovered) > REAPPEAR_DAYS):
        st["keys"][key] = first = discovered
    if (st["klast"].get(key) or "") < day:
        st["klast"][key] = day
    st["jobs"][uid] = {
        "site": site,
        "url": rec.get("url"),
        "title": rec.get("title") or "",
        "company": rec.get("company") or "",
        "key": key,
        "first": first,
        "last": day,
        "type": refine_type(rec.get("type"), rec.get("title"), rec.get("company"), text or rec.get("summary"), rec.get("sal_text")),
        "loc": rec.get("loc") or "",
        "sal": rec.get("sal_text") or "",
        "sm": rec.get("sal_lo"),
        "sx": rec.get("sal_hi"),
        "req": req,
        "q": requirement_lines(text, 200) if text else "",
        "sum": (rec.get("summary") or "")[:100],
        "multi": multi,
        "nt": no_text,
        "tags": rec.get("tags") or [],
        "warn": rec.get("warn") or "",
    }


# ---------- 跑一個網站 ----------
def run_site(st, mod_name, deadline, max_details, day, log):
    mod = importlib.import_module("sites." + mod_name)
    site = mod.NAME
    http = Http(delay=mod.DELAY, block_wait=getattr(mod, "BLOCK_WAIT", 0), no_cookies=getattr(mod, "NO_COOKIES", False))
    t0 = time.time()
    try:
        listed = mod.list_jobs(http)
    except Exception as e:
        log(f"[{site}] 列表失敗：{e}")
        with lock:
            st["sites"].setdefault(site, {})["error"] = f"{day} 列表失敗：{str(e)[:200]}"
        return

    todo = []
    with lock:
        for rec in listed:
            uid = f"{site}:{rec['id']}"
            job = st["jobs"].get(uid)
            if job:
                job["last"] = day
                if job.get("key") and (st["klast"].get(job["key"]) or "") < day:
                    st["klast"][job["key"]] = day
            else:
                p = st["pending"].setdefault(uid, {"found": day, "fails": 0})
                p["seen"] = day
                todo.append(rec)
    log(f"[{site}] 列表 {len(listed)} 則，新的 {len(todo)} 則，請求 {http.count} 次，{time.time() - t0:.0f} 秒")

    done = fails = 0
    for rec in todo:
        if time.time() > deadline or (max_details is not None and done >= max_details):
            log(f"[{site}] 時間或數量到上限，剩下 {len(todo) - done - fails} 則明天繼續")
            break
        uid = f"{site}:{rec['id']}"
        if rec.get("needs_detail"):
            try:
                mod.detail(http, rec)
            except Exception as e:
                fails += 1
                with lock:
                    p = st["pending"].get(uid, {})
                    p["fails"] = p.get("fails", 0) + 1
                    give_up = p["fails"] >= MAX_DETAIL_FAILS and rec.get("title")
                if not give_up:
                    if fails <= 3:
                        log(f"[{site}] 詳細頁失敗 {rec.get('url')}：{e}")
                    continue
                rec["no_text"] = True  # 試了好幾天都失敗：只用列表上的資料
        with lock:
            finalize(st, site, rec, day)
        done += 1
    with lock:
        info = st["sites"].setdefault(site, {})
        info["ok"] = day
        info["listed"] = len(listed)
        info.pop("error", None)
        if fails:
            info["detail_fails"] = fails
        else:
            info.pop("detail_fails", None)
    log(f"[{site}] 完成：新增 {done} 則，失敗 {fails} 則，共請求 {http.count} 次，{time.time() - t0:.0f} 秒")


# ---------- 輸出網頁用資料 ----------
def publish(st, day):
    os.makedirs(OUT_DIR, exist_ok=True)
    groups = {}
    for uid, j in st["jobs"].items():
        ok = st["sites"].get(j["site"], {}).get("ok")
        if not ok or days_between(j["last"], ok) > KEEP_INACTIVE_DAYS:
            continue  # 已經從網站上消失
        groups.setdefault(j["key"], []).append(j)

    out = []
    for key, js in groups.items():
        # 門檻資料最多的那則當主要資料
        js.sort(key=lambda j: (-len(j["req"]), j["nt"], j["site"]))
        m = js[0]
        rec = {
            "k": short_hash(key),
            "t": m["title"],
            "c": m["company"],
            "d": min(j["first"] for j in js),
            "src": [[j["site"], j["url"]] for j in js],
        }
        for f, v in [("ty", m["type"]), ("loc", m["loc"]), ("sal", m["sal"]), ("q", m["q"]), ("s", m["sum"])]:
            if v:
                rec[f] = v
        sm = next((j["sm"] for j in js if j.get("sm")), None)
        sx = next((j["sx"] for j in js if j.get("sx")), None)
        if sm:
            rec["sm"] = sm
        if sx:
            rec["sx"] = sx
        if m["req"]:
            rec["r"] = m["req"]
        if m["multi"]:
            rec["multi"] = 1
        if m["nt"] and not m["req"]:
            rec["nt"] = 1
        if m.get("tags"):
            rec["tg"] = m["tags"][:6]
        warn = next((j.get("warn") for j in js if j.get("warn")), "")
        if warn:
            rec["w"] = warn
        out.append(rec)
    out.sort(key=lambda r: (r["d"], r["t"]), reverse=True)

    with open(os.path.join(OUT_DIR, "jobs.json"), "w", encoding="utf-8") as f:
        f.write("[\n")
        for i, r in enumerate(out):
            f.write(json.dumps(r, ensure_ascii=False, separators=(",", ":")))
            f.write(",\n" if i < len(out) - 1 else "\n")
        f.write("]\n")

    with open(os.path.join(ROOT, "config", "certs.json"), encoding="utf-8") as f:
        certs = [c["name"] for c in json.load(f)["certs"]]
    with open(os.path.join(ROOT, "config", "majors.json"), encoding="utf-8") as f:
        majors = [m["name"] for m in json.load(f)["majors"]]
    sources = []
    for name in sorted(st["sites"]):
        info = st["sites"][name]
        sources.append({"name": name, "ok": info.get("ok"), "listed": info.get("listed"), "error": info.get("error")})
    meta = {
        "updated": datetime.now(MACAU).strftime("%Y-%m-%d %H:%M"),
        "today": day,
        "count": len(out),
        "sources": sources,
        "certs": certs,
        "majors": majors,
        "langs": LANGS,
        "edu": EDU_LEVELS,
    }
    with open(os.path.join(OUT_DIR, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
    return len(out)


def cleanup(st, day):
    for uid in list(st["jobs"]):
        if days_between(st["jobs"][uid]["last"], day) > FORGET_JOB_DAYS:
            del st["jobs"][uid]
    for uid in list(st["pending"]):
        if days_between(st["pending"][uid].get("seen", st["pending"][uid]["found"]), day) > FORGET_JOB_DAYS:
            del st["pending"][uid]


def reparse(st):
    """規則改了之後，用已存的要求句子重新判斷現有招聘，不必重新抓。
    存下來的只有部分要求句子，不是全文，也沒有網站欄位，所以只補上原本沒判斷出來的項目，
    已經有的判斷不動。"""
    changed = 0
    for job in st["jobs"].values():
        before = json.dumps(job, sort_keys=True, ensure_ascii=False)
        # 誤標成時薪／日薪的月薪
        m = re.match(r"MOP ([\d,]+)(?:–([\d,]+))?/(小時|日)$", job.get("sal") or "")
        if m:
            lo, hi = num(m.group(1)), num(m.group(2))
            if (m.group(3) == "小時" and (lo or 0) > 500) or (m.group(3) == "日" and (lo or 0) > 3000):
                job["sm"], job["sx"] = int(lo), (int(hi) if hi and hi >= lo else None)
                job["sal"] = salary_text(job["sm"], job["sx"])
        if not job.get("multi") and not job.get("nt") and job.get("q"):
            old, new = job.get("req") or {}, parse(job["q"])
            merged = dict(old)
            for k, v in new.items():
                # 原本誤判成「優先」、新規則判斷是硬性的（例如「…者優先【學歷要求】高等教育」黏在一起），改用新的
                if k == "edu" and k in old and old[k][1] == 0 and v[1] == 1:
                    merged[k] = v
                merged.setdefault(k, v)
            # 鬆審查用的標記：主修要求寬不寬、經驗是否沒寫年數。
            # 已存句子可能不完整，只在新判斷涵蓋原本所有硬性主修時才標「寬」
            hard_majors = {m for m, h in (old.get("major") or {}).items() if h}
            if new.get("mb") and hard_majors and hard_majors <= set(new.get("major") or {}):
                merged["mb"] = 1
            if old.get("exp") and new.get("exp") == old["exp"][:2] + [1]:
                merged["exp"] = new["exp"]
            job["req"] = merged
        # 這兩個網站的「其他」是從內文猜的，舊規則太寬鬆（international 會被當成實習），重新判斷
        if job.get("site") in ("hello-jobs.com", "jobscall.me") and job.get("type") == "其他":
            job["type"] = ""
        job["type"] = refine_type(job.get("type"), job.get("title"), job.get("company"),
                                  " ".join(x for x in (job.get("q"), job.get("sum")) if x), job.get("sal"))
        if json.dumps(job, sort_keys=True, ensure_ascii=False) != before:
            changed += 1
    return changed


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sites", default=",".join(SITES))
    ap.add_argument("--max-details", type=int, default=None)
    ap.add_argument("--max-minutes", type=float, default=float(os.environ.get("MAX_MINUTES", 300)))
    ap.add_argument("--publish-only", action="store_true")
    ap.add_argument("--reparse", action="store_true", help="用新規則重新判斷已存的招聘，然後發佈（不抓網站）")
    args = ap.parse_args()

    day = today()
    st = load_state()
    deadline = time.time() + args.max_minutes * 60

    def log(msg):
        with lock:
            print(f"{datetime.now(MACAU).strftime('%H:%M:%S')} {msg}", flush=True)

    if args.reparse:
        print(f"重新判斷：{reparse(st)} 則有變動")
        save_state(st)
    elif not args.publish_only:
        threads = []
        for name in args.sites.split(","):
            name = name.strip()
            if name not in SITES:
                print(f"不認識的網站：{name}")
                continue
            t = threading.Thread(target=lambda n=name: _safe(run_site, st, n, deadline, args.max_details, day, log))
            t.start()
            threads.append(t)
        # 中途每 10 分鐘存一次，萬一被中斷也不會全部白做
        while any(t.is_alive() for t in threads):
            for t in threads:
                t.join(timeout=600)
                with lock:
                    save_state(st)
        cleanup(st, day)
        save_state(st)
    n = publish(st, day)
    log(f"完成：網頁上共有 {n} 則招聘")


def _safe(fn, *a):
    try:
        fn(*a)
    except Exception:
        traceback.print_exc()


if __name__ == "__main__":
    main()
