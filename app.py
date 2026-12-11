"""PulseStream - near-real-time e-commerce analytics dashboard.

Run with:  streamlit run app.py

Flow:  Generator (background thread) -> SQLite -> Processor (Pandas) -> this dashboard
The dashboard only READS from the database; it never generates events.
"""

import html
import sqlite3
import time
from datetime import date, datetime, timedelta

import streamlit as st
from streamlit_echarts import st_echarts

import auth
import charts
import config
import database
import processor
from generator import EventGenerator

st.set_page_config(page_title=f"{config.APP_TITLE} Analytics", page_icon="⚡", layout="wide")

BASE_STYLE = """
<style>
.block-container {padding-top: 2rem; padding-bottom: 2rem;}
.burst-banner {
    background: linear-gradient(90deg, #F97316, #EF4444); color: #fff;
    padding: 12px 18px; border-radius: 10px; font-weight: 600; margin-bottom: 10px;
    animation: pulse 1.2s infinite;
}
@keyframes pulse {
    0%   {box-shadow: 0 0 0 0 rgba(239, 68, 68, .55);}
    70%  {box-shadow: 0 0 0 14px rgba(239, 68, 68, 0);}
    100% {box-shadow: 0 0 0 0 rgba(239, 68, 68, 0);}
}
.gen-banner {
    padding: 8px 14px; border-radius: 8px; font-size: 0.9rem; margin-bottom: 10px;
    background: #FFFFFF; border: 1px solid #E5E7EB;
}
.status-card {
    background: #FFFFFF; border: 1px solid #E5E7EB; border-left-width: 6px;
    border-radius: 10px; padding: 14px 16px; margin-bottom: 14px; min-height: 118px;
}
.status-card.green  {border-left-color: #16A34A;}
.status-card.yellow {border-left-color: #EAB308;}
.status-card.red    {border-left-color: #DC2626;}
.status-title  {font-size: 0.8rem; color: #6B7280; text-transform: uppercase; letter-spacing: .04em;}
.status-value  {font-size: 1.25rem; font-weight: 700; margin: 4px 0; color: #111827;}
.status-detail {font-size: 0.82rem; color: #6B7280;}
.dot {display: inline-block; width: 10px; height: 10px; border-radius: 50%; margin-right: 6px;}
.dot.green {background: #16A34A;} .dot.yellow {background: #EAB308;} .dot.red {background: #DC2626;}
</style>
"""

# Applied on top of BASE_STYLE when the Dark mode toggle is on.
DARK_STYLE = """
<style>
.stApp, [data-testid="stHeader"] {background-color: #0F172A !important;}
[data-testid="stSidebar"], [data-testid="stSidebar"] > div:first-child {background-color: #111C33 !important;}

/* text */
.stApp, [data-testid="stMarkdownContainer"] p, [data-testid="stMarkdownContainer"] li,
[data-testid="stWidgetLabel"] p, [data-testid="stWidgetLabel"] label,
[data-testid="stMetricLabel"], [data-testid="stMetricValue"],
[data-testid="stRadio"] label, [data-testid="stToggle"] label,
h1, h2, h3, h4, h5, h6 {color: #E5E7EB !important;}
[data-testid="stCaptionContainer"] {color: #94A3B8 !important;}

/* inputs */
[data-baseweb="input"], [data-baseweb="base-input"], [data-baseweb="textarea"],
[data-baseweb="select"] > div {background-color: #1E293B !important; border-color: #334155 !important;}
[data-baseweb="input"] input, [data-baseweb="select"] div, textarea {
    color: #E5E7EB !important; -webkit-text-fill-color: #E5E7EB !important;}
[data-baseweb="popover"] ul, [data-baseweb="popover"] [data-baseweb="menu"],
[data-baseweb="calendar"] {background-color: #1E293B !important; color: #E5E7EB !important;}

/* buttons */
[data-testid="stBaseButton-secondary"], [data-testid="stBaseButton-secondaryFormSubmit"] {
    background-color: #1E293B !important; color: #E5E7EB !important; border: 1px solid #334155 !important;}

/* containers, expanders, forms, tabs */
[data-testid="stVerticalBlockBorderWrapper"], [data-testid="stForm"] {border-color: #334155 !important;}
[data-testid="stExpander"] details {background-color: #1E293B !important; border-color: #334155 !important;}
[data-testid="stExpander"] summary, [data-testid="stExpander"] p {color: #E5E7EB !important;}
button[data-baseweb="tab"] {color: #94A3B8 !important;}
button[data-baseweb="tab"][aria-selected="true"] {color: #E5E7EB !important;}
[data-testid="stTabs"] [data-baseweb="tab-border"] {background-color: #334155 !important;}
hr {border-color: #334155 !important;}

/* tables (drawn on a canvas, so they are inverted to dark) */
[data-testid="stDataFrame"] {filter: invert(0.92) hue-rotate(180deg);}

/* custom cards and banners */
.gen-banner {background: #1E293B; border-color: #334155; color: #E5E7EB;}
.status-card {background: #1E293B; border-color: #334155;}
.status-card.green  {border-left-color: #22C55E;}
.status-card.yellow {border-left-color: #FACC15;}
.status-card.red    {border-left-color: #F87171;}
.status-title, .status-detail {color: #94A3B8;}
.status-value {color: #F1F5F9;}
</style>
"""


def build_style(dark):
    """Light styles always; dark overrides are added when dark mode is on."""
    return BASE_STYLE + (DARK_STYLE if dark else "")


# ============================================================================
# Start-up (runs once per server process, NOT on every refresh)
# ============================================================================
@st.cache_resource
def init_app():
    """Create the DB, the admin account and start the generator thread once."""
    database.init_db()
    auth.ensure_admin_exists()
    generator = EventGenerator()
    if config.AUTO_START_GENERATOR:
        generator.start()
    return generator


# ============================================================================
# Notifications (shown once, only after the user action that caused them)
# ============================================================================
def flash(kind, message, banner=False):
    """Queue a message to show on the next script run."""
    st.session_state["flash"] = (kind, message, banner)


def show_flash():
    item = st.session_state.pop("flash", None)
    if not item:
        return
    kind, message, banner = item
    st.toast(message, icon="✅" if kind == "success" else "❌")
    if banner:
        (st.success if kind == "success" else st.error)(message)


def logout_user():
    st.session_state["authenticated"] = False
    st.session_state.pop("admin_user", None)


# ============================================================================
# Login screen and sidebar
# ============================================================================
def render_login():
    _, middle, _ = st.columns([1, 1.2, 1])
    with middle:
        st.markdown(f"## ⚡ {config.APP_TITLE}")
        st.caption("Real-time e-commerce analytics · Administrator login")
        with st.form("login_form"):
            username = st.text_input("Username")
            password = st.text_input("Password", type="password")
            submitted = st.form_submit_button("Login", use_container_width=True)
        if submitted:
            if auth.verify_login(username, password):
                st.session_state["authenticated"] = True
                st.session_state["admin_user"] = username.strip()
                flash("success", "Login successful!")
                st.rerun()
            else:
                message = "Login unsuccessful. Invalid username or password."
                st.error(message)
                st.toast(message, icon="❌")


def render_sidebar():
    with st.sidebar:
        st.markdown(f"### ⚡ {config.APP_TITLE}")
        st.caption(f"Signed in as **{st.session_state['admin_user']}**")
        st.toggle(
            "🌙 Dark mode",
            value=st.session_state.get("theme_dark", False),
            key="dark_mode_toggle",
            on_change=lambda: st.session_state.update(theme_dark=st.session_state["dark_mode_toggle"]),
        )
        st.divider()

        st.subheader("Dashboard refresh")
        st.toggle("Auto-refresh dashboard", value=True, key="auto_refresh")
        st.slider(
            "Refresh interval (seconds)",
            min_value=config.REFRESH_RANGE[0],
            max_value=config.REFRESH_RANGE[1],
            value=config.DEFAULT_REFRESH_SECONDS,
            step=0.5,
            key="refresh_seconds",
            disabled=not st.session_state["auto_refresh"],
        )
        st.caption(
            "This only controls how often the screen is redrawn. "
            "The event generation rate is set separately in the Live Analytics tab."
        )
        if not st.session_state["auto_refresh"]:
            st.button("🔄 Refresh now", use_container_width=True)

        st.divider()
        with st.expander("🔑 Change Password"):
            with st.form("change_password_form", clear_on_submit=True):
                current = st.text_input("Current password", type="password")
                new = st.text_input("New password", type="password")
                confirm = st.text_input("Confirm new password", type="password")
                submitted = st.form_submit_button("Change password", use_container_width=True)
            if submitted:
                ok, message = auth.change_password(
                    st.session_state["admin_user"], current, new, confirm
                )
                if ok:
                    logout_user()  # must log in again with the new password
                    flash("success", message, banner=True)
                    st.rerun()
                else:
                    st.error(message)
                    st.toast(message, icon="❌")

        if st.button("🚪 Logout", use_container_width=True):
            logout_user()
            flash("success", "Logged out successfully.")
            st.rerun()


def run_periodically(func):
    """Wrap a function in st.fragment so only that part refreshes every N seconds."""
    if st.session_state.get("auto_refresh", True):
        return st.fragment(run_every=st.session_state.get("refresh_seconds", config.DEFAULT_REFRESH_SECONDS))(func)
    return st.fragment(func)


# ============================================================================
# TAB 1 - Live analytics
# ============================================================================
def trigger_burst(generator):
    """Button callback: start a sale traffic burst."""
    if not generator.snapshot()["running"]:
        st.toast("Start the generator first, then trigger a burst.", icon="⚠️")
        return
    intensity = st.session_state["burst_intensity"]
    duration = st.session_state["burst_duration"]
    generator.start_burst(intensity, duration)
    st.toast(f"Sale burst started: ×{intensity} for {duration}s", icon="🔥")


def render_generator_controls(generator):
    """Start/stop, rate and burst controls. Lives OUTSIDE the refreshing fragment."""
    snap = generator.snapshot()
    with st.container(border=True):
        st.markdown("**⚙️ Event generator controls**")
        row1 = st.columns([1.2, 1.4, 1.4])
        with row1[0]:
            start_col, stop_col = st.columns(2)
            start_col.button("▶ Start", on_click=generator.start, disabled=snap["running"],
                             use_container_width=True)
            stop_col.button("⏹ Stop", on_click=generator.stop, disabled=not snap["running"],
                            use_container_width=True)
        row1[1].slider("Generation interval (seconds)", *config.GEN_INTERVAL_RANGE,
                       value=config.DEFAULT_GEN_INTERVAL, step=0.5, key="gen_interval")
        row1[2].slider("Events per batch", *config.BATCH_SIZE_RANGE,
                       value=config.DEFAULT_BATCH_SIZE, key="gen_batch")

        row2 = st.columns([1.2, 1.4, 1.4])
        row2[0].button("🔥 Simulate sale burst", on_click=trigger_burst, args=(generator,),
                       type="primary", use_container_width=True)
        row2[1].slider("Burst intensity (× batch size)", *config.BURST_INTENSITY_RANGE,
                       value=config.DEFAULT_BURST_INTENSITY, key="burst_intensity")
        row2[2].slider("Burst duration (seconds)", *config.BURST_DURATION_RANGE,
                       value=config.DEFAULT_BURST_DURATION, key="burst_duration")

    # Apply the slider values to the generator (cheap, runs on every normal rerun)
    generator.update_settings(st.session_state["gen_interval"], st.session_state["gen_batch"])


def render_generator_banner(snap):
    refresh_text = (
        f"every {st.session_state.get('refresh_seconds', config.DEFAULT_REFRESH_SECONDS)}s"
        if st.session_state.get("auto_refresh", True) else "paused"
    )
    if snap["bursting"]:
        st.markdown(
            f"<div class='burst-banner'>🔥 SALE TRAFFIC BURST ACTIVE · ×{snap['burst_intensity']} intensity · "
            f"{snap['burst_remaining']:.0f}s remaining · now generating "
            f"{snap['batch_size'] * snap['burst_intensity']} events every {snap['interval']}s</div>",
            unsafe_allow_html=True,
        )
    elif snap["running"]:
        st.markdown(
            f"<div class='gen-banner'>🟢 <b>Generator running</b>: {snap['batch_size']} events every "
            f"{snap['interval']}s &nbsp;|&nbsp; 🖥️ <b>Dashboard refresh</b>: {refresh_text} "
            f"(display only)</div>",
            unsafe_allow_html=True,
        )
    else:
        st.markdown(
            f"<div class='gen-banner'>🟡 <b>Generator stopped</b> - no new events &nbsp;|&nbsp; "
            f"🖥️ <b>Dashboard refresh</b>: {refresh_text}</div>",
            unsafe_allow_html=True,
        )


def render_kpis(k):
    row1 = st.columns(5)
    row1[0].metric("Total Events", processor.format_number(k["total_events"]))
    row1[1].metric("Gross Revenue", processor.format_inr(k["gross_revenue"]),
                   help="Value of completed purchases only.")
    row1[2].metric("Returned Value", processor.format_inr(k["returned_value"]),
                   help="Value of returned purchases.")
    row1[3].metric("Total Revenue (Net)", processor.format_inr(k["net_revenue"]),
                   help="Gross revenue minus returned value.")
    row1[4].metric("Avg Order Value", processor.format_inr(k["avg_order_value"]))
    row2 = st.columns(5)
    row2[0].metric("Total Orders", processor.format_number(k["orders"]))
    row2[1].metric("Total Returns", processor.format_number(k["returns"]))
    row2[2].metric("Products Sold", processor.format_number(k["units_sold"]),
                   help="Units in completed purchases.")
    row2[3].metric("Purchase Conversion", f"{k['conversion_rate']:.1f}%",
                   help="Purchases ÷ product views.")
    row2[4].metric("Return Rate", f"{k['return_rate']:.1f}%", help="Returns ÷ orders.")


def live_fragment(generator):
    """Everything inside this function is redrawn every refresh interval."""
    try:
        _render_live(generator)
    except sqlite3.Error as exc:
        st.error(f"Database error while loading live data: {exc}")


def _render_live(generator):
    render_generator_banner(generator.snapshot())

    opt1, opt2 = st.columns(2)
    scope = opt1.radio("KPI & chart scope", ["Today", "All time"], horizontal=True, key="live_scope")
    window = opt2.radio("Time-series window", list(config.TIME_WINDOWS), horizontal=True,
                        key="live_window")
    start_date = date.today().isoformat() if scope == "Today" else None
    end_date = start_date

    summary = database.get_summary(start_date, end_date)
    kpis = processor.compute_kpis(summary)
    render_kpis(kpis)

    # ---- time series ----
    window_seconds, bucket = config.TIME_WINDOWS[window]
    now = int(time.time())
    start_epoch = processor.window_start(now, window_seconds, bucket)
    series = processor.build_time_series(
        database.get_time_series(start_epoch, bucket), start_epoch, now, bucket
    )
    labels = series["label"].tolist()

    left, right = st.columns([2, 1])
    with left:
        st_echarts(
            charts.axis_chart(
                f"Revenue over time (₹) · last {window}", labels,
                [("Gross", series["gross"], "line"), ("Returns", series["returned"], "line"),
                 ("Net", series["net"], "line")],
                colors=["#4F6BED", "#EF4444", "#22B8A6"], area=True, y_name="₹",
            ),
            height="340px", key="live_revenue",
        )
    with right:
        st_echarts(
            charts.funnel_chart(
                f"Purchase-to-view conversion ({kpis['conversion_rate']:.1f}%)",
                [("Product views", kpis["views"]), ("Added to cart", kpis["carts"]),
                 ("Purchases", kpis["orders"])],
            ),
            height="340px", key="live_funnel",
        )

    left, right = st.columns([2, 1])
    with left:
        st_echarts(
            charts.axis_chart(
                f"Event activity over time · last {window}", labels,
                [("Views", series["views"], "bar"), ("Add to cart", series["carts"], "bar"),
                 ("Purchases", series["orders"], "bar"), ("Returns", series["returns"], "bar")],
                stacked=True, colors=charts.EVENT_COLORS, y_name="events",
            ),
            height="340px", key="live_activity",
        )
    with right:
        devices = database.get_group_stats("device", start_date, end_date, order_by="events")
        st_echarts(
            charts.pie_chart("Device-wise distribution (events)",
                             list(zip(devices["name"], devices["events"]))),
            height="340px", key="live_devices",
        )

    col_a, col_b, col_c = st.columns(3)
    with col_a:
        categories = database.get_group_stats("category", start_date, end_date)
        categories = categories[categories["gross"] > 0]
        st_echarts(
            charts.pie_chart("Sales by category (gross ₹)",
                             list(zip(categories["name"], categories["gross"]))),
            height="340px", key="live_categories",
        )
    with col_b:
        products = database.get_group_stats("product_name", start_date, end_date,
                                            order_by="units", limit=8)
        st_echarts(
            charts.hbar_chart("Top-selling products (units)", products["name"], products["units"],
                              color="#8B5CF6"),
            height="340px", key="live_products",
        )
    with col_c:
        cities = database.get_group_stats("city", start_date, end_date, limit=8)
        st_echarts(
            charts.hbar_chart("City-wise sales (gross ₹)", cities["name"], cities["gross"],
                              color="#22B8A6"),
            height="340px", key="live_cities",
        )

    # ---- live streams ----
    stream_col, feed_col = st.columns([1, 2])
    with stream_col:
        st.markdown("**💳 Live purchase stream**")
        purchases = processor.format_purchase_stream(
            database.get_recent_purchases(config.PURCHASE_STREAM_LIMIT))
        if purchases.empty:
            st.caption("No purchases yet.")
        else:
            st.dataframe(purchases, hide_index=True, use_container_width=True, height=390)
    with feed_col:
        st.markdown("**📡 Live event feed** (all data is synthetic)")
        feed = processor.format_event_feed(database.get_recent_events(config.RECENT_EVENTS_LIMIT))
        if feed.empty:
            st.caption("No events yet - press Start to begin generating.")
        else:
            st.dataframe(feed, hide_index=True, use_container_width=True, height=390)


def render_live_tab(generator):
    render_generator_controls(generator)
    run_periodically(live_fragment)(generator)


# ============================================================================
# TAB 2 - Historical data
# ============================================================================
@st.cache_data(ttl=30, show_spinner=False)
def load_historical(start, end):
    """Cached for 30 s so clicking around does not hammer the database."""
    return {
        "summary": database.get_summary(start, end),
        "daily": database.get_daily_stats(start, end),
        "category": database.get_group_stats("category", start, end),
        "products": database.get_group_stats("product_name", start, end, order_by="net"),
        "cities": database.get_group_stats("city", start, end),
        "category_daily": database.get_daily_group("category", start, end),
    }


def render_historical_tab():
    first_day, last_day = database.get_date_range()
    if not first_day:
        st.info("No stored events yet. Let the generator run for a while, then come back.")
        return

    min_date, max_date = date.fromisoformat(first_day), date.fromisoformat(last_day)
    top = st.columns([2, 1, 3])
    chosen = top[0].date_input(
        "Date range",
        value=(max(min_date, max_date - timedelta(days=6)), max_date),
        min_value=min_date,
        max_value=max(max_date, date.today()),
        key="hist_range",
    )
    if top[1].button("🔄 Reload data", help="Historical results are cached for 30 seconds."):
        load_historical.clear()
    if not isinstance(chosen, (tuple, list)) or len(chosen) != 2:
        st.info("Select both a start date and an end date.")
        return

    start, end = chosen[0].isoformat(), chosen[1].isoformat()
    data = load_historical(start, end)
    kpis = processor.compute_kpis(data["summary"])
    if kpis["total_events"] == 0:
        st.info("No events in the selected date range.")
        return

    cols = st.columns(6)
    cols[0].metric("Events", processor.format_number(kpis["total_events"]))
    cols[1].metric("Orders", processor.format_number(kpis["orders"]))
    cols[2].metric("Gross Revenue", processor.format_inr(kpis["gross_revenue"]))
    cols[3].metric("Returned Value", processor.format_inr(kpis["returned_value"]))
    cols[4].metric("Net Revenue", processor.format_inr(kpis["net_revenue"]))
    cols[5].metric("Return Rate", f"{kpis['return_rate']:.1f}%")

    daily = processor.prepare_daily(data["daily"], start, end)
    days = daily["event_date"].tolist()

    left, right = st.columns(2)
    with left:
        st_echarts(
            charts.axis_chart(
                "Date-wise revenue and orders", days,
                [("Gross revenue", daily["gross"], "bar"), ("Net revenue", daily["net"], "bar"),
                 ("Orders", daily["orders"], "line")],
                secondary=("Orders",), y_name="₹", y2_name="orders",
                colors=["#4F6BED", "#22B8A6", "#F59E0B"],
            ),
            height="340px", key="hist_daily",
        )
    with right:
        st_echarts(
            charts.axis_chart(
                "Historical event activity", days,
                [("Views", daily["views"], "bar"), ("Add to cart", daily["carts"], "bar"),
                 ("Purchases", daily["orders"], "bar"), ("Returns", daily["returns"], "bar")],
                stacked=True, colors=charts.EVENT_COLORS, y_name="events",
            ),
            height="340px", key="hist_events",
        )

    left, right = st.columns(2)
    with left:
        trend_days, trend = processor.category_trend(data["category_daily"], start, end)
        st_echarts(
            charts.axis_chart(
                "Category-wise sales trend (gross ₹)", trend_days,
                [(name, values, "line") for name, values in trend.items()], y_name="₹",
            ),
            height="340px", key="hist_category",
        )
    with right:
        st_echarts(
            charts.axis_chart(
                "Orders vs returns per day", days,
                [("Orders", daily["orders"], "line"), ("Returns", daily["returns"], "line")],
                colors=["#22B8A6", "#EF4444"], area=True, y_name="count",
            ),
            height="340px", key="hist_orders_returns",
        )

    left, right = st.columns(2)
    with left:
        top_products = data["products"].head(10)
        st_echarts(
            charts.hbar_chart("Top 10 products by net revenue (₹)", top_products["name"],
                              top_products["net"], color="#8B5CF6"),
            height="360px", key="hist_products",
        )
    with right:
        top_cities = data["cities"].head(10)
        st_echarts(
            charts.axis_chart(
                "City-wise sales comparison (top 10)", top_cities["name"].tolist(),
                [("Gross", top_cities["gross"], "bar"), ("Net", top_cities["net"], "bar")],
                colors=["#4F6BED", "#22B8A6"], y_name="₹",
            ),
            height="360px", key="hist_cities",
        )

    st.markdown("#### Detailed tables")
    daily_view = processor.daily_table(daily)
    product_view = processor.performance_table(data["products"], "Product")
    city_view = processor.performance_table(data["cities"], "City")
    category_view = processor.performance_table(data["category"], "Category")
    table_tabs = st.tabs(["Daily summary", "Product performance", "City sales", "Category sales"])
    for tab, table in zip(table_tabs, [daily_view, product_view, city_view, category_view]):
        tab.dataframe(table, hide_index=True, use_container_width=True, height=320)

    st.markdown("#### Export CSV")
    exports = st.columns(4)
    exports[0].download_button("⬇ Daily summary", daily_view.to_csv(index=False).encode("utf-8"),
                               file_name=f"daily_summary_{start}_to_{end}.csv", mime="text/csv")
    exports[1].download_button("⬇ Product performance", product_view.to_csv(index=False).encode("utf-8"),
                               file_name=f"products_{start}_to_{end}.csv", mime="text/csv")
    exports[2].download_button("⬇ City sales", city_view.to_csv(index=False).encode("utf-8"),
                               file_name=f"cities_{start}_to_{end}.csv", mime="text/csv")
    # The raw export can be large, so it is only built when the button is pressed.
    if exports[3].button(f"Prepare raw events (max {config.EXPORT_ROW_LIMIT:,})"):
        raw = database.get_events_for_export(start, end, config.EXPORT_ROW_LIMIT)
        st.session_state["raw_csv"] = (start, end, raw.to_csv(index=False).encode("utf-8"))
    prepared = st.session_state.get("raw_csv")
    if prepared and prepared[0] == start and prepared[1] == end:
        st.download_button("⬇ Download raw events CSV", prepared[2],
                           file_name=f"events_{start}_to_{end}.csv", mime="text/csv")


# ============================================================================
# TAB 3 - System status
# ============================================================================
def status_card(title, level, value, detail=""):
    st.markdown(
        f"<div class='status-card {level}'>"
        f"<div class='status-title'><span class='dot {level}'></span>{html.escape(title)}</div>"
        f"<div class='status-value'>{html.escape(str(value))}</div>"
        f"<div class='status-detail'>{html.escape(str(detail))}</div></div>",
        unsafe_allow_html=True,
    )


def _fmt_time(moment):
    return moment.strftime("%d %b %Y, %H:%M:%S") if moment else "-"


def status_fragment(generator):
    """Every value here is read from the live generator state or the real database."""
    snap = generator.snapshot()
    now = datetime.now()
    stale_after = max(5.0, snap["interval"] * 5)
    cards = []

    # Database
    db_ok, db_message = database.check_database()
    try:
        size_kb = config.DB_PATH.stat().st_size / 1024
        db_detail = f"{config.DB_PATH.name} · {size_kb:,.0f} KB"
    except OSError:
        db_detail = db_message
    cards.append(("Database status", "green" if db_ok else "red",
                  "Operational" if db_ok else "Unavailable", db_detail if db_ok else db_message))

    # Generator
    if not snap["thread_alive"]:
        gen_card = ("red", "Crashed", "Generator thread is not running - restart the app.")
    elif snap["bursting"]:
        gen_card = ("green", "Sale burst active",
                    f"×{snap['burst_intensity']} intensity · {snap['burst_remaining']:.0f}s left")
    elif snap["running"]:
        gen_card = ("green", "Running",
                    f"{snap['batch_size']} events every {snap['interval']}s")
    else:
        gen_card = ("yellow", "Stopped", "Press Start in the Live Analytics tab.")
    cards.append(("Data generator status", *gen_card))

    # Data feed
    last_write = snap["last_write_time"]
    write_age = (now - last_write).total_seconds() if last_write else None
    if snap["last_error"]:
        feed_card = ("red", "Write failing", snap["last_error"])
    elif not snap["running"]:
        feed_card = ("yellow", "Idle", "Generator is stopped, so no new events are arriving.")
    elif last_write is None:
        feed_card = ("yellow", "Waiting", "No events stored yet in this session.")
    elif write_age > stale_after:
        feed_card = ("red", "Stalled", f"Last successful write was {write_age:.0f}s ago.")
    else:
        feed_card = ("green", "Flowing",
                     f"{snap['total_written']:,} events stored this session · last write {write_age:.1f}s ago")
    cards.append(("Data feed status", *feed_card))

    # Dashboard
    if st.session_state.get("auto_refresh", True):
        cards.append(("Dashboard status", "green", "Auto-refresh enabled",
                      "Live charts update periodically."))
    else:
        cards.append(("Dashboard status", "yellow", "Auto-refresh paused",
                      "Use 'Refresh now' in the sidebar."))

    # Last event / last write
    last_event = snap["last_event_time"]
    if last_event:
        recent = snap["running"] and (now - last_event).total_seconds() <= stale_after
        cards.append(("Last event generated", "green" if recent else "yellow",
                      _fmt_time(last_event), "This session"))
    else:
        try:
            stored = database.get_last_event_time()
        except sqlite3.Error:
            stored = None
        cards.append(("Last event generated", "yellow", stored or "-",
                      "None generated in this session (showing last stored event)"))
    if last_write:
        recent = snap["running"] and write_age <= stale_after
        cards.append(("Last successful database write", "green" if recent else "yellow",
                      _fmt_time(last_write), "This session"))
    else:
        cards.append(("Last successful database write", "yellow", "-",
                      "No writes in this session yet"))

    # Total records
    try:
        total = database.count_events()
        cards.append(("Total records stored", "green", f"{total:,}", "Events in SQLite"))
    except sqlite3.Error as exc:
        cards.append(("Total records stored", "red", "Unavailable", str(exc)))

    # Uptime & refresh
    cards.append(("Application uptime", "green",
                  processor.format_duration(time.time() - snap["started_at"]),
                  f"Started {_fmt_time(datetime.fromtimestamp(snap['started_at']))}"))
    if st.session_state.get("auto_refresh", True):
        cards.append(("Refresh interval", "green",
                      f"{st.session_state.get('refresh_seconds', config.DEFAULT_REFRESH_SECONDS)} s",
                      "Dashboard redraw frequency (not the generation rate)"))
    else:
        cards.append(("Refresh interval", "yellow", "Off", "Auto-refresh is disabled"))

    for row_start in range(0, len(cards), 3):
        for column, card in zip(st.columns(3), cards[row_start:row_start + 3]):
            with column:
                status_card(*card)


def render_status_tab(generator):
    st.caption("🟢 Operational · 🟡 Warning / inactive · 🔴 Error / unavailable")
    run_periodically(status_fragment)(generator)


# ============================================================================
# Main
# ============================================================================
def main():
    st.markdown(build_style(st.session_state.get("theme_dark", False)), unsafe_allow_html=True)
    try:
        generator = init_app()
    except Exception as exc:
        st.error(f"The application could not start: {exc}")
        st.stop()

    st.session_state.setdefault("authenticated", False)
    show_flash()

    if not st.session_state["authenticated"]:
        render_login()
        return

    render_sidebar()
    st.title(f"⚡ {config.APP_TITLE}")
    st.caption("Near-real-time e-commerce analytics · synthetic data · INR")

    tab_live, tab_history, tab_status = st.tabs(
        ["📈 Live Analytics", "🗂️ Historical Data", "🩺 System Status"]
    )
    with tab_live:
        render_live_tab(generator)
    with tab_history:
        render_historical_tab()
    with tab_status:
        render_status_tab(generator)


main()
