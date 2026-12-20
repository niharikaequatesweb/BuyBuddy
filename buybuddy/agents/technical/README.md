# Technical agent

**Working branch:** `feat_stage/devlohani`

Scope: Dev's existing technical support tickets and runbooks, order-sync failures, checkout errors, OTP/login, stale cart, app crashes, search timeouts and enterprise identity issues.

For the technical PR: adapt the existing `technical_agent/agent.py`, `tickets.py` and runbooks to the common case/result interface. Keep the standalone Streamlit demo on the feature branch until the team agrees how to integrate it. Use the shared Meko provider rather than a separate memory schema/client. Distinguish real measured metrics from simulated demo values.
