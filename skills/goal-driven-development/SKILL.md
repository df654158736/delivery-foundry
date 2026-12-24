---
name: goal-driven-development
description: Guide autonomous multi-stage software development, major changes, and continued iteration from a confirmed user goal through evidence-based acceptance, adaptive checklists and session handoff. Use for complex delivery, ongoing improvement, creating/updating a project handoff, or explicit project archive requests, not routine small fixes or read-only questions.
---

# Goal-driven development

## Existing delivery binding

When .delivery/project.json exists, follow the project's normal AGENTS entry and installed delivery guide. Read status at start, resumption and scope checks. Maintain the existing requirements, evidence, failures, stop point and affected focus references at material changes without waiting for a reminder. Apply explicit decisions within authority. Only proposals need review. Exclude cancelled items from active work, keep paused conditions and preserve necessary safeguards when a design is retired. No live synchronization or automatic publishing. Only consolidate history at authorized outgoing handoff or explicit archive request. Use the project’s native workflow if the optional local tool is missing.

Use the original checklist and the latest explicit scope decision even when an existing focus row is unchanged. At resumption, compare the actual working changes, applicable rules, attachments, unnumbered commitments and same-version receipts. Explain the chosen benefit, stop condition and return path. Record only verified session identity and responsibility. Separate an interrupted subtask from a project pause. Recheck the project, authoritative worktree, binding and snapshot before acting on a copied instruction. Health cleanup needs an explicit request and never authorizes migration. Preserve original failures and independently verify removal and external copies. See the delivery GUIDE.md in the release for the command contracts.

## Establish the goal
Read the user's decisions and existing project rules first. Ask only for consequential missing decisions: who benefits, what observable outcome they need, scope and exclusions, non-negotiable constraints, acceptance conditions, authorized environments and actions. Distinguish facts, assumptions, candidates, and open decisions. Reuse existing requirements and tests; never create duplicate authorities. Adoption must not alter a confirmed stage, scope or authorization. Routine technical decisions belong to the implementer within authorization.

## Compose methods only when applicable

Use [goal-aligned-design](../goal-aligned-design/SKILL.md) when a consequential product or behavior choice needs resolution; for agent/harness changes its additional first principle governs responsibility, capability and stopping conditions before the iteration loop. Use [codebase-design](../codebase-design/SKILL.md) for module/interface design or structural refactoring. Do not load unrelated methods as a mandatory checklist.

## Work in stages
1. Establish the current baseline from actual entrypoints, implementation, data and evidence. Distinguish implementation, isolated tests, real execution and acceptance.
2. Identify the largest gap to the user outcome; compare alternatives by benefit, risks, effort, and reversibility. Prefer repairing the responsible layer and protecting shared invariants over example-specific patches.
3. For consequential changes, specify measurable acceptance, negative cases, regression risks, expected gains and stop conditions before implementation. Seek independent review proportionate to risk.
4. Implement within scope; validate actual user-facing results, representative variations and failure paths. Keep baseline and candidate evidence separate. Do not treat test count, mocks or a single success as proof of broader capability.
5. Inspect the net benefit. If an approach regresses or produces no value, simplify, replace or abandon it. Continue other worthwhile authorized work. Stop when the goal is evidenced, the responsible layer is complete, or an essential decision or external prerequisite is unavailable.

## Maintain the living checklist
- Keep stable acceptance IDs, conditions, normal entry, negatives, current state, evidence references, version and coverage. Distinguish permanent acceptance contracts from disposable implementation tasks.
- States: pending, in progress, partial, passed, failed, blocked, recheck, decision needed. Archived describes a closed activity, not an acceptance result. No mandatory emoji or second ledger.
- Mark affected prior successes recheck when code, dependencies, configuration, data or permissions invalidate evidence; retain the historic result and do not reopen unaffected items. Never hide a current failure, downgrade a required criterion, or turn blocked into pass.
- Add evidence-backed gaps, merge common-cause implementation tasks without dropping acceptance IDs, reorder by expected user value, and retire disproved candidates without retiring their original goals. Ask about material product changes, not routine choices.
- During work and at meaningful stage boundaries, keep the current Spec, Checklist, rechecks, evidence and unresolved obligations accurate. Save original results when obtained, including failures, blocked work and any independently required run records. Retire disproved tasks without losing their evidence. These updates are not a request to consolidate historical records.

## Review and continuity
A reviewer independent of implementation checks original goal, actual scope/authorization, baseline and candidate evidence, current state transitions, regressions and net benefit. Report blocked or unverified requirements separately. For a small routine change, proportionate tests suffice. Optional hooks may remind an agent of unfinished stage closure; they do not decide archive timing, certify acceptance, assign another session's work or grant permissions. No hook is required by default.

## Handoff and archive

Unless the project or user has explicitly agreed to another schedule, consolidate superseded history once when the user requests creating or updating an outgoing handoff, before writing its entry. An explicit separate archive request also authorizes this step. Ordinary work, stage closure, turn end, context compaction, resuming a session or receiving a handoff do not trigger this consolidation.

1. Check the current project rules, actual in-scope work, Spec, Checklist, relevant evidence and existing archive entries. Reuse records already covering this handoff instead of duplicating them. Do not scan unrelated projects or claim concurrent sessions' changes.
2. Archive only useful closed or superseded detail, keeping stable IDs, original outcomes, versions and durable evidence references. Preserve unique originals, historical failures, current obligations and unresolved or unverified work. Remove redundant detail only if recoverable and authorized. If nothing has substantively changed, do not create an empty archive record.
3. Verify links and unresolved obligations. When handing off, leave one concise entry pointing to the current Spec, Checklist, evidence and next action. Report any archive limitation honestly; preserve material that cannot safely be consolidated.

If a `session-handoff` skill is available and consistent with the agreed project policy, use its outgoing workflow for this same archive step; do not perform it twice. Otherwise follow the steps above directly. Repeated saves of the same handoff do not repeat consolidation; a later requested update consolidates only newly superseded or closed material not already recorded. On receiving an existing handoff, read the entry, check current authority and evidence, then resume work; read history only when relevant.

Do not commit, push, deploy, delete unique files, change shared state or use sensitive data without authorization. Archive is neither business acceptance nor a grant of additional permissions.
