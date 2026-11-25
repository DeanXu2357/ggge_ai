# #109 第一版迴圈計畫

> Type: working—#109、#110、#111 的計畫與執行清單；合併關閉 #109 前刪除

標記：［確認］＝使用者明確確認；［提案］＝Claude 提出，等使用者裁定；
［假設］＝沒有驗證的推測，附上來源。

本文件只記還沒做完的工作、待裁定的事項，以及仍然約束後續工作的裁定。做完的工作與已經實作的裁定以
程式碼與提交紀錄為準；2026-11-18 整理前的全文在提交 `a6ee5b7` 的這個檔案。

用語：「錄影」指 `data/ui_recordings/20261014-234132`，「discovery」指它底下的 `discovery/` 目錄。
「判例」指 `data/labeled/cases.jsonl` 裡使用者裁定的資料。

## 1. 現況（2026-11-18）

- dev 與 main 都合併到 `a6ee5b7`（main 的合併提交是 `0b2a2ba`）。分支 `issue-109-stage-detail` 從
  `a6ee5b7` 切出。
- 實機跑到探查完畢：UC HARD 1 的 run `20261116-150140` 存出 25×20 的地圖與 18 台單位。
  ［確認，2026-11-18］使用者確認探查已能拿到正常的相對位置。
- 測試：`tests/ggge_ai_2` 4085 個通過、8 個失敗。8 個失敗都列在 §5：AUTO 光暈 2 個、省電變暗 3 個、
  名稱遮罩 3 個。

#109 驗收條件：

| 驗收 | 狀態 |
|---|---|
| 1 實機從選關跑到掉落獎勵，回到關卡清單 | 未達成。實機目前跑到探查完畢；交給戰鬥、戰鬥計畫、結算畫面都還沒有 |
| 2 每一步記錄 UiSim 預測與 interpreter 結果 | `steps.jsonl` 記 `expected` 與 `interpreted`，`LoggedInterpreter` 記哪一條 interpreter 認出；沒有逐條對照驗收文字 |
| 3 LLM 稽核抽樣 | 未做，不在本計畫內 |
| 4 AUTO | `battle_info_preview` 的 AUTO 檢查已做。開著 AUTO 進入戰鬥後按「重試」重來：缺「重試」的 `to`（§3.4） |
| 5 沒有進度時的處理 | 未做，不在本計畫內 |
| 6 錄影重播測試 | 未做，不在本計畫內；最後單獨提交 |

## 2. 目前的目標：單位詳細數據（2026-11-18）

- ［確認］分支 `issue-109-stage-detail` 的目標是完善獲取地圖的流程。最近的目標是取得每台單位的詳細數據：
  駕駛員與機體的各項數值，以及主動、被動技能。
- ［確認，2026-11-11］一台單位要有單位詳細頁能取得的全部資料，才算沒有缺漏。直接使用關卡資料時，整份資料
  沒有缺漏；不直接使用時，整份資料拿來對照。
- ［確認］敵方單位的資料（陣營、單位內容）是探查關卡時要取得的資料。
- ［提案，2026-11-11］關卡資料的單位存成清單，每台記錨點格、大小、陣營、`controllable`、簡略資訊與詳細資料。
  `stagedata/contract.py` 的 `UnitDetail` 目前沒有欄位，欄位等單位詳細頁的判讀再定。
- 入口：
  - ［確認］戰鬥選單 →「部隊資訊」→ 卡片 →「單位設置詳情」。轉移草圖（`discovery/graph/graph.json` 的
    「閱讀單位」）有每一段的幀證據：#544→#545→#547、#549→#550。
  - ［確認，2026-11-22］長按打開單位詳情：畫面上有鎖定的單位時才長按。我方單位長按右側的機體駕駛簡易視窗，
    敵方單位長按左側。先在當前畫面確立簡易視窗與單位位置的關聯，再讀詳細資料，寫回那個位置的單位。
  - 實機觀察（run `20261112-171531` 的 #37，`20261113-120818` 的 #91、#97）：拖曳誤觸成長按地圖上的單位，也會
    開出「單位設置詳情」。`loop.py` 的 `candidates` 暫時把四頁加進候選。長按簡易視窗的轉移（`dc6cd47`）沒有
    涵蓋這段：`battle_prep_attack` 是「關閉」的目標，但沒有長按。所以這段先留著。
  - ［確認，2026-11-23］長按簡易視窗的來源畫面是地圖畫面加上戰鬥準備的畫面；長按點是簡易視窗機體那一半的
    中央；uisim 一律給出長按，鎖定單位由之後 planner 策略的提交負責。
  - ［確認，2026-11-23］#109 的 Out of scope 那一條「Long-press recognition」指的是當時不在實作範圍；長按入口
    現在實作。
- 畫面：
  - ［確認，2026-11-12］「單位設置詳情」有四個分頁。總覽頁 `unit_detail_summary` 的右上是「⤨ 詳情」，其他三個
    分頁的右上是「⤨ 基本資訊」。我軍多一行 LV 與放大鏡鈕；敵軍可能沒有「支援」那一行。
  - ［確認，2026-11-19］關卡外的「單位詳情」視窗（第一個分頁是「單位情報」）不是這三個分頁，不在這次的判定
    範圍。
  - ［確認，2026-11-19］大框（overlay 外框）是判斷三個分頁的條件之一。判斷的先後到實作時再決定，但不減少判斷
    的依據。
  - screen model 定義了 `unit_detail_summary`、三個分頁與 `unit_detail_state_roster`。
    `unit_detail_action_roster`、`unit_detail_ability_roster`、`unit_detail_summary_roster` 沒有判例幀，沒有
    定義。`mech_normal_info`、`pilot_normal_info`、`weapon_info` 只有 LLM 認得。
  - ［確認］分頁本身是畫面名，分頁之間是普通的轉移，不另做分頁組。`_roster` 版和戰鬥中版是不同的畫面名。
  - 上次停留的分頁由畫面歷程算出（§4）。遊戲的記憶由所有入口共用，但 `_roster` 版和戰鬥中版怎麼對應還沒定，
    目前各自算。
- 轉移：
  - ［確認，2026-11-19］uisim 的轉移以轉移草圖為準（`discovery/graph/caller_groups.json` 的 `unit_detail` 與
    `edge_buttons.json`）。
  - ［確認，2026-11-22］資料和邏輯分開：過去經過的畫面是純資料，uisim 只描述轉移關係，用這份畫面歷程預測操作
    把畫面變成什麼。所以在任何地方換一份資料，就能模擬出不同的計畫。
  - ［確認，2026-11-22］belief 的 `seen` 是純資料紀錄。agent 呼叫 uisim 時把它轉成 uisim 定義的
    `ScreenHistory`。
  - ［確認，2026-11-22］畫面歷程是 uisim 合約的參數，不依賴歷程的轉移不讀它。`uisim.advance` 刪除：轉移歷程不
    需要專門的步驟記錄，由外部直接提供資料給需要它的合約。
  - ［確認，2026-11-22］群組是為了轉移才有的概念，所以放在 uisim 的模型，不放在 screen model。
  - ［確認，2026-11-22］轉移關係只留 `stages.json` 一份 source of truth，uisim 初始化時把 JSON 轉成合約的物件。
  - ［確認，2026-11-23］檢查 JSON 內容合法性是獨立的方法，和轉換分開。`to` 指到模型（`UiScreen`）外的畫面是
    建模失敗，要由建模檢查找出來，不由轉換程式丟掉。載入時兩個檢查都要通過。
  - ［確認，2026-11-23］JSON 要能標出哪些畫面是同一個群組（`entry`、`inside`）、哪些按鈕進入群組
    （`to_group`），進入群組的特性每個群組分開設定（`recall_entry`）。有上次的進入點時停在那裡；沒有時接受任何
    一個入口，再由畫面歷程記住，這段用邏輯做。群組成員先留在群組的陣列裡，改動較小。
  - ［確認，2026-11-23］uisim 的資料不另外記畫面上的元件；轉移用的操作元件由實例從按鈕算出。
  - ［確認，2026-11-23］screen model 用 JSON 記錄（`assets/screen_model/screens.json`），不用 Python 的元件定義。
  - ［確認，2026-11-19］部隊名單版的分頁鈕與「基本資訊」先沿用戰鬥中版的位置，「關閉」「選擇」從 #547 量。
    之後用實機測試補確定的位置與標記資料。
- 搜尋（2026-11-22）：
  - ［確認］`first_move` 是在 uisim 模型上的搜尋，有自己的合約（`uisearch/contract.py`）。各 planner 由外部注入
    `UiSearch`，依需要取用 `first_move` 或 `shortest_moves`。
  - ［確認］`uisearch` 的實作只依賴 uisim 的合約，具體的 uisim 在實作初始化時注入。
  - ［確認］目標是一個 `UiScreen`。
  - ［確認］用回傳結果的聯集做顯式的錯誤處理。pyright strict 會擋下沒判斷型別就取用欄位、`match` 漏掉情況的寫法。
  - ［確認］到不了是建模錯誤：拿到 `Unreachable` 時停止 run 並記錄。已經在目標是另一種要處理的錯誤。等待也是合法
    的操作（像 `sleep(2)`），所以「到不了」不能拿來代表「要等待」；`MapSyncPlanner` 允許 uisim 產生的等待操作。
  - ［確認］planner 用必填的參數過濾允許的操作。黑名單等第二階段和 danger band 一起做。
  - 命名重疊：遊戲的「待機」按鈕叫 `select_action_in_battle__wait`、`select_weapon_in_battle__wait`，點了會結束
    這台單位的行動。uisim 產生的等待叫 `{畫面}__wait`，沒有手勢。目前名稱沒有重複，只能靠有沒有手勢分辨。
- danger band（第二階段）：
  - ［確認，2026-11-22］另外做。使用者的方向：planner 知道自己不能做什麼，自己排除，uisim 不需要定義 danger
    band；danger band 剩下的可能只有按鈕位置與觸發範圍，可以併進 successors。
  - 現況：danger band 只有 `ap_recovery_overlay` 的「鑽石」列；`series_intro_anime` 的禁止點擊在過場畫面上，
    uisim 查不到。actuator 用 band 當最後一道防線：任何手勢碰到就丟 `GestureBlocked`，點地圖、滑地圖也受保護。
  - ［提案］`Operation` 加觸發範圍；「鑽石」列成操作（它現在的 `to` 是空的）；`forbidden` 從資料拿掉；每一步的
    band 改成「這個畫面上沒被允許的操作的觸發範圍」。agent 建立搜尋時注入固定的排除名單（鑽石），planner
    繞不過去。鑽石是付費貨幣，禁止的規則只放在各 planner 的過濾時，漏寫的 planner 會花掉鑽石。
  - ［提案］過濾改成操作名稱的黑名單（純資料）。uisim 合約加 `operation_names()`；黑名單有模型不存在的名稱時報錯。
    白名單型的 planner 用「全部名稱減掉允許的名稱」算出黑名單。代價：預設全部允許，模型新增的危險按鈕在加進名單
    之前，每個 planner 都能按。`MapSyncPlanner` 本質上是白名單（只往回走）：寫成黑名單要列出所有推進遊戲的按鈕，
    否則 BFS 會走最短的路，例如 `battle_prep_attack` 的「開戰」、`select_action_in_battle` 的「待機」都是一步到
    總覽。
- 待做（2026-11-03 記錄）：
  - ［確認，2026-11-23］三個內頁的進出不在這個階段：讀數值只需要「單位設置詳情」的分頁與總覽頁。
  - 三個內頁的進出：JSON 沒有按鈕的 `to` 指到內頁。錄影有內頁前後的幀（#521→#523、#529→#531、#532→#534），
    但沒有拍到打開內頁時按了哪裡：#530 變暗，#533 是空白的過場。
  - `mech_normal_info`、`pilot_normal_info`、`weapon_info` 的「關閉」：`stages.json` 寫回到戰鬥畫面，幀
    #523→#524、#531→#532、#534→#535 是回到單位詳情頁。［假設，使用者］這是狀態記憶的問題。
  - 量按鈕位置：`roster_list_enemy` 的全部按鈕；四個戰鬥畫面的單位圖示。「敵軍」分頁沒有幀。
  - 實機測試：部隊名單版各頁的按鈕位置；補 `unit_detail_action_roster`、`unit_detail_ability_roster`、
    `unit_detail_summary_roster` 的判例幀。
- 判讀單位詳情的數值（2026-11-23）：
  - ［確認］範圍：screen model 要講出哪一頁能讀出機體與駕駛員的數值；interpreter 讀出數字，交給 loop。數值寫回
    單位、簡易視窗與單位位置的關聯對照是 planner 的工作，不在這一步。
  - ［確認］機體與駕駛員的數值是分開的兩個區塊，分開命名。總覽頁讀到的是單位當下的狀態（HP、EN、MP、SP 等），
    名稱要表示出這一點。
  - ［確認］命名：unit 指地圖上的一台機體加上駕駛員，畫面上的識讀區塊不用 unit 命名。screen model 的列舉是
    `ModelReadingBlock`（JSON 鍵 `reading_blocks`）：`mech_condition`、`pilot_condition`（總覽頁的當下狀態）、
    `mech_parameters`、`pilot_parameters`（分頁左欄的能力值），以及三個分頁左上的 `total_power`（總戰鬥力，
    另外記錄的數值）。
  - ［確認］interpreter 照 `mapparser` 的做法：讀數值的元件有自己的合約，注入 interpreter；interpreter 把結果
    轉成自己合約的型別，放進 `Situation`。
  - ［確認］總值與加成都要讀，讀出的結果要標明讀到的是哪一種。等另一種出現的行動由 planner 的行為策略負責。
  - 幀上的事實：
    - 總覽頁（map20261112-35）：機體 HP、EN、移動力、戰鬥力；駕駛戰鬥力、SP、支援 5/5、MP 0/12、狀態「一般」、
      DAMAGE+0%。沒有攻擊力、防禦力、機動力與射擊值等。
    - 三個分頁與 `unit_detail_state_roster`（#535、#547）的左欄：總戰鬥力；機體 HP、EN、移動力、攻擊力、
      防禦力、機動力；駕駛射擊值、格鬥值、覺醒值、守備值、反應值、SP。
    - 分頁左欄有加成的數值在「▲總值」與「+加成」之間交替（#516、#517、#528、#532 是加成），中間有淡出的幀
      （#524、#527、#529）。沒有加成的數值（EN 271、移動力 5）不變。［假設］總覽頁不交替：只看過 map20261112
      的 5 幀。
  - 判例：`86b97d6` 加了 24 幀的數值（分頁 19 幀、總覽頁 5 幀）。［確認］支援與 CHANCE STEP 的圖示一個算一次；
    「5/5」不讀；沒有「支援」列記 0；淡入淡出的數值照畫面上看到的記。
- 探查時取得單位詳細數值（2026-11-23）：
  - ［確認］流程：畫面上有被選中的單位、簡易視窗也出現時，長按簡易視窗進入單位詳情，讀出詳細數值。
  - ［確認］範圍：只讀玩家不能操作的單位（敵方與 NPC 友軍），和簡略資訊的範圍相同。
  - ［確認］planner 從 mapgeom 建立完成的地圖和單位清單，看單位清單規劃操作去讀詳細數值，再更新結果。
  - ［確認］實機上出現沒讀過的字時，在 log 記下畫面編號。執行結束後把那些畫面收進建立標記資料的流程：新增判例、
    改程式、測試，再重新執行實機。
  - ［確認］這次一起把詳細數值存進關卡資料（`StageData` 的 `UnitDetail`）。
- 相關：#39（舊系統）的使用者裁定，單位的數值從名冊與單位詳情取得，不從地圖面板讀。

## 3. 其餘待做［提案的順序］

### 3.1 探查策略

- planner 在視窗內的不確定格之間來回（#186 之後 `targets[0]` 就是視窗中心）。
- 目標每一步重選，不記得去過卻沒解決的目標；遇到解決不了的目標就無限循環（UC HARD 2 的 run
  `20261112-171946` 找上邊界時來回約 12 次）。每次只滑 1–3 格，一個循環約 6.5 秒。
- ［確認］使用者指出：目前的 planner 不以探出邊界為目標；先探完全部邊界再拼圖也是一種做法。
- ［確認］遊戲可以收起可操作單位選單的 HUD，視角可以拉到讓地圖邊界在畫面正中央。一直讀不到的格子交給之後
  的探索上限處理。開發階段探查不中斷；成品要加上停止條件。
- ［確認］滑動被當成點擊（誤觸）先不處理，等實測後看發生頻率再決定。

### 3.2 關卡資料其餘的欄位

- ［確認］出擊點有順序：遊戲依出擊欄位的順序分配格子。出擊單位在隊伍組成的畫面記錄下來，之後拿地圖上的
  單位比對隊伍組成的排序，得出出擊點的順序；比對機體名稱的模板。探查目前存的 `deploy_cells` 是空的。
- ［確認］出擊隊伍在進入關卡前設定，agent 把隊伍記在 belief。設定隊伍的操作流程還沒寫，先手動設定隊伍。
- ［確認］陣容沒有派滿時，空的出擊點讀不到。實機確定派滿，這個問題先不處理。
- ［確認］關卡資料有勝利條件（`victory`）與事件（`events`），細節之後再填。`victory`、`events`、`rules`
  的來源未定。
- 關卡資料版本值（app 的 version name）的來源未定。
- ［確認］先不做第三方陣營。

### 3.3 交給戰鬥

- ［確認］探查統合出最初的地圖狀態，匯入 battle engine，再交給戰鬥的 planner 和 battle engine。探查過程不下
  第一手。battle engine 載入地圖的介面還沒做；戰鬥計畫見 #105。
- ［確認］探查結束後，`MapReading` 是權威，battle engine 輔助判斷辨識結果是否合理，不經過 mapgeom。M/T/W 是
  battle engine 差分比對的證據。
- 戰鬥中的對位（世界格號與畫面格號互換）不依賴 mapgeom，參照物是 battle engine 的盤面。mapparser 判讀的
  可信程度：甲是可識別格子與地圖邊界，乙是 `controllable` 與 `selected`，丙是單位、佔用格與 M/T/W。
  - ［提案］看得到地圖邊界的那一軸，用甲直接定位。
  - ［提案］有選中單位時用乙：battle engine 知道這台單位的世界格號，畫面格號由 `selected` 讀出，兩者相減
    就是位移。
  - ［提案］兩者都沒有時，拿丙的單位分布對照 battle engine 的盤面。
- TURN 的數字辨識：`MapReading.turn` 目前永遠是 None。
- `AutoOffPlan` 的狀態（`UNTOUCHED`、`PENDING`、`CONFIRMED`）之後給戰鬥計畫判斷 lost sync 時讀。

### 3.4 驗收 1 的其餘畫面

- screen model 只定義 8 個戰鬥畫面與單位設置詳情的 5 個畫面（§2）；其餘畫面只有 LLM 認得。
- 主線上還沒有確定性辨識的節點：選關 `stage_chosen`、`series_list`、`series_stage_info`、`story_stage_list`、
  `sortie_prep`；戰鬥 `non_player_phase_battle_view`、`battle_main_setting`、`challenge_battle_check`；
  結算 `battle_score_result`、`exp_reward_result`、`drop_reward_result`。
- 這些畫面的元素（2026-10-22 記錄，位置來自 discovery 的 run7、run9 按鈕框，比例座標）：
  - 選關 4 頁（不含 `sortie_prep`）：底部主導覽列，「關卡」選中。
  - `stage_chosen`：沒有左上返回箭頭；「MAIN STAGE」卡片。
  - `series_list`：返回箭頭；左下「CHALLENGE」「HISTORY STAGE」。
  - `series_stage_info`：右下藍色方形「選擇」，「開發路線圖」在它左邊。
  - `story_stage_list`：右下藍色方形「出擊準備」，位置和「選擇」相同；「開發路線圖」在右上。
  - `sortie_prep`：沒有主導覽列；右下橘色「出擊」；右上「保存編制一覽」「編制詳情」「關卡詳情」。
  - `non_player_phase_battle_view`：「TURN n」框與標題「敵軍回合」「隱藏軍回合」。［假設］「第三軍回合」
    錄影裡沒有；錄影 #1113 對不上任何標題。
  - `battle_main_setting`：「戰鬥選單」視窗，底部中央「關閉」，紅色「放棄」與「重試」。
  - `challenge_battle_check`：紅色「WARNING」橫幅，底部「不挑戰」「挑戰」。達成隱藏戰鬥條件時由遊戲跳出。
  - `battle_score_result`：「TOTAL SCORE」與左下「損傷報告」，右下「下一步」。
  - `exp_reward_result`：「REWARD」，沒有「損傷報告」，右下「下一步」。
  - `drop_reward_result`：「REWARD」與右下「再次出擊」「選擇關卡」。
- 延後辨識（主線不主動進去；出現時 interpreter 回傳 None，loop 停下並記錄）：
  - 戰鬥支線：`battle_prep_detail`、`battle_settings_in_battle`、`win_condition_overlay`。
  - 選關支線：`ap_recovery_overlay`、`ap_recovery_item_check`（#109 不做 AP 補充）、`eternal_stage_list`、
    `event_stage_list`、`training_stage_list`、略過相關畫面、`roster_all_edit`、`reward_detail`、
    `stage_allow_list`、`damage_report`。
- 「重試」「放棄」「不挑戰」的 `to`：錄影沒有證據，由實機的差異補。

### 3.5 interpreter 收尾

- 離線驗收：標記幀的畫面一致率、已裁定地圖幀走完整個 interpreter。部件已接上 `run_loop_v2.py`。
- 接回候選：`interpret(frame, candidates)` 目前忽略 `candidates`。

### 3.6 不在本計畫內

- #109 驗收 3 的 LLM 稽核抽樣、驗收 5 的停留上限與詢問 LLM、驗收 6 的錄影重播測試。
- #111 驗收 4：`test_uisim_recording.py` 已刪除，驗收條件要另外處理（未定）。

## 4. 待使用者裁定

已實作、還沒經過使用者確認的決定：

- chevron（`42f10a2`）：已改成從每台找到的單位往上找，但全畫面搜尋 chevron 與 `_chevron_units` 沒有刪，以
  Warning 註解標明。刪掉後 4 台已裁定的單位消失（map20261112-4 的 (7, 5)、(11, 5)，map20261026-51 的
  (10, 6)，rec20261014-639 的 (9, 5)）：它們的環在提示字條或前方單位的圖後面，只看得到 chevron。刪掉時
  `test_ruled_map` 有 3 幀的可控制單位不符，單位辨識率從 0.983 降到 0.949。要刪時只需拿掉 `read_units`
  裡那一段與 `_chevrons`、`_owns`、`_chevron_units`。
- 遮擋元件的做法（`a0632c3`）：
  - 沿用的按鈕模板改在 HSV value 通道比對（門檻 0.7，切換單位箭頭 0.5）；「技能」「切換目標」各取一個模板。
  - 說明欄只用左邊那條白色細線。使用者裁定用「深色半透明矩形的邊」，這裡只用了其中一邊：上、右、下三邊在
    部分地圖上看不到（map20261026-40 的右邊為 0.0）。
  - 下排停用的圓鈕環形弱，所以兩顆清楚的圓鈕之間的格位都算圓鈕；列兩端的相鄰格位環形 ≥ 0.6 也算。
  - 簡略資訊面板的每條直邊在一段範圍內取最強的線，門檻 7。
- 圓鈕的環形門檻從 0.8 改成 0.9（`971a17a`）：UC HARD 2 的總覽畫面沒有圓鈕時為 0.856（map20261112-4～6）；
  有圓鈕的幀最低 0.944。
- `test_hud` 的測試點跟著這一幀的狀態（`0ef7d3a`）：列表收起時提示與單位列表鈕的點下移 235 px；11 張卡片時
  ACTION 該被蓋住；戰鬥選單幀檢查沒有任何戰鬥 HUD 元件。
- `markers.py` 仍用返回鈕、戰鬥準備的列表鈕、切換單位箭頭的模板決定要讀哪些標記；之後可以改由 `MapScope` 帶。
- uisim 讀畫面歷程的規則（`uisim/history.py`）：
  - 打開群組的畫面：在「歷程加上目前畫面」裡由新往舊找，第一個「群組外的畫面接著群組入口」的位置，群組外的
    那個畫面就是打開群組的畫面。按鈕的目標包含它時，只產生回到它的結果。巢狀時，從內層群組回來落在外層的
    非入口畫面，不算重新打開外層群組。［假設］目前沒有從外層群組的入口直接打開的內層群組；有的話，從內層回到
    那個入口會被當成重新打開外層群組，外層的「關閉」退回產生全部目標。
  - 目標有兩個以上、全部是同一個 `recall_entry` 群組的入口畫面：只產生歷程裡最近一次出現的目標。按鈕寫
    `to_group`（名單卡片、單位圖示、長按）或直接列出入口畫面（總覽頁的「詳情」列三個分頁）都適用。
  - 歷程裡找不到時，產生全部目標。遊戲決定的轉移（開戰、等待等）不在群組裡，不受影響。
- `seen` 只記看到的畫面，畫面變了才加一筆，保留整次 run。`screen_history` 去掉和目前畫面相同的最後一筆。
- `uisim.sync` 與 `Observed` 刪除：拿掉堆疊後 `sync` 只把觀察到的欄位抄進 `UiState`。agent 把 interpreter 的
  結果直接轉成 `UiState`，`Belief.update` 不再需要 uisim。
- `first_move` 的每個節點帶自己的歷程（實際歷程加上假設走到的畫面）；判斷走過沒有只比 `UiState`，所以同一
  個畫面只保留最短的那條路。
- plan trace 的 belief 改記 `seen`，回放時讀回來；舊的 run 沒有 `seen`，讀成空的。`steps.jsonl` 拿掉
  `stack` 欄位。
- 搜尋（`uisearch`）：
  - planner 拿到 `Unreachable` 時丟出 `UnreachableGoal`（`agent/contract.py`）。loop 在 `still_valid`、`think`、
    `next` 外面接住，記下 `no path to the goal`（目標、belief 的畫面、畫面歷程），回傳 HALTED。
  - `AlreadyAtGoal` 的處理：`UiShiftPlan.still_valid` 回傳 False；`StagePlan` 沒有操作，所以不成立；
    `MapSyncPlanner` 繼續探查。
  - 不限制操作的 planner 用 `ui_steps.any_operation`。`MapSyncPlanner` 的 `_way_back` 允許「返回」「關閉」與沒有
    手勢的操作（uisim 產生的等待），所以不會用「待機」回到總覽。
  - BFS 在產生節點時檢查目標；判斷走過只比 `UiState`，和原本的 `first_move` 一樣。
- 合併 uisim（2026-11-23）：
  - 合法性檢查：`to`、`game_to`、`to_group` 與群組成員的名稱都要在檔案裡；按鈕剛好有 `to`、`to_group` 其中
    一個；手勢是已知的值；畫面名稱不重複；一個畫面最多屬於一個群組。
  - 建模檢查：每個 `UiScreen` 在檔案裡都有畫面；`UiScreen` 畫面的按鈕與 `game_to` 展開過場後都落在
    `UiScreen`；群組成員都是 `UiScreen`。兩個檢查都一次列出全部問題。
  - 新增的 4 個 `UiScreen`（`headquarter`、`optional_part_list`、`damage_report`、`event_login_page`）的按鈕
    沒有 `to`，所以沒有操作。`drop_reward_result` 因此多了等待操作：結果是 `event_login_page` 或留在原畫面。
  - `unit_detail_roster` 沒有內頁：沒有從 `_roster` 頁打開內頁的幀。名單版單位詳情的「關閉」不知道呼叫者時，
    產生兩個名單（`battle_menu` 沒有 `recall_entry`）。
  - `roster_list_enemy` 的按鈕照我軍分頁，沒有位置，所以目前沒有操作。
  - `__auto`、`__unit_list` 仍由按鈕名稱的後綴判斷。
  - `scripts/render_ui_graph.py` 把 JSON 畫成轉移圖，並和一個 git ref 比較改動的按鈕與群組。
- screen model 改用 JSON（2026-11-23）：
  - 定義放在自己的檔案，不放進 uisim 的 `stages.json`：screen model 和 uisim 是不同的物件，各自擁有自己的資料。
  - 原本 3 個 Python 檔的 why 註解，原文搬進各畫面的 `note`（英文）；載入時不讀 `note`。
  - 載入時先做合法性檢查：畫面名稱是 `ModelScreen`、元件名稱是 `ModelElement`、沒有未知的欄位、旗標是 true 或
    false、`map` 只有 `chevrons`、每個畫面至少一個條件、每個 `ModelScreen` 剛好一份定義。
  - 沒有檢查 `content` 的值：值的種類由各元件的偵測器決定（例如 `TopLeftTitle`、`RoundButton`），screen model
    的合約不知道。`content` 打錯字時，那個條件永遠不成立。
  - `DefinitionScreenModel` 不再有預設的定義，呼叫方傳入 `load_definitions(SCREENS)`。
- 長按簡易視窗（`dc6cd47`）：
  - ［假設］錄影與 run 都沒有長按簡易視窗的幀，轉移本身沒有證據。期限用沒有計時證據時的 15 秒。
  - 長按的範圍：x 取自 `mapparser/unit_panel.py` 的面板分隔線（我方 1381–1798，敵方 554–971），y 是 120–300。
  - 敵方簡易視窗的來源畫面是我方那 7 個裡的 5 個：總覽、`select_weapon_in_battle`、
    `select_weapon_in_attack_prepare`、`select_weapon_in_battle_response`、`battle_prep_response_attack`。
- 讀單位詳情的數值（`unitdetailparser`）：
  - 讀法照 `mapparser/unit_panel.py`：遮罩、連通區、和模板比對。深色字與藍色字的分數是「比面板暗」加「比面板
    藍」；門檻取框內最強筆畫的 0.45，淡入淡出的字也切得出來。白字用三個通道的最小值。
  - 模板由 `scripts/extract_unit_detail_templates.py` 從判例幀擷取，分字型：`column`（分頁左欄）、`power`
    （總戰鬥力與總覽頁的戰鬥力）、`card`（卡片的 LV）、`mp`、`damage`、`state`。總覽頁的深色數字和分頁左欄是同
    一種字，用 `column` 的模板。
  - 總覽頁有沒有 LV 列：看第一列下面是不是藍色的 HP 條。
  - 圖示的數量：相鄰的圖示會連成一塊，所以每塊同色形狀的寬度除以高度、四捨五入。
  - `%` 會切成三塊：比整字矮的一塊和旁邊的塊在橫向重疊時，算同一個字。
  - 卡片 LV、MP 的數字用 `column` 的 0–9，DAMAGE 的數字用 `power` 的 0–9（`glyphs.DIGITS_FROM`）。判例只看過
    這三種字型的部分數字，缺的數字會讀成別的數字；換成完整的 0–9 後，判例全部讀對。
  - ［確認，2026-11-24］讀數交出讀到的數值與讀不出來的欄位：框裡有字、卻讀不出值的欄位是 None，欄位名
    （`區塊.欄位`）列在 `UnitDetailReading.unmatched`。讀數元件不寫 log。
  - ［確認，2026-11-24］讀數元件只在丟進來的區塊不是預期的 UI 元件時丟出例外 `BlocksNotShown`，例外不在讀數
    元件內接住。形狀檢查：每個區塊的固定標籤（`shown.LABELS`）和判例幀平均出來的 `label_*` 模板比對，門檻 0.8；
    判例幀至少 0.99，其他頁面的判例幀最多 0.61。
  - ［確認，2026-11-24］decorator `UnmatchedFrameSaver` 可裝可不裝：`unmatched` 不是空的時，把幀號寫進 log
    （`unmatched glyphs`）、把整張幀存到 run 的 `frames/`，讀數照原樣交回。`run_loop_v2.py` 裝，
    `render_stage_map.py` 不裝。
- 探查時讀單位詳情（`MapSyncPlanner`）：
  - mapgeom 判定地圖完成（`MapJudgment.complete()` 且每台不能操作的單位都有簡略資訊）之後，才開始讀單位詳情。
  - 畫面上有一台還沒有詳細數值、而且被鎖定的單位，它的簡易視窗也出現時，由 `uisearch` 規劃長按入口
    （`UiOperation.OVERVIEW_ENEMY_PANEL_LONG_PRESS` / `OVERVIEW_ALLY_PANEL_LONG_PRESS`）進入單位詳情，
    並同樣由 `uisearch` 規劃總覽與分頁間切換及關閉。沒有鎖定的單位就點它；看不到就滑向最近的一台。鎖定的單位
    優先於還沒鎖定的單位。
  - 長按時記下單位在完成地圖上的錨點格與當時的 `frame_seq`，由 `_judge()` 累積之後的詳細讀數。關閉回到總覽後，
    這段期間的讀數歸給那個錨點格。
  - 長按的期限沿用 `stages.json` 的 15 秒；期限內沒有出現單位詳情頁，就當作沒按到，重新規劃。
  - 總覽頁讀到一次就算讀完（［假設］總覽頁不交替）。分頁要讀到總戰鬥力，而且每個能力值讀到 `total`，或
    `raised_total` 與 `bonus` 都讀到；從第一次讀到分頁起 10 秒（`TAB_WAIT`，［假設］）還沒讀齊就不再等。三個分頁
    的左欄相同，任何一個分頁都可以。兩頁都讀完才按「關閉」。
- 套件邊界與合約收斂（2026-11-25）：
  - ［確認，2026-11-25］辨識細節收攏在 `interpreter` 之下（`test_package_boundary.py` 強制 `src/ggge_ai_2`
    內只有 `interpreter` 能依賴 `mapparser` 與 `unitdetailparser`）。`Situation` 的單位詳情五個區塊收成獨立物件
    `SeenUnitDetail`。
  - ［確認，2026-11-25］`belief/contract.py` 自行擁有 `Phase`、`MapReading` 與 `UnitDetailReading` 純資料型別
    （不依賴 `interpreter` 與 parser）；`agent` 負責邊界轉譯，`planner` 與 `stage_survey` 只依賴 `belief.contract`。
  - ［確認，2026-11-25］`uisim/contract.py` 定義 `UiOperation`（由 `check_model()` 驗證按鈕存在於
    `stages.json`），供 planner 過濾操作使用。
- 關卡資料的單位詳情：
  - `StageUnit.detail` 存五個區塊；能力值存總值與加成。沒有標記的數值，加成記 0。每個數值取最後一次讀到的值；
    沒讀到記 None。
  - 資料庫：`0010_stage_unit_detail` 在 `stage_unit` 加 42 個可為 NULL 的欄位；舊的資料列讀成全部 None。
    實機執行前要先套用這個 migration。
- mapgeom：最後一張 `View` 接不上任何一張時，輸出最近一張較早 `View` 所在的那一群，`current` 是 None。
  單位佔住的每一格都確定是佔用時，才輸出這台單位；被畫面邊緣切到的單位，要等另一張 `View` 看到整台。
- 探查與關卡資料（2026-11-12）：
  - AUTO 的檢查：計畫停在 `battle_info_preview`，由 `think` 檢查。AUTO 讀成 MANUAL 才放行；讀不到 AUTO 就
    HALTED；沒有經過這個檢查就到了總覽畫面，也是 HALTED。
  - 探查只用決定探查之後的 reading：`MapSyncPlanner.start` 是決定時的 `frame_seq`。
  - 探查途中，省電鎖、過場等待等通用計畫優先於探查。
  - 同一關、同一個 app 版本已經有資料時，存檔失敗，不覆蓋舊資料。
  - 差分比對的名稱遮罩沿用 mapgeom 的 `same_name`，不另訂門檻。
- 單位判讀：中段被擋住的寬血條，中段的格線還看得到就排除；面板圖示的顏色只看框中央、半徑為邊長 0.42 的圓。
- ［假設］五顆按鈕的位置是目測量的（`9d86830`）。
- ［假設］戰鬥準備的行動選擇面板：面板的「返回」「行動選擇」回到 `battle_prep_attack`；技能畫面的「返回」
  回到面板、「發動」回到 `battle_prep_attack`。使用者看過轉移圖沒有提出異議，但沒有逐條確認。

## 5. 沒有解決的問題

- 單位詳情數值的模板涵蓋不足：
  - 測試的幀就是擷取模板的幀。總覽頁的深色數字（HP、EN、移動力、SP、LV）、卡片 LV 與 MP 用 `column` 的數字、
    DAMAGE 用 `power` 的數字，都沒有參與擷取，讀對了判例。
  - 更正 `a20d825`：「沒見過的字讀成 None」不成立。數字之間的相似度高（`column` 的 0 對 8 是 0.93），缺模板的
    數字會讀成另一個數字。現在每種字型都有 0–9，所以數字不再缺模板；`power` 的 7 仍只有 1 個樣本。
  - ［假設］狀態只有「一般」的模板；「強勢」等狀態的分數低於 0.6 時列進 `unmatched`，沒有幀驗證。
  - ［假設］分頁淡入或滑入的幀，標籤的分數可能低於 0.8；`ElementFirstInterpreter` 判定是單位詳情頁、標籤卻比對
    不到時，`BlocksNotShown` 會讓 run 停下來。實機沒有驗證。
  - 總覽頁的位置只看過 map20261112 的 5 幀；`_roster` 版的總覽頁沒有判例。
- plan trace 只記地圖讀數，沒有記單位詳情的讀數。`scripts/analyze_run.py` 重播到單位詳情頁時，planner 讀不到
  數值，重播的步驟和 log 不同（`replay_same` 是 false）。
- 失敗的測試：
  - AUTO 鍵沒有形狀判斷：rec20261014-504 的白色 AUTO 鈕上疊著藍色點擊特效，讀成 full（`test_auto_cue` 2 個）。
  - 省電變暗只看平均亮度：rec20261014-1745～1747 的載入畫面灰階平均 9.8–11.1，低於門檻 20，讀成
    `power_save_dim`（`test_power_save_cue` 3 個）。［假設］實機遇到時迴圈會點畫面上方中央喚醒螢幕。
  - ［確認，2026-10-26］使用者裁定上面兩組測試保持失敗。
  - 名稱遮罩分不開有共同後綴的名稱：「裘亞克 (吉翁殘黨軍)」與「索格克 (吉翁殘黨軍)」為 0.82，同名最低 0.861
    （`test_unit_panel` 3 個）。mapgeom 的 `same_name` 也用同一條規則。先不修。
- 原因沒有查：
  - UC HARD 2 取樣時，連續 5 次點擊空白格都沒有移動標記；之後同樣的點擊又正常。
  - run `20261112-171531` 的 #22 點 (8,3) 點到我方 V2，開出單位移動畫面。推測該幀把 V2 讀成不可控制。
  - ［假設］長按開出「單位設置詳情」後點「關閉」回到總覽畫面，記為 `matched: false`：結果狀態取自
    `stages.json`，沒有 AUTO 與單位列表。
- 辨識的限制：
  - ［確認］相似的畫面同時符合時要記錄下來，使用者再找更多 UI 規則加進辨識。目前 `LoggedInterpreter` 看不到
    screen model 的 `matched`，沒有落實。
  - 下排列尾的暗圓鈕找不到：rec20261014-755、-1122、-779 是讀地圖的畫面，鈕下的格子會讀成可判讀格。
  - 戰鬥標題：沒有「隱藏軍回合」的原型，可能讀成「我軍回合」；「我軍回合」對「敵軍回合」最小差 0.15，
    「戰鬥準備 -應戰-」對「-攻擊-」最小差 0.11；「敵軍回合」的原型幀也是測試它的幀。
  - `player_phase_overview` 不用 ≡ 判斷（AUTO 開時 ≡ 也是暗的），所以我方回合中的展演也會通過；標記資料沒有
    展演的幀。
  - 圓鈕：光效蓋住文字的兩幀分數低（rec20261014-1079 為 0.413、-1105 為 0.392）；「發動」「射程外攻擊」各只有
    一幀；出現模板以外的字時，偵測器不會回報不認得。
  - 血條只涵蓋滿 HP 的單位：rec20261014-672 的兩台受損單位讀不到。3 格寬的血條只有一條判例。
  - 選取敵機的圓擬合只涵蓋 1 格的敵機：還沒有 2×2、3×3 敵機被選取的幀。
  - 地形圖示：水面、海中各只有 2 張，都來自同一關。
  - 點擊敵機後的過渡幀會把敵機那格讀成點擊標記；之後的靜止幀都讀成 None。
  - 單位判讀容錯層的判定方式還沒定。
- 架構：
  - `review` 是命名失誤：它的實際用途是把計畫和信念記進 history。迴圈也沒有把計畫結束的原因（達成目標、
    連續對不上、計畫失效）傳給 plan controller。
  - 過場跳過比對、對不上的次數上限、讀不到畫面時停手，這些規則留在迴圈裡；過場屬於信念的合約，之後再整理。
  - history 是 plan controller 的狀態，卻放在迴圈裡；一次執行跨越多個關卡時，誰在新戰鬥開始時重設
    `UNTOUCHED`，還沒有定。
  - `Belief.history` 的大量紀錄要怎麼處理，之後再做。
  - 信念不知道 AUTO 模式時，進入有 AUTO 按鈕的畫面會預期 None，第一次讀到 AUTO 就對不上一次。［提案］不知道
    模式時 uisim 給三個模式各一個結果；`sync` 讀到 None 時沿用上一個模式。使用者 2026-10-25 決定先不處理。
- 其他：
  - 清單捲動位置 Haiku 讀不出來；捲動位置照 #111 延後。
  - 編隊有不符合關卡標籤的單位時，按「出擊」被遊戲拒絕，提示約 0.5 秒，迴圈看不到（run `20261024-182741`；
    提示幀在 `data/datasets/sortie_rejected_20261024/`）。

## 6. 仍然有效的工作規則

- ［確認］節點是 loop agent 能控制的 UI 狀態。loading 與展演畫面可以辨識，但是不能操作，所以是過場，不是節點。
- ［確認］目的：確認規則、寫下規則。之後大量執行時只比對規則與觀察的差異。
- ［確認］每個單元一個職責、一個提交。完成條件：`uv run pytest tests/ggge_ai_2 -q` 除了 §5 列的失敗全部通過；
  `uv run pyright` 零錯誤；註解只寫 why 與 warning。subagent 實作與測試，主 session 審過後用
  `/commit-message` 提交。
- ［確認］中間的 commit 保持全綠：改合約時一起修呼叫方，需要時用暫時橋接，每個橋接都有 Warning 註解寫明由
  哪個任務拿掉。
- ［確認］`data/labeled/` 是人工判定的正本，直接編輯，沒有腳本重建。元件判例記在每列的 `elements`：沒有 key
  是還沒判，`null` 是判不了。元件只算目前畫面能操作的：被浮窗或模糊蓋住的按鈕判「無」。
- ［確認］測試只讀使用者判讀過的案例。畫面定義不寫重述定義的測試，也不做 mutation 檢查；定義對不對由真實幀
  驗收。
- ［確認］判讀前先用形狀判斷是不是目標 UI 元件，再讀內容。
- ［確認］screen model 的每個畫面是一組「元件名與內容」的必要條件；兩個畫面分不開時再加條件，由使用者裁定。
  確定性 interpreter → LLM interpreter 的順序是硬需求。
- ［確認］MapSyncPlanner 只用各種輸入情境測試處理邏輯，不做模擬器。
- LLM interpreter 的 API key：在 tmux 的行程裡用 `set -a; . ~/.config/ggge_ai/anthropic.env; set +a` 載入成
  `ANTHROPIC_API_KEY`。程式不讀檔、不印出 key。
