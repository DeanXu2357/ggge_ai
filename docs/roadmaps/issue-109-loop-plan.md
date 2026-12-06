# #109 第一版迴圈計畫

> Type: working—#109、#110、#111 的計畫與執行清單；合併關閉 #109 前刪除

標記：［確認］＝使用者明確確認；［提案］＝Claude 提出，等使用者裁定；
［假設］＝沒有驗證的推測，附上來源。

本文件只記還沒做完的工作、待裁定的事項，以及仍然約束後續工作的裁定。做完的工作與已經實作的裁定以
程式碼與提交紀錄為準；2026-11-18 整理前的全文在提交 `a6ee5b7`，2026-11-25 整理前的全文在提交
`a552f51`。

用語：「錄影」指 `data/ui_recordings/20261014-234132`，「discovery」指它底下的 `discovery/` 目錄。
「判例」指 `data/labeled/cases.jsonl` 裡使用者裁定的資料。

## 1. 現況（2026-11-25）

- 分支 `issue-109-stage-detail` 已合併 `issue-109-seen-map`（`86f2ea6`），並完成單位詳情數值探查與
  存檔全鏈路（`5766ebc`～`b37e20c`）。
- 實機最新進度：UC HARD 1 的 run `20261116-150140` 存出 25×20 地圖與 18 台單位（尚未跑新版的單位詳情
  數值探查與 `0010_stage_unit_detail` migration）。
- 測試：`tests/ggge_ai_2` 4100 個通過、8 個失敗（皆列在 §5：AUTO 光暈 2、省電變暗 3、名稱遮罩 3）；
  `pyright` 零錯誤。

### 已完成項目（細節見程式碼與提交紀錄）

- **UI 模型與搜尋**：`screenmodel` 改 JSON（`assets/screen_model/screens.json`）、`uisim` 合併為
  `stages.json` 單一來源（含合法性／建模檢查、群組 `recall_entry`、長按簡易視窗、`UiOperation`）、
  獨立 `uisearch`（`BfsUiSearch`）與顯式錯誤處理。
- **單位詳情判讀（數值）**：`unitdetailparser` 讀五個區塊、標籤形狀檢查（`BlocksNotShown`）、
  `DIGITS_FROM` 字型共用、`unmatched` 欄位紀錄與 `UnmatchedFrameSaver` decorator（已接上 `run_loop_v2.py`）。
- **套件邊界與合約收斂**：辨識細節收攏於 `interpreter` 之下（`test_package_boundary.py` 強制檢查）、
  `Situation.unit_detail`（`SeenUnitDetail`）、`belief/contract.py` 自行擁有 `Phase` / `MapReading` /
  `UnitDetailReading` 純資料型別、`MapSyncPlanner` 與 `MapSyncPlan` 解耦並以 `frame_seq` 追蹤。
- **探查與存檔**：`MapSyncPlanner` 於地圖完成後透過 `uisearch` 開啟／切換／關閉單位詳情頁並收集非可控
  單位數值；`StageUnit.detail`、`0010_stage_unit_detail` migration、`stage_survey` 聚合與差分比對、
  `StagePlanController` 結算存檔。
- **測試效能**：opt-in `pytest-xdist` 平行執行（`62a25d7`）。

### #109 驗收條件

| 驗收 | 狀態 |
|---|---|
| 1 實機從選關跑到掉落獎勵，回到關卡清單 | 未達成。實機停在舊版地圖探查；單位詳情實機驗證、交給戰鬥、戰鬥計畫、結算畫面都還沒有 |
| 2 每一步記錄 UiSim 預測與 interpreter 結果 | `steps.jsonl` 記 `expected` 與 `interpreted`，`LoggedInterpreter` 記哪一條 interpreter 認出；尚未逐條對照驗收文字 |
| 3 LLM 稽核抽樣 | 未做，不在本計畫內 |
| 4 AUTO | `battle_info_preview` 的 AUTO 檢查已做。開著 AUTO 進入戰鬥後按「重試」重來：缺「重試」的 `to`（§2.5） |
| 5 沒有進度時的處理 | 未做，不在本計畫內 |
| 6 錄影重播測試 | 未做，不在本計畫內；最後單獨提交 |

## 2. 尚未完成的待辦［提案的順序］

### 2.1 單位詳情實機驗證與後續缺口

- **實機驗證（套用 `0010_stage_unit_detail` migration 後）**：
  - 驗證長按簡易視窗進入詳情頁、總覽／分頁切換、回總覽寫入 DB 與差分比對。
  - 收集實機出現 `unmatched` 或 `BlocksNotShown` 的幀，補進判例、模板與測試（目前狀態只有「一般」模板；
    `power` 的 `7` 只有 1 個樣本；分頁淡入滑入時標籤分數是否低於 0.8 未驗證）。
- **主動、被動技能與三個內頁**（［確認，2026-11-23］不在第一階段數值範圍，待做）：
  - `mech_normal_info`、`pilot_normal_info`、`weapon_info` 進出未建進 `stages.json`（錄影 #521→#523、
    #529→#531、#532→#534 未拍到點擊位置）；其「關閉」目前寫回戰鬥畫面，但錄影顯示回單位詳情頁
    （［假設，使用者］狀態記憶問題）。
- **部隊名單版單位詳情補齊**：
  - 量按鈕位置：`roster_list_enemy` 全部按鈕、四個戰鬥畫面的單位圖示（「敵軍」分頁缺幀）；實機量部隊名單版
    各頁確定按鈕位置。
  - 補 `unit_detail_action_roster`、`unit_detail_ability_roster`、`unit_detail_summary_roster` 的判例幀
    與 screen model 定義。
  - 決定 `_roster` 版與戰鬥中版 `recall_entry` 記憶要如何共用（目前各自算）。
- **plan trace 補記單位詳情讀數**：目前只記地圖讀數，`scripts/analyze_run.py` 重播到單位詳情頁時
  `replay_same` 為 false。
- **`loop.py` 候選畫面暫時處理**：因拖曳誤觸會開出單位詳情且 `battle_prep_attack` 沒有長按轉移，目前
  `candidates` 暫時額外加入四個單位詳情頁，待後續視情況收斂。

### 2.2 danger band 與操作過濾（第二階段）

- ［確認，2026-11-22］另外做。方向：planner 自己排除不能做的操作，`uisim` 不另定義 danger band，剩下的
  按鈕位置與觸發範圍可併進 successors。
- 現況：danger band 只有 `ap_recovery_overlay` 的「鑽石」列；`series_intro_anime` 在過場畫面上，`uisim`
  查不到。actuator 用 band 當最後防線（`GestureBlocked`）。
- ［提案］`Operation` 加觸發範圍、移除 `forbidden`；每步 band 改為該畫面未被允許操作的觸發範圍；agent 建
  搜尋時注入固定排除名單（鑽石），避免漏寫過濾的 planner 花掉付費貨幣。
- ［提案］操作過濾改用純資料／語意分類，取代目前 `_way_back` 依賴 `__back` / `__close` 字串後綴與
  `stage_plan_controller.py` / `generic_plans.py` 裡的裸按鈕字串；並評估黑名單 vs 白名單（`MapSyncPlanner`
  本質為白名單，否則 BFS 會挑 1 步回總覽的「開戰」或「待機」）。

### 2.3 探查策略

- 修復不確定格循環：planner 目標每步重選、不記得解不掉的目標（UC HARD 2 run `20261112-171946` 找上邊界
  來回約 12 次，每次滑 1–3 格、每輪 ~6.5 秒）。
- ［確認］可考慮先探完全部邊界再拼圖；收起可操作單位 HUD 讓邊界拉到中央。開發階段探查不中斷，成品需加
  探索上限與停止條件。
- ［確認］滑動誤觸成點擊先不處理，等實測頻率再決定。
- **地圖縮放處理**（2026-12-03）：若進場時地圖不在預設縮放檔位（例如 run `20261203-014739` 格寬 `91–94 px`、
  正常為 `127 px`），寫死的 `CELL_PIXELS = 125` 會使推鏡過衝並反覆震盪，地形框模板也因尺度不符全部讀不到。
  後續需處理縮放偵測、還原或依實際格寬換算。

### 2.4 關卡資料其餘欄位

- **`deploy_cells`**：［確認］出擊點依出擊欄位順序分配；出擊隊伍在進關前設定並記在 belief，進關後比對
  機體名稱模板得出出擊點順序。設定隊伍流程未寫，先手動設定；實機皆派滿，空出擊點暫不處理。
- **`victory`、`events`、`rules`**：［確認］細節與資料來源未定。
- **app 版本值來源**：待確認是否沿用目前 `adb dumpsys` 取法。
- ［確認］先不做第三方陣營。
- **`pilot_condition.state` 與 `pilot_condition.damage` schema 清理**（2026-12-03）：［確認］單位詳情摘要頁只需讀取數字
  `mp` / `mp_max`，狀態文字與傷害補正交由 battle engine 依 MP 建模推算，已停止在 `unitdetailparser/summary.py`
  解析 `state` 與 `damage`（固定回傳 `None`）。目前先保留 PostgreSQL 的 `pilot_condition_state` /
  `pilot_condition_damage` 欄位與各層 `PilotCondition` 結構，後續再安排 migration 與契約清理。

### 2.5 驗收 1 的其餘畫面（確定性辨識）

- 目前 screen model 只定義 8 個戰鬥畫面與 5 個單位詳情畫面，其餘靠 LLM fallback。
- 主線待補確定性辨識（元素參考 2026-10-22 discovery run7/run9 紀錄）：
  - 選關：`stage_chosen`、`series_list`、`series_stage_info`、`story_stage_list`、`sortie_prep`
  - 戰鬥：`non_player_phase_battle_view`（［假設］錄影無「第三軍回合」，#1113 對不上標題）、
    `battle_main_setting`、`challenge_battle_check`
  - 結算：`battle_score_result`、`exp_reward_result`、`drop_reward_result`
- 延後辨識（主線不主動進入，出現時回傳 None 並停下紀錄）：
  - 戰鬥支線：`battle_prep_detail`、`battle_settings_in_battle`、`win_condition_overlay`
  - 選關支線：`ap_recovery_overlay`、`ap_recovery_item_check`（#109 不做 AP 補充）、`eternal_stage_list`、
    `event_stage_list`、`training_stage_list`、略過相關畫面、`roster_all_edit`、`reward_detail`、
    `stage_allow_list`、`damage_report`
- 「重試」「放棄」「不挑戰」的 `to`：錄影無證據，待實機補齊。

### 2.6 交給戰鬥

- ［確認］探查統合出最初地圖狀態後匯入 battle engine，再交給戰鬥 planner（探查過程不下第一手；戰鬥計畫見
  #105）。battle engine 載入地圖介面尚未實作。
- ［確認］探查結束後 `MapReading` 是權威，battle engine 輔助驗證不經 mapgeom；M/T/W 為差分比對證據。
- 戰鬥中世界格號與畫面格號對位（可信度：甲＝格線與邊界、乙＝`controllable` 與 `selected`、丙＝單位分布
  與 M/T/W）：
  - ［提案］看得到邊界的那一軸用甲；有選中單位用乙相減；兩者皆無時用丙對照 battle engine 盤面。
- TURN 數字辨識：`MapReading.turn` 目前永遠為 None。
- `AutoOffPlan` 狀態（`UNTOUCHED` / `PENDING` / `CONFIRMED`）後續供戰鬥計畫判斷 lost sync。

### 2.7 interpreter 收尾

- 離線驗收：標記幀畫面一致率、已裁定地圖幀走完整個 interpreter。
- 接回候選：`interpret(frame, candidates)` 目前忽略 `candidates`。
- ［確認］相似畫面同時符合時需記錄下來供補規則：目前 `LoggedInterpreter` 看不到 screen model 的 `matched`，
  尚未落實。

### 2.8 不在本計畫內

- #109 驗收 3（LLM 稽核抽樣）、驗收 5（停留上限與詢問 LLM）、驗收 6（錄影重播測試）。
- #111 驗收 4：`test_uisim_recording.py` 已刪除，驗收方式未定。

### 2.9 地形與地形適性探查的後續（2026-12-01）

探查已完成。UC HARD 1 的 run `20261201-154626` 讀到 500／500 格，使用者看過探查地圖後確認沒有問題，資料庫也已
更新。裁定、數據與查證過程的全文在提交 `10f633f` 的 `docs/roadmaps/issue-109-terrain.md`。

還沒做或還沒驗證：
- 「敵軍全滅」文字還不在 HUD 範圍內。最上排沒有上一格，仍用測試手機的固定座標。文字位置或長度不同的關卡可能
  不適用。
- 還沒有實機驗證：水面、海中、空中、陸地、複合地形、大型單位的藍框、NPC 友軍，以及其他陣營標籤。
- 目前只處理「我軍」與「敵軍」標籤，其他標籤等有案例再擴充。可控制的 NPC 友軍還不會存檔。
- 用藍框補有單位的格子是暫時的實驗性做法：一格可能還有其他地形，大型單位的每一格都寫入同一個地形。
- 左右兩個地形圖示同時被蓋住時，3 個圖示會讀成 1 個。［確認］等遇到案例再處理。
- 樣本少：水面與海中的地形圖示各 2 個，適性的 △ 有 2 個。
- 執行不保存文字答案。`survey-map` 會重讀裁圖，結果可能和執行時不同。

仍然有效的裁定：
- ［確認］判斷範圍是地圖框扣掉 HUD。目標的上一格在地圖上、但不在判斷範圍內時，先往上移動鏡頭。
- ［確認］地形以二值化圖案判斷。`mech_panel` 只檢查方形區塊，不要求花紋，也不影響其他元件。
- ［確認］保留 `17aefa1`：被切到的大型單位不當作拼圖的證據。
- ［確認］每筆判例都要有 `added_at`。`survey-map` 只手動使用，不接進主迴圈，也不做比對功能。

### 2.10 battle engine 輸入資料探查的後續（2026-12-06）

「組合資訊」、我方單位、全名、標籤與系列的判讀、缺漏重訪、`survey_result.json` 與完整性檢查都已提交。
裁定、查證事實與審核附註的全文在提交 `6086d37` 的 `docs/roadmaps/issue-109-battle-input.md`。
2026-12-06 的五輪實機測試見 `issue-109-device-test-20261206.md`。

還沒做，或還沒確認做完：
- 用 `data/draft/try_logos.py` 測試 logo 照抄與轉中文，結果給使用者看。
- 備份正式資料庫，套用 migration `0014`、`0015`。套用前再向使用者確認一次。
- 使用者審核 `data/draft/` 的草稿案例與測試，通過後移進 `data/labeled/` 和正式測試。
- 使用者判讀實機 `--resurvey` 結果的 `survey-map` 頁。
- UC HARD 1 沒有內容不是「無」的「修正效果」樣本，`i` 頁也沒有樣本。遇到時保存畫面，判定資料不足。
- 已知缺口，這次不做：勝敗條件、事件與增援、支援人員主動技能、支援人員被動的來源與數值、部隊編組、突破、
  SP 化／SSP 化、使用的支援人員、中文名稱對應 datamine id、系列的中文對照修正。

未驗證假設：
- 系列卡片的第三、四欄沒有樣本，［假設］間距與前兩欄相同。
- ［假設］每把 MAP 武裝都有彈藥數。
- PNG 的「組合資訊」只有一張樣本（F91）。

仍然有效的裁定：
- ［確認］「資料足夠」是完整性檢查：`load` 需要的每個欄位都有來源。「確實沒有」算完整，「沒讀到」才算缺漏。
  它不代表模擬結果準確。
- ［確認］敵方、不可控制的友軍和我方讀一樣多。一台單位的必要資料都讀到才算完成；有缺漏就只補缺少的頁面，每台
  最多重訪 2 次，仍有缺漏就以「資料不足」結束，記錄單位、欄位、原因和幀。
- ［確認］我方資料不進 PostgreSQL，寫在 run 目錄的 `survey_result.json`，資料不足時也寫。關卡資料以「關卡＋app
  版本＋run 編號」區分，`--resurvey` 新增一份，不覆寫、不比對差異。資料不足時不寫資料庫。
- ［確認］標籤存 LLM 讀到的文字和裁圖，不對應 datamine id，同一標籤的不同寫法只列出。系列先照抄 logo 原文再轉
  中文，兩份都存，兩份都有才算完整。
- ［確認］新案例先放 `data/draft/`，使用者一次審核後才加入 `data/labeled/cases.jsonl`。

## 3. 待使用者裁定與未驗證假設

### 尚未裁定的實作決定

- **chevron 全畫面搜尋（`42f10a2`）**：已改從單位往上找，但保留全畫面搜尋與 `_chevron_units`（以 Warning
  標明）；刪掉會讓 4 台被遮住環的已裁定單位消失（單位辨識率 0.983 → 0.949）。待裁定去留。
- **遮擋元件與地圖偵測參數（`a0632c3`、`971a17a`、`0ef7d3a`）**：HSV value 通道比對、說明欄只用左白線、
  下排停用圓鈕推斷、圓鈕環形門檻 0.9、簡略面板直邊門檻 7、`markers.py` 尚未改由 `MapScope` 帶。
- **單位判讀規則**：中段被擋住的寬血條若中段格線仍可見就排除；面板圖示顏色取中央半徑 0.42 的圓。
- **`screenmodel` 內容值檢查**：載入時不檢查 `content` 值（打錯字時條件永遠不成立），是否需要額外驗證待定。

### 未驗證假設

- ［假設］長按簡易視窗期限 15 秒（錄影與 run 皆無長按幀證據，`dc6cd47`）。
- ［假設］單位詳情總覽頁數值不交替（僅看過 map20261112 的 5 幀）；分頁等待交替加成上限 `TAB_WAIT = 10s`。
- ［假設］`uisim/history.py` 目前無從外層群組入口直接打開的內層群組；若有，從內層返回外層入口會被視為重新
  打開外層群組。
- ［假設］五顆按鈕位置為目測量（`9d86830`）；戰鬥準備的行動選擇面板與技能畫面返回轉移尚未逐條確認。

## 4. 尚未解決的問題與限制

- **已知失敗的測試（共 8 個）**：
  - ［確認，2026-10-26］維持失敗：AUTO 鍵光暈誤讀（`test_auto_cue` 2 個，rec20261014-504）、載入畫面過暗
    誤讀成 `power_save_dim`（`test_power_save_cue` 3 個，rec20261014-1745～1747）。
  - 暫不修：共同後綴名稱遮罩分不開（「裘亞克 (吉翁殘黨軍)」與「索格克 (吉翁殘黨軍)」0.82 vs 同名最低
    0.861，`test_unit_panel` 3 個）。
- **未查明原因**：
  - UC HARD 2 取樣曾連續 5 次點空白格無移動標記，之後恢復正常。
  - run `20261112-171531` #22 點 (8,3) 點到我方 V2 開出移動畫面（推測該幀誤判成不可控制）。
  - ［假設］長按開詳情後按「關閉」回總覽記為 `matched: false`（`stages.json` 結果狀態缺 AUTO 與單位列表）。
- **辨識限制**：
  - 單位詳情：狀態只有「一般」模板、總覽頁只看過 5 幀、`_roster` 總覽無判例、`power` 的 `7` 僅 1 樣本。
  - 地圖與 HUD：下排列尾暗圓鈕漏抓、缺「隱藏軍回合」標題原型、`player_phase_overview` 未判 ≡（我方展演會
    誤通過）、光效蓋住圓鈕文字分數低且無未知字回報、血條只涵蓋滿 HP（3 格寬僅 1 例）、選取敵機圓擬合只涵蓋
    1 格、地形水面／海中樣本少、點擊敵機過渡幀誤讀成點擊標記、單位判讀容錯層判定方式未定。
- **架構技術債**：
  - `review` 命名失誤，且迴圈未把計畫結束原因（達標／連續不符／失效）傳給 controller。
  - 過場跳過比對、mismatch 上限、讀不到畫面停手留在 loop 中，尚未整理進 belief 合約。
  - `history` 屬 controller 狀態卻放在 loop；跨多關執行時 `AutoOffPlan` 何時重設 `UNTOUCHED` 未定。
  - `Belief.history` 長時間執行的記憶體成長處理未定。
  - 信念未知 AUTO 模式時第一次讀到 AUTO 會 mismatch 一次（2026-10-25 決定先不處理）。
- **其他**：
  - 清單捲動位置（#111 延後）；不符編隊標籤按「出擊」後的 0.5 秒拒絕提示迴圈看不到
    （`data/datasets/sortie_rejected_20261024/`）。

## 5. 仍然有效的工作規則

- ［確認］節點是 loop agent 能控制的 UI 狀態；loading 與展演畫面是過場，不是節點。
- ［確認］目的：確認規則、寫下規則；之後大量執行只比對規則與觀察差異。
- ［確認］每個單元一個職責、一個提交。完成條件：`uv run pytest tests/ggge_ai_2 -q` 除了 §4 列的 8 個失敗
  全部通過；`uv run pyright` 零錯誤；註解只寫 why 與 warning。
- ［確認］中間的 commit 保持全綠：改合約時一起修呼叫方，暫時橋接需加 Warning 註解寫明何時移除。
- ［確認］辨識細節收攏在 `interpreter` 之下（`test_package_boundary.py` 強制 `mapparser` /
  `unitdetailparser` 僅由 `interpreter` 依賴）；`belief` 自行擁有純資料型別、`agent` 負責邊界轉譯、
  `planner` 只依賴 `belief` 與模型套件。
- ［確認］`data/labeled/` 是人工判定正本，直接編輯不以腳本重建；元件只算當下可操作的（被蓋住判「無」）。
- ［確認］測試只讀使用者判讀過的案例；畫面定義不寫重述定義或 mutation 測試，以真實幀驗收。
- ［確認］判讀前先用形狀判斷是不是目標 UI 元件，再讀內容；確定性 interpreter → LLM interpreter 是硬需求。
- ［確認］`MapSyncPlanner` 只用各種輸入情境測試處理邏輯，不做模擬器。
- LLM interpreter 的 API key：在 tmux 行程中用 `set -a; . ~/.config/ggge_ai/anthropic.env; set +a` 載入成
  `ANTHROPIC_API_KEY`，程式不讀檔、不印出 key。
