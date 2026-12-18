import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scraper"))
from requirements import parse  # noqa: E402


class RealExamples(unittest.TestCase):
    """用實際在網站上看到的招聘內文測試。"""

    def test_macaujobfinder_bank(self):
        t = ("【學歷要求】高等教育,大專程度或以上，主修款客服務等相關專業者優先；,廣東話良好;普通話良好;英語一般 "
             "【經驗／技能】6年相關工作經驗;具商務接待經驗，熟識商務禮儀規範，具咖啡、茶道等相關認證；"
             "具流利粵語、普通話及基本英語語言能力；")
        r = parse(t)
        self.assertEqual(r["edu"], [4, 1])          # 大專或以上：硬性
        self.assertEqual(r["exp"], [6, 1])          # 6年：硬性
        self.assertEqual(r["major"].get("酒店／旅遊／博彩管理"), 0)  # 款客相關專業者優先
        self.assertEqual(r["lang"]["粵語"], 1)
        self.assertEqual(r["lang"]["普通話"], 1)

    def test_jobwonders_admin(self):
        t = ("任職要求\n學歷專業：本科或以上，行政管理、法律、中文、工商管理、財務等相關專業優先。\n"
             "工作經驗：1 – 3年行政、文秘、法務助理或工商事務相關經驗；優秀應屆畢業生亦可考慮。\n"
             "語言能力：粵語及普通話流利，具備良好的中文書面表達能力；具備英語能力者優先（需對接琴澳兩地機構）。\n"
             "具備澳門居民身份證及港澳居民來往內地通行證")
        r = parse(t)
        self.assertEqual(r["edu"], [5, 1])           # 本科或以上：硬性
        self.assertEqual(r["exp"][1], 0)             # 應屆畢業生可考慮 → 經驗不算硬性
        self.assertEqual(r["major"]["法律"], 0)      # 相關專業優先
        self.assertEqual(r["major"]["會計"] if "會計" in r["major"] else 0, 0)
        self.assertEqual(r["lang"]["粵語"], 1)
        self.assertEqual(r["lang"]["英語"], 0)       # 英語能力者優先
        self.assertEqual(r["res"], 1)                # 須澳門居民身份證

    def test_ctm_english(self):
        t = ("Requirement:\nDegree holder in Human Resources or relevant discipline \n"
             "Fluency in spoken / written English & Chinese\nFluency in Putonghua is a definite advantage\n"
             "3 years of experience in employee training and development ")
        r = parse(t)
        self.assertEqual(r["edu"], [5, 1])
        self.assertEqual(r["major"], {"人力資源": 1})
        self.assertEqual(r["exp"], [3, 1])
        self.assertEqual(r["lang"]["英語"], 1)
        self.assertEqual(r["lang"]["普通話"], 0)

    def test_job853_parttime(self):
        t = "如你具備以下條件:\n勤奮主動，有責任感\n流利廣東話及普通話，基本英語\n持有澳門居民身份証"
        r = parse(t, {"edu": "高中", "exp": "1年"})
        self.assertEqual(r["res"], 1)
        self.assertEqual(r["edu"], [3, 1])
        self.assertEqual(r["exp"], [1, 1])

    def test_ikea_grads_welcome(self):
        t = "你能操流利粵語及一般英語\n你熟悉一般電腦運作\n你擁有初中或以上學歷\n歡迎對零售業充滿熱誠的應屆畢業生加入我們"
        r = parse(t)
        self.assertEqual(r["edu"], [2, 1])
        self.assertNotIn("exp", r)
        self.assertNotIn("major", r)   # 熟悉電腦不是科系

    def test_macauhr_store_manager(self):
        t = "Age：24 - 38 years old.\nExperience： Minimum 2 years of Store Manager experience"
        r = parse(t)
        self.assertEqual(r["age"], [24, 38, 1])
        self.assertEqual(r["exp"], [2, 1])

    def test_marriott_no_experience(self):
        t = ("PREFERRED QUALIFICATIONS\nEducation: High school diploma or G.E.D. equivalent.\n"
             "Related Work Experience: No related work experience.\nSupervisory Experience: No supervisory experience.")
        r = parse(t)
        self.assertNotIn("exp", r)


class Rules(unittest.TestCase):
    def test_driving_licence_hard_vs_pref(self):
        self.assertEqual(parse("須持有效澳門駕駛執照")["cert"], {"駕駛執照（輕型汽車）": 1})
        self.assertEqual(parse("持駕駛執照者優先")["cert"], {"駕駛執照（輕型汽車）": 0})
        self.assertNotIn("cert", parse("無需駕駛執照"))

    def test_experience_variants(self):
        self.assertEqual(parse("具三年或以上相關工作經驗")["exp"], [3, 1])
        self.assertEqual(parse("有相關經驗者優先")["exp"], [1, 0])
        self.assertEqual(parse("具相關經驗")["exp"], [1, 1, 1])   # 沒寫年數：嚴審查算 1 年，第三個值標記鬆審查不篩
        self.assertNotIn("exp", parse("經驗不拘，歡迎新人"))
        self.assertNotIn("exp", parse("3年合約，薪金面議"))

    def test_major_hard(self):
        r = parse("會計、財務或相關專業畢業")
        self.assertEqual(r["major"], {"會計": 1, "財務／金融": 1})
        r = parse("大學會計系畢業者優先")
        self.assertEqual(r["major"], {"會計": 0})

    def test_resident_variants(self):
        self.assertEqual(parse("只限澳門居民")["res"], 1)
        self.assertEqual(parse("澳門居民優先")["res"], 0)
        self.assertEqual(parse("歡迎外僱及澳門居民申請")["res"], 0)

    def test_english_comma_preference_tail(self):
        r = parse("Fluency in spoken/written English and Chinese, fluency in Putonghua is an advantage.\n"
                  "1 to 2 years of experience in commercial sector")
        self.assertEqual(r["lang"]["英語"], 1)
        self.assertEqual(r["lang"]["普通話"], 0)
        self.assertEqual(r["exp"], [1, 1])
        r = parse("Degree in Accounting, Finance or related discipline is preferred")
        self.assertEqual(r["major"]["會計"], 0)

    def test_macau_driving_licence_not_residency(self):
        r = parse("持有澳門輕型汽車駕駛執照，熟悉澳門街道")
        self.assertNotIn("res", r)
        self.assertEqual(r["cert"], {"駕駛執照（輕型汽車）": 1})

    def test_resident_in_duties_not_requirement(self):
        self.assertNotIn("res", parse("為顧客提供方便的購物體驗和反映本地居民對家居生活的需求"))

    def test_software_engineering_not_generic_engineering(self):
        r = parse("計算機科學、軟件工程或相關專業碩士或以上學歷")
        self.assertEqual(r["major"], {"資訊科技／電腦": 1})

    def test_explicit_years_beat_generic_experience(self):
        t = ("招聘對象：澳門本地居民；或具備相關經驗之外地専業人士；【任職要求】；"
             "2. 工作經驗:具備8年以上工程維修保養經驗,其中 3年以上團隊管理經驗")
        r = parse(t)
        self.assertEqual(r["exp"], [3, 1])
        self.assertEqual(r["res"], 0)   # 也接受外地專業人士

    def test_registered_nurse(self):
        self.assertEqual(parse("持有本地註冊護士完全執照")["cert"], {"護士執照": 1})

    def test_university_name_not_degree(self):
        self.assertNotIn("edu", parse("澳門大學現招聘以下職位"))

    def test_professional_attitude_not_major(self):
        self.assertNotIn("major", parse("具專業精神及良好的酒店服務態度"))

    def test_edu_more_wordings(self):
        cases = {
            "【學歷要求】高等教育,廣東話良好；普通話良好": [4, 1],
            "初中教育,廣東話良好": [2, 1],
            "學歷要求為中等及以上學歷": [3, 1],
            "高等課程或等同學歷（資訊科技相關學科）": [4, 1],
            "建築/土木工程或任何相關專業的學位": [5, 1],
            "Bachelor's or above in Business Admin": [5, 1],
            "【學歷要求】職業技術教育": [3, 1],
            "持有博士學位": [7, 1],
        }
        for t, want in cases.items():
            self.assertEqual(parse(t).get("edu"), want, t)

    def test_bracket_heading_starts_new_clause(self):
        r = parse("具備零售/銷售工作經驗者優先 【學歷要求】高等教育,廣東話良好 【經驗／技能】1年相關工作經驗")
        self.assertEqual(r["edu"], [4, 1])
        self.assertEqual(r["exp"], [1, 1])

    def test_no_experience_required(self):
        self.assertNotIn("exp", parse("土木或建築工程相關專業大學專科或以上學歷；不要求任何工作經驗"))
        self.assertNotIn("exp", parse("持有澳門身份證；無需工作經驗"))

    def test_major_breadth(self):
        r = parse("大學畢業，主修資訊科技/數學/統計/財務/工商管理")
        self.assertEqual(r.get("mb"), 1)
        r = parse("具有金融學、管理學、經濟學或相關學科的博士學位（或即將完成博士學位）")
        self.assertEqual(r.get("mb"), 1)
        self.assertEqual(r["edu"], [7, 1])           # 博士：鬆審查也要篩
        self.assertEqual(parse("會計或相關專業").get("mb"), 1)
        self.assertEqual(parse("Degree in Accounting or related discipline").get("mb"), 1)
        self.assertNotIn("mb", parse("須為會計系畢業"))
        self.assertNotIn("mb", parse("Degree in Accounting"))

    def test_edu_not_required(self):
        for t in ["3.學歷要求: 豁免", "學歷及工作經驗不拘", "有意請親繕履歷、要求待遇、學歷證明及近照等",
                  "歡迎將個人履歷、畢業證書及專業資格證書副本發送", "【學歷要求】不論學歷,廣東話良好"]:
            self.assertNotIn("edu", parse(t), t)


class JobType(unittest.TestCase):
    def test_refine_type(self):
        from common import job_type, refine_type
        self.assertEqual(refine_type("", "宴會員", "兼職易"), "兼職")
        self.assertEqual(refine_type("", "攝影助理", "某公司", "時薪 MOP 80"), "兼職")
        self.assertEqual(refine_type("", "體操教練", "", "Salary: $300/hr"), "兼職")
        self.assertEqual(refine_type("全職", "店員", "", "全職薪金：$18,000 / 兼職時薪：$53"), "全職/兼職")
        self.assertEqual(refine_type("", "文員", "", "", "MOP 50–50/小時"), "兼職")
        self.assertEqual(refine_type("", "ESPRIT 招聘", "", "全職薪金：$18,000 / 兼職時薪：$53"), "全職/兼職")
        self.assertEqual(refine_type("全職", "經理", "", "請說明現時薪金及薪金要求"), "全職")
        self.assertEqual(refine_type("", "跟單文員", "", "如需安排加班按實際時薪1.2倍計算"), "")
        self.assertEqual(job_type("請說明現時薪金"), "")
        self.assertEqual(job_type("Branch Manager", "comply with internal policies and international standards"), "")
        self.assertEqual(job_type("Civil Engineer", "work with construction contractors"), "")
        self.assertEqual(job_type("行政助理", "處理臨時專案或指派的職責"), "")
        self.assertEqual(job_type("設計助理實習生"), "其他")
        self.assertEqual(job_type("CONTRACTOR"), "其他")
        self.assertEqual(job_type("Marketing Intern"), "其他")

    def test_fix_unit(self):
        from common import fix_unit
        self.assertEqual(fix_unit("13000", None, "DAY"), "MONTH")
        self.assertEqual(fix_unit("35000", None, "HOUR"), "MONTH")
        self.assertEqual(fix_unit("60", "60", "HOUR"), "HOUR")
        self.assertEqual(fix_unit("500", None, "DAY"), "DAY")


if __name__ == "__main__":
    unittest.main()
