# Unified hackathon branch

Base: feature_niharika at 25949827e214bccf727284945f3f6569f0591b2d. All original branches remain untouched.

| Branch reviewed | Integration decision |
| --- | --- |
| feature_niharika, integration/niharika-khushboo | Keep canonical Python FastAPI storefront, mock gateway, customer and employee access, 45 sample cases, Meko/Groq, existing verified benchmark report and SQLite snapshots. Both source refs were identical at audit time. |
| logistics | Port protected employee shipment workspace, read-only tracking, dispatch and delivery into the canonical ledger; preserve current gateway, benchmark and shared API. Tracking route is illustrative, not live. |
| feat/logistics-agent, fix/logistics-restricted-actions, fix/logistics-shared-api, proposal/logistics-shared-data | Keep latest restricted shared API adapter/test as optional external-client reference; central server uses the existing role-scoped shared API. No Node service, legacy DB, separate deployment or refund action. |
| feat_stage/devlohani | Preserve the already integrated 32 technical fixture scenarios, safe runbooks and human escalation; archived original runbooks as reference only, not active policy. No standalone Streamlit app or second memory schema. |
| shopping-guidance | Merge shopping guidance policy; add catalog-backed product comparison by category and budget to storefront chat. |
| main | Preserve useful PR template and proposed shared agent contract. No placeholder files overwrite working app. |
| ci/niharika-khushboo-deploy, ci/two-agent-deployments | Adapt independent, isolated validation to test this actual unified revision; avoid invoking old independent deploy hooks or validating unpinned branches as a substitute for integration tests. |

## Storage and safety
No new Render resource or storage plan is required. The shipment workspace writes status and events in a single transaction using the existing tables, then follows the current Meko immediate snapshot mechanism. The shared audit table is optional in snapshot validation so internal API actions can be restored. A pre-unified version may reject a snapshot containing that audit table; before rollback choose a compatible revision and preserve the latest verified artifact. Never delete snapshots or reset a live database. Warehouse holds and uncertain payment/refund states are rejected; customer support review must resolve holds. No real payment, carrier or infrastructure operations.

The previously published Meko benchmark describes its original measured run, not a new 36-ticket benchmark of this release. Use isolated namespaces/approved tests before capturing new live metrics; do not test mutations against existing demo state just to verify deployment.

## Local verification
Run unittest discovery, the shared security pytest, Node contract tests, and browser smoke tests in isolated local mode. GitHub CI runs against the unified branch. Render should use the existing free service and its environment/secrets unchanged; deploy only its exact verified revision.
