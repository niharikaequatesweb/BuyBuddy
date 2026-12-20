# Team workflow

## Active branches (preserved)

| Workstream | Existing branch | Planned responsibility |
| --- | --- | --- |
| Niharika | `feature_niharika` | Shared backend, chatbot, finance, Meko/Groq provider and common review/metrics |
| Dev | `feat_stage/devlohani` | Technical agent logic, synthetic tickets, runbooks and tests |
| Logistics teammate | `feat/logistics-agent` | Logistics agent logic, synthetic shipment/returns cases and tests |

No feature branch is merged, deleted, or rewritten by the base template. The table is a proposed ownership split; shared files need team agreement.

## Sync and open pull requests

Commit or stash any local changes first. Each teammate uses their own existing branch:

```bash
git fetch origin
git switch YOUR_EXISTING_BRANCH
git merge origin/main
# Resolve template conflicts, if any; inspect the diff and run relevant tests.
git push origin YOUR_EXISTING_BRANCH
```

In GitHub, create a pull request with **base: main** and **compare: your feature branch**. To submit just an individual feature rather than all earlier branch work, create a new branch from `origin/main` and port/cherry-pick only the needed commits. Do not force-push teammates' branches.

The existing branches already contain overlapping README, env and ignore files. On the first sync, reconcile those intentionally; preserve only safe example configuration and the shared documentation. Avoid overwriting another agent's work.

## Suggested integration order

1. Shared skeleton (this commit).
2. Niharika PR: common entry point, router, memory provider, finance, UI and baseline tests.
3. Dev PR: technical module and runbooks using shared interface; add tests for repeated issues and approved memory reuse.
4. Logistics PR: logistics module/adapter with tracking, fulfilment and returns checks.
5. Integration PR: end-to-end three-agent handoff, Meko memory reuse, human approval, measured performance and deployment instructions.

Independent feature work can continue in parallel, but sync main before opening or updating a PR. Avoid designing three competing memory stores or API entry points.

## PR and merge checklist

- Target `main`; include what changed and any compatibility changes.
- Include unit/integration evidence and clearly label local, mocked and actual live verification.
- Request at least one teammate review; do not merge failing or unreviewed changes.
- Never include keys, tokens, private IDs, .env, runtime SQLite files or personal data.
- Add CI and Docker startup checks in the first executable integration PR.
- Recommended repository setting: protect main, require a review, and require passing checks once CI exists. This template does not change repository settings.
