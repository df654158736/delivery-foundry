# Skill composition · 按需组合

This framework is intended for general software delivery, with specialized extensions considered only when the problem requires them.

| Portable core | When to load | Responsibility |
| --- | --- | --- |
| [goal-driven-development](../skills/goal-driven-development/SKILL.md) | Cross-stage delivery, ongoing optimization, outgoing handoff or explicit archive | Choose and revisit high-value work; evidence, dynamic Checklist, archive |
| [goal-aligned-design](../skills/goal-aligned-design/SKILL.md) | Consequential product/behavior decisions; autonomous-agent design or evaluation | User outcome, responsible layer, generalizable invariants and stop conditions |
| [codebase-design](../skills/codebase-design/SKILL.md) | Module/interface design and structural refactoring | Useful abstraction, responsibility, locality and testability |

All three are bundled for offline use. They are concise portable editions, not a full copy of any particular local installation. Read the relevant method on demand. Do not introduce AI-specific checks into normal CRUD, a small fix or a read-only task. The project Spec, user decisions and authorization remain authoritative. If already installed, use the current confirmed authority; no duplicate name or silent downgrade.

## Optional extensions, not prerequisites

The separate [Agent Foundry repository](https://github.com/df654158736/agent-foundry) contains agent-focused workflows. When building or improving an autonomous agent, select debug-agent-reallink for real execution diagnosis or agent-evaluation-scoring for trace-based structured evaluation. session-handoff is useful for complex cross-session continuity: on an outgoing handoff it can perform the single archive step defined by goal-driven-development; when absent, the core method works directly. Receiving a handoff does not trigger archive. Routine stage closure needs only the core method and no history consolidation by default. improve-codebase-architecture is for broader architecture diagnosis rather than every design change.

These are optional references, not automatic downloads, installs or version dependencies. Review the current source and its applicability before adopting it, especially any references required by the skill. The published Agent Foundry versions may differ from a later local version; do not silently replace this framework's capability and responsibility principle with an older edition.
