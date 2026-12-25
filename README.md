# Delivery Foundry · 软件交付工坊

为前端、后端、全栈和业务系统提供一套从需求确认到交付复验的开发流程。项目用 Spec 定义目标和约束，用一份持续更新的 Checklist 记录验收与工作进度。每个项目都有独立的本机看板。

| 你想做什么 | 从哪里开始 |
| --- | --- |
| 启动一个新项目 | [需求访谈](docs/interview.md) · [试跑示例](#试跑一个新项目) |
| 接入已有代码库 | [已有项目接入](docs/adopt.md) |
| 换会话继续工作 | [接手入口](ENTRY.md) |
| 核对任务、分工、证据或历史归档 | [交付工具使用指南](delivery/GUIDE.md) |
| 维护框架 | [维护规则](AGENTS.md) · [来源与验收](docs/verification.md) |

## 选择资料存放方式

| 模式 | 原件和入口 | 看板 |
| --- | --- | --- |
| 共享文档模式（脚手架默认） | 项目规则指定的 Spec 和清单，运行 `delivery status` | 按需生成的离线快照 |
| [个人模式](docs/personal.md) | 本机索引和各需求目录，日常用 `delivery check --brief` | 本机可编辑工作台，支持阶段、决定、实测和验收 |

两种模式都在本机维护运行资料。共享文档通过项目原有的版本管理协作，跨机器自动同步仍在[待办](docs/backlog.md)。[架构与设计原则](docs/architecture.md)说明了版本选择、数据归属和验证边界。

## 安装

在 Linux 或 WSL 中准备 Git、Python 3.10 或更高版本。工具仅依赖标准库，命令行可离线使用。先在本仓根目录执行以下命令。

```bash
python3 delivery/flow.py install
export PATH="${XDG_BIN_HOME:-$HOME/.local/bin}:$PATH"
```

Delivery Foundry 和 Agent Foundry 可以单独安装，也可以使用不同版本。命令按项目绑定选择对应框架的当前版本。在项目根用 `delivery --version` 核对，用 `delivery guide` 查看指南。升级时从新发行目录执行 `python3 delivery/flow.py install --upgrade`，回退用 `python3 delivery/flow.py rollback`。两者只切换 Delivery Foundry 的工具，不修改项目资料或 Agent Foundry。

已有旧版共享安装时会拒绝覆盖。先备份原安装及项目 .delivery，在新的 XDG_DATA_HOME 和 XDG_BIN_HOME 下安装所需框架，将新 bin 放在 PATH 前。分别核对项目 status 和看板 verify 后再沿用这组环境变量。恢复旧环境即可切回。不要删除原安装。公共包的发布步骤见[维护说明](docs/verification.md)。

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

首次绑定校验原件、建立本机基线并核对项目规则、忽略项与 Skill。示例不包含业务实现，AC-001 仍需开发和验收。真实项目可以省略 `--answers`，按引导回答五个问题。

## 共享文档模式的日常使用

- 在项目根运行 `delivery status`。结合最新决定、实际修改和证据选择下一步。
- 让开发会话按验收条件实现、测试并更新清单。失败要保留原始结果，受影响的旧结论要复验。涉及业务范围、权限或验收标准变化时先确认。
- 运行 `delivery dashboard --refresh` 更新看板。无桌面环境加 `--no-open`，再用浏览器打开 `.delivery/dashboard/index.html`。静态页面不实时更新。
- 新会话可以直接说「按项目当前目标继续开发，先核对上次停点和未验项」。接续不继承旧会话权限。

## 项目级 Skill

脚手架复制[三项开发方法](docs/skills.md)，同时安装以下三个项目 Skill。已有项目首次绑定 Delivery Foundry 时只同步这三个项目 Skill。已绑定项目在根目录执行 `delivery skills` 预览，`delivery skills diff` 查看项目与框架文本的差异，`delivery skills sync` 同步本项目。安装或回退工具不扫描项目。升级工具后逐项目同步，不需要重新绑定。

- `$delivery-new` 从当前讨论登记独立需求，先查重，待定方案留在 Spec 中，默认不开工。也可发送 `/delivery-new` 或「把刚才讨论的内容新建为独立需求」。
- `$delivery-check R03` 核对当前范围和进度，保留轻量检查的会话差异。对话简写为 `/delivery-check` 或「检查需求」。
- `$delivery-update R03` 按证据维护当前进展。可发 `/delivery-update R03` 或「更新清单 R03」。斜杠写法是项目消息约定，客户端未转发时使用 Skill 选择器或自然语言。
- 直接审阅和修改 `.agents/skills/delivery-new/SKILL.md`、`.agents/skills/delivery-check/SKILL.md` 与 `.agents/skills/delivery-update/SKILL.md`。三份文件及仅含发行内容摘要的 `.agents/delivery-skills.json` 随项目管理。不要把本机标识、会话记录和业务证据写进 Skill。保留名称和目录对应关系。修改后在项目根新会话复核加载路径和行为。
- 同步时 install 表示首次安装，current 表示与发行文本一致，upgrade 表示原副本未经修改，可安全更新。modified 和 deleted 保留项目选择，按 diff 审查后手动合并；恢复为框架原文后再同步即可跟随框架。无记录的同名目录、根 Skill 目录中重名声明、同名个人安装和目标链接会阻止写入。不要通过删除别人的 Skill 解决冲突。

## 个人模式

按[个人模式说明](docs/personal.md)维护需求、接续和证据，整个 `.delivery/` 不加入 Git。个人项目首次在主仓运行 `delivery manage enable`，之后直接打开 `.delivery/dashboard/index.html`。用户级 systemd 在回环地址等待连接，浏览器打开时唤起本项目的 Python 工作台，无请求 180 秒后进程退出。需要正在运行的 Linux 或 WSL 用户会话。入口含本机访问凭据，不分享、不上传，换机后重新启用。用 `delivery manage disable` 移除本项目启动配置和入口，保留需求与证据。

个人项目按 [会话检查](docs/personal.md#会话检查) 配置每轮轻量核对。发 `/check` 或「检查需求」主动查看当前范围和差异。

日常开发按证据维护一级开发子项。发送 `/delivery-update R03`（简写 `/update R03` 或「更新清单 R03」）可集中复盘讨论、验收覆盖、实际证据与接续条件。需求默认打开负责人概览。主项单独统计验收勾选，已拆子项包含准备和验证，只显示数量。实际开发进展以阶段记录和证据为准。

## 既有项目文件归属（非个人模式）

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
