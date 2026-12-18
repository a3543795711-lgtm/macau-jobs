"""jobscall.me：每篇文章是「一間公司的多個職位」，列表頁就有全文。

因為一篇裡有很多職位、各自要求不同，這個網站的招聘不套用門檻篩選，只用關鍵字、公司、薪資等篩選。
"""
import re

from common import clean, html_to_text, num, salary_text, soup

NAME = "jobscall.me"
DELAY = 3
BASE = "https://www.jobscall.me"
MAX_PAGES = 40


def _salary(tags):
    lows, highs = [], []
    for t in tags:
        m = re.match(r"\$\s*(\d+)\s*k\s*-\s*(\d+)\s*k", t, re.I)
        if m:
            lows.append(int(m.group(1)) * 1000)
            highs.append(int(m.group(2)) * 1000)
        else:
            m = re.match(r"\$\s*(\d+)\s*k\s*\+", t, re.I)
            if m:
                lows.append(int(m.group(1)) * 1000)
    if not lows:
        return None, None
    return min(lows), (max(highs) if highs else None)


def list_jobs(http):
    out, seen = [], set()
    url = f"{BASE}/job"
    for _ in range(MAX_PAGES):
        html = http.text(url)
        s = soup(html)
        arts = s.select("article.entry")
        if not arts:
            break
        for art in arts:
            a = art.select_one("h1.entry-title a[href]")
            if not a:
                continue
            slug = a["href"].rstrip("/").split("/")[-1]
            if slug in seen:
                continue
            seen.add(slug)
            title = clean(a.get_text())
            tags = [clean(x.get_text()) for x in art.select(".entry-categories a")]
            body = art.select_one(".entry-content")
            text = html_to_text(str(body)) if body else ""
            lo, hi = _salary(tags)
            company = re.sub(r"\s*(澳門)?(招聘|誠聘).*$", "", title).strip() or title
            positions = len(re.findall(r"(?im)^\s*(?:job description|工作職責|職責|工作內容|崗位職責)", text))
            out.append({
                "id": slug,
                "url": f"{BASE}/job/{slug}",
                "title": title,
                "company": company,
                "type": "",
                "sal_lo": lo, "sal_hi": hi,
                "sal_text": salary_text(lo, hi) if (lo or hi) else "",
                "loc": "",
                "fields": {},
                "text": text,
                "summary": re.sub(r"\s+", " ", text)[:120],
                "multi": True if positions != 1 else False,
                "tags": [t for t in tags if not re.match(r"^[A-Z0-9]{4,9}$", t) and not t.startswith("$")],
                "needs_detail": False,
            })
        # 只找「下一頁（較舊）」，不要 reversePaginate 的「上一頁」
        nxt = next((a for a in s.select('a[href*="/job?offset="]') if "reversePaginate" not in a["href"]), None)
        if not nxt:
            break
        url = BASE + nxt["href"] if nxt["href"].startswith("/") else nxt["href"]
    if not out:
        raise RuntimeError("jobscall: 列表沒有找到任何文章，網頁結構可能改了")
    return out


def detail(http, job):
    pass
