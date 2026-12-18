"""sendcv.me：有公開的資料介面。職位內容是圖片，所以只能用標題、公司篩選，門檻篩選不適用。"""
from common import job_type

NAME = "sendcv.me"
DELAY = 2
API = "https://www.sendcv.me/app/EmployerJobController/searchAllEmployerJobList.public"
PAGE = 50


def list_jobs(http):
    out, page, total = [], 1, None
    while total is None or len(out) < total:
        d = http.json(API, method="POST", data={
            "pageNum": page, "limit": PAGE, "sourceId": 1, "sortFlag": 2,
            "jobCategoryIds": "", "jobTypeId": 0, "workLocationId": 0,
        })
        if d.get("result") != 101:
            raise RuntimeError(f"sendcv result {d.get('result')}")
        total = int(d.get("totalAmount") or 0)
        items = d.get("data") or []
        if not items:
            break
        for it in items:
            comp = (it.get("employerName") or it.get("abbreviation") or "").strip()
            out.append({
                "id": str(it["jobId"]),
                "url": f"https://www.sendcv.me/job/{it['employerId']}-{it['jobId']}",
                "title": it.get("jobTitle") or "",
                "company": comp,
                "type": job_type(it.get("jobTypeName"), it.get("jobTitle")),
                "sal_lo": None, "sal_hi": None, "sal_text": "",
                "loc": "",
                "fields": {},
                "text": "",
                "summary": "（職位內容是圖片，請到原網站查看）",
                "no_text": True,
                "needs_detail": False,
            })
        page += 1
        if page > 40:
            break
    return out


def detail(http, job):
    pass
