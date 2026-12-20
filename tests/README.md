# Tests

Add test files in the feature PRs using the relevant stack. Proposed shared Python command once the backend and dependencies exist: `python -m unittest discover -s tests -v`.

Minimum acceptance coverage: intent routing; cold search, reviewed learning write, warm reuse; cross-agent handoff; inapplicable memory rejection; failed retrieval; human-review guardrails; customer/employee separation; mock transport. Test actual external integrations in a dedicated authorized environment, never using committed secrets.

No test implementation is included in this template.
