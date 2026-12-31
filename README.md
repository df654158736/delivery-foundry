# Delivery Foundry · 软件交付工坊

Delivery Foundry 让开发者和 AI 从项目文件接手工作。Spec 说明要交付什么，Checklist 记录做到哪里、哪些结果有证据、还缺什么。项目负责人通过看板核对业务结果，决定范围和签收。

## 第一次打开仓库

在 AI 编程工具中打开这个仓库，发送下面这段话，把最后一行换成你的任务。

> 请读 AGENTS.md 和 ENTRY.md，按我的任务选择入口。先核对项目规则、现行目标、代码和未完成项。已有结论按证据复用，缺少的信息先从项目里找。只在需要我决定范围、成本或权限时提问。
>
> 我的任务是熟悉框架。请在独立临时目录试跑库存示例，告诉我第一项需求、验收依据和下一步，不修改现有项目或本机安装。

| 你的任务 | 入口 |
| --- | --- |
| 接手团队项目 | 在业务仓打开 AGENTS.md，按[接手流程](ENTRY.md#接手业务项目)核对项目和工作树 |
| 为已有业务仓接入工具 | [接入指南](docs/adopt.md)，先盘点现有规范、清单和证据 |
| 把个人项目中的讨论整理成需求 | [从当前会话新建独立需求](docs/personal.md#从当前会话新建独立需求) |
| 创建新项目 | [需求访谈](docs/interview.md)和下方示例 |
| 维护框架 | [维护规则](AGENTS.md) · [架构](docs/architecture.md) · [验证与发行](docs/verification.md) |

克隆框架能获得工具、模板、开发方法和测试。实际业务进度来自业务仓。团队共享的规范和清单随 Git 传递，个人需求、原始证据和会话关联只保存在所属机器。换机请先看[个人资料恢复](docs/personal.md#换机)。

## 接手已有需求

在业务仓打开 AI 编程工具，告诉它需求编号和这次要做的事。例如「只看 R03，哪些已验证，哪些还要我决定？」不确定编号时先查主仓的 `.delivery/CHECKLIST.md`。只读查询不关联会话，也不改变验收状态。

个人项目从 `.delivery/requirements/R03/START.md` 了解目标和下一步。按需查看同目录的 `OPEN.md`、`SPEC.md` 和 `verification.json`。负责人从需求首页看业务结果、证据和待处理反馈。程序维护进度与引用，AI 解释证据适用范围，负责人决定取舍和签收。共享项目按项目配置定位原件，详见[接手入口](ENTRY.md)。

## 试跑一个新项目

需要 Linux 或 WSL、Git 和 Python 3.10 及以上版本。命令行仅使用 Python 标准库。以下命令在框架仓根目录执行，使用独立安装位置和虚构的[库存需求](examples/inventory.json)，退出子 Shell 后恢复原环境。

```bash
(
  set -eu
  demo=$(mktemp -d)
  export XDG_DATA_HOME="$demo/data" XDG_BIN_HOME="$demo/bin"
  export PATH="$XDG_BIN_HOME:$PATH"
  python3 -B delivery/flow.py install
  project="$demo/inventory"
  python3 -B scaffold.py plan "$project"
  python3 -B scaffold.py init "$project" --answers examples/inventory.json
  python3 -B scaffold.py init "$project" --answers examples/inventory.json --apply
  cd "$project"
  git init -q
  delivery bind < .delivery/project.json
  delivery status
  delivery dashboard --no-open
  delivery verify . --out .delivery/dashboard/index.html
  printf '示例项目保存在 %s\n' "$project"
)
```

成功时，`status` 的 `main` 为 `AC-001`，`verify` 返回 `"matched"`。打开示例目录下的 `.delivery/dashboard/index.html` 查看清单。库存查询尚未实现，AI 接手后应先从 Spec 拆出有库存、零库存、无匹配和无权限的独立验收条件。

创建正式项目时使用自己的空目录和已确认的回答。省略 `--answers` 可交互填写。先预览，再用 `--apply` 写入。已有项目只运行 `plan`。

## 安装

需要在日常项目中使用时，在框架仓根目录执行下列命令。若团队已安装工具，先在业务仓核对 `delivery --version`。

```bash
python3 -B delivery/flow.py install
export PATH="${XDG_BIN_HOME:-$HOME/.local/bin}:$PATH"
delivery --framework delivery --version
```

将上面的 PATH 设置保留在使用工具的终端环境中。在业务仓运行 `delivery guide` 查看与安装版本匹配的命令说明。首次绑定按[接入指南](docs/adopt.md)操作。

## 日常开发

| 模式 | 工作依据 | 常用入口 | 看板 |
| --- | --- | --- | --- |
| 共享文档，脚手架默认 | 团队配置指向的 Spec 和活动清单 | `delivery status` | `delivery dashboard --refresh` 生成离线快照 |
| [个人模式](docs/personal.md) | 主工作目录的个人索引和各需求原件 | `delivery check --brief` | 主仓首次运行 `delivery manage enable`，随后用 `delivery dashboard` 打开本机工作台 |

在项目会话说「检查需求」「继续开发」或指定需求编号即可。AI 按项目规则读取必要资料，保留原始失败、修复结果、未验条件和下一步。开发完成、实测通过和负责人签收分别记录。

核心业务按独立结果验收，技术验证和专项场景分列。样本结论只适用于实际验证范围。任何类别中影响数据正确性、权限或交付的风险都要说明。需要改变验收范围时由负责人决定。

## 项目级 Skill

项目内的 `$delivery-new`、`$delivery-check` 和 `$delivery-update` 分别负责登记、核对和更新。可以直接使用自然语言。详见[方法与操作](docs/skills.md)。常规开发无需安装 [Hook](docs/hooks.md)。

## 安装维护

从可信源码根执行 `python3 -B delivery/flow.py install --upgrade`，回退用 `python3 -B delivery/flow.py rollback`。默认只切换本框架的运行时。已配置[双框架同步升级](docs/verification.md#本机同步升级)的维护机还会同步两个运行时、离线包和指定项目中未经修改的操作 Skill。回退运行时不会恢复项目资料。

遇到安装位置冲突，保留原安装，在独立的 XDG 目录验证后再决定切换。项目数据归属和备份边界见[架构说明](docs/architecture.md)。智能体专项开发可按需配合 [Agent Foundry](https://github.com/df654158736/agent-foundry)。
