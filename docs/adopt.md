# 接入已有业务项目

在业务仓打开 AI 会话，告诉它框架仓的位置和本次任务。已有需求、验收编号、开发阶段、归档规则和正在进行的修改都要保留。

> 请按 Delivery Foundry 的 ENTRY.md 接手这个项目。检查已有规则、绑定、Spec、活动清单和未提交修改。先给出当前目标、已验证范围和下一步。已有入口直接使用，缺少入口时先说明需要写入哪些文件。

## 判断是否已接入

在目标工作树运行 `git rev-parse --path-format=absolute --git-common-dir`，从返回的普通 `.git` 目录定位主工作目录。检查主工作目录中的项目规则和配置。

| 现场情况 | 应做的事 |
| --- | --- |
| 已绑定且本机基线可用 | 按[接手入口](../ENTRY.md#接手业务项目)继续，无需绑定 |
| 克隆了团队仓库，只有团队配置 | 核对配置引用的原件，按下节建立本机基线 |
| 有个人配置 | 核对工作区标识、索引和需求目录。资料缺失先[恢复](personal.md#换机)，不以团队绑定覆盖 |
| 没有配置 | 在框架根执行 `python3 -B scaffold.py plan /path/to/project` 只读盘点。确认存储模式后只补缺失文件 |

## 共享文档模式

使用团队已有的 `.delivery/project.json`。需要建立映射时，按下面的示例替换项目名称、范围、规则、路径和锚点。锚点必须能在活动清单中唯一定位。项目自有的约束、状态和下一步以原件为准。

```json
{
  "project": "inventory",
  "scope": "inventory",
  "framework": "Delivery Foundry",
  "goal": "仓库人员能查询有权查看的库存",
  "limits": ["不得显示无权查看的库位"],
  "rules": ["AGENTS.md"],
  "specs": ["docs/spec.md"],
  "checklist": "docs/CHECKLIST.md",
  "focus": [
    {"id": "AC-001", "title": "查询库存", "anchor": "| AC-001 |", "status": "未启动", "next": "核对查询入口和权限边界"}
  ]
}
```

先[安装对应框架](../README.md#安装)。核对目标仓、配置、AGENTS.md 和引用文件。首次绑定会建立本机来源基线，检查忽略规则、项目入口和 Skill，并可能补写缺失的项目文件。获准后在业务主仓执行以下命令。

```bash
delivery --version
delivery bind < .delivery/project.json
delivery status
git status --short
git ls-files -co --exclude-standard -- .delivery
```

核对 `main`、`focus`、`alerts` 和实际停点。`.delivery` 下只应列出团队配置。缺少本机回执时，不能继承其他人的实测结论。若获准生成看板，执行 `delivery dashboard --refresh --no-open`，再执行 `delivery verify . --out .delivery/dashboard/index.html`，应返回 `"matched"`。

## 个人模式

按[个人项目](personal.md#资料如何放置)准备主仓的个人配置、索引和原件。团队配置可以同时存在，两份配置的框架必须一致。只使用个人配置时，Git 不应列出任何个人资料。个人配置不会自动把会话规则写进团队 AGENTS.md，按[会话检查](personal.md#会话检查)核对实际加载的本机规则。

## 已绑定项目增加 Skill

在主仓运行 `delivery skills` 查看状态，`delivery skills diff` 查看差异。获准后运行 `delivery skills sync`。保留项目定制、主动删除的副本及同名冲突，按[Skill 说明](skills.md)逐项核对。同步 Skill 不改写项目规则。
