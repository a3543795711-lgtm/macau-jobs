/* 澳門新招聘：網頁程式。所有個人資料只存在這個瀏覽器（和使用者自己連結的備份檔）。 */
(() => {
  "use strict";

  const STORE_KEY = "macau-jobs-v1";
  const PAGE_SIZE = 40;
  const TYPES = ["全職", "兼職", "其他"];

  // ---------- 小工具 ----------
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const safeUrl = (u) => (/^https?:\/\//i.test(u || "") ? u : "#");
  const words = (s) => String(s || "").split(/[\s,，、;；]+/).map((w) => w.trim().toLowerCase()).filter(Boolean);
  const fmtDate = (d) => { if (!d) return ""; const [, m, dd] = d.split("-"); return `${+m}月${+dd}日`; };
  const addDays = (d, n) => { const t = new Date(d + "T00:00:00Z"); t.setUTCDate(t.getUTCDate() + n); return t.toISOString().slice(0, 10); };
  // 使用者電腦的當地日期（不能用 toISOString，那是 UTC，澳門早上 8 點前會差一天）
  const localDay = () => { const t = new Date(); return `${t.getFullYear()}-${String(t.getMonth() + 1).padStart(2, "0")}-${String(t.getDate()).padStart(2, "0")}`; };
  const nowIso = () => new Date().toISOString();
  const debounce = (fn, ms) => { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; };

  // ---------- 狀態 ----------
  let META = null;
  let JOBS = [];
  let EDU = {};
  let tab = "new";
  let page = 0; // 目前第幾頁（從 0 算）
  let undoKeys = null; // 剛剛打叉的，給「復原」用
  let toastTimer = null;
  let currentPageKeys = [];

  const defaultStore = () => ({
    version: 1,
    updatedAt: nowIso(),
    filters: { include: "", exclude: "", company: "", types: [], typeUnknown: true, salary: "", sources: [] },
    profile: { mode: "strict", edu: "", exp: "", age: "", res: "", langOn: false, langs: [], majorOn: false, majors: [], certOn: false, certs: [] },
    fav: {},
    nofit: {}, // 不適配：key → 標記的日期
    applied: {},
    visit: { lastDay: null, prevDay: null },
    since: null,
    dateMode: "since", // since：從某天起；day：只看某一天；range：某天到某天
    day: null,
    rangeFrom: null,
    rangeTo: null,
    lastBackup: null,
  });

  let store = loadLocal();

  function loadLocal() {
    try {
      const s = JSON.parse(localStorage.getItem(STORE_KEY));
      if (s && s.version === 1) return mergeDefaults(s);
    } catch (e) { /* 壞掉就重新開始 */ }
    return defaultStore();
  }

  function mergeDefaults(s) {
    const d = defaultStore();
    return { ...d, ...s, filters: { ...d.filters, ...(s.filters || {}) }, profile: { ...d.profile, ...(s.profile || {}) }, visit: { ...d.visit, ...(s.visit || {}) } };
  }

  // touch=false：只是記錄畫面狀態（打開日期、顯示的日期），不算資料變動，
  // 這樣另一台電腦寫進備份檔的收藏、已投履歷不會被這台蓋掉
  function save(touch = true) {
    if (touch) store.updatedAt = nowIso();
    localStorage.setItem(STORE_KEY, JSON.stringify(store));
    if (touch) writeFileSoon();
  }

  // ---------- 備份檔（Chrome / Edge 的 File System Access） ----------
  const fsSupported = "showSaveFilePicker" in window;
  let fileHandle = null;
  let filePerm = "none"; // none | granted | prompt

  function idb() {
    return new Promise((res, rej) => {
      const r = indexedDB.open("macau-jobs", 1);
      r.onupgradeneeded = () => r.result.createObjectStore("kv");
      r.onsuccess = () => res(r.result);
      r.onerror = () => rej(r.error);
    });
  }
  async function idbGet(k) {
    const db = await idb();
    return new Promise((res) => { const q = db.transaction("kv").objectStore("kv").get(k); q.onsuccess = () => res(q.result); q.onerror = () => res(null); });
  }
  async function idbSet(k, v) {
    const db = await idb();
    return new Promise((res) => { const t = db.transaction("kv", "readwrite"); t.objectStore("kv").put(v, k); t.oncomplete = res; t.onerror = res; });
  }
  async function idbDel(k) {
    const db = await idb();
    return new Promise((res) => { const t = db.transaction("kv", "readwrite"); t.objectStore("kv").delete(k); t.oncomplete = res; t.onerror = res; });
  }

  async function readFile() {
    const f = await fileHandle.getFile();
    const txt = await f.text();
    if (!txt.trim()) return null;
    const data = JSON.parse(txt);
    return data && data.version === 1 ? mergeDefaults(data) : null;
  }

  async function writeFile() {
    if (!fileHandle || filePerm !== "granted") return;
    try {
      const w = await fileHandle.createWritable();
      await w.write(JSON.stringify(store, null, 1));
      await w.close();
      store.lastBackup = nowIso();
      localStorage.setItem(STORE_KEY, JSON.stringify(store));
      updateStorageStatus();
    } catch (e) {
      filePerm = "prompt";
      updateStorageStatus();
    }
  }
  const writeFileSoon = debounce(writeFile, 800);

  // 檔案和瀏覽器裡的資料，以比較新的為準
  async function syncWithFile() {
    try {
      const fromFile = await readFile();
      if (fromFile && fromFile.updatedAt > store.updatedAt) {
        const keep = { visit: store.visit, since: store.since };
        store = { ...fromFile, ...keep };
        localStorage.setItem(STORE_KEY, JSON.stringify(store));
        applyStoreToForm();
        render();
      } else {
        await writeFile();
      }
    } catch (e) {
      showBanner("讀取備份檔失敗：" + e.message);
    }
    updateStorageStatus();
  }

  async function initFile() {
    if (!fsSupported) return;
    fileHandle = (await idbGet("file")) || null;
    if (!fileHandle) return;
    const p = await fileHandle.queryPermission({ mode: "readwrite" });
    if (p === "granted") {
      filePerm = "granted";
      await syncWithFile();
    } else {
      filePerm = "prompt";
      showBanner(`要繼續同步備份檔「${esc(fileHandle.name)}」，請按 <button id="reconnect">連線到備份檔</button>`, true);
      $("reconnect").onclick = async () => {
        const r = await fileHandle.requestPermission({ mode: "readwrite" });
        if (r === "granted") { filePerm = "granted"; hideBanner(); await syncWithFile(); }
      };
    }
    updateStorageStatus();
  }

  async function linkFile(create) {
    if (!fsSupported) { alert("這個瀏覽器不支援自動同步檔案，請用 Chrome 或 Edge，或改用「下載一份備份」。"); return; }
    try {
      if (create) {
        fileHandle = await window.showSaveFilePicker({ suggestedName: "macau-jobs-backup.json", types: [{ description: "JSON", accept: { "application/json": [".json"] } }] });
      } else {
        [fileHandle] = await window.showOpenFilePicker({ types: [{ description: "JSON", accept: { "application/json": [".json"] } }] });
      }
    } catch (e) { return; } // 使用者取消
    await idbSet("file", fileHandle);
    filePerm = (await fileHandle.requestPermission({ mode: "readwrite" })) === "granted" ? "granted" : "prompt";
    hideBanner();
    if (create) await writeFile(); else await syncWithFile();
    updateStorageStatus();
  }

  async function unlinkFile() {
    await idbDel("file");
    fileHandle = null;
    filePerm = "none";
    updateStorageStatus();
  }

  function updateStorageStatus() {
    const el = $("storage-status");
    const info = $("file-info");
    $("file-unlink").hidden = !fileHandle;
    if (fileHandle && filePerm === "granted") {
      el.className = "storage-status ok";
      el.textContent = `已自動同步到「${fileHandle.name}」`;
      info.textContent = `目前連結：${fileHandle.name}` + (store.lastBackup ? `（最後寫入 ${new Date(store.lastBackup).toLocaleString("zh-HK")}）` : "");
    } else if (fileHandle) {
      el.className = "storage-status warn";
      el.textContent = `備份檔「${fileHandle.name}」尚未連線`;
      info.textContent = "重新打開網頁後，需要按一下「連線到備份檔」。";
    } else {
      el.className = "storage-status";
      el.textContent = "紀錄只存在這個瀏覽器";
      info.textContent = fsSupported ? "還沒有連結備份檔。" : "這個瀏覽器不支援自動同步，請定期「下載一份備份」。";
    }
  }

  function exportBackup() {
    const blob = new Blob([JSON.stringify(store, null, 1)], { type: "application/json" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `macau-jobs-backup-${localDay()}.json`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 5000);
    store.lastBackup = nowIso();
    save(false);
    updateStorageStatus();
  }

  async function importBackup(file) {
    try {
      const data = JSON.parse(await file.text());
      if (!data || data.version !== 1) throw new Error("不是這個網站的備份檔");
      if (!confirm("載入備份會取代目前瀏覽器裡的收藏、已投履歷和篩選條件，確定嗎？")) return;
      store = mergeDefaults(data);
      save();
      applyStoreToForm();
      render();
    } catch (e) {
      alert("載入失敗：" + e.message);
    }
  }

  // ---------- 橫幅 ----------
  function showBanner(html, keep) {
    const b = $("banner");
    b.innerHTML = html + (keep ? "" : ' <button id="banner-close">知道了</button>');
    b.hidden = false;
    const c = $("banner-close");
    if (c) c.onclick = hideBanner;
  }
  function hideBanner() { $("banner").hidden = true; }

  // ---------- 篩選 ----------
  function filterReasons(j) {
    const f = store.filters;
    const hay = (j._hay ||= [j.t, j.c, j.q, j.s, (j.tg || []).join(" ")].join(" ").toLowerCase());
    const inc = words(f.include);
    if (inc.length && !inc.some((w) => hay.includes(w))) return false;
    const exc = words(f.exclude);
    if (exc.some((w) => hay.includes(w))) return false;
    const comp = words(f.company);
    const c = (j.c || "").toLowerCase();
    if (comp.length && c && comp.some((w) => c.includes(w))) return false;
    if (f.types.length) {
      if (j.ty) {
        const jt = j.ty.split("/");
        if (!jt.some((t) => f.types.includes(t))) return false;
      } else if (f.typeUnknown === false) return false;
    }
    const min = +f.salary || 0;
    const pay = j.sx || j.sm;
    if (min && pay && pay < min) return false;
    if (f.sources.length && !j.src.some(([s]) => f.sources.includes(s))) return false;
    return true;
  }

  // 回傳不符合的門檻（空陣列＝符合）。每一項 {t: 說明, relax: 鬆審查是否放行}
  function profileReasons(j) {
    const p = store.profile;
    const r = j.r;
    const out = [];
    if (!r) return out;
    const add = (t, relax = false) => out.push({ t, relax });
    if (p.edu && r.edu && r.edu[1] === 1 && +p.edu < r.edu[0]) add(`學歷要求${EDU[r.edu[0]]}或以上`);
    if (p.exp !== "" && p.exp != null && r.exp && r.exp[1] === 1 && +p.exp < r.exp[0]) {
      // 只寫「具相關經驗」沒寫年數，或只差 1 年：鬆審查放行
      if (r.exp[2] === 1) add("要求具相關經驗（沒寫年數）", true);
      else add(`要求 ${r.exp[0]} 年以上經驗`, +p.exp >= r.exp[0] - 1);
    }
    if (p.age !== "" && p.age != null && r.age && r.age[2] === 1 && (+p.age < r.age[0] || +p.age > r.age[1])) add(`年齡要求 ${ageText(r.age)}`);
    if (p.res === "no" && r.res === 1) add("須持澳門居民身份證");
    if (p.langOn && r.lang) {
      const miss = Object.entries(r.lang).filter(([l, h]) => h === 1 && !p.langs.includes(l)).map(([l]) => l);
      if (miss.length) add("要求語言：" + miss.join("、"));
    }
    if (p.certOn && r.cert) {
      const miss = Object.entries(r.cert).filter(([c, h]) => h === 1 && !p.certs.includes(c)).map(([c]) => c);
      if (miss.length) add("要求證照：" + miss.join("、"));
    }
    if (p.majorOn && r.major) {
      const hard = Object.entries(r.major).filter(([, h]) => h === 1).map(([m]) => m);
      // 列了好幾個科系或寫「或相關學科」（mb）：鬆審查放行
      if (hard.length && !hard.some((m) => p.majors.includes(m))) add("要求科系：" + hard.join("／"), r.mb === 1);
    }
    return out;
  }

  function ageText(a) {
    if (a[0] && a[1] < 99) return `${a[0]}–${a[1]} 歲`;
    if (a[1] < 99) return `${a[1]} 歲或以下`;
    return `${a[0]} 歲或以上`;
  }

  // 卡片上顯示的門檻和優先條件
  function reqChips(j) {
    const r = j.r || {};
    const hard = [];
    const pref = [];
    const put = (h, txt) => (h === 1 ? hard : pref).push(txt);
    if (r.edu) put(r.edu[1], `${EDU[r.edu[0]]}或以上`);
    if (r.exp) put(r.exp[1], `${r.exp[0]} 年經驗`);
    if (r.age) put(r.age[2], ageText(r.age));
    if (r.res != null) put(r.res, "澳門居民");
    for (const [k, h] of Object.entries(r.lang || {})) put(h, k);
    for (const [k, h] of Object.entries(r.cert || {})) put(h, k);
    const mh = Object.entries(r.major || {}).filter(([, h]) => h === 1).map(([k]) => k);
    const mp = Object.entries(r.major || {}).filter(([, h]) => h === 0).map(([k]) => k);
    if (mh.length) hard.push("科系：" + mh.join("／"));
    if (mp.length) pref.push("科系：" + mp.join("／"));
    return { hard, pref };
  }

  // ---------- 日期 ----------
  let calMonth = null; // 日曆顯示的月份 YYYY-MM

  // 目前選的日期範圍 [from, to]（含頭尾）
  function dateRange() {
    const today = (META && META.today) || "";
    const m = store.dateMode || "since";
    if (m === "day" && store.day) return [store.day, store.day];
    if (m === "range" && store.rangeFrom) return [store.rangeFrom, store.rangeTo || store.rangeFrom];
    return [sinceDate(), today > sinceDate() ? today : sinceDate()];
  }

  function dateText() {
    const m = store.dateMode || "since";
    const [a, b] = dateRange();
    if (m === "day") return `只看${fmtDate(a)}新增`;
    if (m === "range") return store.rangeTo ? `${fmtDate(a)}到${fmtDate(b)}新增` : `${fmtDate(a)}新增（請再點結束日）`;
    return `${fmtDate(a)}起新增`;
  }

  function renderCalendar(counts) {
    const today = META.today;
    const [a, b] = dateRange();
    if (!calMonth) calMonth = (b || today).slice(0, 7);
    const [y, mo] = calMonth.split("-").map(Number);
    const first = new Date(Date.UTC(y, mo - 1, 1)).getUTCDay();
    const nDays = new Date(Date.UTC(y, mo, 0)).getUTCDate();
    const m = store.dateMode || "since";
    document.querySelectorAll("#date-mode button").forEach((x) => x.classList.toggle("active", x.dataset.mode === m));
    $("cal-title").textContent = `${y} 年 ${mo} 月`;
    $("cal-next").disabled = calMonth >= today.slice(0, 7);
    let html = ["日", "一", "二", "三", "四", "五", "六"].map((w) => `<div class="wd">${w}</div>`).join("");
    for (let i = 0; i < first; i++) html += "<div></div>";
    for (let dd = 1; dd <= nDays; dd++) {
      const d = `${calMonth}-${String(dd).padStart(2, "0")}`;
      const n = counts[d] || 0;
      const cls = ["day"];
      if (d > today) cls.push("future");
      if (!n) cls.push("zero");
      if (d >= a && d <= b) cls.push("inrange");
      if (d === a) cls.push("start");
      if (d === b) cls.push("end");
      if (d === today) cls.push("latest");
      html += `<button class="${cls.join(" ")}" data-cal="${d}" ${d > today ? "disabled" : ""}><span class="dn">${dd}</span><span class="cn">${d > today ? "" : n}</span></button>`;
    }
    $("cal-grid").innerHTML = html;
    const hint = { since: "點一個日期：顯示從那天到最新一天新增的招聘。", day: "點一個日期：只顯示那一天新增的招聘。", range: store.rangeFrom && !store.rangeTo ? "請點結束日。" : "先點開始日，再點結束日。" };
    $("cal-hint").textContent = hint[m];
  }

  function sinceDate() {
    return store.since || (META && META.today) || "";
  }

  function defaultSince() {
    const prev = store.visit.prevDay;
    return prev ? addDays(prev, 1) : null;
  }

  function setSince(kind) {
    const days = [...new Set(JOBS.map((j) => j.d))].sort();
    const latest = days[days.length - 1] || META.today;
    if (kind === "last") store.since = defaultSince() || latest;
    else if (kind === "today") store.since = latest;
    else if (kind === "all") store.since = days[0] || latest;
    else store.since = addDays(latest, -(+kind - 1));
    store.dateMode = "since";
    calMonth = store.since.slice(0, 7);
    page = 0;
    save(false);
    render();
  }

  // ---------- 畫面 ----------
  function render() {
    if (!META) return;
    const since = sinceDate();
    const mode = store.profile.mode || "strict";
    const pass = [];
    const hidden = [];
    const nofit = store.nofit || {};
    for (const j of JOBS) {
      if (nofit[j.k]) continue;
      if (!filterReasons(j)) continue;
      const why = profileReasons(j);
      const hard = mode === "strict" ? why : why.filter((w) => !w.relax);
      const soft = mode === "strict" ? [] : why.filter((w) => w.relax);
      if (hard.length) hidden.push([j, hard.map((w) => w.t)]);
      else if (mode === "diff" && !soft.length) continue; // 嚴審查也會出現的，不在「鬆減嚴」裡
      else pass.push([j, null, soft.map((w) => w.t)]);
    }
    const [from, to] = dateRange();
    const inRange = (j) => j.d >= from && j.d <= to;
    const newList = pass.filter(([j]) => inRange(j));
    const hiddenList = hidden.filter(([j]) => inRange(j));

    // 每日數量（套用篩選後）
    const counts = {};
    for (const [j] of pass) counts[j.d] = (counts[j.d] || 0) + 1;
    renderCalendar(counts);

    const favs = Object.values(store.fav).sort((a, b) => (b.added || "").localeCompare(a.added || ""));
    const apps = Object.values(store.applied).sort((a, b) => (b.date || "").localeCompare(a.date || ""));
    const tabsEl = $("tabs");
    tabsEl.querySelector('[data-tab="new"] span').textContent = `(${newList.length})`;
    tabsEl.querySelector('[data-tab="fav"] span').textContent = `(${favs.length})`;
    tabsEl.querySelector('[data-tab="applied"] span').textContent = `(${apps.length})`;
    tabsEl.querySelector('[data-tab="hidden"] span').textContent = `(${hiddenList.length})`;
    const nofitList = JOBS.filter((j) => nofit[j.k]).sort((a, b) => (nofit[b.k] || "").localeCompare(nofit[a.k] || "") || b.d.localeCompare(a.d));
    tabsEl.querySelector('[data-tab="nofit"] span').textContent = `(${nofitList.length})`;
    tabsEl.querySelectorAll("button").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));

    const byKey = new Map(JOBS.map((j) => [j.k, j]));
    let items;
    let note = "";
    if (tab === "new") {
      items = newList;
      const when = dateText();
      note = mode === "diff"
        ? `${when}、鬆審查才會出現（嚴審查會被篩掉）的招聘共 ${newList.length} 則。`
        : `${when}、符合條件的招聘共 ${newList.length} 則（${mode === "loose" ? "鬆審查" : "嚴審查"}）。`;
      if ((store.dateMode || "since") === "since" && !newList.length && since > (META.today || "")) note = "上次打開之後還沒有新的招聘。可以按左邊「最新一天」看最近一次更新的內容。";
    } else if (tab === "hidden") {
      items = hiddenList;
      note = `這些招聘有你不符合的硬性門檻（${dateText()}，共 ${hiddenList.length} 則）。如果發現判斷錯誤，可以直接點進原網站確認。`;
    } else if (tab === "nofit") {
      items = nofitList.map((j) => [j, null]);
      note = `標為不適配的招聘共 ${nofitList.length} 則，不管選哪個日期都不會出現在「招聘」。按「移回」可以放回去。`;
    } else {
      const src = tab === "fav" ? favs : apps;
      items = src.map((s) => [byKey.get(s.k) || snapshotJob(s), null]);
      note = tab === "fav" ? "收藏的招聘（已下架的也會保留）。" : "已投履歷的招聘（已下架的也會保留）。";
    }
    if (!JOBS.length) note = "還沒有招聘資料。第一次自動更新完成後（可能要幾個小時），重新整理這個網頁就會出現。";
    $("list-note").textContent = note;
    const pages = Math.max(1, Math.ceil(items.length / PAGE_SIZE));
    if (page >= pages) page = pages - 1;
    const slice = items.slice(page * PAGE_SIZE, (page + 1) * PAGE_SIZE);
    currentPageKeys = slice.map(([j]) => j.k);
    $("list").innerHTML = slice.length ? slice.map(([j, why, soft]) => card(j, why, soft)).join("") : '<div class="empty">沒有符合的招聘</div>';
    const canBulk = (tab === "new" || tab === "hidden") && slice.some(([j]) => !store.fav[j.k] && !store.applied[j.k]);
    const bulk = canBulk ? '<button class="bulk" data-bulk="1">✕ 這一頁全部標為不適配（收藏、已投履歷的除外）</button>' : "";
    $("pager-top").innerHTML = bulk + pagerHtml(pages);
    $("pager").innerHTML = pagerHtml(pages);
  }

  function pagerHtml(pages) {
    if (pages <= 1) return "";
    const nums = new Set([0, pages - 1]);
    for (let i = page - 2; i <= page + 2; i++) if (i >= 0 && i < pages) nums.add(i);
    const sorted = [...nums].sort((a, b) => a - b);
    let html = `<button data-page="${page - 1}" ${page === 0 ? "disabled" : ""}>‹ 上一頁</button>`;
    let last = -1;
    for (const i of sorted) {
      if (i - last > 1) html += '<span class="gap">…</span>';
      html += `<button data-page="${i}" class="${i === page ? "active" : ""}">${i + 1}</button>`;
      last = i;
    }
    html += `<button data-page="${page + 1}" ${page >= pages - 1 ? "disabled" : ""}>下一頁 ›</button>`;
    return `<span class="pages">${html}</span>`;
  }

  function showToast(html) {
    const t = $("toast");
    t.innerHTML = html;
    t.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { t.hidden = true; undoKeys = null; }, 8000);
  }

  function snapshotJob(s) {
    return { k: s.k, t: s.t, c: s.c, d: s.d, src: s.u ? [[s.site || "原網站", s.u]] : [], gone: true };
  }

  function card(j, why, soft) {
    const fav = store.fav[j.k];
    const app = store.applied[j.k];
    const { hard, pref } = reqChips(j);
    const chips = [];
    if (why) why.forEach((w) => chips.push(`<span class="chip reason">不符：${esc(w)}</span>`));
    if (soft) soft.forEach((w) => chips.push(`<span class="chip note">鬆審查放行：${esc(w)}</span>`));
    hard.forEach((h) => chips.push(`<span class="chip">${esc(h)}</span>`));
    pref.forEach((p) => chips.push(`<span class="chip pref">優先：${esc(p)}</span>`));
    if (j.w) chips.push(`<span class="chip reason">⚠ ${esc(j.w)}</span>`);
    if (j.multi) chips.push('<span class="chip note">一篇有多個職位，門檻請看原文</span>');
    if (j.nt) chips.push('<span class="chip note">內容是圖片，未判斷門檻</span>');
    if (j.gone) chips.push('<span class="chip note">已從網站下架或超過保存期限</span>');
    const meta = [];
    if (j.d) meta.push(`<span>第一次出現：<b>${fmtDate(j.d)}</b></span>`);
    if (j.sal) meta.push(`<span>薪資：<b>${esc(j.sal)}</b></span>`);
    if (j.ty) meta.push(`<span>${esc(j.ty)}</span>`);
    if (j.loc) meta.push(`<span>${esc(j.loc)}</span>`);
    const first = j.src[0] ? safeUrl(j.src[0][1]) : "#";
    const links = j.src.map(([s, u]) => `<a href="${esc(safeUrl(u))}" target="_blank" rel="noopener noreferrer">${esc(s)}</a>`).join("");
    const q = j.q ? `<button class="toggle-q" data-q="${esc(j.k)}">顯示要求原文</button><div class="q" id="q-${esc(j.k)}" hidden>${esc(j.q)}</div>` : "";
    return `<article class="card ${app ? "applied" : ""}">
      <div class="card-head">
        <div>
          <h3><a href="${esc(first)}" target="_blank" rel="noopener noreferrer">${esc(j.t || "（沒有標題）")}</a></h3>
          <div class="company">${esc(j.c || "（公司未公開）")}</div>
        </div>
        <div class="actions">
          <button data-fav="${esc(j.k)}" class="${fav ? "on" : ""}">${fav ? "★ 已收藏" : "☆ 收藏"}</button>
          <button data-apply="${esc(j.k)}" class="${app ? "applied-on" : ""}">${app ? `${fmtDate(app.date)}已投` : "標記已投履歷"}</button>
          ${(store.nofit || {})[j.k] ? `<button data-nofit="${esc(j.k)}" class="restore">↩ 移回</button>` : (j.gone ? "" : `<button data-nofit="${esc(j.k)}" class="nofit" title="不適配：以後不再出現在「招聘」">✕ 不適配</button>`)}
        </div>
      </div>
      <div class="meta">${meta.join("")}</div>
      ${chips.length ? `<div class="chips">${chips.join("")}</div>` : ""}
      ${j.s ? `<div class="summary">${esc(j.s)}</div>` : ""}
      ${q}
      <div class="links">來源：${links}</div>
    </article>`;
  }

  function jobSnapshot(j) {
    return { k: j.k, t: j.t, c: j.c, d: j.d, u: j.src[0] && j.src[0][1], site: j.src[0] && j.src[0][0] };
  }

  function findJob(k) {
    return JOBS.find((j) => j.k === k) || store.fav[k] && snapshotJob(store.fav[k]) || store.applied[k] && snapshotJob(store.applied[k]);
  }

  // ---------- 表單 ----------
  function checks(container, values, selected, name) {
    container.innerHTML = values.map((v) => `<label><input type="checkbox" name="${name}" value="${esc(v)}" ${selected.includes(v) ? "checked" : ""}> ${esc(v)}</label>`).join("");
  }

  function buildForm() {
    checks($("f-types"), TYPES, store.filters.types, "type");
    checks($("f-sources"), META.sources.map((s) => s.name), store.filters.sources, "source");
    checks($("p-langs"), META.langs, store.profile.langs, "lang");
    checks($("p-majors"), META.majors, store.profile.majors, "major");
    checks($("p-certs"), META.certs, store.profile.certs, "cert");
    const sel = $("p-edu");
    sel.innerHTML = '<option value="">（不篩）</option><option value="0">未完成小學</option>' +
      Object.entries(EDU).map(([k, v]) => `<option value="${k}">${esc(v)}</option>`).join("");
    applyStoreToForm();
  }

  function applyStoreToForm() {
    const f = store.filters;
    const p = store.profile;
    $("f-include").value = f.include;
    $("f-exclude").value = f.exclude;
    $("f-company").value = f.company;
    $("f-salary").value = f.salary;
    $("p-edu").value = p.edu;
    document.querySelectorAll('input[name="p-mode"]').forEach((i) => (i.checked = i.value === (p.mode || "strict")));
    $("p-exp").value = p.exp;
    $("p-age").value = p.age;
    $("p-res").value = p.res;
    $("p-lang-on").checked = p.langOn;
    $("p-major-on").checked = p.majorOn;
    $("p-cert-on").checked = p.certOn;
    const setChecks = (id, arr) => $(id).querySelectorAll("input").forEach((i) => (i.checked = arr.includes(i.value)));
    setChecks("f-types", f.types);
    $("f-type-unknown").checked = f.typeUnknown !== false;
    setChecks("f-sources", f.sources);
    setChecks("p-langs", p.langs);
    setChecks("p-majors", p.majors);
    setChecks("p-certs", p.certs);
    $("p-langs").classList.toggle("disabled", !p.langOn);
    $("p-majors").classList.toggle("disabled", !p.majorOn);
    $("p-certs").classList.toggle("disabled", !p.certOn);
  }

  function readForm() {
    const f = store.filters;
    const p = store.profile;
    f.include = $("f-include").value;
    f.exclude = $("f-exclude").value;
    f.company = $("f-company").value;
    f.salary = $("f-salary").value;
    const got = (id) => [...$(id).querySelectorAll("input:checked")].map((i) => i.value);
    f.types = got("f-types");
    f.typeUnknown = $("f-type-unknown").checked;
    f.sources = got("f-sources");
    p.edu = $("p-edu").value;
    p.mode = (document.querySelector('input[name="p-mode"]:checked') || {}).value || "strict";
    p.exp = $("p-exp").value;
    p.age = $("p-age").value;
    p.res = $("p-res").value;
    p.langOn = $("p-lang-on").checked;
    p.majorOn = $("p-major-on").checked;
    p.certOn = $("p-cert-on").checked;
    p.langs = got("p-langs");
    p.majors = got("p-majors");
    p.certs = got("p-certs");
    $("p-langs").classList.toggle("disabled", !p.langOn);
    $("p-majors").classList.toggle("disabled", !p.majorOn);
    $("p-certs").classList.toggle("disabled", !p.certOn);
  }

  const onFormChange = debounce(() => { readForm(); page = 0; save(); render(); }, 250);

  function bind() {
    document.querySelector(".side").addEventListener("input", (e) => {
      if (e.target.id === "import") return;
      onFormChange();
    });
    $("date-mode").addEventListener("click", (e) => {
      const b = e.target.closest("button[data-mode]");
      if (!b) return;
      const [a, z] = dateRange();
      const m = b.dataset.mode;
      if (m === store.dateMode) return;
      // 換模式時沿用目前選的日子
      if (m === "since") store.since = a;
      if (m === "day") store.day = a;
      if (m === "range") { store.rangeFrom = a; store.rangeTo = z; }
      store.dateMode = m;
      page = 0; save(false); render();
    });
    $("cal-prev").onclick = () => { const [y, m] = calMonth.split("-").map(Number); calMonth = m === 1 ? `${y - 1}-12` : `${y}-${String(m - 1).padStart(2, "0")}`; render(); };
    $("cal-next").onclick = () => { const [y, m] = calMonth.split("-").map(Number); calMonth = m === 12 ? `${y + 1}-01` : `${y}-${String(m + 1).padStart(2, "0")}`; render(); };
    $("cal-grid").addEventListener("click", (e) => {
      const b = e.target.closest("button[data-cal]");
      if (!b || b.disabled) return;
      const d = b.dataset.cal;
      const m = store.dateMode || "since";
      if (m === "since") store.since = d;
      else if (m === "day") store.day = d;
      else if (!store.rangeFrom || store.rangeTo) { store.rangeFrom = d; store.rangeTo = null; }
      else if (d < store.rangeFrom) { store.rangeTo = store.rangeFrom; store.rangeFrom = d; }
      else store.rangeTo = d;
      page = 0; save(false); render();
    });
    document.querySelectorAll(".quick button").forEach((b) => (b.onclick = () => setSince(b.dataset.since)));
    $("tabs").addEventListener("click", (e) => {
      const b = e.target.closest("button[data-tab]");
      if (b) { tab = b.dataset.tab; page = 0; render(); window.scrollTo({ top: 0 }); }
    });
    const onPager = (e) => {
      const b = e.target.closest("button[data-page]");
      if (b && !b.disabled) { page = +b.dataset.page; render(); window.scrollTo({ top: 0 }); return; }
      if (e.target.closest("[data-bulk]")) {
        store.nofit ||= {};
        const day = localDay();
        const keys = currentPageKeys.filter((k) => !store.fav[k] && !store.applied[k] && !store.nofit[k]);
        keys.forEach((k) => (store.nofit[k] = day));
        undoKeys = keys;
        save(); render(); window.scrollTo({ top: 0 });
        showToast(`已將 ${keys.length} 則標為不適配。<button data-undo="1">復原</button>`);
      }
    };
    $("pager-top").addEventListener("click", onPager);
    $("pager").addEventListener("click", onPager);
    $("toast").addEventListener("click", (e) => {
      if (!e.target.closest("[data-undo]") || !undoKeys) return;
      undoKeys.forEach((k) => delete store.nofit[k]);
      undoKeys = null;
      $("toast").hidden = true;
      save(); render();
    });
    $("list").addEventListener("click", (e) => {
      const fav = e.target.closest("[data-fav]");
      const app = e.target.closest("[data-apply]");
      const tq = e.target.closest("[data-q]");
      const nf = e.target.closest("[data-nofit]");
      if (nf) {
        const k = nf.dataset.nofit;
        store.nofit ||= {};
        if (store.nofit[k]) delete store.nofit[k];
        else { store.nofit[k] = localDay(); undoKeys = [k]; showToast(`已標為不適配。<button data-undo="1">復原</button>`); }
        save(); render();
        return;
      }
      if (fav) {
        const k = fav.dataset.fav;
        if (store.fav[k]) delete store.fav[k];
        else { const j = findJob(k); if (j) store.fav[k] = { ...jobSnapshot(j), added: nowIso() }; }
        save(); render();
      } else if (app) {
        const k = app.dataset.apply;
        if (store.applied[k]) {
          if (!confirm("取消「已投履歷」標記？")) return;
          delete store.applied[k];
        } else {
          const j = findJob(k);
          if (j) store.applied[k] = { ...jobSnapshot(j), date: localDay() };
        }
        save(); render();
      } else if (tq) {
        const el = document.getElementById("q-" + tq.dataset.q);
        if (el) { el.hidden = !el.hidden; tq.textContent = el.hidden ? "顯示要求原文" : "隱藏要求原文"; }
      }
    });
    $("file-create").onclick = () => linkFile(true);
    $("file-open").onclick = () => linkFile(false);
    $("file-unlink").onclick = unlinkFile;
    $("export").onclick = exportBackup;
    $("import").addEventListener("change", (e) => { if (e.target.files[0]) importBackup(e.target.files[0]); e.target.value = ""; });
  }

  function renderSources() {
    $("sources").innerHTML = META.sources.map((s) =>
      `<li>${esc(s.name)}：${s.ok ? `${fmtDate(s.ok)}更新，${s.listed ?? "?"} 則` : "尚未成功"}${s.error ? ` <span class="err">（${esc(s.error)}）</span>` : ""}</li>`).join("");
  }

  // ---------- 開始 ----------
  async function start() {
    try {
      const [m, j] = await Promise.all([
        fetch("data/meta.json", { cache: "no-cache" }).then((r) => r.json()),
        fetch("data/jobs.json", { cache: "no-cache" }).then((r) => r.json()),
      ]);
      META = m;
      JOBS = j;
      EDU = m.edu;
    } catch (e) {
      $("list").innerHTML = `<div class="empty">資料載入失敗：${esc(e.message)}</div>`;
      return;
    }
    $("updated").textContent = `資料更新：${META.updated}，共 ${JOBS.length} 則招聘`;

    // 記錄打開的日子：換了一天才更新，同一天重開看到的內容一樣
    if (store.visit.lastDay !== META.today) {
      store.visit.prevDay = store.visit.lastDay;
      store.visit.lastDay = META.today;
      store.since = defaultSince() || META.today;
      store.dateMode = "since";
      save(false);
    }
    buildForm();
    bind();
    renderSources();
    updateStorageStatus();
    render();
    await initFile();
    const marks = Object.keys(store.fav).length + Object.keys(store.applied).length + Object.keys(store.nofit || {}).length;
    if (!fileHandle && marks > 0) {
      const last = store.lastBackup ? new Date(store.lastBackup) : null;
      if (!last) showBanner("你的收藏、已投履歷和不適配紀錄只存在這個瀏覽器，還沒有備份過。建議到左邊「備份與存檔」按「建立新備份檔」。");
      else if (Date.now() - last.getTime() > 14 * 864e5) showBanner("你的收藏、已投履歷和不適配紀錄只存在這個瀏覽器，超過兩星期沒有備份了。建議到左邊「備份與存檔」連結一個備份檔。");
    }
  }

  start();
})();
