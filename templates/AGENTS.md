# Project operating rules

For multi-stage development, major changes, ongoing optimization, or creating/updating a handoff or explicit archive requests, read [goal-driven-development](.agents/skills/goal-driven-development/SKILL.md) at kickoff, stage review, outgoing handoff or archive as applicable. Ordinary small fixes and read-only consultation use only proportionate checks. For consequential product/behavior choices use [goal-aligned-design](.agents/skills/goal-aligned-design/SKILL.md); for module/interface design or structural refactoring use [codebase-design](.agents/skills/codebase-design/SKILL.md). Load each only when its role applies; for agent/harness changes the capability and responsibility principle in goal-aligned-design takes precedence over structural or scoring preferences.

- Current authority: [Spec](docs/spec.md); current work and acceptance: [Checklist](docs/CHECKLIST.md); historical evidence: [archive index](docs/archive/README.md). Read only relevant sections. Existing project rules and user decisions retain precedence.
- Use .delivery/project.json for local delivery checks. At startup and scope changes run flow.py status when available. Verify sources before first bind. Never publish automatically.
- Choose work by user value and actual baseline; preserve scope, permissions, and acceptance criteria. No unauthorized commits, pushes, deployments, data access or deletion.
- During work and at meaningful stage closure, update actual checklist state and affected rechecks, preserve original evidence and results, consolidate tasks without removing acceptance IDs, and verify unresolved obligations and links.
- By default, consolidate historical records once before writing a user-requested outgoing handoff (creation or update), using the Handoff and archive section of goal-driven-development, or on a separate explicit archive request. Do not archive merely because a stage or turn ends, a session resumes or compacts, or an existing handoff is received. Preserve independently required evidence records as work proceeds. Follow an explicitly agreed project-specific schedule if one exists.
- For consequential changes request independent review of design and actual delivery evidence, including net user benefit and regressions. Review or a hook receipt is not a business acceptance result.
- No hook or stage marker is needed by default. Only if the project explicitly opts into lifecycle reminders and the hook is installed and trusted, register an independently meaningful stage with `python3 .codex/hooks/stage.py begin`; after performing closure run `python3 .codex/hooks/stage.py seal`. Reminders do not change the archive policy. Never block routine questions or interrupt unrelated work.

## 项目看板

在已接入项目根目录执行 `delivery dashboard`。首次生成或刷新用 `delivery dashboard --refresh`，离线打开 `.delivery/dashboard/index.html`。仅共享 `.delivery/project.json`。常规搜索、上下文收集和文档扫描排除其余本机资料，仅按任务查指定索引或原件。
