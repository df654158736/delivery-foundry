---
name: goal-aligned-design
description: Select and validate designs against the user's actual outcome. Use when product behavior, architecture choices, recurring defects or autonomous-agent behavior require a consequential decision; not for routine changes with a clear contract.
---

# Goal-aligned design

The desired user outcome, confirmed constraints and authorized scope are the authority. A screenshot, requested implementation, failing test or existing architecture is evidence, not necessarily the goal. Do not silently replace a confirmed requirement with a more convenient one.

## Choose a design by observable consequences

1. Describe the user, normal entry, intended result and constraints that must remain true. Inspect actual behavior, capabilities and relevant dependencies before deciding why it fails.
2. Identify the first layer that breaks a confirmed invariant. Separate missing capability, wrong implementation, unclear requirement, environment limits, and incorrect evaluation. A dependency gap does not authorize bypassing permissions or pretending the result is complete.
3. Compare alternatives, including simplifying or discarding the existing approach. Specify expected user benefit, tradeoff, applicable domain, counterexample and how a normal-entry observation could distinguish candidates. Ask only about unresolved consequential product decisions.
4. Implement at the responsible layer; test actual user output, legitimate variations, failure paths and affected regressions. Preserve behavior the user wants retained. Distinguish partial technical success from full business acceptance. If evidence disproves the approach, revise or stop rather than protecting the earlier design.

Example: a report export omits rows. Do not merely change the displayed total or force every report to use a new export path. Check the confirmed scope and actual selection, the query's result, pagination and export construction. Test ordinary and filtered exports, unauthorized scopes and interrupted queries against independent evidence. Fix the first layer that loses the selected rows.

## Additional first principle for autonomous AI agents and their harnesses

Apply only when designing, debugging or reviewing a system in which a model legitimately interprets, plans or acts. Confirm user scope, authorization, backend capability and real model-visible information before changing rules.

- Prioritize accurate, discoverable context, legal tools, actionable feedback and the model's legitimate freedom to interpret, plan, recover and express. The system owns objective contracts such as permissions, types, evidence, calculation and actual delivery state; open-ended intent and presentation do not become deterministic classifications merely because a sample failed.
- Determine whether the promised capability exists. Missing promised features are defects at their owner; a new capability is a scope/design decision, not a sample patch. Every deterministic restriction must protect a proven, generalizable invariant within a known domain and permit legitimate counterexamples.
- At the first observable deviation, check the actual model input, decision, tool call, return, persistence and user-facing exchange. Attribute independent deviations to their own responsible layers. Never write rules tailored to benchmark questions or answers, narrow evidence requirements, or make unsupported claims.
- Once this layer has supplied appropriate context, legal discovery/correction paths, and satisfied its objective contracts, stop adding rules to compensate for remaining model errors. Record the actual failure. In authorized overall improvement, evaluate other grounded opportunities for better information organization, useful tools or usable interfaces; stop if evidence does not justify further intervention.
- Judge user-visible accuracy, evidence, task completion, natural interaction and proportional resource cost together. Verify actual clarification, continuation, correction, and final delivered state when relevant; preserve the original user constraints and distinguish no data, no permission, unsupported capability, and execution failure. A compliant refusal may satisfy a negative-path contract but does not prove positive task capability. If blocked, retain user constraints, deliver independently verified partial results where appropriate, and state the gap and legal next action; assess business result and interaction separately. For overall capability improvements compare a credible baseline with the candidate under equivalent conditions, including variants not used for design, counterexamples and actual costs. Retire a candidate that lacks evidence of net improvement.

This first principle governs agent-related architecture and evaluation choices; it does not impose an agent-specific evaluation workflow on ordinary software development.
