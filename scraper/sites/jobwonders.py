"""jobwonders.com：列表依更新日期排序，詳細頁有完整「任職要求」。"""
import re

from common import clean, html_to_text, job_type, parse_salary_text, salary_text, soup

NAME = "jobwonders.com"
DELAY = 2
BASE = "https://www.jobwonders.com"
MAX_PAGES = 150


def list_jobs(http):
    out, seen = [], set()
    page = 1
    last = None
    while page <= MAX_PAGES:
        html = http.text(f"{BASE}/web/JobType?page={page}")
        s = soup(html)
        if last is None:
            nums = [int(x) for x in re.findall(r"JobType\?page=(\d+)", html)]
            last = max(nums) if nums else 1
        posts = s.select("div.blog-post")
        added = 0
        for p in posts:
            a = p.select_one("h5 a[href]")
            if not a:
                continue
            m = re.search(r"JobInfo/(\d+)", a["href"])
            if not m or m.group(1) in seen:
                continue
            seen.add(m.group(1))
            added += 1
            comp = p.select_one(".company-name")
            date = p.select_one(".meta span")
            title = clean(a.get_text())
            out.append({
                "id": m.group(1),
                "url": f"{BASE}/web/JobInfo/{m.group(1)}",
                "title": title,
                "company": clean(comp.get_text()) if comp else "",
                "type": job_type(title),
                "posted": clean(date.get_text()) if date else "",
                "needs_detail": True,
            })
        if not added or page >= last:
            break
        page += 1
    if not out:
        raise RuntimeError("jobwonders: 列表沒有找到任何職位，網頁結構可能改了")
    return out


def detail(http, job):
    html = http.text(job["url"])
    s = soup(html)
    box = s.select_one("div.job-content")
    # 申請表格之後的內容不要
    if box:
        for f in box.select("form"):
            f.decompose()
    text = html_to_text(str(box)) if box else ""
    text = text.split("申請表格")[0]
    info = {}
    for li in s.select("ul.list-content li"):
        t = clean(li.get_text())
        if "：" in t:
            k, v = t.split("：", 1)
            info[k.strip()] = v.strip()
    job["text"] = text
    job["summary"] = re.sub(r"\s+", " ", text)[:120]
    job["type"] = job_type(info.get("合同形式", ""), job["title"]) or job.get("type", "")
    job["loc"] = info.get("工作地點", "")
    lo, hi = parse_salary_text(info.get("薪金範疇", ""))
    job["sal_lo"], job["sal_hi"] = lo, hi
    job["sal_text"] = salary_text(lo, hi) if (lo or hi) else info.get("薪金範疇", "")
    job["fields"] = {}
