"""job853.com（澳門人才網）：企業招聘列表分頁，每個職位有詳細頁。"""
import re

from common import clean, html_to_text, job_type, parse_salary_text, salary_text, soup

NAME = "job853.com"
DELAY = 5
BLOCK_WAIT = 30  # 被暫時擋下（403）時，先停一下再試
NO_COOKIES = True  # 這個網站的防火牆會標記重複使用的 cookie，所以每次都用全新連線
BASE = "https://www.job853.com/Personal"
MAX_PAGES = 60


def list_jobs(http):
    out, seen = [], set()
    page, last = 1, None
    while page <= MAX_PAGES:
        html = http.text(f"{BASE}/CorpJob_List.aspx?page={page}")
        if last is None:
            nums = [int(x) for x in re.findall(r"CorpJob_List\.aspx\?page=(\d+)", html)]
            last = max(nums) if nums else 1
        s = soup(html)
        added = 0
        for tr in s.find_all("tr"):
            comp_a = tr.find("a", href=re.compile(r"CorpInfo\.aspx\?bid="))
            jobs = tr.find_all("a", href=re.compile(r"JobInfo\.aspx\?bid=\d+"))
            if not comp_a or not jobs:
                continue
            company = clean(comp_a.get("title") or comp_a.get_text())
            for a in jobs:
                bid = re.search(r"bid=(\d+)", a["href"]).group(1)
                if bid in seen:
                    continue
                seen.add(bid)
                added += 1
                title = clean(a.get("title") or a.get_text())
                out.append({
                    "id": bid,
                    "url": f"{BASE}/JobInfo.aspx?bid={bid}",
                    "title": title,
                    "company": company,
                    "type": job_type(title),
                    "needs_detail": True,
                })
        if not added or page >= last:
            break
        page += 1
    if not out:
        raise RuntimeError("job853: 列表沒有找到任何職位，網頁結構可能改了")
    return out


def _span(s, sid):
    el = s.find(id=sid)
    return clean(el.get_text()) if el else ""


def detail(http, job):
    s = soup(http.text(job["url"]))
    title = _span(s, "L_JobName")
    if title:
        job["title"] = title
    req = s.find(id="L_Requirement")
    text = html_to_text(str(req)) if req else ""
    cert = _span(s, "L_RequireContent")
    if cert:
        text = "認證要求：" + cert + "\n" + text
    job["text"] = text
    job["summary"] = re.sub(r"\s+", " ", text)[:120]
    income = _span(s, "L_Income")
    lo, hi = parse_salary_text(income)
    job["sal_lo"], job["sal_hi"] = lo, hi
    job["sal_text"] = salary_text(lo, hi) if (lo or hi) else income
    job["type"] = job_type(_span(s, "L_JobKind"), job["title"])
    job["loc"] = _span(s, "L_WorkPlace")
    job["posted"] = _span(s, "L_ReshDate")
    fields = {}
    edu = _span(s, "L_Degree")
    if edu and not re.search(r"不限|其他", edu):
        fields["edu"] = edu
    exp = _span(s, "L_ExpYear")
    m = re.match(r"(\d+)", exp)
    if m and int(m.group(1)) > 0:
        fields["exp"] = m.group(1) + "年"
    job["fields"] = fields
