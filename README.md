# BuyBuddy — Never Solve It Twice

E-commerce customer support · Meko ContextCon · Track 2: Agentic Support

This is the shared **base template** for collaborative development. It deliberately contains no application or agent implementation. The active feature branches retain their own prototypes. Integrate tested changes by pull request (PR) into `main`.

## Three agent roles

| Agent | Scope | Active development branch |
| --- | --- | --- |
| Finance | Payments, pricing, refunds, costs, billing disputes | `feature_niharika` |
| Technical | App/API issues, database and order-sync errors, authentication and troubleshooting | `feat_stage/devlohani` |
| Logistics | Shipping, delivery, inventory, tracking and returns | `feat/logistics-agent` |

## Shared development structure

```text
buybuddy/
  agents/
    finance/          # Finance-owned implementation
    technical/        # Technical-owned implementation
    logistics/        # Logistics-owned implementation
  README.md           # Shared API, orchestration, memory and metrics conventions
static/               # Shared customer and employee UI
data/knowledge-base/  # Synthetic policies, fixtures and runbooks
tests/                # Agent and integration test convention
scripts/              # Demo, benchmark and test utilities
docs/                 # Team workflow and integration contract
.github/              # PR template
.env.example           # Safe example configuration only
.gitignore
```

## Shared architecture target

Customer chat → intent router → Finance / Technical / Logistics → one shared Meko datapack and knowledge base → verified evidence / human review → customer response and approved learning.

Use the existing FastAPI prototype in Niharika's branch as the proposed common entry point. Dev's technical fixtures, runbooks and support logic will be integrated by Dev's PR; Logistics may retain its existing Node prototype until its integration boundary is agreed. The directory structure is a convention, not a completed implementation.

## Start contributing

1. Fetch and merge the latest `main` into your development branch (do not overwrite another teammate's branch).
2. Work in your assigned module and keep shared interfaces compatible.
3. Open a PR targeting `main`; request a teammate review.
4. Merge only after relevant checks pass.

- [Team workflow and branch migration](docs/TEAM_WORKFLOW.md)
- [Shared agent and memory contract](docs/AGENT_CONTRACT.md)

**Baseline status:** documentation and scaffolding only. No runnable server or live Meko/Groq integration is present on `main` yet. Keep real keys, datapack IDs, reviewer tokens and local state out of Git.
