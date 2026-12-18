"""hello-jobs.com：職位放在 jobsearch.hello-jobs.com，列表依日期排序，每頁約 15 則。"""
import re
from urllib.parse import urljoin

from common import clean, html_to_text, job_type, soup

NAME = "hello-jobs.com"
DELAY = 2
LIST = "https://jobsearch.hello-jobs.com/Job-Search/%e4%bb%bb%e4%bd%95%e8%81%b7%e4%bd%8d%e7%a8%ae%e9%a1%9e-Functional-Area-Jobs-in-Macau/F-1.aspx?Lang=CHN&pageNumber={page}"
MAX_PAGES = 300


def list_jobs(http):
    out, seen, pages = [], set(), None
    page = 1
    while page <= (pages or 1) and page <= MAX_PAGES:
        html = http.text(LIST.format(page=page))
        if pages is None:
            m = re.search(r"頁面顯示中\s*\d+\s*of\s*(\d+)", re.sub(r"<[^>]+>", " ", html))
            pages = int(m.group(1)) if m else 1
        s = soup(html)
        rows = s.select("div.RMjob-table-row")
        if not rows:
            break
        for row in rows:
            a = row.select_one("div.RMcol1 > a[href]")
            if not a:
                continue
            href = urljoin("https://jobsearch.hello-jobs.com/Job-Search/x/", a["href"])
            m = re.search(r"/(\d+)\.aspx", href)
            if not m or m.group(1) in seen:
                continue
            seen.add(m.group(1))
            comp = row.select_one(".RMsubtitle a")
            date = row.select_one("div.RMcol2")
            title = clean(a.get("title") or a.get_text())
            out.append({
                "id": m.group(1),
                "url": href + ("&" if "?" in href else "?") + "Lang=CHN",
                "title": title,
                "company": clean(comp.get_text()) if comp else "",
                "type": job_type(title),
                "posted": clean(date.get_text()) if date else "",
                "needs_detail": True,
            })
        page += 1
    if not out:
        raise RuntimeError("hello-jobs: 列表沒有找到任何職位，網頁結構可能改了")
    return out


def detail(http, job):
    html = http.text(job["url"])
    s = soup(html)
    box = s.select_one("#ctl00_MasterContentPlaceHolder_GeneralJobDescription_DivJobDescription") or \
        s.select_one("#ctl00_MasterContentPlaceHolder_GeneralJobDescription_PnlActivePositionDetails")
    text = html_to_text(str(box)) if box else ""
    edu = s.select_one("#ctl00_MasterContentPlaceHolder_GeneralJobDescription_lblEducationLevel")
    loc = s.select_one("#ctl00_MasterContentPlaceHolder_GeneralJobDescription_LblReqLocation")
    comp = s.select_one("#ctl00_MasterContentPlaceHolder_GeneralJobDescription_lblCompanyDisplayName")
    if comp and not job.get("company"):
        job["company"] = clean(comp.get_text())
    job["text"] = text
    job["summary"] = re.sub(r"\s+", " ", text)[:120]
    job["fields"] = {}
    e = clean(edu.get_text()) if edu else ""
    if e and not re.search(r"不限|any", e, re.I):
        job["fields"]["edu"] = e
    job["loc"] = clean(loc.get_text()) if loc else ""
    job["type"] = job_type(job["title"], text[:300]) or job.get("type", "")
    job["sal_lo"] = job["sal_hi"] = None
    job["sal_text"] = ""
