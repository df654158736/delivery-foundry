# Delivery Foundry · 接手入口

## 继续一个业务项目

在业务项目根目录读取该项目的 AGENTS.md 和当前用户指令。运行 `git status --short --branch`，核实项目、分支和已有改动。按主仓的 `.delivery/project.json` 选择入口。

- 个人模式按项目规则运行一次 `delivery check --brief`。明确接手时在主仓用 `delivery next --id Rxx --resume`，仅查看用 `--brief` 替换 `--resume`。保留接续指令中的版本条件。显式检查需求时直接用 `delivery check`。有冲突、认领或来源告警时再查 `delivery status`。
- 共享文档模式运行 `delivery status`，按实际分工和停点读取相关 Spec 与活动清单。

已有绑定但缺本机基线时，先核对 .delivery/project.json 指向的原件。经授权后执行 `delivery bind < .delivery/project.json`。没有绑定时按[接入指南](docs/adopt.md)处理。不要对已有业务仓运行 init。

给开发会话的提示词可以直接使用下段。

> 继续已确认目标。先核对当前用户决定、未结任务、实际代码、失败证据和影响范围。在授权内选收益最高的可执行项，开发并测试正常入口、反例和相邻回归。发现遗漏就补充原清单，保留失败和未验。说明结果、证据及停止理由。不得自行降低验收标准。

需要恢复指定交接时再读相应入口。查看本机看板可运行 `delivery dashboard`，[个人工作台](docs/personal.md#本机需求管理)须先启用。共享模式的旧快照在核对后用 `delivery dashboard --refresh` 更新。

## 维护 Delivery Foundry 自身

先读[维护规则](AGENTS.md)和[项目说明](README.md)，核对 Git 现场。按照[复验说明](docs/verification.md)在临时目录验证两种模式及安装、升级和回退。避免在框架仓内创建业务项目或写入用户资料。
