---
name: codebase-design
description: Design maintainable modules, interfaces and tests; use when a change involves architecture, responsibilities, cross-module contracts or structural refactoring, not every small edit.
---

# Codebase design

Choose structure after the user outcome and relevant constraints are clear; use [goal-aligned-design](../goal-aligned-design/SKILL.md) for consequential behavior decisions. In agent systems, its capability boundaries and objective-invariant principle override architectural preferences.

## Evaluate modules through their interfaces

A module has an implementation and the interface callers need to understand: input, output, invariants, errors, lifecycle, ordering, dependencies and relevant costs. Depth is the useful behavior the module encapsulates compared with what callers must learn, not line count or class count.

- Prefer an interface that hides difficult implementation decisions while enforcing the actual business contract. Centralize shared invariants in their owning module, not a second shadow authority.
- Ask what would happen if the module disappeared: if complexity returns in many callers it pays its way; if complexity vanishes it may be an unnecessary forwarding layer.
- Place seams where behavior genuinely varies or a boundary must be isolated (for example, a database adapter or an external service). Do not create generic factories, interfaces or adapters merely because future variation is conceivable.
- Keep state, errors and ownership explicit. Changing one module should not require unrelated callers to understand its internals. Don't merge distinct responsibilities solely to reduce file count.
- Compare alternatives by caller burden, locality of change, preservation of invariants, testability, interoperability and migration cost. Refactor in coherent slices while protecting existing behavior. Prefer the smallest structural change that addresses the actual friction; don't require a refactor for an ordinary local defect.

## Test through normal interfaces

Inject meaningful variable dependencies rather than creating them inside the behavior being tested. Prefer pure computation when appropriate, and keep required effects behind explicit interfaces. Tests should verify relevant invariants, errors, variations and actual caller-facing outcomes, not internal method sequences or incidental implementation details.

A controlled adapter test can prove module behavior but cannot prove a live dependency or complete business result. Preserve a normal-entry integration check where risk warrants it. Don't add production switches or layers merely to make tests pass.

Example: several screens construct identical permission and scope filters. First verify they share the same authority and semantic rules. If so, expose a small shared operation that owns the filter contract and test the allowed, denied and missing-scope paths; don't wrap every screen in a new generic service or combine distinct access rules without evidence.
