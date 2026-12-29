# 业务项目工作入口

先读用户最新要求和适用的目录规则，核对 Git 分支、远端和未提交修改。按任务读取 [Spec](docs/spec.md) 和 [活动清单](docs/CHECKLIST.md)。需要追溯时再查[归档索引](docs/archive/README.md)。

## 接手

本项目用 `.delivery/project.json` 映射共享文档。已绑定时在项目根执行 `delivery status`。从原件核对目标、主线、未验项和最新决定。关联工作树以 Git 主工作目录的交付资料为准，保留当前树的代码差异。

首次克隆时，先核对映射中的来源。工具已安装且获准建立本机基线时，在主工作目录执行 `delivery bind < .delivery/project.json`，再用 `delivery status` 核对。缺少工具时仍可按 Spec 和清单检查任务。不要重新初始化项目或把缺失的个人证据视为已通过。

## 开发与交付

- 新建独立需求用 [delivery-new](.agents/skills/delivery-new/SKILL.md)，核对进度用 [delivery-check](.agents/skills/delivery-check/SKILL.md)，维护成果用 [delivery-update](.agents/skills/delivery-update/SKILL.md)。使用共享模式对应的说明。
- 按用户能独立判断的结果拆分业务验收，分列技术验证和专项场景。保持验收编号，记录正常入口、预期、反例、被测版本和证据。保留失败、修复、未验范围和下一步。有效证据按范围复用。
- 跨阶段开发和交接按 [goal-driven-development](.agents/skills/goal-driven-development/SKILL.md) 推进。涉及产品行为或智能体能力先读 [goal-aligned-design](.agents/skills/goal-aligned-design/SKILL.md)，设计模块或接口时读 [codebase-design](.agents/skills/codebase-design/SKILL.md)。重大变更对方案和实际交付证据做独立复核。
- 可执行工作按授权推进。需要改变范围、投入或承担风险时，说明影响、建议、剩余阻塞及可交付范围，由负责人决定。技术验证和评审不能代替业务签收。未经授权不提交、推送、部署、删除或访问受限数据。
- 及时维护原件。按项目约定归档，默认只在明确要求交出交接包或单独归档时集中整理。接手、普通收尾、恢复会话和上下文压缩不触发归档。仅在明确启用并信任阶段提醒时使用 `python3 .codex/hooks/stage.py begin` 和 `python3 .codex/hooks/stage.py seal`。

## 项目看板

获准后用 `delivery dashboard` 打开本机快照，来源变动后用 `delivery dashboard --refresh` 更新。`.delivery` 下仅共享 `project.json`。常规检索排除其余本机资料，按需核对指定原件和脱敏证据。
