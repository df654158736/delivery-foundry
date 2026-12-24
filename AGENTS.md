# Delivery Foundry 维护规则

本仓维护普通软件开发脚手架、开发方法和项目交付工具。业务项目采用 [AGENTS 模板](templates/AGENTS.md)。维护框架时先读 [README](README.md) 与 [来源及验证说明](docs/verification.md)，核对 Git 分支、远端及已有改动。

- 保持 Git 和 Python 标准库即可离线工作。安装、写入、归档、发布看板、提交或部署分别遵守用户授权。
- 与现有项目整合时保护现行 Spec、清单、失败和验收编号。不得通过更改业务标准让检查变绿。
- 按需使用[目标驱动开发](skills/goal-driven-development/SKILL.md)、[目标对齐](skills/goal-aligned-design/SKILL.md)及[代码设计](skills/codebase-design/SKILL.md)。
- 运行资料、个人会话和历史原件只留在所属项目本机目录。常规检索排除 .delivery 私有子目录。测试和示例只使用虚构数据，禁止携带业务仓快照、个人路径、密钥或独有证据。
- 变更模板时验证真实生成物。交付工具改动同时验证已有项目、首次绑定、隔离、失败路径及旧证据复核。用临时 XDG 目录测试安装，不覆盖在用工具。
