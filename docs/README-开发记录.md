# jev整合 V1.0.5（Windows · 线上模型版）

以 [jev-chat-windows](https://github.com/jev-chat/jev-chat-windows) 为底座的 Windows 桌面回复辅助：
保留它成熟的 WGC 截图 / 本地 OCR / 置顶悬浮窗 / 按会话隔离 / **只填入不发送**，把大脑换成可插拔的
「判断 + 来源化回复包」，方便按不同关系写出更合适的话。

> 本目录是 **V1.0.5 源码版（jev线上模型版）**，面向 Windows。Android / iOS 不在本版范围。
> 版本号规则：V1.0 → V1.0.1 起，每次需求变更 +0.1 迭代。窗口标题、副标题、页脚均显示版本类型 + 版本号。

## V1.0.5 新增（本次）

| 能力 | 说明 |
|---|---|
| **只采目标窗口，不被遮挡影响** | GDI 回退从「屏幕 DC 按矩形抓」改为**优先 PrintWindow 抓目标窗口自身内容**——即便微信压在抖音网页上面、或窗口最小化（自动无激活还原），也只读你选的那个窗口，不再读到上面那层。PrintWindow 返回全黑时才退回屏幕抓取。标记工具抓帧同样受益。 |
| **标记窗口可拖动并记住位置** | 「选择窗口」对话框和「截图窗口」标记界面可拖到桌面任意位置，位置存 `data/window_pos.json`，下次打开还在原处，不再固定在左上角。 |

备份在 `_backup_before_v105\`。V1.0.5 是通用采集能力修复；本地 Laya/Qwen/自进化仍是 V2 专属。

## V1.0.4 新增

| 能力 | 说明 |
|---|---|
| **下拉只留微信 + 自定义** | 标题栏下拉与设置页「采集对象」都只列**微信**和你标记过的**自定义档案**；v1.0.2 遗留的 QQ/钉钉/抖音网页等内置模板文件自动清理，不再出现。 |
| **标记第②步取色修复** | 之前取色步骤点在已画的框内会被当成「移动框」拦住，导致取不了我/对方气泡颜色；现在**取色优先**，点哪取哪。 |
| **调试视图识别框参照** | 标记画布按调试视图同款规则先跑一次 OCR，把识别框画出来（绿=我 / 蓝=对方 / 灰=过滤），照着框选/取色；已画的框仍可拖动/缩放/清除重来。 |

备份在 `_backup_before_v104\`。V1.0.4 是通用采集能力修复；本地 Laya/Qwen/自进化仍是 V2 专属。

## V1.0.3 新增

| 能力 | 说明 |
|---|---|
| **标记画布修复** | 框坐标统一为「图片坐标」——此前鼠标按下/拖动存控件坐标、画框/归一化却当图片坐标用，导致框错位、尺寸偏；现已统一，框的位置和尺寸准确。 |
| **已画框可调整** | 框选后可**拖动框整体移动**、**拖右下角手柄缩放**，不再画完就定死；加「清除重来」按钮，一步回到第一步。 |
| **默认微信 + 自定义框选** | 内置模板精简为**只留微信**（开箱即用，默认选中）。QQ / 钉钉 / Telegram / 抖音网页等不再预置，要采别的就点「标记新对象」自己框选、取色，存成自定义档案。 |

备份在 `_backup_before_v103\`。V1.0.3 是通用采集能力修复；本地 Laya/Qwen/自进化仍是 V2 专属。

## V1.0.2 新增

| 能力 | 说明 |
|---|---|
| **采集对象自选** | 开启采集后可选采哪个窗口：微信 / QQ / 钉钉 / Telegram 桌面客户端，或网页版抖音私信 / 微信网页（浏览器）。设置页「采集对象」下拉 + 标题栏快捷下拉（即时切换）；切换会停旧采集、清当前会话、按新档案重开。存 `data/capture_profiles/*.json`（可用 `JEV_CAPTURE_PROFILES` 覆盖目录）。 |
| **标记新对象（仿调试视图）** | 设置页点「标记新对象」→ 列出当前可见窗口让你选 → 选「全屏覆盖层框选」或「截图窗口框选」→ 框选消息区、点我方/对方气泡取色（取区域中位数，避渐变）、框选顶部会话名区 → 存成档案。任意客户端/网页都能自己教；未标记的内置模板会提示「未标记」，标记后按你框选/取色采。 |
| **页面匹配与填入** | 桌面档案靠进程名 + 标题；网页档案靠标题关键词（支持 chrome/edge/猎豹/QQ 浏览器等），名字含「抖音/微信」即认。网页档案**只出候选 + 手动复制**（自动填入按钮隐藏），桌面客户端保留自动填入。消息区既支持自动像素检测，也支持标记的固定区域（按窗口比例换算）。 |

备份在 `_backup_before_v102\`（验证通过后按你的习惯清理）。V1.0.2 是通用采集能力；本地 Laya/Qwen/自进化仍是 V2 专属。

## V1.0.1 新增

| 能力 | 说明 |
|---|---|
| **WorkBuddy 免密钥行隐藏** | 起草/判断来源选 `WorkBuddy（本机 dsh 插件，仅测试使用）` 时，「密钥」标签与输入框整行隐藏，状态显示「已配置/未配置」（看本机桥），不再误导用户填 key。 |
| **检查更新默认关 + GitHub 地址库** | 「启动时检查更新」默认**关闭**；开启前必须先在下方「GitHub 地址库」填有效地址（如 `https://github.com/owner/repo`，或 `owner/repo`），否则保存被拦截。默认占位符 `GITHUB_REPO_URL`，占位符/非法地址一律不发请求。`update.py` 从地址库解析 releases API，版本号兼容 `V1.0.1` 前缀。 |
| **本地对话记录 + 周期蒸馏总结** | 设置新增「记录本地对话并蒸馏总结」开关（**默认关**），开启后：① 只把「我」发出的消息存本机 `data/chatlog.db`（同会话同文本当天去重）；② **每次启动软件后在后台**用起草模型把本周期我说的话整理成精炼总结，绝不上传。周期可选**每天 / 每周 / 每月**（开关开才显示），同一周期桶只整理一次，重复启动不重写。可用 `python -m core.chatlog stats/summaries/messages` 查看，`JEV_CHATLOG_DB` 可覆盖库路径。蒸馏失败静默、绝不影响主流程，下次启动重试。 |

备份在 `_backup_before_v101\`。V1.0.1 只加上述通用/在线能力；本地 Laya/Qwen/自进化仍是 V2 专属，未写入 V1。

## V1.0 做了什么

| 能力 | 说明 |
|---|---|
| **保留原 Jev** | 设置里「判断来源」下拉直接列出：`Jev 原版 · OpenRouter（typesafe/jev-1.13）`、`Jev 原版 · TypeSafe 直连（jev-latest）`；选中即走原版 7 道题 + `best_reply` 校准概率排序，下方同时显示 Jev 来源/密钥/模型配置，老用户配置继续可用 |
| **新增狗头军师判断（默认）** | 用国内模型的 OpenAI 兼容 API 输出结构化判断（先接住情绪 → 事实/推测/未知 → 意图/需要/建议动作/紧张度/回复方向），映射回原界面显示 |
| **默认同一个模型** | 默认判断与起草共用同一组来源、模型、密钥（默认 DeepSeek 官网直连 `deepseek-flash`）；在设置打开「判断使用独立模型」后，可单独选来源/模型和 `JUDGE_API_KEY` |
| **回复来源按关系单选** | 只选一个合适的来源，不把多个包混在一起；**候选卡片与判断摘要都注明来源**：<br>• 恋人 → `恋爱宝典`<br>• 同事 → `厚黑学 · 平级篇`<br>• 上级领导 → `厚黑学 · 向上篇`<br>• 朋友 / 家人 / 自定义 → `通用` |
| **按需加载** | 只加载「核心口吻」+ 最近消息/判断命中的 1~2 个场景片段（总字数有预算）；不把整套内容塞进提示词 |
| **恋爱宝典初稿** | 按开源「恋爱大师（LoveApp）」原始内容**重写**为可直接对比的话术包初稿，详见 `docs/恋爱宝典改写说明.md` |
| **厚黑学占位** | 按你的要求，厚黑学正文等你后续提供；当前只有占位骨架与来源标签，结构已就绪 |
| **界面语言（修订）** | 设置页已移除「微信搜一搜」二维码横幅；语言选项简化为 **跟随系统 / 简体中文 / English**，默认 **简体中文**；`跟随系统` 中文系统显示中文、其它系统回退 English；已补齐 232 条英文界面文案 |
| **回复语言（修订）** | 设置页「回复偏好」新增独立下拉 **回复语言：中文 / English**，默认 **中文**；只决定生成的回复内容语言，**与界面语言互不影响**（界面可中文而回复英文，反之亦然）。中文模式强制候选写自然中文、English 模式强制写自然英语——即使对方消息/口吻样本/参考话术库是另一种语言；狗头军师的 `reply_direction` 也跟随该语言 |
| **对话前五轮（修订）** | 面板原「对方最近说」改为 **对话前五轮** 滚动框，显示最近五轮（最多 10 条，含我和对方/群聊发言人名）；狗头军师判断、起草、排序都明确只结合这最近五轮（10 条）上下文，更早的不再进入本次判断 |
| **换关系自动重生成（修订）** | 在设置里把关系从朋友切到恋人（或任意不同关系）并保存后，若当前会话有对方消息，立即按新关系重新判断、切换回复来源包并起草候选（不需要等新消息；旧候选/旧缓存作废；若当时正在分析则排队按新关系重跑） |
| **本地长期记忆（V1.0 新增）** | 每条新消息后台由当前模型判断是否值得以后用；承诺/约定、一次性重要日程、纪念日/周年、生日、节日、稳定偏好/重要事实写入本机会话文档 `memory/chats/<安全名>_<hash>.json`（相对日期/月日按消息时间换算成绝对日期，如 2026-12-17「三天后去泡温泉」→ `event_date=2026-12-20`；`5月20日是在一起纪念日` → 周年节点 `recurrence=yearly`）；吐槽寒暄不存。判断和起草自动注入该会话长期记忆 + 日期节点分类，模糊问法也能跨天召回 |
| **日期节点模糊召回（V1.0 新增）** | 记忆按节点分类：`anniversary` 纪念日/周年、`birthday` 生日、`holiday` 节日（每年重复 `yearly`）、`commitment` 约定、`event` 日程（一次性 `none`）。每次判断不读关键词，纯按“今天”与记忆的 `event_date`/每年同月同日自动算出【今日/近期日期命中】；如「今天什么日子来着」「猜猜今天为啥我非让你出来」「知道我为何今天这么开心吗」都能命中纪念日/生日并决定回复类型：纪念日→说记得并表达在意/庆祝，生日→记得+祝福/陪伴，约定/日程→确认并落实；没命中不编造 |
| **回复常识/语用修复** | 修复模型把对方正在吐槽的第三方当未知来反问（例：对方说「心态差还玩什么伽罗」却回复「伽罗是队友还是自己」）。现在狗头军师与起草提示词都要求按语用常识理解吐槽对象不是对方本人、不许反问「X 是队友还是自己/是你吗」、不要擅自把对象说成队友或对手；吐槽优先 `vent_anger`/`acknowledge`/`say_less` 先接情绪；不再把容易误导的 `unknowns` 喂给起草 |
| **判断模型两阶段识别（V1.0 新增）** | 话题/领域/术语全部交给**判断模型自己判断**，不靠固定词表或硬编码领域枚举：① 判断模型先做话题理解（`TOPIC_SYSTEM`）自由输出 `topic`、`domain`（自然语言自由判断，如「游戏/多人在线战术竞技（MOBA）」「汽车/智能驾驶与辅助驾驶」）、`entities`（术语在当前语境的真实含义/角色）；② 同一判断模型基于上游话题理解再做情绪/意图/动作决策；③ 把识别结果 + 决策作为「判断参考」传给起草，排名也按该话题理解优先切题；悬浮窗显示 `话题 · …（领域）`。起草只执行判断模型的识别与决策，不再内置具体游戏/汽车术语表 |
| **我最后说但对方没回时的续聊备选（V1.0 新增）** | 点开/切到某会话时，若最后一条是我且已有对方消息：判断模型先识别当前话题/领域/术语，再由起草结合最近五轮 + 长期记忆生成 3 条低压续聊备选（承接刚才话题/自然延展相邻点/轻松分享或关心），回复来源标「续聊话题」。不催回（在吗/怎么不回/忙吗等被提示词 + 出口正则双重过滤）、不假装对方回了、不编造；同一状态缓存复用，不重复调模型；自己在当前打开会话里刚发消息不会立刻追发，要等重新点开/切回该会话才触发；换关系后也会按新关系重新生成续聊；等对方新消息的常规判断流程不变 |

**没变的安全边界**：只截自己的聊天窗口；截图只在内存、不落盘不上传；填入只做剪贴板 + Ctrl+V，绝不自动发送；
API key 只进环境变量/注册表，不写文件；起草保留提示词注入过滤与防雷同。

## 运行（源码）

需要 Windows 10 1903+ / 11，Python 3.10–3.12。

```powershell
cd "I:\deepseek\20261215-214400-f2f04ba4\jev整合"
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

首次打开设置：

1. **模型 → 判断来源**：默认「狗头军师 · 国内模型」；下拉里也直接有原版 Jev 的两个模型来源（OpenRouter `typesafe/jev-1.13` / TypeSafe 直连 `jev-latest`）。
2. 在「起草 · 语言模型」选来源并填密钥（默认 DeepSeek 官网，注册表存为 `LLM_API_KEY`），模型默认 `deepseek-flash`。
   默认判断也用它，不用再填第二把密钥。
3. 如需判断用不同模型：打开「判断使用独立模型」，选来源/模型，填独立判断密钥（存为 `JUDGE_API_KEY`）。
4. 想用回原版 Jev：在「判断来源」选 `Jev 原版 · OpenRouter（typesafe/jev-1.13）` 或 `Jev 原版 · TypeSafe 直连（jev-latest）`，下方会显示「判断 · Jev（原版保留）」来源/密钥/模型，填对应 key（`JEV_API_KEY`）。
5. 保存后保持聊天窗口可见；对方发新消息，悬浮窗出现判断摘要 + 3 条候选，点「填入」后自己确认发送。

### 离线验证（不需要 key、不碰微信）

```powershell
$env:PYTHONPATH = (Get-Location).Path
python -m unittest discover -s tests -p "test_*.py" -v
python -m core.reply_packs
python -m core.judge.doghead

# Qt 界面合成预览（Windows 上中文正常；Linux 无头需 QT_QPA_PLATFORM=offscreen 与 QT_QPA_FONTDIR）
python tools/preview_ui.py --state ready --screenshot docs\v1.0-screenshots\ready.png
python tools/preview_ui.py --state settings --scroll bottom --screenshot docs\v1.0-screenshots\settings-models.png
```

本机实际验证结果与截图见 `docs/V1.0-验证记录.md`；界面截图：
`docs/v1.0-screenshots/ready.png`（主界面，来源：恋爱宝典）、`settings-models.png`（模型区，默认同模型/独立判断开关/保留 Jev）。

## 模型默认值

| 用途 | 默认来源 | 默认模型 | 密钥槽 | 可改 |
|---|---|---|---|---|
| 判断（狗头军师） | 跟随起草，默认 DeepSeek 官网 | `deepseek-flash` | 默认用 `LLM_API_KEY`；独立时 `JUDGE_API_KEY` | 来源：DeepSeek / 通义千问 / 智谱 GLM / Moonshot Kimi / 硅基流动 / OpenCode Go 等 `DRAFT_PROVIDERS`；可开独立判断 |
| 起草 | DeepSeek 官网 | `deepseek-flash` | `LLM_API_KEY` | 同上，也可选 OpenAI / Anthropic / Gemini / 自定义兼容地址 |
| Jev（可选） | OpenRouter | `typesafe/jev-1.13` | `JEV_API_KEY` | 判断来源下拉可选 `Jev 原版 · TypeSafe 直连（jev-latest）`；只有判断来源选 Jev 才需要 Jev key |

普通大模型的判断是**模型自评**（JSON 里的 confidence，不用于界面百分比）；只有 Jev 模式才有原来的校准概率。

### 回复语言规则（`core/draft.py: language_rule`）

- 设置项 `reply_language`（settings.reply_language()）：只允许 `zh`（中文，默认）/ `en`（English）；旧值/缺失按 `zh`。由设置页「回复偏好 → 回复语言」下拉保存（`overlay.py:_REPLY_LANGUAGES`），独立于界面语言 `lang`。
- `reply_language="en"`：system 追加「回复语言（最高优先级）」规则，user 再次强调必须自然英语，压过中文样本/中文话术库的干扰（专有名词可保留）。
- `reply_language="zh"`：同样最高优先级强制自然中文（简体中文），即使对方原文或口吻样本是英文，也写自然中文、不输出整句英文。
- `main.py` 每次分析把 `settings.reply_language()` 传给 `core.engine.analyze()` → `draft_candidates()` 与狗头军师判断的 `output_language`；保存后下一条新消息即按新设置起草。界面语言 `i18n.language()` 只影响界面文案，不再影响回复语言。
- 预览对照：`ready-zh-ui-en-reply.png`（中文界面 + 回复语言 English → 英文候选）、`ready-en-ui-zh-reply.png`（英文界面 + 回复语言中文 → 中文候选）、`ready-en.png`（英文界面 + English 回复）。

### 对话前五轮与换关系重生成

- `core/recent.py`: `RECENT_ROUNDS=5`（一轮按一来一回两条消息估算，最多 10 条）；面板与引擎共用同一窗口常量。
- `core/engine.py`: 将模型上下文收紧为 `context = min(settings.context(), 10)`；狗头军师判断提示词、起草提示词、Jev 状态机、候选排序都只看最近五轮（10 条），同时仍保留完整历史供会话切换查看。
- `app/overlay.py`: 「对方最近说」单行标签替换为「对话前五轮」只读文本框（132px 高、可滚动，自动滚到底）；`log_message` 不论我方/对方都刷新该框；`_switch_to` 切会话时更新为新会话最近五轮。
- `app/overlay.py:_save` 保存前记下旧关系，保存成功且关系变化时回调 `on_relationship_change`；`main.py:on_relationship_change` 清掉旧缓存、递增 rev、立即用当前会话历史重新 `start_analyze()`（busy 时写 `rerun`），状态显示「正在按新关系重新生成回复…」；朋友→恋人时来源自动由「通用」切换为「恋爱宝典」，不再沿用旧关系候选。

### 本地长期记忆与回复语用

- `core/memory.py`:
  - `extract_memories()` 用当前模型（WorkBuddy 等）判断消息是否值得存入长期记忆并输出 JSON；分类 `type` + `recurrence` + `event_date`，相对日期/月日按消息时间换算；模型不可用/无密钥退回本地关键词+日期规则。
  - `MemoryStore` 按会话保存 `memory/chats/<安全名>_<sha1前8>.json`，原子写、内容去重合并；`format_for_prompt()` 生成带今天日期与 `event_date` 的「长期记忆」块，最多 1800 字。
  - `MemoryStore.upcoming()` 按今天日期与 `recurrence` 计算 0~7 天内命中（周年按同月同日跨年匹配）；`format_for_prompt()` 把命中项放进【今日/近期日期命中】并标注分类/是否每年/就是今天|明天|N 天后，未命中则明示“没有命中”，其余放【其他长期记忆】按语义参考。
  - `memory/README.md` 说明字段与手动删除方式（会话 JSON 只存本机；判断/起草时相关要点会随提示词发给当前配置的模型）。
- `main.py`: 每个会话额外保存带时间戳的 `timed` 缓冲与 `memory_done`；`drain()` 收到新消息后立刻 `queue_memory()` 启后台线程 `remember_bg()` 判断存储（所以即使消息后来滑出五轮窗口甚至程序关闭/重启后，重要约定仍在）；`analyze_bg()` 每次带上 `memory_store.format_for_prompt(title)` 传给 `engine.analyze(..., memory_text=...)`。
- `core/engine.py` / `core/judge/doghead.py` / `core/draft.py`: `memory_text` 注入判断提示词、起草提示词和排序提示词；起草与判断系统提示增加语用常识、长期记忆使用规则和**模糊日期召回规则**（看【今日/近期日期命中】按纪念日/生日/约定分类决定回复类型，不靠固定句式、不许反问今天什么日子、没命中不许编造）；`guidance_text` 不再把 `unknowns` 塞给起草，避免「伽罗是队友还是自己」类反问被放大。
- 话题理解两阶段（判断模型自己判断，无硬编码术语表）：
  - `doghead.TOPIC_SYSTEM`：判断模型第一阶段只做话题理解，自行根据上下文/常识自由输出 `topic`、`domain`（不限定分类）、`entities`（term/meaning/role）、`confidence`；明确不依赖预置词表、不把专名默认当人名。
  - `doghead.analyze_topic()`：同一个判断模型（judge provider/model，WorkBuddy 或独立判断模型）先跑这一阶段。
  - `doghead.ask_doghead()`：第二阶段把上游`【话题理解】`块放进决策提示，`SYSTEM` 要求沿用上游 topic/domain/entities 再判断情绪/意图/建议动作与 reply_direction；上游失败时决策模型自行补识别；合并后返回。
  - `normalize_answers()` 接受判断模型给出的任意 domain 自由文本（不再映射 other）；`guidance_text()` 输出「当前话题/所属领域/术语指代 + 决策」给起草；`draft.SYSTEM` 只要求沿用判断模型的识别与决策，不含任何具体游戏/汽车术语硬编码；`rank_candidates(topic_hint=doghead.topic_brief(judge_raw))` 按判断模型的话题理解排序。
  - `engine.analyze` 返回 `topic/domain/entities`；overlay 显示 `话题 · {topic}（{domain}）`；i18n 241 条；预览假 result 的 domain 用中文合成值并重渲 `ready.png`/`ready-en.png`。

### 最后一条是我时的续聊话题模式

- `core/draft.py`: `FOLLOWUP_SYSTEM` + `draft_followups(...)`——当最后一条是我、对方未回时，根据最近对话、双方关系、长期记忆和判断模型的话题理解生成 3 条不同低压方向续聊（①承接刚才话题 ②顺势延展相邻具体点 ③轻松分享/关心但不查岗）；禁催回/质问/卖惨；`_FOLLOWUP_BANNED` 对「在吗/怎么不回/忙吗/已读不回…」出口硬过滤，过滤后不足 3 条自动续调补齐；支持回复语言中文/English 与口吻样本。
- `core/engine.py`: `analyze_followup(...)`——只取最近五轮（≤10 条），先调用同一判断模型的 `analyze_topic` 识别话题/领域/术语，再把 `topic_info + memory_text` 交给 `draft_followups`；返回 `mode="followup"`、`reply_source="续聊话题"`、正常 `candidates/best_index` 与话题字段，不假设对方刚说了什么。
- `main.py`: `analyze_bg(..., mode="reply"|"followup")`、`start_followup()`、`maybe_followup(title, force=False)`；worker 的 `chat` 事件或首次 lines 记录 `just_switched`，仅当刚打开/切到该会话且最后一条是 `me`、历史里有过对方消息时生成/展示续聊；同一 rev 用 `followup_result/followup_rev` 缓存复用；当前会话自己刚发消息时 `just_opened=False`，只显示「你已回复，等待对方的新消息」不追发；`tick()` 结果按 mode 缓存并展示，失败只提示续聊生成失败；`on_relationship_change` 对最后是我时重跑续聊。
- `app/overlay.py`: `mode=="followup"` 时建议行显示「续聊备选 · 挑一条自然接下去」、说明「对方还没回复；不催促，顺着刚才的话题或相关近况轻松续聊。」、隐藏紧张度、来源显示「续聊话题」、仍可复制/填入由人确认发送；i18n 241→244。

## 从 V2 同步的通用行为（不含本地模型）

V2 本地测试版里与具体模型无关的通用改动已同步到 V1 在线版：

- **启动默认暂停采集**：打开软件不自动读取聊天，状态提示「采集已暂停，点标题栏开关开始」，点开关后才开始。
- **关闭采集清空当前会话**：连同对话历史、候选、最近五轮一起清掉，下次打开从干净状态开始；本机学习数据不受影响。
- **退出收尾**：后台网络/记忆线程统一登记，关闭软件时等线程收尾再停采集子进程。
- **WorkBuddy 标注**：来源名改为「WorkBuddy（本机 dsh 插件，仅测试使用）」，设置页说明需本机安装 DSH + `dsh-connect-workbuddy` 且 WorkBuddy 已登录打开才生效。

V2 专属内容（本地 Qwen/Laya、CUDA 开关、模型文件夹、话术库上限、自我进化库、锁定本地起草等）**没有**写入 V1；V1 仍走 WorkBuddy/在线模型。源文件修改前已备份到 `_backup_before_common_sync\`。

## WorkBuddy 模型实测（本机 dsh 插件）

不想填官方 API key 时，可以直接用本机 `dsh-connect-workbuddy` 插件已经登录的 WorkBuddy 账号模型：

1. 先启动回环桥（保持终端/后台进程运行；它只监听 `127.0.0.1` 随机端口，每次启动随机 token，写到
   `%TEMP%\jev-workbuddy-bridge.json`，退出删除，不写入源码 / config.json / 注册表）：

   ```powershell
   $env:DSH_HOME = "I:\dshshujuk\dsh"
   node tools\workbuddy_bridge.mjs --region cn
   ```

   依赖本机已安装 `dsh-connect-workbuddy` 并已登录 WorkBuddy 国内版；可用环境变量
   `JEV_WORKBUDDY_PLUGIN` 指向插件 `lib/index.js`，`JEV_WORKBUDDY_BRIDGE` 改握手文件位置。
2. 设置 → 模型 → 「起草 · 语言模型」来源选 **WorkBuddy（本机 dsh 插件）**；默认模型
   `deepseek-v4.1-flash`（实测整条判断+起草+排序约 9 秒）。也可以填 `hy4flash-free` 等思维链模型：
   程序会给 WorkBuddy 至少 3000 `max_tokens` 预算，避免 reasoning 把最终答案挤没（hy4flash-free 约 50 秒）。
   该来源**不需要填 API key**，点「获取模型」会列出桥提供的 17 个 WorkBuddy 模型。
3. 默认「判断使用独立模型」关闭时，狗头军师判断+排序自动共用此 WorkBuddy 模型；无需任何环境变量 key。
4. 注意：走的是插件读取的本机 WorkBuddy 非官方客户端接口，上游收紧时可能失效并有账号受限风险；
   仅本机回环桥，不要暴露端口/握手文件。

`config.json` 实测配置示例（无任何密钥字段）：

```json
{"relationship":"romantic partners","judge_engine":"doghead","judge_same_model":true,
 "judge_provider":"workbuddy","judge_model":"deepseek-v4.1-flash",
 "draft_provider":"workbuddy","draft_model":"deepseek-v4.1-flash","reply_language":"zh"}
```

## 采集兼容性（WGC + GDI 回退）

- 默认用 Windows Graphics Capture（WGC）盯聊天窗口；若当前桌面会话创建 `GraphicsCaptureItem` 失败，
  `app/capture.py: Capture` 会自动回退到 GDI `BitBlt(SRCCOPY|CAPTUREBLT)` 抓窗口矩形，接口不变、帧仍只在内存。
- **GDI 回退要求聊天窗口可见且未被其它窗口遮挡**（WGC 则支持被遮挡）。本机实测走了 GDI 回退：
  成功抓到微信窗口 `728×730` 帧并 OCR 出会话名与消息，随后真实 WorkBuddy 分析出候选。

### 真实微信实测修复（切换会话 / 填入）

- **当前会话不切换**：新版微信 GDI 帧头部包含右上角窗口控制按钮（被 OCR 成「口/X」），原 `read_title` 取最顶行
  会误把按钮当标题；已改为丢弃头部右侧 35% 的图标按钮框/控制符，再在剩余框里取最顶行最左文字。
  实测能从头部正确读出群名/联系人名（含去掉末尾 `(191)` 成员数），切换会话时标题变化会创建独立 Reader 并更新「当前会话」。
- **填入按钮点不动/不生效**：两个原因都已处理：
  1. 新版微信分隔线下先是工具栏、再是文字输入区；原固定点 `y1+40` 会点到工具栏。现改为
     `app/fill.py` 取分隔线以下区域高度的 45%（至少 60px）处并靠左点击，避开工具栏与右下角「发送」；
     键盘事件带扫描码并延长等待，且校验聊天窗口保持前台，否则抛出可读错误（界面显示「未能填入」）。
  2. 模型选 `hy4flash-free`（带思维链）时一次分析可能 40~50 秒，期间状态「正在根据新消息整理回复…」且
     **填入/复制按钮会按设计禁用**（旧候选相对新消息已过期）。实测换回 WorkBuddy `deepseek-v4.1-flash`
     后完整链路约 9~15 秒，出结果后按钮恢复可用。想立即测试请用快模型，或等状态变成「建议已更新」。
- **运行完整性**：Windows 的 UIPI 会阻止低完整性进程向中等完整性微信发送前台/键鼠输入（表现：点输入框无光标、
  Ctrl+V 无反应）。请从桌面 / 普通终端启动；本机 DSH 会话目录里的旧 venv 被继承为 Low integrity，
  已另建中等完整性环境 `I:\dshshujuk\jev-real-venv` 启动真实应用。实测该进程调用 `app/fill.py` 能把测试文本
  `JEVAPPTEST456` 写入微信输入框（随后已清空测试文本）；未发送任何消息。

## 目录结构（V1.0 相关）

```
main.py                      入口；analyze_bg 把判断来源/独立判断模型参数传进 engine
app/
  overlay.py                 设置页新增：判断来源（含 Jev 两个原版模型）、判断使用独立模型、保留 Jev 配置；候选/摘要显示来源
  settings.py                新增 judge_engine / judge_same_model / judge_provider(_raw) / judge_key(_raw) 等
  version.py                 VERSION = "V1.0.5"
core/
  engine.py                  新三段式：狗头军师判断(或 Jev) → 按关系加载回复包 → 起草 → 排序；返回来源
  judge/doghead.py           狗头军师提示词、结构化 JSON 解析、归一化 answers、guidance、rank_candidates
  workbuddy_bridge.py        读取 tools/workbuddy_bridge.mjs 写在 %TEMP% 的回环连接信息（每次启动随机 token，过期/非回环拒绝）
  llm.py                     新增 workbuddy 协议：POST 回环 shim，解析 SSE 只累加 content，忽略 reasoning_content；min max_tokens 3000
  reply_packs.py             关系路由 + 按需加载（core + 命中场景，受 token/字数预算限制）
  draft.py                   新增 pack_text / pack_source 注入「参考话术库」
  providers.py / llm.py      复用现有模型 SDK 适配（OpenAI 兼容含国内各家）；新增 JUDGE_ENV
packs/
  lianai-baodian/           恋爱宝典（V1.0 改写初稿，供对比）
  houheixue-pingji/         厚黑学 · 平级篇（占位，待你的文本）
  houheixue-xiangshang/     厚黑学 · 向上篇（占位，待你的文本）
  tongyong/                 通用（其它关系兜底）
  README.md                  pack schema 与后续接入说明
tests/test_v1_0.py           12 个离线用例（路由/按需加载/预算/判断归一/排序/降级/Jev 保留/默认同模型）
tools/preview_ui.py         离线合成预览（不采集、不联网）；新增 --scroll bottom
tools/workbuddy_bridge.mjs  本机 WorkBuddy 回环桥（复用 dsh-connect-workbuddy 导出：凭据库/上游客户端/shim）
docs/
  V1.0-设计与改动.md
  V1.0-验证记录.md
  恋爱宝典改写说明.md
  参考来源.md
  v1.0-screenshots/
  UPSTREAM_README.md         原 jev-chat-windows README（保留备查）
```

## 后续（等你提供文本）

- **厚黑学**：把文本按场景贴进 `packs/houheixue-pingji/scenarios/`、`packs/houheixue-xiangshang/scenarios/`，
  更新对应 `manifest.json` 的 tags/title 即可；V1.0 不用改代码。当前内容只是占位。
- **自定义其它文本**：新增 `packs/<id>/manifest.json + md`，把 `relationships` 指向想用的关系；
  详见 `packs/README.md`。
- 恋爱宝典初稿请先对比；如需调整口吻/场景，直接改 `packs/lianai-baodian/` 下 md 即可。

## 参考与许可

本项目自身修改基于 MIT 的 jev-chat-windows 与上游 Jev；判断提示词参考 MIT 的 goutoujunshi（狗头军师）；
恋爱宝典为对公开资料的原意重写，不是复制；详细出处见 `docs/参考来源.md` 与 `NOTICE`。
发布包内 PySide6-Fluent-Widgets 为 GPLv3（非商用免费，商用需授权）的说明沿用上游 `NOTICE`。
