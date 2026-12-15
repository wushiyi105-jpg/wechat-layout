# Changelog

## 0.3.1 - 2026-12-15

- 整改 WL-R1：持久化原始 case、draft、原稿/模型稿、gate、完整 plan、digests、stage、编辑日志与模型元信息；确认/编辑从原始 case 重建 facts、重渲染 HTML/Markdown，复算 report/final/plan/html 摘要，Agent 计划逐工具重放并绑定唯一 final。
- 整改 WL-R2：保存的模型设置接入 base/Agent/Web/CLI/probe 业务路径；逐字段环境优先、SQLite 回退，每次调用重新解析，空 Key 不发送 Bearer。
- 整改 WL-R3：新增 hardened 测试与 23 文件实际证据包，含 base A/B、Agent 5 步失败恢复与 5 次 HTTP、confirmed 对象、HTML/Markdown、编辑前后/日志、manifest 字节复核、单字节负例和六项 BYOK 观察。
- 新增 21 例硬化/证据测试，总用例 102；同 SHA CI 3.10 / 3.12 双绿；版本 0.3.1。

## 0.3.0 - 2026-12-13

- 阶段 C：7 个只读工具取证、tool-or-final 计划（最多 5 步、final 前至少两个不同工具）、逐工具重放确认。
- 运行时模型基于 observation 划分版块、排版并核对数字；计划、轨迹、终稿三重 SHA 落库。
- 新增 `agent-run`、`agent-confirm` 与 `settings` 4 子命令；Web 扩到 8 页、25 个路由。
- BYOK：SQLite 单行、异或密文、仅回末四位、真实探活；未配置时 503。
- 新增 9 例 Agent/UI/BYOK/契约测试，总用例 81；同 SHA CI 3.10 / 3.12 双绿，8 个 artifact。
- 文档补 `docs/PAGES.md`、`docs/SELF_CHECK.md` 与 10 张实拍截图。

## 0.2.0 - 2026-12-11

- 阶段 B：结构块拆分、数字表述抽取、敏感词定位与数字白名单。
- 运行时模型生成分节 HTML、标题摘要与事实结论，20 项门禁校验逐字保留、来源覆盖与话术。
- 新增可粘贴 HTML 导出、SQLite 落库、改稿与确认、8 个 CLI 命令与 12 个 Web 端点。
- 合成 HTTP 证据与双版本 CI（3.10 / 3.12），样例 7 版块、8 条数字表述、5 条可核。

## 0.1.0 - 2026-12-10

- 阶段 A 原创骨架、输入样例、契约测试与基础 CI。
