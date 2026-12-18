"""macauhr.com：有公開的資料介面，列表就附完整的要求內容，不用另外開詳細頁。"""
import re

from common import fix_unit, html_to_text, job_type, monthly, salary_text

NAME = "macauhr.com"
DELAY = 2
API = "https://macauhr.com/PublicSelect/selectJobByRequirements.public"
PAGE = 200

EDU = {"POSTGRADUATE": "碩士", "BACHELOR": "學士", "HIGH_DIPLOMA": "大專", "HIGH_SCHOOL": "高中", "PRIMARY": "小學"}
TYPE = {"FULL_TIME": "全職", "PART_TIME": "兼職", "CONTRACT_BASED": "合約", "TEMPORARY": "臨時", "SUMMER_JOB": "暑期", "FREELANCE": "自由"}
RATE = {"MONTHLY_SALARY": "MONTH", "ANNUAL_SALARY": "YEAR", "HOURLY_EARNINGS": "HOUR", "DAILY_SALARY": "DAY", "PIECE_COUNTING": "PIECE"}


def list_jobs(http):
    out, page, total = [], 1, None
    while total is None or len(out) < total:
        data = {
            "isSelectJob": 1, "isSelectEmployerName": 1, "title": "", "searchKeyword": "",
            "educationId": 1, "industryId": -1, "jobCategoryId": -1, "jobTypeId": 1, "workLocationId": -1,
            "jobLevelId": -1, "workExp": -1, "workExpYear": -1, "salary": -1, "limit": PAGE, "pageNum": page,
        }
        d = http.json(API, method="POST", data=data)
        if d.get("result") != 101:
            raise RuntimeError(f"macauhr result {d.get('result')}")
        total = int(d.get("allNum") or 0)
        items = d.get("data") or []
        if not items:
            break
        for it in items:
            unit = fix_unit(it.get("salaryFrom"), it.get("salaryTo"), RATE.get(it.get("rateTypeName"), ""))
            lo, hi = monthly(it.get("salaryFrom"), it.get("salaryTo"), unit) if unit in ("MONTH", "YEAR") else (None, None)
            if lo or hi:
                sal = salary_text(lo, hi)
            elif unit in ("HOUR", "DAY") and it.get("salaryFrom"):
                sal = f"MOP {it.get('salaryFrom')}" + (f"–{it.get('salaryTo')}" if it.get("salaryTo") else "") + ("/小時" if unit == "HOUR" else "/日")
            else:
                sal = "面議"
            fields = {}
            if EDU.get(it.get("educationName")):
                fields["edu"] = EDU[it["educationName"]]
            if int(it.get("workExpFrom") or 0) > 0:
                fields["exp"] = f"{it['workExpFrom']}年"
            text = "\n".join(x for x in [html_to_text(it.get("jobSkill")), html_to_text(it.get("jobBenefit"))] if x)
            out.append({
                "id": str(it["jobId"]),
                "url": f"https://macauhr.com/job/m/{it['jobId']}",
                "title": it.get("jobTitle") or "",
                "company": it.get("employerName") or it.get("brandName") or "",
                "type": job_type(TYPE.get(it.get("jobTypeName"), ""), it.get("jobTitle")),
                "sal_lo": lo, "sal_hi": hi, "sal_text": sal,
                "loc": "",
                "fields": fields,
                "text": text,
                "summary": re.sub(r"\s+", " ", text)[:120],
                "needs_detail": False,
            })
        page += 1
        if page > 50:
            break
    return out


def detail(http, job):
    pass
