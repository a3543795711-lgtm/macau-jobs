"""jobu.pro：有公開的資料介面。網站的 robots.txt 要求每次請求間隔 5 秒。"""
import re

from common import html_to_text, job_type, monthly, salary_text

NAME = "jobu.pro"
DELAY = 5
API = "https://www.jobu.pro/api/v1/positions"
PAGE = 200


def _fields(it):
    f = {}
    edu = it.get("educationName") or ""
    if edu and "不限" not in edu:
        f["edu"] = edu.replace("及以上", "")
    exp = it.get("experienceName") or ""
    m = re.match(r"(\d+)", exp)
    if m and int(m.group(1)) > 0:
        f["exp"] = m.group(1) + "年"
    return f


def list_jobs(http):
    out, skip, total = [], 0, None
    while total is None or skip < total:
        d = http.json(f"{API}/getPage?skipCount={skip}&maxResultCount={PAGE}&expired=false&lang=zh_TW")["result"]
        total = int(d["totalCount"])
        items = d["items"]
        if not items:
            break
        for it in items:
            lo, hi = (None, None)
            unit = it.get("salaryType") or ""
            if unit in ("MONTH", "YEAR"):
                lo, hi = monthly(it.get("salaryFrom"), it.get("salaryTo"), unit)
            sal = salary_text(lo, hi) if (lo or hi) else (it.get("salaryTypeName") or "")
            comp = (it.get("company") or {}).get("fullName") or (it.get("company") or {}).get("shortName") or ""
            out.append({
                "id": str(it["id"]),
                "url": f"https://www.jobu.pro/jobs/{it['id']}",
                "title": it.get("name") or "",
                "company": comp,
                "type": job_type(it.get("posTypeName"), it.get("name")),
                "sal_lo": lo, "sal_hi": hi, "sal_text": sal,
                "loc": it.get("workingPlaceName") or "",
                "fields": _fields(it),
                "summary": (it.get("description") or "")[:120],
                "needs_detail": True,
            })
        skip += len(items)
    return out


def detail(http, job):
    d = http.json(f"{API}/get?id={job['id']}&lang=zh_TW")["result"]
    text = html_to_text(d.get("description") or "")
    req = html_to_text(d.get("requirement") or "")
    langs = "、".join(d.get("languageNames") or [])
    job["text"] = "\n".join(x for x in [req, text] if x)
    if langs:
        # 網站另外列出的語言要求，當作語言要求的一句
        job["text"] += "\n語言要求：" + langs + "（良好）"
    job["summary"] = re.sub(r"\s+", " ", text)[:120]
