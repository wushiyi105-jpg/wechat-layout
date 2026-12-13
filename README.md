# 公众号排版

把一篇公众号稿件排成可直接粘贴的 HTML，并逐条核对稿件里的数字。

- 核心任务：基于用户稿件生成有实际排版结构的 HTML 并核对事实
- 正式产物：可粘贴排版 HTML（行内样式，无脚本、无外链，粘进公众号编辑器即可）
- 程序先算：结构块拆分、字数、带数字的句子、敏感词位置、数字白名单
- 模型负责：版块划分与 HTML 排版、标题与摘要改写、逐条事实结论
- 硬约束：正文逐字保留；数字照抄；来源支撑必须能在来源原文里找到同一数字

## 快速开始

```bash
python -m venv .venv
. .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]"

export WECHAT_LAYOUT_MODEL_BASE_URL=http://127.0.0.1:8000/v1
export WECHAT_LAYOUT_MODEL_API_KEY=test-key
export WECHAT_LAYOUT_MODEL_NAME=test-model

python -m wechat_layout run --input examples/wechat-layout-case.json
python -m wechat_layout export --report-id WL-XXXXXXXXXXXX --out paste.html
uvicorn wechat_layout.iface.web:app --reload
```

没有模型配置时 `run` / `POST /reports` 直接失败（退出码 3 / HTTP 503），不会退回规则假装完成。

## 样例实算（合成数据）

`examples/wechat-layout-case.json` 是一篇 12 个结构块的华南仓稿件，结果：

- 全文 346 字、418 个字符；拆成 12 个结构块（小标题 3、段落 6、引用 1、清单 1 组 3 条、图注 1）
- 抽出 8 条数字表述，其中 5 条能被来源原文同时覆盖；3 条待补来源
- 敏感词命中 2 处（“最”“第一”），模型逐处给处理动作，正文保留须写原因
- 模型排成 7 个版块（导语 / 正文 / 清单 / 引用 / 图注），HTML 约 3.7 KB
- 20 项门禁全过，`report_id=WL-600B0EA4E624`

## 命令

| 命令 | 作用 |
| --- | --- |
| `intake` | 校验输入并写出 `model_pending` 草稿 |
| `run` | 拆块、调用运行时模型、过门禁并落库 |
| `show` | 打印排版单 Markdown |
| `export` | 导出可粘贴 HTML（`--format html`）或 Markdown（`--format md`） |
| `revise` | 应用 JSON 补丁并重跑门禁，生成新版本 |
| `confirm` | 校验 HTML 摘要并锁定版本 |
| `history` | 列出排版单与汇总计数 |
| `doctor` | 检查包版本与样例可读性 |
| `agent-run` | 运行 tool-or-final 计划：先调用只读工具，再出终稿并过 20 项门禁 |
| `agent-confirm` | 逐工具重放 observation 并重跑门禁后锁定版本 |
| `settings show/save/test/clear` | BYOK 设置的查看、保存、真实探活与清除 Key |

退出码：2 输入无效 / 3 未配置模型 / 4 超时或不可达 / 5 非法输出或门禁未过 / 6 改稿被拒或已确认 / 7 未知编号 / 8 摘要被篡改。

## Web

- `GET /` 首页与计数
- `POST /intake` 校验并返回草稿
- `GET /reports`、`POST /reports` 列表与生成
- `GET /reports/{id}`、`/page`、`/sheet`、`/html` 详情、页面、Markdown、可粘贴 HTML
- `POST /reports/{id}/edits`、`/confirm` 改稿与确认
- `GET /sample`、`GET /healthz`
- `GET /workbench`、`GET /reports-page`、`GET /agent`、`GET /agent/reports`
- `POST /agent/run`、`POST /agent/{id}/confirm`
- `GET/POST /settings/api`、`POST /settings/test`、`POST /settings/key`
- `GET /about`

## Agent 执行（阶段 C）

`agent-run` 让运行时模型先取证再生成：每步只输出一个 JSON 对象，`tool` 调只读工具，`final` 给终稿；最多 5 步，出终稿前至少调用两个不同工具。工具 observation、计划、轨迹与终稿分别落库并算 SHA；`agent-confirm` 会逐工具重放 observation、重跑 20 项门禁，任一不符即拒绝确认。

7 个只读工具：`layout_overview`、`block_detail`、`claim_detail`、`term_detail`、`style_detail`、`source_lookup`、`section_candidates`。

BYOK：`settings save` 把 base_url、模型名与 Key 写进本地 SQLite（Key 异或密文，接口只回末四位），`settings test` 发一次最小探活请求；未配置时正式生成返回 503，不退回规则假装完成。

## 门禁（20 项）

G1 结构：summary 长度、版块 4-8 个、每节 `<section>` 加行内样式、note 长度、无脚本与外链。
G2 覆盖：块全覆盖且不乱序、正文逐字保留、数字表述逐条有结论、敏感词逐处有处理。
G3 交付：标题摘要长度、数字必须出现在成品、summary 含程序锚点、标题摘要不含极限词。
G4 溯源：source_id 真实存在、支撑结论必须被来源原文覆盖、冲突与待补口径一致。
G5 话术：全文无营销承诺。
G6 质量：checks/risks 条数与长度、首节导语且版块按原文顺序。
G7 数字：模型文字里的数字都在白名单、成品正文与稿件逐字一致。

## 目录

```text
wechat_layout/
  domain/      spec / facts / model / gate / render / store / engine
  iface/       Typer CLI / FastAPI Web
  templates/   Web 首页与排版单页面
examples/      合成输入
scripts/       合成 HTTP 证据
docs/          商用标准、AI 能力边界、构建状态
tests/         契约、事实、模型、门禁、流程测试
```

## 开发边界

- Python 3.10+；不在仓库内提交真实 Key，`.env.example` 只列变量名。
- 只跑 `ruff`、`compileall` 与合成 HTTP 冒烟；项目测试在远端 CI 跑，双版本 3.10 / 3.12。
- 样例为合成数据，正式使用须替换为授权稿件并标注来源与版本。
- 商用标准见 `docs/PRODUCT_STANDARD.md`，能力边界见 `docs/AI_CAPABILITIES.md`。

## 作者

Nathaniel Brooks · GitHub @wushiyi105-jpg · MiltonWouters@outlook.com
