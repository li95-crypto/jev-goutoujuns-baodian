# jev-国产恋爱宝典（Windows · V1.0.5）

> GitHub 仓库：`https://github.com/li95-crypto/jev-goutoujuns-baodian`

一个 Windows 桌面聊天回复辅助：读取聊天窗口里的新消息，用可插拔的「判断模型 + 回复话术包」生成 3 条候选回复，浮在桌面供你点选。**只填入输入框，绝不自动发送**。

基于 [jev-chat-windows](https://github.com/jev-chat/jev-chat-windows)（MIT）二次开发，保留其成熟的截图 / OCR / 置顶悬浮窗 / 按会话隔离能力，把"大脑"换成可配置的判断与起草模型。

---

## 界面预览

![主界面](docs/v1.0-screenshots/ready.png)
![设置-模型](docs/v1.0-screenshots/settings-models.png)

---

## 它做什么

| 能力 | 说明 |
|---|---|
| **只填入不发送** | 截屏与 OCR 都在本机完成；候选回复只写进聊天输入框，点「填入」后由你手动确认发送。 |
| **可插拔判断** | 默认「狗头军师」用国内模型的 OpenAI 兼容 API 输出结构化判断（情绪/意图/建议动作/回复方向）；下拉里也保留原版 Jev 的 7 道题 + 概率排序。 |
| **默认同模型** | 判断与起草默认共用一组来源、模型、密钥；可打开「判断使用独立模型」单独配置。 |
| **按关系选话术包** | 恋人→恋爱宝典；同事→厚黑学·平级篇；上级→厚黑学·向上篇；朋友/家人→通用。只选一个合适的包，候选卡片与摘要标注来源。 |
| **按需加载** | 只加载核心口吻 + 命中场景的 1~2 个片段，受字数预算限制，不把整套内容塞进提示词。 |
| **对话前五轮** | 判断、起草、排序只看最近五轮（≤10 条）；面板有只读滚动框显示这五轮。 |
| **话题两阶段识别** | 判断模型先自由输出话题/领域/术语含义，再做情绪/意图决策；无硬编码术语表，起草沿用识别结果切题。 |
| **本地长期记忆** | 承诺、纪念日、生日、日程、偏好等由模型判断后写入本机会话文档；按日期节点自动算"今天/明天/N 天后命中"，模糊问法也能跨天召回。数据只存本机。 |
| **续聊备选** | 最后一条是你、对方没回时，按当前话题生成 3 条低压续聊方向；不催回、不假装对方回复。 |
| **换关系重生成** | 在设置里换了关系并保存后，立即按新关系重跑当前会话，不等新消息。 |
| **中英双语** | 界面语言可选跟随系统/简体中文/English；回复语言独立可选中文/English，互不影响。 |
| **采集对象自选** | 默认采微信；其它客户端或网页（QQ / 钉钉 / 抖音私信等）用「标记新对象」框选消息区、点取我方/对方气泡颜色，存成自定义档案。 |
| **WorkBuddy（测试）** | 可选本机 `dsh-connect-workbuddy` 插件提供的模型，免 API key，仅本机回环桥。 |

**安全边界**：只截自己的聊天窗口；帧只在内存、不落盘不上传；填入只做剪贴板 + Ctrl+V；API key 只进环境变量/注册表，不写文件；起草保留提示词注入过滤与防雷同。

---

## 安装与使用说明

### 一、环境要求

- **系统**：Windows 10 1903+ / 11（采集与填入依赖 Windows API，不支持 macOS / Linux 实际运行）。
- **Python**：3.10–3.12。注意 `rapidocr-onnxruntime` 1.4.x 要求 Python < 3.13；3.13+ 会静默退到旧版并在启动时报错。
- **一个可用的大模型 API 密钥**（DeepSeek / 通义 / 智谱 / Moonshot 等任一 OpenAI 兼容来源），或使用本机 WorkBuddy 插件（见下）。

### 二、安装步骤

```powershell
# 1. 克隆仓库
git clone https://github.com/<你的用户名>/jev-国产恋爱宝典.git
cd jev-国产恋爱宝典

# 2. 建虚拟环境并激活
python -m venv .venv
.\.venv\Scripts\activate

# 3. 安装依赖
pip install -r requirements.txt

# 4. 启动
python main.py
```

> 若 `pip install` 较慢，可加国内镜像：`pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple`。
> `requirements.txt` 里的注释全为 ASCII，避免中文 Windows 按 GBK 解码报错。

### 三、首次配置（设置页）

启动后点标题栏「设置」，按下面顺序填：

1. **回复偏好 → 关系**：选恋人 / 同事 / 上级领导 / 朋友 / 家人 / 自定义——决定用哪个话术包（恋人→恋爱宝典，同事→厚黑学平级篇，上级→向上篇，其它→通用）。
2. **模型 → 起草 · 语言模型**：
   - 来源选一家（默认 DeepSeek 官网），填该家的 API 密钥——存为环境变量 `LLM_API_KEY`，**不写进任何文件**。
   - 模型默认 `deepseek-flash`；点「获取模型」可拉取该来源当前可用模型列表。
3. **判断来源**：默认「狗头军师 · 国内模型」并**与起草共用一个模型/密钥**，不用再填第二把。若想让判断用别的模型，打开「判断使用独立模型」，单独选来源/模型并填 `JUDGE_API_KEY`。
4. **（可选）原版 Jev**：判断来源下拉里选 `Jev 原版 · OpenRouter` 或 `Jev 原版 · TypeSafe 直连`，填 `JEV_API_KEY`，走原版 7 题 + 概率排序。
5. **（可选）回复语言**：设置页「回复偏好 → 回复语言」选中文 / English，只决定生成的回复语言，与界面语言互不影响。
6. 点「保存设置」。

**不想填 API key？** 若本机装了 `dsh-connect-workbuddy` 插件并已登录 WorkBuddy，可启动附带的回环桥后，在起草来源里选 `WorkBuddy（本机 dsh 插件，仅测试使用）`——免密钥。该来源仅测试用，依赖本机插件与登录态，上游接口变动时可能失效。

### 四、日常使用

1. 保持聊天窗口（默认微信）**可见**；启动后软件默认**暂停采集**，状态显示「采集已暂停，点标题栏开关开始」。
2. 点标题栏开关开始采集。对方发来新消息，悬浮窗出现判断摘要 + 3 条候选回复 + 来源标注。
3. 挑一条点「填入」（或「复制」）——程序只把文字写进输入框，**不会替你点发送**，你自己确认后再发。
4. 若最后一条是你发的、对方没回，切到该会话时会出现 3 条续聊备选（不催回）。
5. 关闭采集会清空当前会话的显示与候选；长期记忆等本机数据不受影响。
6. 退出时程序会等后台任务收尾再停采集子进程。

### 五、采集对象（可选）

默认微信开箱即用。要采其它窗口：

1. 设置 → 采集对象 → 「标记新对象」→ 选目标窗口 → 选「全屏覆盖层」或「截图窗口」界面。
2. 画布会按调试视图规则先画出识别框（绿=我 / 蓝=对方 / 灰=过滤）作参照。
3. 框选消息区、点我方/对方气泡取色；已画的框可拖动/缩放/清除重来。标记窗口可拖到桌面任意位置，位置会被记住。
4. 保存后下拉选中它即可；标题栏也有快捷下拉可即时切换。网页类档案只出候选 + 手动复制，不自动填入。

采集用 Windows Graphics Capture，失败时回退 PrintWindow 抓目标窗口自身内容——即便被其它窗口遮挡或最小化，也只读目标窗口。

### 六、常见问题

- **填入按钮点不动 / Ctrl+V 没反应**：多半是进程完整性级别低于微信（UIPI 限制）。请从桌面或普通终端以中等完整性启动，不要用低完整性的会话目录终端。
- **候选很久不出 / 按钮被禁用**：带思维链的慢模型（如 `hy4flash-free`）一次分析可能 40~50 秒，期间按钮按设计禁用；换用快模型或等状态变成「建议已更新」。
- **识别不到会话名 / 消息区**：确认聊天窗口可见未被工具窗遮挡；可在设置里打开「调试视图」看 OCR 框分类。
- **中文显示成方块**：确认系统装有中文字体；无头环境预览需设 `QT_QPA_PLATFORM=offscreen` 与 `QT_QPA_FONTDIR`。

### 七、不联网的验证（开发者）

```powershell
$env:PYTHONPATH = (Get-Location).Path
python -m unittest discover -s tests -p "test_*.py"   # 57 个离线用例
python -m core.reply_packs                            # 话术包路由自检
python -m core.judge.doghead                          # 判断模块自检
python tools/preview_ui.py --state ready --screenshot docs\v1.0-screenshots\ready.png
```

---

## 模型来源

| 用途 | 默认 | 密钥槽 | 可选项 |
|---|---|---|---|
| 判断（狗头军师） | 跟随起草 | `LLM_API_KEY`；独立时 `JUDGE_API_KEY` | DeepSeek / 通义千问 / 智谱 GLM / Moonshot / 硅基流动 等 OpenAI 兼容来源 |
| 起草 | DeepSeek 官网 `deepseek-flash` | `LLM_API_KEY` | 同上，另支持 OpenAI / Anthropic / Gemini / 自定义 Base URL |
| Jev（可选） | OpenRouter `typesafe/jev-1.13` | `JEV_API_KEY` | TypeSafe 直连 `jev-latest` |

普通大模型的判断是模型自评；只有原版 Jev 模式有校准概率。

---

## 目录结构与各模块作用

```
main.py                 程序入口：会话调度、后台任务、采集开关、退出收尾
app/                    界面与本机交互层
  overlay.py            置顶悬浮窗、设置页、候选卡片、采集对象下拉
  capture.py            找窗口 + WGC/GDI(PrintWindow) 采集、抓帧
  ocr.py                消息区 OCR、气泡分类（谁说的）、会话名识别
  ocr_windows.py        Windows.Media.Ocr 识别器（韩/日等 RapidOCR 不擅长的语言）
  worker.py             采集子进程：截图→OCR→按会话去重→发队列
  profiles.py           采集对象档案（默认微信 + 用户自定义）
  markwin.py            「标记新对象」界面（全屏覆盖 / 截图窗口）
  settings.py           配置读写（config.json + 注册表密钥）
  i18n.py               中英界面文案与切换
  update.py             GitHub Release 版本检查（默认关）
  fill.py               把候选填入聊天输入框（只填不发送）
  debugwin.py           识别调试视图（画 OCR 框，排错用）
  chatapps.py           各聊天 app 的识别规则（进程名/主标题/我方气泡颜色）
core/                   判断与起草的业务内核（纯 Python，不依赖界面）
  engine.py             主链：判断 → 选话术包 → 起草 → 排序
  judge/doghead.py      狗头军师判断、话题两阶段识别、候选排序
  draft.py              候选起草、续聊备选、语言规则、提示词注入防护
  reply_packs.py        话术包路由与按需加载（读 packs/）
  memory.py             本地长期记忆与日期节点计算
  chatlog.py            本地对话记录与周期蒸馏总结
  providers.py          模型来源表（各家协议/默认模型/是否免密钥）
  llm.py                三家协议 + WorkBuddy 回环的统一调用
  jev_client.py         原版 Jev 判断客户端（7 题 + best_reply）
  questions.py          Jev 题目定义
  recent.py             「对话前五轮」窗口常量
  workbuddy_bridge.py   WorkBuddy 本机回环桥客户端
packs/                  话术包数据（见下节「话术库位置」）
tests/                  离线回归测试（不联网、不碰微信）
tools/                  辅助工具：预览界面、WorkBuddy 桥、图标生成
probe/                  一次性探测脚本（截图/OCR/窗口，排错用，非运行时依赖）
docs/                   设计、验证记录、改写说明、参考来源、界面截图
.github/workflows/       Release 打包工作流
```

### 后续可开发方向

- **话术包**：按 `packs/README.md` 新增或修改 `packs/<id>/` 下的 manifest 与 md，无需改 Python 代码即可接入新文本；详见下节。
- **新聊天客户端**：在 `app/chatapps.py` 加一条规则，或用「标记新对象」界面框选生成自定义档案。
- **新模型来源**：在 `core/providers.py` 加一家来源、在 `core/llm.py` 接对应协议。
- **新关系类型**：在 `app/overlay.py:_RELATIONSHIPS` 加一行，并在话术包 manifest 的 `relationships` 里匹配。
- **记忆与蒸馏**：`core/memory.py` / `core/chatlog.py` 可扩展分类、周期与总结策略。
- **多语言**：`app/i18n.py` 增补文案；`ocr_windows.py` 可接入更多系统识别器。

---

## 话术库位置与加载方式

所有话术内容都在 **`packs/`** 目录，纯文本 Markdown + JSON 清单，不写死在代码里：

```
packs/
  lianai-baodian/            恋爱宝典（恋人）
    manifest.json            关系匹配、优先级、场景 tags、字数预算
    core.md                  核心口吻/原则（每次都加载）
    scenarios/*.md           按场景拆分的片段（争吵/情绪/浪漫/未来/自我/缺点/单身/婚后）
  houheixue-pingji/          厚黑学 · 平级篇（同事，占位）
  houheixue-xiangshang/      厚黑学 · 向上篇（上级，占位）
  tongyong/                  通用兜底（朋友/家人/自定义）
  README.md                  manifest 字段说明与接入新文本的步骤
```

加载规则（`core/reply_packs.py`）：
1. 按 `manifest.json` 的 `relationships` 匹配当前关系，**只选一个**最合适的包（都不中才用通用的 `fallback`）。
2. 先读 `core.md`，再按最近消息命中 `scenarios` 里的 `tags` 打分，取分数最高的至多 `max_modules`（默认 1~2）个场景片段。
3. `core + 命中片段` 受 `max_chars` 字数预算限制（恋爱宝典默认 2200 字），超预算截断。
4. 来源标注（如「恋爱宝典」）显示在候选卡片与判断摘要上。

**改话术不用动代码**：直接编辑 `packs/<包>/core.md` 或 `scenarios/*.md`，或按 `packs/README.md` 新建包。改完可跑 `python -m core.reply_packs` 验证路由与预算。

> **免责声明**：候选回复的效果**取决于 `packs/` 里话术库的内容质量与当下对话语境**，由你自行判断后决定是否使用。仓库内置的恋爱宝典是对公开资料重写的**初稿**、厚黑学为**占位骨架**，均非权威结论，也不构成情感/心理/法律建议。模型会参照话术库措辞，但不保证准确、得体或适合你的具体情况；请以自己的判断为准，本项目不对使用后果负责。

## 隐私与数据

- 截图、OCR、记忆、对话记录、蒸馏总结全部只在本机，不上传。
- `memory/chats/`、`data/`、`config.json` 属于个人数据，已加入 `.gitignore`，不会进仓库。
- API key 只存 Windows 注册表 `HKCU\Environment` 与进程环境，不写文件、不进日志。
- 仓库里不含任何真实聊天记录或个人配置。

---

## 许可与出处

- 本项目自身代码：**MIT**（见 `LICENSE`）。
- 基于 [jev-chat-windows](https://github.com/jev-chat/jev-chat-windows) 二次开发；判断题目口径来自上游 Jev 聊天助手（MIT），版权归原作者。
- 判断提示词参考 goutoujunshi（MIT）的原则与结构，经压缩改写，未复制其知识库。
- 恋爱宝典话术包是对公开资料的原意重写初稿，非复制；详见 `docs/恋爱宝典改写说明.md`、`docs/参考来源.md`、`NOTICE`。
- 注意：发布包内 `PySide6-Fluent-Widgets` 为 GPLv3（非商用免费，商用需授权），因此打包后的发布物整体受 GPLv3 约束；源码本身仍为 MIT。

---

## 状态

- 版本：V1.0.5。版本号规则：V1.0 → V1.0.1 起，每次需求变更 +0.1。
- 离线测试：57 个用例全过。
- 厚黑学话术包当前为占位结构，正文待后续补充；恋爱宝典为初稿，可按需要改 `packs/` 下的 md。
