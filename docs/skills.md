# 开发方法与项目操作

项目的 Spec、用户决定和授权确定工作范围。AI 根据任务加载需要的 Skill，普通咨询和小修复无需完整开发流程。

## 开发方法

| 方法 | 适用任务 |
| --- | --- |
| [goal-driven-development](../skills/goal-driven-development/SKILL.md) | 跨阶段开发、持续优化、明确交出交接包或归档 |
| [goal-aligned-design](../skills/goal-aligned-design/SKILL.md) | 产品行为取舍、智能体设计与评估，核对用户结果、责任边界和停止条件 |
| [codebase-design](../skills/codebase-design/SKILL.md) | 模块职责、接口设计、结构重构和可测试性 |

## 项目操作

| 用户意图 | AI 使用的入口 |
| --- | --- |
| 把讨论登记为独立需求 | [delivery-new](../delivery/skills/delivery-new/SKILL.md) |
| 核对范围、进度和下一步 | [delivery-check](../delivery/skills/delivery-check/SKILL.md) |
| 保存实际成果、失败、修复和剩余工作 | [delivery-update](../delivery/skills/delivery-update/SKILL.md) |

脚手架将六项 Skill 复制到业务项目的 `.agents/skills/`，可以离线使用。已有项目的绑定和同步仅管理三项项目操作。项目保留 `.agents/delivery-skills.json` 中的发行摘要，不在 Skill 内写入会话、凭据或业务证据。

## 同步与定制

先运行 `delivery skills` 和 `delivery skills diff`。核实范围后使用 `delivery skills sync`。

- `install` 表示可首次安装，`current` 表示内容一致，`upgrade` 表示项目副本未经定制，可同步。
- `modified` 和 `deleted` 保留项目的修改或删除选择。需要跟随发行内容时，核对差异，恢复为框架原文后再同步。
- 同名目录、重名声明、同名个人安装或目标链接可能阻止写入。先核对项目认可的来源，保留他人的文件。用新会话确认实际加载的路径及行为。

## 可选工具

智能体真链排查、轨迹评分可按需参考 [Agent Foundry](https://github.com/df654158736/agent-foundry)。复杂的跨会话交接可使用 session-handoff。项目无需依赖个人安装或自动下载。接收交接和普通阶段收尾不会自动触发归档。
