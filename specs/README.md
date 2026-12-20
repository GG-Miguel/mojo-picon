# Specifications

Spec-Driven Development: what the product must do and why, written before the code. If a task conflicts with a principle, the principle wins.

| Document | Content |
|---|---|
| [principles.md](principles.md) | Rules that are never broken (the "constitution") |
| [functional-spec.md](functional-spec.md) | Use cases with acceptance criteria and non-functional requirements |
| [guardrails.md](guardrails.md) | Input and output guardrails, the three-level risk policy and numbers with origin |
| [food-table.md](food-table.md) | Sources, licences and build method of the curated food table |
| [decisions.md](decisions.md) | Architecture Decision Records (ADR-01 … ADR-26, ADR-29; ADR-27 and ADR-28 are proposals in their specs) |
| [shared-household.md](shared-household.md) | **Proposal:** a couple's household: shared shopping list, pantry, household recipes and joint plan (UC-13, UC-14, ADR-27) |
| [recipe-import.md](recipe-import.md) | **Proposal:** importing a recipe the user brings from Instagram, a web page or a screenshot (UC-15, ADR-28) |

## How to keep them up to date

- These documents are the English, repository copy of the author's planning notes. Content was transferred on 2026-10-12 without changes, except where marked **(implementation note)**.
- If a pull request changes behaviour, it updates the affected spec in the same pull request ([CONTRIBUTING.md](../CONTRIBUTING.md)).
- New design decisions are recorded as a new ADR in [decisions.md](decisions.md), with context, decision, discarded alternatives and the evidence needed to defend it.
- Values marked **provisional** must be validated by the author before the milestone that depends on them.
