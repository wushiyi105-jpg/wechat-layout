# 自检报告（阶段 C + WL 整改）

- 项目：`wechat-layout`（公众号排版）
- 批次：`next40-20261210`，第 33/40 项
- 版本：`0.3.1`
- 同 SHA CI：Python 3.10 / 3.12 双 job，各 102 例；run 号见交付报告
- 证据：10 个 artifact（junit ×2、test-evidence ×2、agent-evidence ×2、synthetic-evidence ×2、layout ×2）
- 自评：**92 / 100**（阶段 C 基线；整改后以 Codex 复验为准）

## 1. 能力与实现

| 能力 | 实现 |
| --- | --- |
| 只读取证 | 7 个工具：`layout_overview`、`block_detail`、`claim_detail`、`term_detail`、`style_detail`、`source_lookup`、`section_candidates`；observation 带 SHA |
| 归因/解释 | 模型按块读结构、数字表述、敏感词、样式与来源，解释覆盖/缺口后再取舍版块 |
| 生成 | 7 个版块的可粘贴 HTML + 8 条数字表述结论 + 敏感词处理 + 标题摘要，20 项门禁 |
| 规划 | tool-or-final，最多 5 步；final 前至少调用两个不同工具；计划逐工具重放校验 |
| 独立领取并执行返回 | CLI `agent-run` / `agent-confirm`；Web `/agent`、`/agent/run`、`/agent/{id}/confirm` |
| BYOK | SQLite 单行设置、异或密文、只回末四位、真实探活；CLI `settings show/save/test/clear` |
| 多页 UI | 8 页、25 个 `@app` 路由、8 个模板、10 张截图 |

## 2. 自检结果

- `ruff check wechat_layout tests scripts`：All checks passed。
- `compileall`：退出码 0。
- 页面冒烟：8 个页面全部 HTTP 200；`/healthz` 返回 `{"status":"ok","version":"0.3.1"}`。
- 截图：Chromium headless 实拍 10 张（8 桌面 1440×1000 + 2 移动 390×844），页面均带阶段 C 文案与首页入口。
- 合成证据：`WL-600B0EA4E624`，20/20 门禁、1 次 HTTP；12 结构块、346 字、8 条数字表述（5 可核）、2 个敏感词、7 版块、HTML 3759B。
- Agent 证据：5 步、3 个成功工具（`layout_overview` → `claim_detail` → `source_lookup`），首步 `block_detail` 参数错误后恢复，20 门禁；`plan_sha256=1d030da98e891c5ff25caf8af0b81b8ac730f7149376556d53848ac0b6cdce5b`、`final_sha256=2af431418226d36caeb10831e2fc920d38fb9cc0cf67f74621bc0e4041e5a21f`。
- 测试：新增 21 个硬化/证据用例；总用例 102 例（Python 3.10 / 3.12 各 102 tests、0 failures、0 errors，同 SHA CI JUnit）。
- 按批次约束未在本机运行项目 pytest/E2E。

## 3. 评分明细

| 维度 | 满分 | 得分 | 说明 |
| --- | ---: | ---: | --- |
| 功能完整与业务正确性 | 25 | 24 | 结构块、数字表述、敏感词、来源覆盖与 20 门禁齐备 |
| 运行时模型真实参与 | 25 | 24 | 先取证再取舍再生成；计划/轨迹/成稿三重 SHA |
| 多页 UI 与交互 | 20 | 18 | 8 页、10 张截图、首页六入口；详情页信息密度较高 |
| 可靠性设计 | 15 | 14 | 5 步上限、工具参数报错、逐工具重放、门禁与 artifact |
| 文档、证据与可复现性 | 15 | 12 | README/PAGES/AI_CAPABILITIES/CHANGELOG/10 截图/10 artifact；真实模型效果未记录 |
| **合计** | **100** | **92** | 高于 85 分达标线 |

## 4. 已知边界与风险

- 桩模型为 `tests/fixture_model.py` 的确定性输出，未接真实公众号接口或真实模型。
- 截图来自本地种子排版单 `WL-600B0EA4E624`，与 CI artifact 不是同一进程，但同一代码路径。
- 跨 Python 3.10/3.12 的 Agent 计划/成稿 SHA 可能不同；CI 只断言同版本内复现。
- 署名沿用仓库既有「大钊 · 17382987315」，与用户长期偏好“统一署名 shiyi”不一致，未擅自改动。
- 40 仓统一审核仍 hold，本仓不请求单仓 Codex 提前审核。

## 5. 复现命令

```bash
python3 -m pip install -e .[dev]
python3 -m ruff check wechat_layout tests scripts
python3 scripts/synthetic_evidence.py
python3 scripts/agent_evidence.py
python3 -m pytest -q
```
