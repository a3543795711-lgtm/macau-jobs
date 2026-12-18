"""從招聘內文找出門檻，並判斷是「硬性要求」還是「優先」。

輸出格式（只放有找到的項目）：
    edu:   [學歷等級, 硬性1/優先0]
    exp:   [年數, 硬性1/優先0]
    lang:  {語言: 1/0}
    res:   1/0            須持澳門居民身份證
    age:   [最小, 最大, 1/0]
    cert:  {證照名稱: 1/0}
    major: {科系名稱: 1/0}
"""
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

EDU_LEVELS = {1: "小學", 2: "初中", 3: "高中", 4: "大專／文憑", 5: "學士", 6: "碩士", 7: "博士"}
LANGS = ["粵語", "普通話", "英語", "葡語", "中文書寫", "日語", "韓語"]


def _load(name, key):
    with open(os.path.join(ROOT, "config", name), encoding="utf-8") as f:
        return json.load(f)[key]


def _alias_re(aliases):
    parts = []
    for a in aliases:
        esc = re.escape(a)
        if re.fullmatch(r"[A-Za-z' ]+", a):
            # 英文字：要完整單字，避免 law 配到 lawyer 以外的字
            parts.append(r"(?<![A-Za-z])" + esc + r"(?![a-z])" if len(a) <= 5 else r"(?<![A-Za-z])" + esc)
        else:
            parts.append(esc)
    return re.compile("|".join(parts), re.I)


CERTS = [(c["name"], _alias_re(c["aliases"])) for c in _load("certs.json", "certs")]
MAJORS = [(m["name"], _alias_re(m["aliases"])) for m in _load("majors.json", "majors")]

# ---- 共用 ----
PREF = re.compile(
    r"優先|為佳|者佳|更佳|尤佳|較佳|佳者|則佳|加分|可考慮|"
    r"advantage|advantageous|preferred|preferabl|a plus|desirable|bonus|nice to have|is an asset|will be an asset",
    re.I,
)
NEG = re.compile(r"不限|不拘|無需|毋須|不需|不必|無要求|不要求|not required|not necessary|no need", re.I)

CN_NUM = {"一": 1, "兩": 2, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10, "半": 0.5}


def _num(s):
    s = s.strip()
    try:
        return float(s)
    except ValueError:
        pass
    if s in CN_NUM:
        return CN_NUM[s]
    if s.startswith("十") and len(s) == 2:
        return 10 + CN_NUM.get(s[1], 0)
    if len(s) == 2 and s[1] == "十":
        return CN_NUM.get(s[0], 1) * 10
    return None


def split_clauses(text):
    """把內文切成一句一句。中文逗號也切，但只剩「優先」之類的短句會併回上一句。"""
    text = text.replace("\r", "\n")
    # 換行、句號、分號、項目符號
    raw = re.split(r"[\n。；;！!？?•●▪◆■★☆▶►]|(?=【)|(?<=[a-z\)])\.\s+(?=[A-Z])|\s(?=\d{1,2}[\.、)）]\s*\D)", text)
    out = []
    for chunk in raw:
        pieces = []
        for p in re.split(r"[，]", chunk):
            # 英文句子：「, fluency in Putonghua is an advantage」這種小寫開頭又帶「優先」的尾巴，切開來
            sub = re.split(r",\s*(?=(?:and\s+)?[a-z][^,]*(?:advantage|preferred|a plus|desirable|bonus|asset))", p)
            pieces.extend(x for x in sub if x)
        for piece in pieces:
            piece = piece.strip(" \t:：-–—*、,")
            if not piece:
                continue
            # 很短而且只是在說「優先」的片段，算在上一句
            if out and len(piece) <= 8 and PREF.search(piece) and not re.search(r"\d", piece):
                out[-1] = out[-1] + "，" + piece
            else:
                out.append(piece)
    return out


# ---- 學歷 ----
EDU_CTX = re.compile(
    r"學歷|程度|或以上|以上學歷|畢業|學位|文憑|educat|degree|diploma|holder|graduat|qualification|university|"
    r"(?:小學|初中|高中|中等|高等|專上|職業技術|職業)教育|高等課程|學士|碩士|博士|本科|大專|bachelor",
    re.I,
)
EDU_WORDS = [
    (7, re.compile(r"博士|ph\.?\s?d|doctoral|doctorate", re.I)),
    (6, re.compile(r"碩士|研究生|master", re.I)),
    (5, re.compile(r"學士|本科|大學(?:程度|學歷|畢業|學位|或以上|本科|生)|大學以上|(?<![a-z])degree(?!\s+of)|bachelor|university graduate", re.I)),
    (4, re.compile(r"大專|副學士|高級文憑|高等專科|專科|文憑|高等教育|高等課程|專上教育|(?<!high school )diploma|associate degree|tertiary", re.I)),
    (3, re.compile(r"高中|中學|中專|中技|中六|中五|高三|中等(?:教育|學歷|程度|及以上|或以上)|職業(?:技術)?教育|high school|secondary|form\s?[56]|f\.?\s?[56](?!\d)", re.I)),
    (2, re.compile(r"初中|中三|form\s?3|f\.?\s?3(?!\d)", re.I)),
    (1, re.compile(r"小學|primary", re.I)),
]
EDU_NONE = re.compile(
    r"學歷[^，,；;。\n]{0,8}不[限拘論]|不[限拘論]學歷|教育程度[:：]?\s*不限|學歷(?:要求)?[:：]?\s*豁免|"
    r"no (?:specific |formal )?(?:education|degree) (?:is )?required",
    re.I,
)
# 只寫「學位」沒寫哪一級：當作學士。學位證書、學歷證明是應徵要交的文件，不算要求
BARE_DEGREE = re.compile(r"(?<!副學士)學位(?!證|課程)")
DOCS = re.compile(r"(?:學歷|學位|畢業)證(?:明|書)")


def _edu(cl):
    if not EDU_CTX.search(cl):
        return None
    if EDU_NONE.search(cl):
        return 0
    c = DOCS.sub("", cl)
    found = [lvl for lvl, rx in EDU_WORDS if rx.search(c)]
    if not found and BARE_DEGREE.search(c):
        found = [5]
    return min(found) if found else None


# ---- 經驗 ----
EXP_CTX = re.compile(r"經驗|經歷|年資|experience", re.I)
EXP_NONE = re.compile(
    r"經驗不限|經驗不拘|不限經驗|不需經驗|無需經驗|毋須經驗|不需要經驗|無經驗|沒有經驗|零經驗|"
    r"不要求(?:任何)?(?:相關)?(?:工作)?經驗|無需(?:任何)?(?:相關)?(?:工作)?經驗|"
    r"no (?:prior |previous |related |relevant )?(?:work )?experience|experience (?:is )?not required|without experience|"
    r"no related work experience",
    re.I,
)
EXP_YEARS = re.compile(
    r"(\d+(?:\.\d+)?|[一二兩三四五六七八九十半]{1,2})\s*(?:(?:[-–~至到]|to)\s*(?:\d+|[一二兩三四五六七八九十]{1,2})\s*)?"
    r"(?:個)?\s*(?:年|years?|yrs?)(?![齡紀代度底初中末份薪])",
    re.I,
)
EXP_GENERIC = re.compile(r"相關經驗|相關工作經驗|有經驗|具經驗|具備經驗|.經驗者|工作經驗|experience in|experience with|relevant experience|related experience|proven experience|working experience|work experience|years of", re.I)
GRADS = re.compile(r"應屆畢業生|應屆生|新畢業生|fresh graduates?|new graduates?", re.I)


def _exp(cl):
    if not EXP_CTX.search(cl):
        return None
    if EXP_NONE.search(cl):
        return 0
    years = []
    for m in EXP_YEARS.finditer(cl):
        n = _num(m.group(1))
        if n is not None and 0 < n <= 30:
            years.append(n)
    if years:
        return min(years)
    if EXP_GENERIC.search(cl):
        return -1  # 有要求經驗但沒寫年數，最後才決定要不要算 1 年
    return None


# ---- 語言 ----
LANG_CTX = re.compile(
    r"流利|良好|熟練|熟悉|能操|操|說|講|讀|寫|聽|口語|書面|能力|水平|溝通|精通|基本|一般|"
    r"fluen|proficien|spoken|written|command|speak|conversant|good|excellent|language",
    re.I,
)
LANG_WORDS = [
    ("粵語", re.compile(r"粵語|廣東話|廣州話|cantonese", re.I)),
    ("普通話", re.compile(r"普通話|國語|putonghua|mandarin", re.I)),
    ("英語", re.compile(r"英語|英文|english", re.I)),
    ("葡語", re.compile(r"葡語|葡文|葡萄牙語|葡萄牙文|portuguese", re.I)),
    ("中文書寫", re.compile(r"中文(?!大學)|chinese(?! university)", re.I)),
    ("日語", re.compile(r"日語|日文|japanese", re.I)),
    ("韓語", re.compile(r"韓語|韓文|korean", re.I)),
]
MAJOR_CTX = re.compile(
    r"專業(?!精神|態度|服務|形象|知識|技能|操守|素質|水平|能力)|主修|學系|科系|學科|系畢業|相關學位|學位|"
    r"degree (?:holder )?in|bachelor'?s? (?:degree )?in|diploma in|master'?s? (?:degree )?in|major(?:ing)? in|discipline|field of|graduated? (?:from|in)|qualification in|holder in",
    re.I,
)
# 主修寫得很寬：「或相關學科」「任何學科」「related discipline」之類。鬆審查不篩這種
MAJOR_BROAD = re.compile(
    r"相關(?:學科|專業|科目|科系|學系|領域|範疇|學位)|或同等|或等同|任何(?:學科|專業|科目|範疇)|不限(?:專業|科系|學科)|"
    r"related (?:field|discipline|subject|area|major)s?|relevant (?:field|discipline|subject|area)s?|any (?:field|discipline|subject)|or equivalent|similar",
    re.I,
)


def _langs(cl):
    if not LANG_CTX.search(cl):
        return []
    if MAJOR_CTX.search(cl) and not re.search(r"流利|良好|熟練|能操|口語|書面|fluen|spoken|written", cl, re.I):
        return []  # 例如「中文系畢業」是科系不是語言
    return [name for name, rx in LANG_WORDS if rx.search(cl)]


# ---- 身分 ----
RES = re.compile(
    r"澳門(?:特別行政區)?(?:永久性?)?居民(?:身份證|身分證|身份証)?|澳門身份證|澳門身分證|澳門身份証|本澳居民|本地居民|"
    r"永久性?居民身份證|BIR|macau (?:permanent )?(?:resident|id|identity)|macao (?:permanent )?(?:resident|id|identity)|local residents?|non-?resident",
    re.I,
)
RES_OPEN = re.compile(r"外僱|外地僱員|非本地|外地人|外勞|blue card|non-?resident|不限身份|不限身分|歡迎.*內地|work permit", re.I)


RES_OPEN_ANY = re.compile(
    r"(?:或|及|和|歡迎|接受|亦可|也可)[^。；\n]{0,12}(?:外地|外僱|非本地|內地)[^。；\n]{0,6}(?:人士|人才|專業|専業|僱員|申請)|"
    r"(?:外地|外僱|非本地)[^。；\n]{0,10}(?:亦可|也可|歡迎|可申請)|non-?residents? (?:are )?welcome",
    re.I,
)
RES_ID = re.compile(r"身份證|身分證|身份証|藍卡|BIR|\bID\b|identity", re.I)
RES_NEED = re.compile(r"持|須|需(?!求)|必須|只限|僅限|限|具備|具有|要求|申請|歡迎|優先|招聘|聘請|only|must|required|applicants?|eligible|holder|open to", re.I)


def _res(cl):
    if not RES.search(cl):
        return None
    if not RES_ID.search(cl) and not RES_NEED.search(cl):
        return None  # 例如「反映本地居民的需求」只是工作內容
    if RES_OPEN.search(cl) and re.search(r"歡迎|接受|可|亦|welcome|accept|也", cl, re.I):
        return 0
    if re.search(r"non-?resident|外僱|外地僱員", cl, re.I):
        return None
    return 1


# ---- 年齡 ----
AGE_PATS = [
    re.compile(r"(\d{2})\s*(?:歲|岁)?\s*(?:[-–~至到]|to)\s*(\d{2})\s*(?:歲|岁|years? old)", re.I),
    re.compile(r"(?:年齡|age)\s*[:：]?\s*(?:約|介乎|介於)?\s*(\d{2})\s*(?:歲|岁)?\s*(?:[-–~至到]|to)\s*(\d{2})", re.I),
]
AGE_MAX = re.compile(r"(\d{2})\s*(?:歲|岁)\s*(?:或)?以下|(?:age|年齡)\s*(?:below|under|不超過|不多於)\s*(\d{2})|不超過\s*(\d{2})\s*歲", re.I)
AGE_MIN = re.compile(r"(?:年滿|滿)\s*(\d{2})\s*(?:周)?歲|(\d{2})\s*(?:歲|岁)\s*(?:或)?以上|aged? (?:over|above) (\d{2})", re.I)


def _age(cl):
    for p in AGE_PATS:
        m = p.search(cl)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            if 14 <= a < b <= 80:
                return [a, b]
    m = AGE_MAX.search(cl)
    if m:
        v = int(next(g for g in m.groups() if g))
        if 18 <= v <= 80:
            return [0, v]
    m = AGE_MIN.search(cl)
    if m and re.search(r"歲|岁|age", cl, re.I):
        v = int(next(g for g in m.groups() if g))
        if 14 <= v <= 30:  # 「滿18歲」這種
            return [v, 99]
    return None


def _merge_flag(d, key, hard):
    """同一項出現多次：只要有一次是硬性，就算硬性。"""
    d[key] = max(d.get(key, 0), hard)


def parse(text, fields=None):
    """text：招聘內文；fields：網站本身的結構化欄位，例如 {"edu": "大專", "exp": "1年"}，一律當作硬性要求。"""
    text = text or ""
    clauses = split_clauses(text)
    if fields:
        if fields.get("edu"):
            clauses.append("學歷要求：" + str(fields["edu"]))
        if fields.get("exp"):
            clauses.append("工作經驗要求：" + str(fields["exp"]))
    grads_ok = bool(GRADS.search(text)) and not re.search(r"只限應屆|僅限應屆", text)

    edu_hard, edu_pref = [], []
    exp_hard, exp_pref = [], []
    lang, cert, major = {}, {}, {}
    major_narrow = False
    res = None
    age = None

    for cl in clauses:
        pref = 1 if PREF.search(cl) else 0
        hard = 0 if pref else 1

        e = _edu(cl)
        if e is not None:
            if e == 0:
                edu_hard.append(0)
            else:
                (edu_hard if hard else edu_pref).append(e)

        x = _exp(cl)
        if x is not None:
            (exp_hard if hard else exp_pref).append(x)

        for name in _langs(cl):
            _merge_flag(lang, name, hard)

        r = _res(cl)
        if r is not None:
            r = r and hard
            res = r if res is None else max(res, r)

        a = _age(cl)
        if a and age is None:
            age = a + [hard]

        neg = bool(NEG.search(cl))
        for name, rx in CERTS:
            if rx.search(cl):
                if neg and re.search(r"(?:不需|無需|毋須|不必|不要求)[^，,]{0,6}" , cl):
                    continue
                _merge_flag(cert, name, hard)

        if MAJOR_CTX.search(cl):
            rest = cl
            found = []
            for name, rx in MAJORS:
                if rx.search(rest):
                    _merge_flag(major, name, hard)
                    found.append(name)
                    # 已經算過的字拿掉，例如「軟件工程」算資訊科技後，不再算成「工程（其他）」
                    rest = rx.sub(" ", rest)
            # 硬性的主修要求只要有一句是「窄」的（只列一個科系、沒寫或相關），鬆審查也照樣篩
            if found and hard and not (len(found) >= 2 or MAJOR_BROAD.search(cl)):
                major_narrow = True

    # 「工程（其他）」只在沒有更細的工程科系時才保留
    if "工程（其他）" in major and any(k in major for k in ("土木工程", "機械工程", "電機／電子工程")):
        major.pop("工程（其他）")

    out = {}
    if edu_hard:
        lvl = min(edu_hard)
        if lvl > 0:
            out["edu"] = [lvl, 1]
    elif edu_pref:
        out["edu"] = [min(edu_pref), 0]

    def _pick(lst):
        explicit = [x for x in lst if x > 0]
        if explicit:
            return explicit
        return [1 if x == -1 else x for x in lst]

    # 只寫「具相關經驗」沒寫年數：嚴審查算 1 年，鬆審查不篩（第三個值 1 表示這種情況）
    exp_generic = bool(exp_hard) and not any(x > 0 for x in exp_hard) and -1 in exp_hard
    exp_hard, exp_pref = _pick(exp_hard), _pick(exp_pref)
    if exp_hard and not grads_ok:
        yrs = min(exp_hard)
        if yrs > 0:
            out["exp"] = [yrs, 1, 1] if exp_generic else [yrs, 1]
    elif exp_hard and grads_ok and min(exp_hard) > 0:
        out["exp"] = [min(exp_hard), 0]
    elif exp_pref and min(exp_pref) > 0:
        out["exp"] = [min(exp_pref), 0]

    if lang:
        out["lang"] = lang
    if res == 1 and RES_OPEN_ANY.search(text):
        res = 0
    if res is not None:
        out["res"] = res
    if age:
        out["age"] = age
    if cert:
        out["cert"] = cert
    if major:
        out["major"] = major
        # mb＝1：硬性主修要求都是寬的（列了好幾個科系或寫了「或相關」），鬆審查不篩
        if any(major.values()) and not major_narrow:
            out["mb"] = 1
    return out


def requirement_lines(text, limit=600):
    """挑出跟門檻有關的句子，給網頁做關鍵字搜尋和顯示用。"""
    keep = []
    rx = re.compile(r"要求|資格|條件|經驗|學歷|專業|主修|證|牌|執照|語|話|英文|居民|身份|年齡|歲|優先|佳|requirement|qualif|experience|degree|licen|fluen", re.I)
    for cl in split_clauses(text or ""):
        if rx.search(cl) and len(cl) < 200:
            keep.append(cl)
    s = "；".join(keep)
    return s[:limit]
