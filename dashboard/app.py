"""Streamlit dashboard entry point."""

import json
import sys
from pathlib import Path

import streamlit as st
import yaml

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from storage.database import Database


def load_config():
    with open(Path(__file__).parent.parent / "config" / "settings.yaml") as f:
        return yaml.safe_load(f)


def main():
    st.set_page_config(page_title="Internet Scrubber", page_icon="🔍", layout="wide")
    st.title("Internet Scrubber — Business Opportunity Discovery")

    config = load_config()
    db = Database(config["database"]["path"])

    # Sidebar navigation
    page = st.sidebar.radio("Navigate", ["Opportunities", "Analytics", "Job History"])

    if page == "Opportunities":
        show_opportunities(db)
    elif page == "Analytics":
        show_analytics(db)
    elif page == "Job History":
        show_jobs(db)


def show_opportunities(db: Database):
    st.header("Opportunities")

    # Filters
    col1, col2, col3 = st.columns(3)
    with col1:
        status_filter = st.selectbox("Status", ["all", "new", "reviewing", "pursuing", "rejected"])
    with col2:
        min_score = st.slider("Min Opportunity Score", 1, 10, 5)
    with col3:
        limit = st.number_input("Max results", 10, 200, 50)

    status = status_filter if status_filter != "all" else None
    opportunities = db.get_opportunities(status=status, min_score=float(min_score), limit=limit)

    if not opportunities:
        st.info("No opportunities found matching filters.")
        return

    st.write(f"**{len(opportunities)} opportunities found**")

    for opp in opportunities:
        score = opp.get("opportunity_score", 0)
        title = opp.get("title", "Untitled")
        source = opp.get("source", "unknown")
        status = opp.get("status", "new")

        # Color coding
        if score >= 8:
            color = "🟢"
        elif score >= 5:
            color = "🟡"
        else:
            color = "🔴"

        with st.expander(f"{color} [{score}/10] {title[:80]} ({source}) — {status}"):
            col1, col2 = st.columns([2, 1])

            with col1:
                st.write(f"**Source:** {source} | **Author:** {opp.get('author', 'unknown')}")
                st.write(f"**URL:** {opp.get('url', 'N/A')}")
                st.write("---")
                body = opp.get("body", "")
                st.write(body[:500] + ("..." if len(body) > 500 else ""))

            with col2:
                st.metric("Opportunity Score", f"{score}/10")
                st.metric("AI Feasibility", f"{opp.get('ai_feasibility', 'N/A')}/10")
                st.metric("Willingness to Pay", f"{opp.get('willingness_to_pay', 'N/A')}/10")
                st.write(f"**Competition:** {opp.get('competition_level', 'N/A')}")
                st.write(f"**Market Size:** {opp.get('market_size_estimate', 'N/A')}")

            st.write(f"**Suggested Approach:** {opp.get('suggested_approach', 'N/A')}")

            # Claude analysis details
            analysis = opp.get("claude_analysis")
            if analysis:
                try:
                    parsed = json.loads(analysis) if isinstance(analysis, str) else analysis
                    if "reasoning" in parsed:
                        st.write(f"**Reasoning:** {parsed['reasoning']}")
                    if "category" in parsed:
                        st.write(f"**Category:** {parsed['category']}")
                except (json.JSONDecodeError, TypeError):
                    pass

            # Status management
            st.write("---")
            col_a, col_b = st.columns(2)
            with col_a:
                new_status = st.selectbox(
                    "Update status", ["new", "reviewing", "pursuing", "rejected"],
                    index=["new", "reviewing", "pursuing", "rejected"].index(opp.get("status", "new")),
                    key=f"status_{opp['id']}"
                )
            with col_b:
                notes = st.text_input("Notes", value=opp.get("user_notes", "") or "",
                                      key=f"notes_{opp['id']}")

            if st.button("Save", key=f"save_{opp['id']}"):
                db.update_opportunity_status(opp["id"], new_status, notes)
                st.success("Updated!")
                st.rerun()


def show_analytics(db: Database):
    st.header("Analytics")

    stats = db.get_funnel_stats()

    # Funnel metrics
    col1, col2, col3 = st.columns(3)
    col1.metric("Raw Content", stats["raw_content"])
    col2.metric("Keyword Matches", stats["keyword_matches"])
    col3.metric("Opportunities", stats["opportunities"])

    # Conversion rates
    if stats["raw_content"] > 0:
        tier1_rate = stats["keyword_matches"] / stats["raw_content"] * 100
        st.write(f"**Tier 1 pass rate:** {tier1_rate:.1f}%")
    if stats["keyword_matches"] > 0:
        tier2_rate = stats["opportunities"] / stats["keyword_matches"] * 100
        st.write(f"**Tier 2 pass rate:** {tier2_rate:.1f}%")

    # Score distribution
    opportunities = db.get_opportunities(limit=200)
    if opportunities:
        scores = [o["opportunity_score"] for o in opportunities if o.get("opportunity_score")]
        if scores:
            st.subheader("Opportunity Score Distribution")
            import collections
            score_counts = collections.Counter(int(s) for s in scores)
            chart_data = {str(i): score_counts.get(i, 0) for i in range(1, 11)}
            st.bar_chart(chart_data)

        # Status breakdown
        statuses = [o["status"] for o in opportunities]
        status_counts = collections.Counter(statuses)
        st.subheader("Status Breakdown")
        for s, c in sorted(status_counts.items()):
            st.write(f"- **{s}:** {c}")

        # Top categories
        categories = []
        for o in opportunities:
            analysis = o.get("claude_analysis")
            if analysis:
                try:
                    parsed = json.loads(analysis) if isinstance(analysis, str) else analysis
                    if "category" in parsed:
                        categories.append(parsed["category"])
                except (json.JSONDecodeError, TypeError):
                    pass
        if categories:
            st.subheader("Top Categories")
            cat_counts = collections.Counter(categories).most_common(10)
            for cat, count in cat_counts:
                st.write(f"- **{cat}:** {count}")


def show_jobs(db: Database):
    st.header("Job History")

    jobs = db.get_recent_jobs(limit=50)
    if not jobs:
        st.info("No job runs recorded yet.")
        return

    for job in jobs:
        status_icon = "✅" if job["status"] == "completed" else "❌" if job["status"] == "failed" else "⏳"
        with st.expander(f"{status_icon} {job['job_name']} — {job['started_at']}"):
            st.write(f"**Status:** {job['status']}")
            st.write(f"**Started:** {job['started_at']}")
            st.write(f"**Finished:** {job.get('finished_at', 'N/A')}")
            st.write(f"**Items fetched:** {job.get('items_fetched', 0)}")
            st.write(f"**Passed Tier 1:** {job.get('items_passed_tier1', 0)}")
            st.write(f"**Passed Tier 2:** {job.get('items_passed_tier2', 0)}")
            if job.get("errors"):
                st.error(f"Errors: {job['errors']}")


if __name__ == "__main__":
    main()
