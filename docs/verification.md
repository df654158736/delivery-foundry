# 迁移来源及复验

## 初始版本

本仓沿用 [AI-driven-development 的已合并版本](https://github.com/df654158736/ai-driven-development/tree/eac84388dc308bac1211191315c87c6a4e276ac5) 的五问脚手架、三项核心 Skill、模板、可选阶段提醒和测试。新项目的框架标识为 `Delivery Foundry`。原项目的 Git 历史、业务绑定和本机数据保留原处。

公共交付工具及完整契约测试由本仓独立维护。Agent Foundry 只在决定升级时引入发行包。绑定与看板格式、安装协议和工具版本分别管理。工具版本以 [VERSION](../delivery/VERSION) 为准。

1. 修改公共实现时递增工具版本，运行下方测试。协议 1 的 router.py、命令入口及其指南提示保持字节稳定。变更协议须另行安排兼容迁移。
2. 在仓库根执行 `python3 -B delivery/release.py /tmp/delivery-release`，从可信源码复建并核对 core.zip 和 core.lock.json。只打包固定文件，禁止用同一版本重新发布不同内容。
3. Agent Foundry 维护者按需成对引入这两个文件，运行 check 和独立安装测试。无需跟随每次源码变更。锁文件用于核对完整性，来源可信性须由发布审查保证。
4. 本机 codex-delivery 下的 agent 和 delivery 各有独立版本目录及 active.json。升级仅切换本框架记录，回退只交换当前和上一版本。升级前另行备份项目数据，回退工具不会回退项目写入。

## 本机验证

在仓库根目录执行：

```bash
python3 -B -m unittest discover -s tests -v
```

| 验收范围 | 核对方式 |
| --- | --- |
| 初始化 | 在临时目录用示例执行 plan、预览、写入和重复初始化。预览不得写入，已有内容不得覆盖 |
| 已有项目 | 只读盘点，保留项目自有 Spec、Checklist 和规则。首次绑定不生成验收通过结论 |
| 使用入口 | 隔离安装后执行 status、dashboard、verify。两项目只展示自身信息，互相覆盖应失败 |
| 本机边界 | 共享模式 Git 在 .delivery 中仅列出 project.json，个人模式无任何条目。无个人状态的副本不得出现前一用户的认领或回执 |
| 接续与失败 | 检查任务认领、插单、回归重验、回执变化、只读查漏以及显式交接附件 |
| 发布范围 | 核对 Git 候选及文档链接，无生成看板、会话、真实项目资料或机器配置 |

框架单测不能证明业务产品已经交付，也不能证明任意智能体可以无人干预连续开发。真实项目仍按其自身约束和验收依据复核。

## 干净目录复验

在候选源码根运行下列命令。用独立目录对照两次打包，确认安装入口及指南与候选版本一致。

```bash
set -eu
tmp=$(mktemp -d)
export XDG_DATA_HOME="$tmp/data" XDG_BIN_HOME="$tmp/bin"
export PATH="$XDG_BIN_HOME:$PATH"
python3 -B delivery/release.py "$tmp/a"
python3 -B delivery/release.py "$tmp/b"
cmp "$tmp/a/core.zip" "$tmp/b/core.zip"
cmp "$tmp/a/core.lock.json" "$tmp/b/core.lock.json"
python3 -B delivery/flow.py install
delivery --framework delivery --version
delivery --framework delivery guide > "$tmp/guide"
diff -B delivery/GUIDE.md "$tmp/guide"
```

在另一组隔离目录先安装上一版，再用候选源码执行 `install --upgrade`、`rollback`，每一步都检查版本、项目原件和指南。项目 Skill 单独执行 `delivery skills` 核对，回退工具也不会自动覆盖项目副本。

## 个人模式回归

在临时 Git 项目运行 tests/test_personal.py，覆盖个人绑定、目录换机、忽略规则、子清单计数、归档条件、会话关联、看板过期、证据越界与摘要变化。个人项目启用工作台后，用 verify 核对入口及用户套接字。先确认进程未启动，再用真实浏览器从项目 index.html 进入需求管理。用隔离副本归档、改写规格及验收项，分别从全新会话和原会话下一轮核对活动范围。检查移除项未回流，归档和恢复不破坏原会话、证据和顺序。停用试验用的套接字。

## 项目 Skill 回归

发行时把 delivery/skills 三份原文编入受版本摘要保护的 maintenance.py，保持协议 1 的运行文件列表不变。核对源安装与离线包安装、脚手架与既有项目绑定、同名目录与声明冲突、软链接、用户级重名、改动和删除保护。使用 Codex 的 skills/list 从目标项目确认路径、作用域与启用状态。隔离项目应另验显式调用、修改规则后的真实执行和无差异复跑，不把文件存在当作调用证据。
