# 迁移来源及复验

## 初始版本

本仓沿用 [AI-driven-development 的已合并版本](https://github.com/df654158736/ai-driven-development/tree/eac84388dc308bac1211191315c87c6a4e276ac5) 的五问脚手架、三项核心 Skill、模板、可选阶段提醒和测试。新项目的框架标识为 `Delivery Foundry`。原项目的 Git 历史、业务绑定和本机数据保留原处。

参照 [Agent Foundry 的已合并版本](https://github.com/df654158736/agent-foundry/tree/3c36541b8da1616eb597dda5765f577f4d1ac486) 提供接手入口、项目约束、试跑示例和复验说明。初次迁移时，两仓的 flow.py、maintenance.py、board.html、GUIDE.md 与 test_delivery.py 内容一致。本仓的交付工具在 delivery/，Agent Foundry 对应文件在 scripts/delivery/。共用工具变更时逐文件核实版本和测试，两个仓均需支持独立安装。

## 本机验证

在仓库根目录执行：

```bash
python3 -B -m unittest discover -s tests -v
```

| 验收范围 | 核对方式 |
| --- | --- |
| 初始化 | 在临时目录用示例执行 plan、预览、写入和重复初始化。预览不得写入，已有内容不得覆盖 |
| 已有项目 | 只读盘点，保留项目自有 Spec、Checklist 和规则。首次绑定不生成验收通过结论 |
| 使用入口 | 隔离安装后执行 status、dashboard、verify。两项目只展示自身信息，互相覆盖应失败 |
| 本机边界 | Git 在 .delivery 中仅列出 project.json。无个人状态的副本不得出现前一用户的认领或回执 |
| 接续与失败 | 检查任务认领、插单、回归重验、回执变化、只读查漏以及显式交接附件 |
| 发布范围 | 核对 Git 候选及文档链接，无生成看板、会话、真实项目资料或机器配置 |

框架单测不能证明业务产品已经交付，也不能证明任意智能体可以无人干预连续开发。真实项目仍按其自身约束和验收依据复核。
