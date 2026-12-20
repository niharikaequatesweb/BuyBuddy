# Shared backend

Reserved for the common Python/FastAPI entry point and coordination code from the integration PRs.

| Proposed file | Responsibility |
| --- | --- |
| `app.py` | API routes, input validation, auth and static UI |
| `engine.py` | Intent routing, handoffs, memory-first execution, human approval |
| `cases.py` | Shared synthetic case registry and evidence constraints |
| `memory.py` | Local and Meko MCP memory providers |
| `llm.py` | Optional bounded model reasoning |
| `store.py` | Shared local persistence and measurement |

These names already exist in `feature_niharika`. Keep agents' business rules under `agents/`; avoid adding duplicate memory clients or central routing to every agent. Changes to the shared interface require cross-team review.
