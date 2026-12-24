# Delivery Foundry · 软件交付工坊

为前端、后端、全栈和业务系统提供一套从需求确认到交付复验的开发流程。项目用 Spec 定义目标和约束，用一份持续更新的 Checklist 记录验收与工作进度。每个项目都有独立的本机看板。

| 你想做什么 | 从哪里开始 |
| --- | --- |
| 启动一个新项目 | [需求访谈](docs/interview.md) · [试跑示例](#试跑一个新项目) |
| 接入已有代码库 | [已有项目接入](docs/adopt.md) |
| 换会话继续工作 | [接手入口](ENTRY.md) |
| 核对任务、分工、证据或历史归档 | [交付工具使用指南](delivery/GUIDE.md) |
| 维护框架 | [维护规则](AGENTS.md) · [来源与验收](docs/verification.md) |

## 安装

在 Linux 或 WSL 中准备 Git、Python 3.10 或更高版本。工具仅依赖标准库，离线使用，无需启动服务。先在本仓根目录执行以下命令。

```bash
python3 delivery/flow.py install
export PATH="${XDG_BIN_HOME:-$HOME/.local/bin}:$PATH"
```

工具可与同版本的 Agent Foundry 共用。已有不同版本时安装会停止。试用可先设置独立的 XDG_DATA_HOME 和 XDG_BIN_HOME，后续使用同一环境。

## 试跑一个新项目

以下示例为虚构的库存查询需求。请选择尚不存在的目标目录。先查看计划，确认后再写入文件。

```bash
project="$HOME/inventory-demo"
python3 scaffold.py plan "$project"
python3 scaffold.py init "$project" --answers examples/inventory.json
python3 scaffold.py init "$project" --answers examples/inventory.json --apply
cd "$project"
git init -q
```

打开生成的 AGENTS.md、docs/spec.md 和 docs/CHECKLIST.md，核对授权及原始目标。以示例为例，应把正常查询、无结果和越权访问拆成可独立验证的条件。首次接入前核实配置与原件，再执行以下命令。

```bash
delivery bind < .delivery/project.json
delivery status
delivery dashboard
```

首次绑定只登记基线。示例不包含业务实现，AC-001 仍需开发和验收。真实项目可以省略 `--answers`，按引导回答五个问题。

## 日常使用

- 在项目根运行 `delivery status`。结合最新决定、实际修改和证据选择下一步。
- 让开发会话按验收条件实现、测试并更新清单。失败要保留原始结果，受影响的旧结论要复验。涉及业务范围、权限或验收标准变化时先确认。
- 运行 `delivery dashboard --refresh` 更新看板。无桌面环境加 `--no-open`，再用浏览器打开 `.delivery/dashboard/index.html`。静态页面不实时更新。
- 新会话可以直接说「按项目当前目标继续开发，先核对上次停点和未验项」。接续不继承旧会话权限。

## 文件归属

| 项目内路径 | 用途 | Git |
| --- | --- | --- |
| AGENTS.md、.agents/skills/ | 项目规则与按需使用的开发方法 | 共享 |
| docs/spec.md、docs/CHECKLIST.md | 现行契约与唯一活动清单 | 共享 |
| .delivery/project.json | 项目绑定、依据与接续定位 | 共享 |
| .delivery/dashboard/、.delivery/tmp/ | 项目看板和临时文件 | 本机 |
| .delivery/state/、.delivery/evidence/ | 运行状态、个人会话定位和验证资料 | 本机 |
| .delivery/archives/、.delivery/handoffs/ | 历史归档与交接包 | 本机 |

本机目录不随克隆恢复。删除项目、换机或清理忽略文件前，请备份不可再生的资料和外部证据。不要强制添加本机文件。历史正文按需读取，普通启动不加载交接包或归档。默认不安装 [Hook](docs/hooks.md)。

智能体专项开发、模型轨迹、金标评测和归因验证见 [Agent Foundry](https://github.com/df654158736/agent-foundry)。通用项目不依赖该仓库。
