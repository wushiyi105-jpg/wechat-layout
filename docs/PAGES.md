# 页面清单（阶段 C）

| 路径 | 用途 | 截图 |
| --- | --- | --- |
| `/` | 落地页：阶段标识、统计、核心模型任务、正式产物与页面入口 | `01-home.png` |
| `/workbench` | 工作台：排版单总数、已确认与累计数字表述，最近排版单列表 | `02-workbench.png` |
| `/intake` | 录入页：粘贴完整案件 JSON，生成 `model_pending` 草稿 | `03-intake.png` |
| `/reports-page` | 排版库：全部排版单、版本、状态、版块与核对数 | `04-reports.png` |
| `/agent` | Agent 执行：粘贴案件 JSON，运行 tool-or-final 计划并显示结果 | `05-agent.png` |
| `/reports/{id}/page` | 详情页：版块、数字表述、敏感词、门禁、计划/轨迹/成稿 SHA 与可粘贴 HTML | `06-detail.png` |
| `/settings` | BYOK：base_url、模型名、Key 末四位、保存/测试/清除 | `07-settings.png` |
| `/about` | 边界与可靠性：工具协议、步数上限、失败语义、逐工具重放 | `08-about.png` |

移动端（390×844）：`09-home-mobile.png`、`10-agent-mobile.png`。

模板共 8 个：`index.html`、`workbench.html`、`intake.html`、`reports.html`、`agent.html`、`card.html`、`settings.html`、`about.html`。首页底部提供工作台、录入、排版库、Agent、BYOK、边界与可靠性六个入口。

截图用本地种子排版单 `WL-600B0EA4E624`（`scripts/seed_ui.py` 生成）实拍；桌面 1440×1000，移动 390×844。截图与 CI artifact 不是同一进程，但走同一代码路径。
