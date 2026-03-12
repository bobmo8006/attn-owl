#!/usr/bin/env python3
"""ATTN Owl - Streamlit Dashboard."""

import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from datetime import datetime

from attn_owl.database import (
    init_db,
    get_latest_items,
    get_items_since,
    get_rising_items,
    get_trackers,
    create_tracker,
    update_tracker,
    delete_tracker,
    get_tracker_results,
    get_tracker_history,
)

st.set_page_config(
    page_title="ATTN Owl",
    page_icon="🦉",  # user-requested app name includes owl theming
    layout="wide",
)

init_db()

# ── Sidebar ──────────────────────────────────────────────────────────────

st.sidebar.title("ATTN Owl")
st.sidebar.caption("Trending content monitor")

page = st.sidebar.radio(
    "Navigate",
    ["Dashboard", "By Category", "By Platform", "Custom Trackers"],
)

# Manual refresh button
if st.sidebar.button("Refresh data from APIs"):
    with st.spinner("Fetching from all platforms..."):
        from attn_owl.collector import run_all
        count = run_all()
    st.sidebar.success(f"Fetched and scored content")
    st.rerun()

last_fetch = None
items = get_latest_items(limit=200)
if items:
    last_fetch = items[0].get("fetched_at", "")
    st.sidebar.info(f"Last fetch: {last_fetch}")
else:
    st.sidebar.warning("No data yet. Click 'Refresh data from APIs' or run: python main.py")


# ── Helper ───────────────────────────────────────────────────────────────

def items_to_df(items):
    if not items:
        return pd.DataFrame()
    df = pd.DataFrame(items)
    display_cols = [
        c for c in [
            "title", "platform", "category", "author",
            "virality_score", "engagement_raw", "url",
        ]
        if c in df.columns
    ]
    return df[display_cols] if display_cols else df


def show_items_table(df, key=None):
    if df.empty:
        st.info("No data available")
        return
    st.dataframe(
        df,
        use_container_width=True,
        column_config={
            "url": st.column_config.LinkColumn("Link", display_text="Open"),
            "virality_score": st.column_config.NumberColumn(
                "Virality", format="%.2f"
            ),
            "engagement_raw": st.column_config.NumberColumn(
                "Engagement", format="%d"
            ),
        },
        hide_index=True,
        key=key,
    )


# ══════════════════════════════════════════════════════════════════════════
# DASHBOARD PAGE
# ══════════════════════════════════════════════════════════════════════════

if page == "Dashboard":
    st.header("Top 20 Trending Right Now")

    df = items_to_df(items[:20])
    show_items_table(df, key="top20")

    # ── Rising Fast ──────────────────────────────────────────────────────
    st.header("Rising Fast")
    st.caption("Content accelerating in momentum between the last two fetches")

    rising = get_rising_items(limit=10)
    if rising:
        rdf = pd.DataFrame(rising)
        display_cols = [
            c for c in [
                "title", "platform", "category", "virality_score",
                "momentum", "pct_change", "url",
            ]
            if c in rdf.columns
        ]
        st.dataframe(
            rdf[display_cols] if display_cols else rdf,
            use_container_width=True,
            column_config={
                "url": st.column_config.LinkColumn("Link", display_text="Open"),
                "virality_score": st.column_config.NumberColumn(
                    "Virality", format="%.2f"
                ),
                "momentum": st.column_config.NumberColumn("Momentum", format="%d"),
                "pct_change": st.column_config.NumberColumn("% Change", format="%.1f%%"),
            },
            hide_index=True,
        )
    else:
        st.info("Need at least 2 fetch cycles to detect rising content")

    # ── 24-Hour Trend Chart ──────────────────────────────────────────────
    st.header("24-Hour Trends")

    history = get_items_since(hours=24)
    if history:
        hdf = pd.DataFrame(history)
        if "fetched_at" in hdf.columns:
            hdf["fetched_at"] = pd.to_datetime(hdf["fetched_at"])

            # Aggregate: avg virality per platform per fetch
            agg = hdf.groupby(
                [pd.Grouper(key="fetched_at", freq="h"), "platform"]
            ).agg(
                avg_virality=("virality_score", "mean"),
                count=("title", "count"),
            ).reset_index()

            fig = px.line(
                agg, x="fetched_at", y="avg_virality",
                color="platform",
                title="Average Virality Score by Platform (Hourly)",
                labels={"fetched_at": "Time", "avg_virality": "Avg Virality Score"},
            )
            st.plotly_chart(fig, use_container_width=True)

            # Volume chart
            fig2 = px.bar(
                agg, x="fetched_at", y="count",
                color="platform",
                title="Trending Items Count by Platform (Hourly)",
                labels={"fetched_at": "Time", "count": "Items"},
                barmode="stack",
            )
            st.plotly_chart(fig2, use_container_width=True)
    else:
        st.info("No historical data yet")


# ══════════════════════════════════════════════════════════════════════════
# BY CATEGORY PAGE
# ══════════════════════════════════════════════════════════════════════════

elif page == "By Category":
    st.header("Trending by Category")

    if items:
        df = pd.DataFrame(items)
        categories = sorted(df["category"].unique())

        # Category distribution chart
        cat_counts = df["category"].value_counts().reset_index()
        cat_counts.columns = ["Category", "Count"]
        fig = px.pie(
            cat_counts, values="Count", names="Category",
            title="Content Distribution by Category",
        )
        st.plotly_chart(fig, use_container_width=True)

        # Per-category tables
        selected_cat = st.selectbox("Select category", categories)
        cat_df = df[df["category"] == selected_cat].sort_values(
            "virality_score", ascending=False
        )
        show_items_table(items_to_df(cat_df.to_dict("records")), key="cat_table")
    else:
        st.info("No data available")


# ══════════════════════════════════════════════════════════════════════════
# BY PLATFORM PAGE
# ══════════════════════════════════════════════════════════════════════════

elif page == "By Platform":
    st.header("Trending by Platform")

    if items:
        df = pd.DataFrame(items)
        platforms = sorted(df["platform"].unique())

        # Platform comparison chart
        plat_stats = df.groupby("platform").agg(
            count=("title", "count"),
            avg_virality=("virality_score", "mean"),
            max_virality=("virality_score", "max"),
        ).reset_index()

        fig = px.bar(
            plat_stats, x="platform", y="count",
            color="avg_virality",
            title="Items per Platform (colored by avg virality)",
            labels={"count": "Item Count", "platform": "Platform"},
            color_continuous_scale="Reds",
        )
        st.plotly_chart(fig, use_container_width=True)

        # Per-platform tables
        selected_plat = st.selectbox("Select platform", platforms)
        plat_df = df[df["platform"] == selected_plat].sort_values(
            "virality_score", ascending=False
        )
        show_items_table(
            items_to_df(plat_df.to_dict("records")), key="plat_table"
        )
    else:
        st.info("No data available")


# ══════════════════════════════════════════════════════════════════════════
# CUSTOM TRACKERS PAGE
# ══════════════════════════════════════════════════════════════════════════

elif page == "Custom Trackers":
    st.header("Custom Topic Trackers")

    # ── Create new tracker ───────────────────────────────────────────────
    with st.expander("Create New Tracker", expanded=False):
        with st.form("create_tracker"):
            new_name = st.text_input(
                "Tracker name", placeholder="e.g. Middle East"
            )
            new_keywords = st.text_area(
                "Keywords (comma-separated)",
                placeholder="e.g. Iran, Israel, Gaza, Middle East, IDF, Hamas",
            )
            submitted = st.form_submit_button("Create Tracker")
            if submitted and new_name and new_keywords:
                keywords = [k.strip() for k in new_keywords.split(",") if k.strip()]
                try:
                    create_tracker(new_name, keywords)
                    st.success(f"Created tracker '{new_name}'")
                    st.rerun()
                except Exception as e:
                    st.error(f"Error: {e}")

    # ── List existing trackers ───────────────────────────────────────────
    trackers = get_trackers()

    if not trackers:
        st.info(
            "No custom trackers yet. Create one above to start tracking "
            "specific topics across all platforms."
        )
    else:
        for tracker in trackers:
            keywords_list = [
                k.strip() for k in tracker["keywords"].split(",")
            ]

            with st.expander(
                f"**{tracker['name']}** — {', '.join(keywords_list[:5])}"
                + (f" +{len(keywords_list)-5} more" if len(keywords_list) > 5 else ""),
                expanded=False,
            ):
                # Edit / Delete row
                col1, col2 = st.columns([3, 1])
                with col1:
                    with st.form(f"edit_{tracker['id']}"):
                        edit_name = st.text_input("Name", value=tracker["name"])
                        edit_kw = st.text_area(
                            "Keywords", value=tracker["keywords"]
                        )
                        if st.form_submit_button("Save Changes"):
                            kws = [
                                k.strip() for k in edit_kw.split(",") if k.strip()
                            ]
                            update_tracker(tracker["id"], edit_name, kws)
                            st.success("Updated")
                            st.rerun()
                with col2:
                    st.write("")
                    st.write("")
                    if st.button(
                        "Delete", key=f"del_{tracker['id']}", type="secondary"
                    ):
                        delete_tracker(tracker["id"])
                        st.success(f"Deleted '{tracker['name']}'")
                        st.rerun()

                # Results
                st.subheader("Latest Results")
                results = get_tracker_results(tracker["id"])
                if results:
                    rdf = pd.DataFrame(results)
                    display_cols = [
                        c for c in [
                            "title", "platform", "author",
                            "virality_score", "engagement_raw",
                            "matched_keywords", "url",
                        ]
                        if c in rdf.columns
                    ]
                    st.dataframe(
                        rdf[display_cols] if display_cols else rdf,
                        use_container_width=True,
                        column_config={
                            "url": st.column_config.LinkColumn(
                                "Link", display_text="Open"
                            ),
                            "virality_score": st.column_config.NumberColumn(
                                "Virality", format="%.2f"
                            ),
                        },
                        hide_index=True,
                        key=f"results_{tracker['id']}",
                    )

                    # Tracker trend chart
                    th = get_tracker_history(tracker["id"])
                    if th:
                        thdf = pd.DataFrame(th)
                        thdf["fetched_at"] = pd.to_datetime(thdf["fetched_at"])
                        fig = go.Figure()
                        fig.add_trace(go.Scatter(
                            x=thdf["fetched_at"],
                            y=thdf["max_score"],
                            name="Max Virality",
                            mode="lines+markers",
                        ))
                        fig.add_trace(go.Scatter(
                            x=thdf["fetched_at"],
                            y=thdf["avg_score"],
                            name="Avg Virality",
                            mode="lines+markers",
                        ))
                        fig.add_trace(go.Bar(
                            x=thdf["fetched_at"],
                            y=thdf["item_count"],
                            name="Item Count",
                            yaxis="y2",
                            opacity=0.3,
                        ))
                        fig.update_layout(
                            title=f"'{tracker['name']}' - 24hr Trend",
                            yaxis=dict(title="Virality Score"),
                            yaxis2=dict(
                                title="Item Count",
                                overlaying="y",
                                side="right",
                            ),
                        )
                        st.plotly_chart(fig, use_container_width=True)
                else:
                    st.info(
                        "No results yet. Click 'Refresh data from APIs' "
                        "in the sidebar to fetch."
                    )
