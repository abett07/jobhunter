"""
JobHunter AI — Streamlit Dashboard
Visual monitoring, control panel, and analytics for job hunting.
"""

import json
from datetime import datetime, timedelta
from pathlib import Path

import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from openpyxl import load_workbook

# Page config
st.set_page_config(
    page_title="JobHunter AI",
    page_icon="🎯",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Custom CSS
st.markdown("""
<style>
    .main-header {
        font-size: 2.5rem;
        font-weight: bold;
        background: linear-gradient(120deg, #1a1a2e, #16213e, #0f3460);
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
        margin-bottom: 0;
    }
    .metric-card {
        background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
        padding: 20px;
        border-radius: 12px;
        color: white;
    }
    .stMetric > div { background-color: #f8f9fa; padding: 15px; border-radius: 10px; }
</style>
""", unsafe_allow_html=True)


def load_tracker_data():
    """Load application data from Excel tracker."""
    tracker_path = Path("data/applications_tracker.xlsx")
    if not tracker_path.exists():
        return pd.DataFrame(), pd.DataFrame(), pd.DataFrame()

    try:
        apps_df = pd.read_excel(tracker_path, sheet_name="Applications")
        outreach_df = pd.read_excel(tracker_path, sheet_name="Recruiter Outreach")
        research_df = pd.read_excel(tracker_path, sheet_name="Company Research")
        return apps_df, outreach_df, research_df
    except Exception as e:
        st.error(f"Error loading tracker: {e}")
        return pd.DataFrame(), pd.DataFrame(), pd.DataFrame()


def load_outreach_log():
    """Load outreach log JSON."""
    log_path = Path("data/outreach_log.json")
    if log_path.exists():
        with open(log_path) as f:
            return json.load(f)
    return []


# ============================================================
# SIDEBAR
# ============================================================

with st.sidebar:
    st.image("https://img.icons8.com/fluency/96/target.png", width=60)
    st.title("JobHunter AI")
    st.markdown("---")

    page = st.radio("Navigation", [
        "📊 Dashboard",
        "🔍 Job Search",
        "📝 Applications",
        "✉️ Outreach",
        "🔬 Research",
        "⚙️ Settings",
        "🚀 Run Pipeline",
    ])

    st.markdown("---")
    st.markdown("**Quick Stats**")

    apps_df, outreach_df, research_df = load_tracker_data()

    if not apps_df.empty:
        st.metric("Total Apps", len(apps_df))
        applied = len(apps_df[apps_df["Status"] == "Applied"]) if "Status" in apps_df.columns else 0
        st.metric("Applied", applied)
    else:
        st.info("No applications tracked yet")

    st.markdown("---")
    st.caption(f"Last updated: {datetime.now():%H:%M}")


# ============================================================
# PAGES
# ============================================================

if page == "📊 Dashboard":
    st.markdown('<h1 class="main-header">📊 Application Dashboard</h1>', unsafe_allow_html=True)
    st.markdown("---")

    if apps_df.empty:
        st.info("🚀 No applications yet! Run the pipeline to get started.")
        st.code("python main.py run --dry-run", language="bash")
    else:
        # Key Metrics Row
        col1, col2, col3, col4, col5 = st.columns(5)

        total = len(apps_df)
        with col1:
            st.metric("Total Applications", total)
        with col2:
            if "Status" in apps_df.columns:
                interviews = len(apps_df[apps_df["Status"].isin([
                    "Screening", "Phone Interview", "Technical Interview", "Final Interview"
                ])])
                st.metric("Interviews", interviews)
        with col3:
            if "Match Score" in apps_df.columns:
                avg_score = apps_df["Match Score"].astype(float, errors='ignore').mean()
                st.metric("Avg Match Score", f"{avg_score:.0f}")
        with col4:
            if "Status" in apps_df.columns:
                offers = len(apps_df[apps_df["Status"] == "Offer"])
                st.metric("Offers", offers)
        with col5:
            outreach_log = load_outreach_log()
            st.metric("Emails Sent", len(outreach_log))

        st.markdown("---")

        # Charts Row
        col_left, col_right = st.columns(2)

        with col_left:
            if "Status" in apps_df.columns:
                status_counts = apps_df["Status"].value_counts()
                fig = px.pie(
                    values=status_counts.values,
                    names=status_counts.index,
                    title="Application Status Distribution",
                    color_discrete_sequence=px.colors.qualitative.Set3,
                    hole=0.4,
                )
                fig.update_layout(height=400)
                st.plotly_chart(fig, use_container_width=True)

        with col_right:
            if "Source Board" in apps_df.columns:
                source_counts = apps_df["Source Board"].value_counts()
                fig = px.bar(
                    x=source_counts.index,
                    y=source_counts.values,
                    title="Applications by Source",
                    labels={"x": "Job Board", "y": "Count"},
                    color=source_counts.values,
                    color_continuous_scale="Viridis",
                )
                fig.update_layout(height=400, showlegend=False)
                st.plotly_chart(fig, use_container_width=True)

        # Timeline
        if "Date Applied" in apps_df.columns:
            st.markdown("### 📈 Application Timeline")
            apps_df["Date Applied"] = pd.to_datetime(apps_df["Date Applied"], errors="coerce")
            daily = apps_df.groupby(apps_df["Date Applied"].dt.date).size().reset_index()
            daily.columns = ["Date", "Applications"]

            fig = px.area(
                daily, x="Date", y="Applications",
                title="Daily Applications",
                color_discrete_sequence=["#667eea"],
            )
            fig.update_layout(height=300)
            st.plotly_chart(fig, use_container_width=True)

        # Match Score Distribution
        if "Match Score" in apps_df.columns:
            st.markdown("### 🎯 Match Score Distribution")
            scores = apps_df["Match Score"].dropna().astype(float, errors="ignore")
            fig = px.histogram(
                scores, nbins=20,
                title="Job Match Score Distribution",
                labels={"value": "Match Score", "count": "Jobs"},
                color_discrete_sequence=["#764ba2"],
            )
            fig.update_layout(height=300)
            st.plotly_chart(fig, use_container_width=True)


elif page == "🔍 Job Search":
    st.markdown('<h1 class="main-header">🔍 Job Search</h1>', unsafe_allow_html=True)
    st.markdown("---")

    col1, col2 = st.columns([3, 1])
    with col1:
        query = st.text_input("Search Query", "Cybersecurity Analyst")
    with col2:
        location = st.text_input("Location", "Remote")

    col3, col4, col5 = st.columns(3)
    with col3:
        max_results = st.slider("Max results per board", 5, 50, 25)
    with col4:
        min_score = st.slider("Min match score", 0, 100, 60)
    with col5:
        boards = st.multiselect("Job Boards", [
            "Indeed", "LinkedIn", "RemoteOK", "Google Jobs",
            "Dice", "BuiltIn", "ZipRecruiter"
        ], default=["Indeed", "LinkedIn", "RemoteOK"])

    if st.button("🔍 Search Jobs", type="primary"):
        with st.spinner("Searching job boards..."):
            st.info("Run from CLI: `python main.py search -q '{}'`".format(query))
            st.warning("Job search requires running the CLI due to web scraping. "
                       "Results will appear in the tracker.")

    # Show saved job data
    if "data/seen_jobs.json" and Path("data/seen_jobs.json").exists():
        with open("data/seen_jobs.json") as f:
            seen = json.load(f)
        st.metric("Jobs in Database", len(seen))


elif page == "📝 Applications":
    st.markdown('<h1 class="main-header">📝 Applications</h1>', unsafe_allow_html=True)
    st.markdown("---")

    if apps_df.empty:
        st.info("No applications tracked yet.")
    else:
        # Filters
        col1, col2, col3 = st.columns(3)
        with col1:
            if "Status" in apps_df.columns:
                status_filter = st.multiselect(
                    "Filter by Status",
                    apps_df["Status"].unique(),
                    default=list(apps_df["Status"].unique())
                )
        with col2:
            if "Source Board" in apps_df.columns:
                source_filter = st.multiselect(
                    "Filter by Source",
                    apps_df["Source Board"].unique(),
                    default=list(apps_df["Source Board"].unique())
                )
        with col3:
            sort_by = st.selectbox("Sort by", ["Date Applied", "Match Score", "Company"])

        # Apply filters
        filtered = apps_df.copy()
        if "Status" in filtered.columns and status_filter:
            filtered = filtered[filtered["Status"].isin(status_filter)]
        if "Source Board" in filtered.columns and source_filter:
            filtered = filtered[filtered["Source Board"].isin(source_filter)]

        st.dataframe(
            filtered[["Date Applied", "Job Title", "Company", "Status",
                       "Match Score", "Source Board", "Location", "Salary Range"]],
            use_container_width=True,
            height=500,
        )

        # Download
        st.download_button(
            "📥 Download as CSV",
            filtered.to_csv(index=False),
            "applications.csv",
            "text/csv",
        )


elif page == "✉️ Outreach":
    st.markdown('<h1 class="main-header">✉️ Recruiter Outreach</h1>', unsafe_allow_html=True)
    st.markdown("---")

    outreach_log = load_outreach_log()

    if not outreach_log:
        st.info("No outreach emails sent yet.")
    else:
        outreach_df = pd.DataFrame(outreach_log)
        
        col1, col2, col3 = st.columns(3)
        with col1:
            st.metric("Total Emails", len(outreach_df))
        with col2:
            sent = len(outreach_df[outreach_df.get("type", "") == "sent"]) if "type" in outreach_df.columns else 0
            st.metric("Successfully Sent", sent)
        with col3:
            follow_ups = len(outreach_df[outreach_df.get("email_type", "") == "follow_up"]) if "email_type" in outreach_df.columns else 0
            st.metric("Follow-ups", follow_ups)

        st.dataframe(outreach_df, use_container_width=True)


elif page == "🔬 Research":
    st.markdown('<h1 class="main-header">🔬 Company Research</h1>', unsafe_allow_html=True)
    st.markdown("---")

    company = st.text_input("Company Name", "CrowdStrike")
    role = st.text_input("Target Role", "Cybersecurity Analyst")

    if st.button("🔬 Research", type="primary"):
        st.info(f"Run from CLI: `python main.py research '{company}' -t '{role}'`")

    if not research_df.empty:
        st.markdown("### Saved Research")
        st.dataframe(research_df, use_container_width=True)


elif page == "⚙️ Settings":
    st.markdown('<h1 class="main-header">⚙️ Settings</h1>', unsafe_allow_html=True)
    st.markdown("---")

    config_path = Path("config/config.yaml")
    if config_path.exists():
        with open(config_path) as f:
            config_text = f.read()
        st.code(config_text, language="yaml")
        st.info("Edit config/config.yaml to update settings, then restart.")
    else:
        st.warning("Config not found. Copy config_template.yaml to config.yaml")
        st.code("copy config\\config_template.yaml config\\config.yaml", language="bash")


elif page == "🚀 Run Pipeline":
    st.markdown('<h1 class="main-header">🚀 Run Pipeline</h1>', unsafe_allow_html=True)
    st.markdown("---")

    st.markdown("""
    ### CLI Commands
    The pipeline runs best from the command line for full browser automation support.
    """)

    st.code("""
# Full pipeline (dry run - safe mode)
python main.py run --dry-run

# Full pipeline (live - actually applies!)
python main.py run --live

# Search only
python main.py search -q "penetration tester"

# View stats
python main.py stats

# Send follow-ups
python main.py follow-up

# Research a company
python main.py research "CrowdStrike" -t "Security Engineer"

# Launch this dashboard
python main.py dashboard
    """, language="bash")

    st.markdown("---")
    st.markdown("### ADHD Mode Features")
    st.markdown("""
    - 🍅 **Pomodoro Timer**: 25min work / 5min break cycles
    - 🎉 **Milestone Celebrations**: Every 5 applications
    - 📊 **Visual Progress**: See your momentum
    - ✅ **Task Chunking**: Pipeline broken into clear steps
    """)
