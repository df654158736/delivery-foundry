# Delivery Foundry · AI 工作入口

先读 [ENTRY.md](ENTRY.md) 选择任务。用户要使用框架时，在目标业务项目中按该项目规则工作。用户要维护框架时，按下列规则工作。首次了解项目可直接运行 [README](README.md#试跑一个新项目) 的隔离示例。

## 维护框架

1. 核对 `git status --short --branch` 和 `git remote -v`，保留已有改动。按[架构](docs/architecture.md)定位模块，按[验证与发行](docs/verification.md)选择测试。
2. 以用户能否从现行目标、约束和证据做出正确判断为准。程序校验能确定的矛盾，AI 解释适用范围，负责人决定取舍和签收。保留原始验收编号、失败、修复证据和未验项。提示随实际变化出现，同一会话不重复追问。
3. 保持 Git 和 Python 标准库即可离线工作。个人会话、业务证据和运行资料留在所属项目。测试和示例使用虚构数据。常规检索排除项目的私有资料。
4. 修改模板要核对真实生成物。修改交付核心要验证首次绑定、已有项目、跨项目隔离、失败和证据复核。用临时 XDG 目录测试安装。命令、Skill、指南和看板须表达同一套规则。
5. 安装、业务写入、归档、发布看板、提交、推送和部署分别遵守授权。维护机配置了 `${XDG_DATA_HOME:-$HOME/.local/share}/codex-delivery/sync-upgrade.json` 时，公共核心优化通过隔离验证后执行 `python3 -B delivery/flow.py install --upgrade`。按[同步升级说明](docs/verification.md#本机同步升级)验证两端版本、摘要、离线包、实际入口和看板，保留独立回退能力。

需要跨阶段推进、产品取舍或模块设计时按[方法说明](docs/skills.md)加载相应 Skill。业务项目的规则模板见 [templates/AGENTS.md](templates/AGENTS.md)。
