"""Clean 3-column Shared AI Workspace UI for BuyBuddy Technical Agent (Pure Python / Streamlit)."""
import asyncio
import streamlit as st

from technical_agent import agent, store
from technical_agent.config import settings
from technical_agent.meko_client import check_connection
from technical_agent.tickets import TICKETS

st.set_page_config(
    page_title="BuyBuddy · Shared AI Workspace",
    page_icon="BB",
    layout="wide",
    initial_sidebar_state="expanded",
)

store.init_db()

PRODUCTS = [
    {"id": "p1", "name": "AeroRun Sneakers", "price": 2499, "desc": "Lightweight mesh running shoes."},
    {"id": "p2", "name": "Pulse ANC Headphones", "price": 4299, "desc": "Noise-canceling wireless audio."},
    {"id": "p3", "name": "Orbit Smartwatch", "price": 3799, "desc": "AMOLED display, 7-day battery."},
    {"id": "p4", "name": "Slate Backpack", "price": 1899, "desc": "Water-resistant 22L laptop bag."},
]

if "page" not in st.session_state:
    st.session_state.page = "Shared Chat"
if "cart" not in st.session_state:
    st.session_state.cart = []
if "messages" not in st.session_state:
    st.session_state.messages = []
if "last_run" not in st.session_state:
    st.session_state.last_run = None


def run_async(coro):
    return asyncio.run(coro)


def solve(ticket_id=None, query=None):
    with st.spinner("Searching Meko shared memory..."):
        run = run_async(agent.solve_ticket(ticket_id=ticket_id, custom_query=query))
    st.session_state.last_run = run
    st.session_state.messages.append({"role": "user", "content": query or run["query"]})
    st.session_state.messages.append({"role": "assistant", "content": run["response_text"], "run": run})
    st.session_state.page = "Shared Chat"


# ── Left Navigation Sidebar ──────────────────────────────────────────────────
with st.sidebar:
    st.markdown("## BuyBuddy")
    st.caption("Shared AI Support Workspace")

    st.divider()
    nav_choice = st.radio(
        "Navigation",
        ["Shared Chat", "Mini Store", "Memory", "Tickets (32)", "Metrics"],
        index=["Shared Chat", "Mini Store", "Memory", "Tickets (32)", "Metrics"].index(st.session_state.page),
        label_visibility="collapsed",
    )
    st.session_state.page = nav_choice

    st.divider()
    if settings.is_meko_live:
        st.success("Meko Cloud · Live")
    else:
        st.info("Local Demo Mode")

    if st.button("Test Meko Connection", use_container_width=True):
        res = run_async(check_connection())
        st.success(res["message"]) if res.get("ok") else st.error(res["message"])

    if st.button("Reset Workspace", use_container_width=True):
        store.reset_all()
        st.session_state.messages = []
        st.session_state.last_run = None
        st.rerun()

    st.divider()
    st.caption("Dev Lohani · Technical Agent")


# ── Main Layout: Center Content + Right Inspector Rail ───────────────────────
center, right = st.columns([2.6, 1.0], gap="large")

with right:
    # Active Agents Card
    with st.container(border=True):
        st.markdown("#### Active Agents")
        st.caption("3 online")
        st.markdown("**Technical Agent**\n\nDiagnoses order, checkout & app issues")
        st.markdown("**Meko Memory**\n\nSearches & stores verified fixes")
        st.markdown("**Human Reviewer**\n\nApproves learnings before saving")

    # Shared Memory Card
    learnings = store.list_learnings()
    with st.container(border=True):
        st.markdown("#### Shared Memory")
        st.metric("Saved Learnings", len(learnings))
        if learnings:
            st.success(f"Last saved: {learnings[0]['learning_id']}")
        else:
            st.caption("No learnings saved yet.")

    # Quick Actions Card (First-Time vs Repeat!)
    with st.container(border=True):
        st.markdown("#### Quick Actions")
        if st.button("First-Time Issue (TECH-1001)", type="primary", use_container_width=True):
            solve(ticket_id="TECH-1001")
            st.rerun()
        if st.button("Repeat Issue (TECH-1002)", use_container_width=True):
            solve(ticket_id="TECH-1002")
            st.rerun()
        if st.button("502 Promo Error (TECH-1007)", use_container_width=True):
            solve(ticket_id="TECH-1007")
            st.rerun()
        if st.button("OTP Not Received (TECH-1012)", use_container_width=True):
            solve(ticket_id="TECH-1012")
            st.rerun()
        if st.button("Charged Twice / Escalate", use_container_width=True):
            solve(ticket_id="TECH-2001")
            st.rerun()
        if st.button("Run All 32 Tickets", use_container_width=True):
            bar = st.progress(0)
            for i, t in enumerate(TICKETS):
                r = run_async(agent.solve_ticket(ticket_id=t["id"]))
                if r.get("pending_learning"):
                    run_async(agent.review_run(r["run_id"], approve=True))
                bar.progress((i + 1) / len(TICKETS))
            st.session_state.page = "Metrics"
            st.rerun()


with center:
    if st.session_state.page == "Shared Chat":
        st.markdown("### BuyBuddy Support Chat")
        st.caption("Shared space · Meko Context Engine (YugabyteDB)")
        st.divider()

        if not st.session_state.messages:
            st.info(
                "Click **First-Time Issue (TECH-1001)** on the right → click **Approve & Save to Meko** right in the chat → "
                "then click **Repeat Issue (TECH-1002)** to see a live **MEMORY HIT** with `0` tokens."
            )

        for idx, msg in enumerate(st.session_state.messages):
            with st.chat_message(msg["role"]):
                st.markdown(msg["content"])
                r = msg.get("run")
                if r:
                    if r["path"] == "memory":
                        st.success(f"MEMORY HIT · Reused `{r['reused_learning_id']}` · {r['latency_ms']} ms · 0 tokens · source: {r['memory_source']}")
                    else:
                        st.warning(f"FIRST-TIME ISSUE (MISS) · {r['latency_ms']} ms · {r['tokens']} tokens · source: {r['memory_source']}")

                    # Inline Approve & Save / Reject buttons right inside the chat!
                    if r.get("pending_learning"):
                        c1, c2, _ = st.columns([1.4, 1, 2])
                        if c1.button("Approve & Save to Meko", key=f"approve_{idx}", type="primary", use_container_width=True):
                            res = run_async(agent.review_run(r["run_id"], approve=True))
                            if res.get("ok"):
                                r["pending_learning"] = None
                                st.success(res["message"])
                                st.rerun()
                            else:
                                st.error(res.get("message"))
                        if c2.button("Skip", key=f"skip_{idx}", use_container_width=True):
                            run_async(agent.review_run(r["run_id"], approve=False))
                            r["pending_learning"] = None
                            st.rerun()

                    with st.expander("View Execution Trace & Evidence"):
                        for step in r.get("trace", []):
                            st.markdown(f"- **{step['title']}** — {step['detail']}")
                        st.json(r.get("evidence", {}))

        user_prompt = st.chat_input("Ask anything or describe a technical error...")
        if user_prompt:
            solve(query=user_prompt)
            st.rerun()

    elif st.session_state.page == "Mini Store":
        st.markdown("### BuyBuddy Mini Store")
        st.caption("Add items to your cart and simulate a checkout problem directly into Shared Chat.")
        st.divider()

        cols = st.columns(2)
        for i, p in enumerate(PRODUCTS):
            with cols[i % 2]:
                with st.container(border=True):
                    st.markdown(f"#### {p['name']}")
                    st.caption(p["desc"])
                    st.markdown(f"**₹{p['price']}**")
                    if st.button("Add to Cart", key=f"add_{p['id']}", use_container_width=True):
                        st.session_state.cart.append(p)
                        st.toast(f"Added {p['name']}")

        st.divider()
        total = sum(x["price"] for x in st.session_state.cart)
        st.write(f"**Cart:** {len(st.session_state.cart)} item(s) · **Total:** ₹{total}")
        if st.button("Checkout (Simulate Missing Order)", type="primary"):
            amt = total or 2499
            solve(query=f"I paid ₹{amt} at checkout, card was debited, but no order was created.")
            st.rerun()

    elif st.session_state.page == "Memory":
        st.markdown("### Shared Memory (Meko Learnings)")
        st.caption("Approved fixes stored via memory_add and reused on repeat issues.")
        st.divider()
        if not learnings:
            st.info("No learnings saved yet. Solve a first-time issue and click **Approve & Save to Meko**.")
        else:
            for item in learnings:
                with st.container(border=True):
                    st.markdown(f"**{item['title']}** · `{item['learning_id']}`")
                    st.caption(f"Category: {item['issue_type']} · Source: {item['memory_source']}")
                    st.write(item["root_cause"])
                    st.code(item["resolution"])

    elif st.session_state.page == "Tickets (32)":
        st.markdown("### 32 Synthetic Technical Tickets")
        st.divider()
        st.dataframe(
            [
                {
                    "ID": t["id"],
                    "Issue": t["issue_type"],
                    "Title": t["title"],
                    "Type": "First-time" if t["is_first"] else "Repeat",
                    "Priority": t["priority"],
                }
                for t in TICKETS
            ],
            use_container_width=True,
            hide_index=True,
        )

    elif st.session_state.page == "Metrics":
        st.markdown("### First-Time vs. Repeat Metrics")
        st.divider()
        summary = store.compute_metrics()
        savings = summary.get("savings", {})
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Latency Saved", f"{savings.get('latency_pct', 0)}%" if "latency_pct" in savings else "—")
        m2.metric("Tokens Saved", f"{savings.get('tokens_pct', 0)}%" if "tokens_pct" in savings else "—")
        m3.metric("Steps Saved", f"{savings.get('steps_pct', 0)}%" if "steps_pct" in savings else "—")
        m4.metric("Saved Learnings", summary["learnings_count"])

        st.subheader("Recent Runs")
        runs = store.list_recent_runs(32)
        if runs:
            st.dataframe(runs, use_container_width=True, hide_index=True)
        else:
            st.info("No runs yet.")
