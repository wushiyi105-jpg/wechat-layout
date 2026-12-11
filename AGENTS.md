# AGENTS.md

本仓属于 `next40-20261210`，任务 ID `next40-33-wechat-layout-20261210`。

## 必读

1. `docs/PRODUCT_STANDARD.md`：立项与商用交付标准。
2. `docs/AI_CAPABILITIES.md`：本仓模型任务、程序职责、失败口径与当前阶段。
3. `docs/BUILD_STATUS.md`：当前构建事实，不得把阶段 B 写成阶段 C 完成。

## 工程入口

- CLI：`python -m wechat_layout run --input examples/wechat-layout-case.json`
- Web：`uvicorn wechat_layout.iface.web:app`
- 测试：`pytest -q`（只在远端 CI 跑，本机不跑项目 pytest）
- 静态检查：`ruff check .`

## 硬约束

- 程序先算结构块、字数、数字表述、敏感词与数字白名单；模型不得改写这些值。
- 正文逐字保留：改字、删段、合并句子、改写数字都会被门禁拦下。
- `supported` 结论必须被来源原文的数字 token 覆盖；没有来源就写 `unverified`。
- 每节必须 `<section>` + 行内样式；禁止脚本、iframe、外链样式与外部资源。
- 无 Key、超时、非法输出时保留失败状态，不生成成品、不伪造成功。
- 不使用真实 Key 提交或截图；合成端点与真实模型效果分开记录。
- 不 fork、不导入第三方仓库历史、不复制成品改标。
