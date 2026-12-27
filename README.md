# 澳門新招聘

每天自動整理 8 個澳門招聘網站的新招聘，依「第一次出現的日期」列出，並依個人條件篩掉不符合硬性門檻的職位。

收錄網站：jobu.pro、macauhr.com、sendcv.me、macaujobfinder.com、hello-jobs.com、jobwonders.com、job853.com、jobscall.me

## 運作方式

- **每天澳門時間早上 7 點左右**，GitHub Actions 自動執行 `scraper/main.py`，抓取各網站的列表，只讀取新招聘的詳細頁。
- 每則招聘記錄「**第一次被抓到的日期**」。同公司、同職位重新上架，日期仍然算第一次出現的那天，所以長期掛著的招聘不會一直冒出來。但如果之前那則已經從網站下架超過 30 天才又出現，就算新的招聘。
- 不同網站的同一個職位（公司名稱和職位名稱相同）會合併成一則，列出所有來源。
- 網頁放在 GitHub Pages，打開網址就能用。
- 收藏、已投履歷、篩選條件**只存在使用者自己的瀏覽器**，可以連結一個備份檔自動同步（Chrome／Edge），或手動下載備份。

## 第一次設定（只要做一次）

1. 這個專案必須是 **Public（公開）**，GitHub Pages 和 Actions 才能免費使用。
2. 到專案的 **Settings → Pages**，在「Build and deployment」的 **Source** 選 **GitHub Actions**。
3. 到 **Actions** 分頁，如果有提示要啟用 workflows，按啟用。
4. 在 Actions 分頁左邊選「每日更新招聘」，按 **Run workflow** 手動跑第一次。
   - 第一次要讀幾千則詳細頁，可能要 2～5 小時。超過 5 小時會先停下來存檔，剩下的隔天繼續。
5. 跑完後，網址會顯示在 **Settings → Pages** 最上面，通常是 `https://<你的帳號>.github.io/<專案名稱>/`。把這個網址給朋友就好。

## 篩選規則

**篩選條件**（沒填的項目不篩）：包含關鍵字、排除關鍵字、排除公司、工作性質、最低月薪、來源網站。沒寫薪資的招聘照樣顯示。

**我的條件**：學歷、工作經驗、年齡、澳門居民身份證、語言、科系、證照。
- 招聘寫了**硬性要求**而你不符合 → 篩掉，可以在「被條件篩掉」分頁看到原因。
- 只寫「**優先**」「**為佳**」「advantage」「preferred」→ 照常顯示，並標註「優先：…」。
- 「具相關經驗」沒寫年數 → 算至少 1 年。
- 「經驗不拘」「歡迎應屆畢業生」→ 不算經驗門檻。
- 網站本身的「學歷要求」「工作經驗」欄位，一律當作硬性要求。

**不套用門檻篩選的情況**：
- jobscall.me：一篇文章是一間公司的多個職位，各職位要求不同。
- sendcv.me：職位內容是圖片，讀不到文字。

門檻是用關鍵字判斷的，一定會有判斷錯的時候。覺得某則被誤篩，可以到「被條件篩掉」分頁點進原網站確認。

## 修改證照和科系清單

- 證照：`config/certs.json`
- 科系：`config/majors.json`

每一項有 `name`（網頁上顯示的名稱）和 `aliases`（招聘內文可能出現的寫法）。要新增寫法，直接在 GitHub 網頁上編輯檔案、在 `aliases` 裡加一個詞，存檔後隔天更新就會生效。

注意：改了 `aliases` 只影響之後新抓到的招聘，已經判斷過的不會重新判斷。

## 在自己電腦上執行

```bash
pip install -r requirements.txt
```

```bash
python -m unittest discover -s tests
```

```bash
python scraper/main.py --sites jobu,macauhr --max-details 20
```

改了判斷規則（例如 `scraper/requirements.py`）之後，可以用已存的資料重新判斷，不必重新抓網站：

```bash
python scraper/main.py --reparse
```

已存的只有部分要求句子，所以這個指令只會補上原本沒判斷出來的項目，已經判斷過的大多不動。

```bash
cd site && python -m http.server 8000
```

然後打開 `http://localhost:8000`。

## 檔案說明

| 路徑 | 用途 |
|---|---|
| `scraper/main.py` | 主程式：抓取、記錄日期、合併、輸出 |
| `scraper/sites/*.py` | 各網站的抓取方式 |
| `scraper/requirements.py` | 從內文判斷門檻是硬性還是優先 |
| `config/*.json` | 證照、科系清單 |
| `data/state.json` | 抓取記錄（第一次出現日期等），程式自動維護 |
| `site/` | 網頁 |
| `site/data/*.json` | 網頁用的招聘資料，程式自動產生 |
| `.github/workflows/update.yml` | 每日排程 |

## 注意事項

- 網頁只顯示標題、公司、摘要和門檻，點進去會連回原網站，不複製全文。
- 每次請求之間會停 2～5 秒，避免造成網站負擔（jobu.pro 的 robots.txt 要求間隔 5 秒；job853.com 短時間請求太多會暫時拒絕存取）。
- 網站改版時，對應的抓取程式可能失效。網頁左邊「資料來源」會顯示每個網站最後成功更新的日期和錯誤訊息。
- 招聘資料是公開的（任何人知道網址都看得到），但使用者的收藏和個人條件只存在各自的瀏覽器，不會上傳。
