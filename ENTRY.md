# Delivery Foundry · 接手入口

## 继续一个业务项目

在业务项目根目录读取该项目的 AGENTS.md 和当前用户指令。运行 `git status --short --branch` 及 `delivery status`，核实所在项目、分支、实际修改、认领、现行清单和相关 Spec。只读当前任务需要的原件。

已有绑定但缺本机基线时，先核对 .delivery/project.json 指向的原件。经授权后执行 `delivery bind < .delivery/project.json`。没有绑定时按[接入指南](docs/adopt.md)处理。不要对已有业务仓运行 init。

给开发会话的提示词可以直接使用下段。

> 继续已确认目标。先核对当前用户决定、未结任务、实际代码、失败证据和影响范围。在授权内选收益最高的可执行项，开发并测试正常入口、反例和相邻回归。发现遗漏就补充原清单，保留失败和未验。说明结果、证据及停止理由。不得自行降低验收标准。

需要恢复指定交接时再读相应入口。查看本机看板可运行 `delivery dashboard`，旧快照在核对后用 `delivery dashboard --refresh` 更新。

## 维护 Delivery Foundry 自身

先读[维护规则](AGENTS.md)和[项目说明](README.md)，核对 Git 现场。按照[复验说明](docs/verification.md)在临时目录验证两个入口。避免在框架仓内创建业务项目或写入用户资料。
