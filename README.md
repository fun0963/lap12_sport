# 大同運動中心人流監測小程式（零 Token 消耗）

純本機 Python 標準函式庫實作的定時監測與視覺化網站，無須任何外部套件或 LLM Token。

## 功能特色
- **零 Token 消耗**：純 Python 腳本直接抓取 `https://www.dtsc-wdyg.com.tw/` 公開 HTML 頁面。
- **營業時間每小時監測**：每日 `06:00 ~ 22:00` 於整點（`XX:00:05`）自動記錄健身房與游泳池人數與容留上限。
- **本機資料庫儲存**：資料保存於 `data/crowd.db`（SQLite）。
- **本機網站折線圖**：提供 `http://127.0.0.1:8765` 儀表板，支援今日 / 近 7 天 / 近 30 天 / 全部 / 自訂日期篩選、人數與使用率（%）切換，以及「立即抓取一次」按鈕。

## 使用方式
1. **無黑框背景常駐啟動（推薦）**：雙擊 `start_bg.bat`（會以 `pythonw.exe` 在背景靜默執行並開啟瀏覽器）。
2. **一鍵關閉背景監聽**：雙擊 `stop_bg.bat` 即可停止背景監聽程序。
3. **終端機前景啟動**：雙擊 `start.bat` 或執行 `python app.py`，開啟瀏覽器前往 `http://127.0.0.1:8765`。
4. **單次抓取模式**（若想搭配 Windows 工作排程器）：
   ```powershell
   python app.py --once
   ```

## GitHub Actions + GitHub Pages（電腦關機也能持續執行）
1. 在 GitHub 建立一個新倉庫（Public 或 Private 皆可；若要使用免費 GitHub Pages，Public 倉庫可直接開啟）。
2. 將本專案推送到 GitHub `main` 分支：
   ```powershell
   git init
   git add .
   git commit -m "init: sports center monitor"
   git branch -M main
   git remote add origin https://github.com/<你的帳號>/<你的倉庫>.git
   git push -u origin main
   ```
3. 開啟 GitHub Pages：
   - 進入倉庫 **Settings → Pages**
   - **Source** 選 `Deploy from a branch`，**Branch** 選 `main`、資料夾選 `/docs`，按 **Save**。
4. 確認排程權限：
   - 進入倉庫 **Actions** 分頁，確認 `Datong Sports Center Hourly Monitor` 已啟用（每日台灣時間 `06:00 ~ 22:00` 每小時自動抓取並更新 `docs/data.json`），也可點擊 **Run workflow** 手動測試。
