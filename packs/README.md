# 回复内容包（Reply Packs）

V1.0 的「回复来源」是一组纯文本 + JSON 的数据包，**不把整包塞进 prompt**：

1. `core/reply_packs.py: route_pack(relationship)` 按 `manifest.json` 的 `relationships` 精确/包含匹配，
   只选一个最合适的非 fallback 包；都不中才用 `fallback: true` 的 `tongyong`。
2. `select_pack()` 永远先读 `core`（核心口吻/原则），再在 `scenarios` 中按最近消息文本命中 `tags` 打分，
   取分数最高的至多 `max_modules`（默认 1~2）个场景文件；一个都没命中才用 `default_scenarios`。
3. `core + 命中片段` 拼接后受 `max_chars` 预算限制（超预算截断，不追加其它场景）。
4. 结果里的 `source_label` 会显示在悬浮窗候选卡片与判断摘要上（例如「来源：恋爱宝典」「来源：厚黑学 · 向上篇」）。

## manifest.json 字段

| 字段 | 作用 |
|---|---|
| `id` / `name` / `source_label` | 包 id、名称、界面来源标注 |
| `version` / `status` | 版本与状态；`placeholder` 表示占位待填正文，`draft_rewrite` 表示改写初稿 |
| `priority` | 路由匹配优先级（上级 95 > 平级 90 > 恋爱 80 > 通用 0） |
| `relationships.exact / contains` | 关系字符串（大小写、下划线归一后）的精确匹配列表 / 包含匹配关键词 |
| `fallback` | `true` 时仅在所有非 fallback 都不匹配时使用 |
| `core` | 核心原则文件（相对包目录） |
| `max_modules` / `max_chars` | 除 core 外最多加载几个场景 / 总字符预算 |
| `default_scenarios` | 没有任何标签命中时的兜底场景 id |
| `scenarios.<id>` | `{title, file, priority, tags[]}`：标题、markdown 文件、同分排序、触发关键词 |

## V1.0 内置包

| id | source_label | 关系 | 状态 |
|---|---|---|---|
| `lianai-baodian` | 恋爱宝典 | 恋人（romantic partners / 恋人 / 情侣 / 伴侣…） | `draft_rewrite`：依据开源恋爱大师 LoveApp 公开资料重写的初稿，仅供对比 |
| `houheixue-pingji` | 厚黑学 · 平级篇 | 同事（colleagues / 同事…） | `placeholder`：待你提供厚黑学文本后替换场景正文 |
| `houheixue-xiangshang` | 厚黑学 · 向上篇 | 上级领导（boss / leader / 上级 / 领导…） | `placeholder`：待你提供厚黑学文本后替换 |
| `tongyong` | 通用 | 其它/朋友/家人/自定义 | `placeholder`：兜底通用话术 |

## 后续接入你的文本

- **厚黑学**：把平级/向上两套内容按场景写到 `houheixue-pingji/scenarios/*.md` 与 `houheixue-xiangshang/scenarios/*.md`，
  同步调整两个 `manifest.json` 的 `scenarios`（增删场景、tags、title、priority）即可；`status` 可从 `placeholder` 改成 `ready`。
- **其它自定义文本**：新建 `packs/<你的id>/manifest.json` + 若干 `.md`，如有互斥关系设置 `priority`；
  无需改 Python 代码即会被路由/加载。若想增加新的「关系」下拉值，在 `app/overlay.py:_RELATIONSHIPS` 加一行即可。
- 改完跑 `python -m core.reply_packs` 与 `python -m unittest discover -s tests -p "test_*.py" -v`
  检查路由、按需命中与预算。
