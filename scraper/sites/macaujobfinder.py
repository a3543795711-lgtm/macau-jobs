"""macaujobfinder.com：列表在一頁裡，詳細頁有標準格式（JSON-LD）的職位資料。"""
import json
import re

from common import clean, fix_unit, html_to_text, job_type, monthly, salary_text

NAME = "macaujobfinder.com"
DELAY = 2
BASE = "https://www.macaujobfinder.com"


def list_jobs(http):
    html = http.text(f"{BASE}/zh-HK/jobs")
    ids = []
    for m in re.finditer(r'href="/zh-HK/jobs/([0-9a-f-]{36})"', html):
        if m.group(1) not in ids:
            ids.append(m.group(1))
    if not ids:
        raise RuntimeError("macaujobfinder: 列表沒有找到任何職位，網頁結構可能改了")
    return [{"id": i, "url": f"{BASE}/zh-HK/jobs/{i}", "title": "", "company": "", "needs_detail": True} for i in ids]


def detail(http, job):
    html = http.text(job["url"])
    data = None
    for m in re.finditer(r'<script type="application/ld\+json">(.*?)</script>', html, re.S):
        try:
            d = json.loads(m.group(1))
        except ValueError:
            continue
        if isinstance(d, dict) and d.get("@type") == "JobPosting":
            data = d
            break
    if not data:
        data = _fallback(html)
    if re.search(r"此職位有可疑特徵", html):
        job["warn"] = "原網站標示此職位有可疑特徵"
    job["title"] = clean(data.get("title"))
    job["company"] = clean((data.get("hiringOrganization") or {}).get("name"))
    text = html_to_text(data.get("description") or "")
    job["text"] = text
    job["summary"] = re.sub(r"\s+", " ", text)[:120]
    job["type"] = job_type(str(data.get("employmentType") or ""), job["title"])
    loc = ((data.get("jobLocation") or {}).get("address") or {}).get("addressLocality") or ""
    m = re.search(r"地區\s*</[^>]+>\s*<[^>]+>\s*([^<]{2,10})<", html)
    job["loc"] = clean(m.group(1)) if m else loc
    sal = (data.get("baseSalary") or {}).get("value") or {}
    unit = fix_unit(sal.get("minValue"), sal.get("maxValue"), (sal.get("unitText") or "").upper())
    lo, hi = monthly(sal.get("minValue"), sal.get("maxValue"), unit) if unit in ("MONTH", "YEAR") else (None, None)
    job["sal_lo"], job["sal_hi"] = lo, hi
    if lo or hi:
        job["sal_text"] = salary_text(lo, hi)
    elif sal.get("minValue"):
        job["sal_text"] = f"MOP {sal.get('minValue')}/" + {"HOUR": "小時", "DAY": "日"}.get(unit, unit.lower())
    else:
        job["sal_text"] = ""
    job["posted"] = (data.get("datePosted") or "")[:10]


def _fallback(html):
    """沒有 JSON-LD 的頁面（例如被標示可疑的職位）：直接從網頁文字抓。"""
    m = re.search(r"<title>(.*?)</title>", html, re.S)
    title_full = clean(m.group(1)) if m else ""
    m = re.match(r"(.*?)\s+-\s+(.*?)招聘\s*\|", title_full)
    if not m:
        raise RuntimeError("macaujobfinder: 詳細頁沒有職位資料")
    body = html_to_text(re.sub(r"(?s)<head>.*?</head>", "", html))
    desc = ""
    d = re.search(r"職位描述\n(.*?)(?:\n工作地點|\n累計|$)", body, re.S)
    if d:
        desc = d.group(1)
    sal = re.search(r"薪金範圍\n(?:MOP)?\s*\$?([\d,]+)\s*-\s*\$?([\d,]+)", body)
    jt = re.search(r"工作類型\n(\S+)", body)
    return {
        "title": m.group(1),
        "hiringOrganization": {"name": m.group(2)},
        "description": desc,
        "employmentType": jt.group(1) if jt else "",
        "baseSalary": {"value": {"minValue": sal.group(1).replace(",", ""), "maxValue": sal.group(2).replace(",", ""), "unitText": "MONTH"}} if sal else {},
    }
