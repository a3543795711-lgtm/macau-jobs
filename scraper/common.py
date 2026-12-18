"""抓取用的共用工具。"""
import re
import time
from html import unescape

import requests
from bs4 import BeautifulSoup

# 誠實表明是個人用途的整理工具，同時保留瀏覽器字樣，避免被當成惡意爬蟲擋掉
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0 Safari/537.36 MacauJobDigest/1.0 (personal job digest; low frequency)"
)


class Http:
    """每個網站一個，請求之間固定停頓，避免造成網站負擔。"""

    def __init__(self, delay=2.0, timeout=30, retries=3, block_wait=0, no_cookies=False):
        self.delay = delay
        self.no_cookies = no_cookies
        self.block_wait = block_wait  # 遇到 403 時等多久再試（0＝不重試）
        self.timeout = timeout
        self.retries = retries
        self.s = requests.Session()
        self.s.headers.update({"User-Agent": USER_AGENT, "Accept-Language": "zh-HK,zh-TW;q=0.9,zh;q=0.8,en;q=0.7"})
        self._last = 0.0
        self.count = 0

    def _wait(self):
        gap = time.time() - self._last
        if gap < self.delay:
            time.sleep(self.delay - gap)
        self._last = time.time()

    def request(self, method, url, **kw):
        last_err = None
        for attempt in range(self.retries):
            self._wait()
            if self.no_cookies:
                self.s.cookies.clear()
            try:
                r = self.s.request(method, url, timeout=self.timeout, **kw)
                self.count += 1
                if r.status_code == 403 and self.block_wait and attempt < self.retries - 1:
                    last_err = RuntimeError(f"HTTP 403 {url}")
                    time.sleep(self.block_wait * (attempt + 1))
                    continue
                if r.status_code in (429, 500, 502, 503, 504):
                    last_err = RuntimeError(f"HTTP {r.status_code} {url}")
                    time.sleep(5 * (attempt + 1))
                    continue
                r.raise_for_status()
                return r
            except requests.RequestException as e:
                last_err = e
                time.sleep(5 * (attempt + 1))
        raise last_err

    def text(self, url, **kw):
        r = self.request("GET", url, **kw)
        if not r.encoding or r.encoding.lower() == "iso-8859-1":
            r.encoding = r.apparent_encoding or "utf-8"
        return r.text

    def json(self, url, method="GET", **kw):
        return self.request(method, url, **kw).json()


BLOCK_TAGS = ["p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "table", "section", "article"]


def html_to_text(html):
    if not html:
        return ""
    soup = BeautifulSoup(html, "html.parser")
    for t in soup(["script", "style", "noscript"]):
        t.decompose()
    for t in soup.find_all(BLOCK_TAGS):
        t.insert_before("\n")
        t.insert_after("\n")
    text = soup.get_text()
    text = unescape(text).replace("\xa0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n", text)
    return text.strip()


def soup(html):
    return BeautifulSoup(html, "html.parser")


def clean(s):
    return re.sub(r"\s+", " ", unescape(s or "")).strip()


def job_type(*texts):
    """把各網站的工作性質統一成 全職／兼職／其他。找不到就回傳空字串。"""
    t = " ".join(x for x in texts if x).lower()
    if not t:
        return ""
    full = bool(re.search(r"全職|full[\s_-]?time", t))
    part = bool(re.search(r"兼職|part[\s_-]?time", t) or HOURLY.search(t))
    if full and part:
        return "全職/兼職"
    if full:
        return "全職"
    if part:
        return "兼職"
    # 網站欄位（短字）用寬鬆的比對；內文要嚴格，免得「international」「contractor」「臨時性的工作」被當成實習、合約、臨時工
    for x in texts:
        x = (x or "").lower()
        if not x:
            continue
        if OTHER_FIELD.fullmatch(x.strip()):
            return "其他"
        if OTHER_TEXT.search(x):
            return "其他"
    return ""


# 整個欄位只是工作性質的字（例如「合約」「TEMPORARY」「全職/合約」）
OTHER_FIELD = re.compile(
    r"[\s/,、()（）]*(?:(?:合約|合同|contract(?:or)?|臨時|temporary|實習|intern(?:ship)?|自由|freelance|日薪|summer|暑期|"
    r"全職|兼職|full[\s_-]?time|part[\s_-]?time|seasonal)(?:工|制|生|員工|\s*job)?[\s/,、()（）]*)+",
    re.I,
)
OTHER_TEXT = re.compile(
    r"合約(?:制|工|員工|職位|崗位|期)|合同(?:制|工)|短期合約|\d+\s*個月合約|"
    r"(?<![a-z])(?:contract|fixed[\s-]term|temporary)\s+(?:position|role|basis|staff|job|post)|"
    r"臨時(?:工|職位|員工|文員|崗位)|實習生|實習(?:計劃|職位|崗位|專項)|(?<![a-z])intern(?:ship)?s?(?![a-z])(?!\s+experience)|"
    r"暑期工|暑期實習|summer\s+(?:job|intern)|freelance|自由職業|日薪",
    re.I,
)


# 時薪的寫法。排除「現時薪金」「加班按實際時薪 1.2 倍」這類不是時薪工作的說法
HOURLY = re.compile(
    r"(?<![現際])時薪(?![^，,；;。\n]{0,8}倍)|"
    r"(?:\$|mop|澳門元|澳幣)\s*\d+(?:\.\d+)?\s*元?\s*/\s*(?:小時|hr|hour)|"
    r"\d+(?:\.\d+)?\s*元?\s*/\s*(?:小時|hr\b|hour)|每小時\s*(?:\$|mop)?\s*\d|per\s+hour|hourly\s+(?:rate|pay|wage)",
    re.I,
)


def refine_type(ty, title="", company="", text="", sal=""):
    """補判兼職：公司名有「兼職」（例如兼職仲介）、薪資以小時計、內文寫時薪。"""
    ty = ty or job_type(title, (text or "")[:800])
    part = "兼職" in (company or "")
    m = re.search(r"([\d,.]+)\s*/小時$", sal or "")
    if m:
        v = num(m.group(1))
        part = part or (v is not None and v <= 300)
    if not part:
        part = bool(HOURLY.search(" ".join(x for x in (title, (text or "")[:800]) if x)))
    if not part or "兼職" in ty:
        return ty
    if ty == "全職":
        return "全職/兼職"
    return "兼職"


def fix_unit(lo, hi, unit):
    """有些網站把月薪誤標成時薪或日薪（例如 13,000/日），數字明顯是月薪時改當月薪。"""
    unit = (unit or "").upper()
    v = num(lo) or num(hi) or 0
    if ("HOUR" in unit and v > 500) or ("DAY" in unit and v > 3000):
        return "MONTH"
    return unit


def num(s):
    if s is None:
        return None
    s = str(s).replace(",", "").strip()
    m = re.search(r"\d+(?:\.\d+)?", s)
    if not m:
        return None
    v = float(m.group())
    if re.search(r"\d\s*[kK]", s):
        v *= 1000
    return v


def monthly(lo, hi, unit):
    """換算成月薪（澳門元）。時薪、日薪、件計不換算，回傳 (None, None)。"""
    lo = num(lo) or None
    hi = num(hi) or None
    unit = (unit or "").upper()
    if "YEAR" in unit or "ANNUAL" in unit or unit in ("年薪",):
        lo = lo / 12 if lo else None
        hi = hi / 12 if hi else None
    elif unit and not ("MONTH" in unit or unit in ("月薪", "月")):
        return None, None
    # 明顯不合理的數字（例如 0、太小）當作沒寫
    if lo and lo < 1000:
        lo = None
    if hi and hi < 1000:
        hi = None
    if lo and hi and hi < lo:
        hi = None
    return (int(lo) if lo else None), (int(hi) if hi else None)


def salary_text(lo, hi, unit_label="月"):
    if lo and hi:
        return f"MOP {lo:,}–{hi:,}/{unit_label}"
    if lo:
        return f"MOP {lo:,} 起/{unit_label}"
    if hi:
        return f"最高 MOP {hi:,}/{unit_label}"
    return ""


def parse_salary_text(s):
    """從「10000-15000」「$12,000 - $15,000」之類的文字抓出月薪範圍。"""
    if not s or re.search(r"面議|negotiable", s, re.I):
        return None, None
    nums = [num(x) for x in re.findall(r"\$?\s*\d[\d,]*(?:\.\d+)?\s*[kK]?", s)]
    nums = [n for n in nums if n]
    if not nums:
        return None, None
    unit = "MONTH"
    if re.search(r"時薪|每小時|/\s*(?:小時|hr|hour)|per hour|hourly", s, re.I):
        unit = "HOUR"
    elif re.search(r"日薪|每日|/\s*(?:日|天|day)|per day|daily", s, re.I):
        unit = "DAY"
    elif re.search(r"年薪|annual|per annum|/\s*年", s, re.I):
        unit = "YEAR"
    lo = nums[0]
    hi = nums[1] if len(nums) > 1 else None
    return monthly(lo, hi, unit)
