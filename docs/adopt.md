# Adopt an existing project (no automatic migration)

Use `python3 scaffold.py plan /path/to/project` for read-only document candidates. The owning development session must inspect its actual status, rules, current requirements, acceptance and pending edits. Do not run init against the existing worktree.

Copy the following prompt into that session, replacing the framework path:

> Read the framework at <framework>/skills/goal-driven-development/SKILL.md and follow its method for this project's confirmed goal. Use its linked goal-aligned-design and codebase-design only when applicable. If these skills already exist in the project or local installation, reconcile their versions and use the confirmed authority rather than overwriting or registering duplicate names. First read existing AGENTS, Spec, Checklist, current state, evidence and git status. Reuse authoritative files and existing IDs. Ask only missing material product/permission questions; if requirements are already confirmed, do not repeat the interview. At a safe stage boundary propose and implement the smallest non-conflicting adaptation: reference the skill, add living checklist state/recheck/priority/archival semantics, preserve current stage and every acceptance criterion. Keep real state and original evidence current; default to one archive at a requested outgoing handoff, or explicit archive request, unless an alternative timing has been agreed. Reconcile existing hook and archive rules without silently changing a confirmed project policy; never install a second archive trigger. Do not overwrite ongoing changes, restart validated work, alter product scope, increase acceptance budgets or introduce a new gate. Use independent review for the adaptation and prove no business state changed. Optional stage reminders require explicit project opt-in, local review and trust. Resume the existing work immediately. No new Git or deployment authorization.

For absent roles, create only the missing file with the agreed owner. Read historical records only when specifically needed. An existing project's current requirements are not extracted or sent to this repository.

## 已有项目的本地交付工具

按[接入指南](../delivery/GUIDE.md)核实项目入口。接入先确认工作区和现有规则，不把项目数据放回框架仓库。工具不改变现有阶段、审批和归档时机。按项目分别执行接手指令与空白会话“继续开发”两种验证，核实首个实际方案选择而非仅检查输出是否包含目标。

## 绑定前检查

先决定资料归属。共享文档沿用仓内契约。选择[个人模式](personal.md#资料如何放置)时先按该说明准备本机目录、索引和项目标识。已被 Git 跟踪的文件不会因忽略规则自动退出，遇到冲突先停止核对。

1. 从项目现行规则确认目标、范围、授权和唯一活动清单。只读执行 `python3 scaffold.py plan 项目路径`。现有绑定先确认版本及归属，禁止重建覆盖。
2. 在业务仓备份受影响文件。仅在获准时补充缺失入口，并按[工具指南](../delivery/GUIDE.md)建立 `.delivery/project.json`。新接入的普通项目使用 `Delivery Foundry`，已有框架的标识由项目负责人决定是否切换。
3. 在业务仓根目录执行 `delivery bind < .delivery/project.json`。检查 `delivery status` 的目标、主线、告警和实际证据。没有主线时先核清单和最新决定，不自行标通过。
4. 个人模式先在主仓启用 `delivery manage enable`。获准后执行 `delivery dashboard --refresh --no-open`，再用 `delivery verify . --out .delivery/dashboard/index.html` 复核。确认 `git ls-files -co --exclude-standard -- .delivery` 在共享模式只列出 project.json，个人模式应无输出。

## 已绑定项目增加 Skill

升级安装后，按[项目级 Skill](../README.md#项目级-skill)核对差异并显式同步。保留项目自定义说明。项目 Skill 同步不会更新 AGENTS.md。按实际模式核对旧入口，个人项目参照 [会话检查](personal.md#会话检查)，保留用户边界和原有轻量检查，避免同一轮重复读取。项目仅启用共享模式时使用原生清单和 status。
