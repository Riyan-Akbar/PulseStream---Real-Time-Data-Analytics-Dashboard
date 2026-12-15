"""Analytics and calculations (pure Pandas / Python, no Streamlit code).

The database already does the heavy aggregation in SQL; this module turns those
results into KPIs, filled time series and display-ready tables.
"""

from datetime import datetime

import pandas as pd

EVENT_LABELS = {
    "view": "View",
    "add_to_cart": "Add to cart",
    "purchase": "Purchase",
    "return": "Return",
}


# ----------------------------------------------------------------------------
# Formatting helpers
# ----------------------------------------------------------------------------
def format_number(value, decimals=0):
    """Indian digit grouping: 1234567 -> '12,34,567'."""
    value = float(value)
    text = f"{abs(value):.{decimals}f}"
    whole, _, fraction = text.partition(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        whole = ",".join(groups + [tail])
    sign = "-" if value < 0 and float(text) != 0 else ""
    return f"{sign}{whole}" + (f".{fraction}" if fraction else "")


def format_inr(value, decimals=0):
    text = format_number(value, decimals)
    return f"-₹{text[1:]}" if text.startswith("-") else f"₹{text}"


def format_duration(seconds):
    seconds = int(seconds)
    days, rem = divmod(seconds, 86400)
    hours, rem = divmod(rem, 3600)
    minutes, secs = divmod(rem, 60)
    if days:
        return f"{days}d {hours}h {minutes}m {secs}s"
    if hours:
        return f"{hours}h {minutes}m {secs}s"
    return f"{minutes}m {secs}s"


def safe_divide(numerator, denominator):
    return float(numerator) / float(denominator) if denominator else 0.0


# ----------------------------------------------------------------------------
# KPIs
# ----------------------------------------------------------------------------
def compute_kpis(summary):
    """Turn the SQL totals into the dashboard KPIs.

    gross revenue = value of completed purchases
    returned value = value of returned purchases
    net revenue    = gross - returned   (views / carts are never counted)
    """
    gross = float(summary["gross"])
    returned = float(summary["returned"])
    orders = int(summary["orders"])
    views = int(summary["views"])
    returns = int(summary["returns"])
    return {
        "total_events": int(summary["events"]),
        "views": views,
        "carts": int(summary["carts"]),
        "orders": orders,
        "returns": returns,
        "units_sold": int(summary["units"]),
        "gross_revenue": gross,
        "returned_value": returned,
        "net_revenue": gross - returned,
        "avg_order_value": safe_divide(gross, orders),
        "conversion_rate": safe_divide(orders, views) * 100,   # purchases per 100 views
        "return_rate": safe_divide(returns, orders) * 100,     # returns per 100 orders
    }


# ----------------------------------------------------------------------------
# Live time series (60 seconds / 1 hour / 5 hours)
# ----------------------------------------------------------------------------
def window_start(now_epoch, window_seconds, bucket_seconds):
    """First bucket (unix seconds) of a window that ends at `now_epoch`."""
    buckets = window_seconds // bucket_seconds
    last_bucket = (now_epoch // bucket_seconds) * bucket_seconds
    return last_bucket - (buckets - 1) * bucket_seconds


def build_time_series(raw, start_epoch, now_epoch, bucket_seconds):
    """Fill empty buckets with zeros so charts have a continuous x-axis."""
    last_bucket = (now_epoch // bucket_seconds) * bucket_seconds
    full_index = pd.Index(range(start_epoch, last_bucket + 1, bucket_seconds), name="bucket")
    value_columns = ["views", "carts", "orders", "returns", "gross", "returned"]

    if raw.empty:
        series = pd.DataFrame(0.0, index=full_index, columns=value_columns)
    else:
        series = raw.set_index("bucket")[value_columns].reindex(full_index, fill_value=0)

    series["net"] = series["gross"] - series["returned"]
    label_format = "%H:%M:%S" if bucket_seconds < 60 else "%H:%M"
    series["label"] = [datetime.fromtimestamp(b).strftime(label_format) for b in series.index]
    return series.reset_index(drop=True)


# ----------------------------------------------------------------------------
# Feed tables
# ----------------------------------------------------------------------------
def format_event_feed(df):
    """Display-ready table for the live event feed."""
    if df.empty:
        return df
    feed = pd.DataFrame(
        {
            "Time": df["timestamp"],
            "Event": df["event_type"].map(EVENT_LABELS),
            "Product": df["product_name"],
            "User": df["user_name"],
            "Place": df["city"],
            "Location": df["state"],
            "Gender": df["gender"],
            "Email": df["email"],
            "Price (₹)": df["price"],
        }
    )
    return feed


def format_purchase_stream(df):
    if df.empty:
        return df
    return pd.DataFrame(
        {
            "Time": df["timestamp"].str[11:],
            "Product": df["product_name"],
            "Qty": df["quantity"],
            "Amount (₹)": df["amount"],
            "City": df["city"],
        }
    )


# ----------------------------------------------------------------------------
# Historical helpers
# ----------------------------------------------------------------------------
def prepare_daily(daily, start_date, end_date):
    """One row per calendar day in the range (missing days become zeros)."""
    all_days = pd.date_range(start_date, end_date).strftime("%Y-%m-%d")
    if daily.empty:
        daily = pd.DataFrame({"event_date": []}) 
        """ daily_table can be improved because empty-data handling could be improved by creating all expected columns with zero values. """
    filled = (
        daily.set_index("event_date")
        .reindex(all_days, fill_value=0)
        .rename_axis("event_date")
        .reset_index()
    )
    return filled


def category_trend(daily_group, start_date, end_date):
    """Return (dates, {category: [daily gross revenue, ...]})."""
    all_days = list(pd.date_range(start_date, end_date).strftime("%Y-%m-%d"))
    if daily_group.empty:
        return all_days, {}
    pivot = daily_group.pivot_table(
        index="event_date", columns="name", values="gross", aggfunc="sum", fill_value=0
    ).reindex(all_days, fill_value=0)
    return all_days, {name: pivot[name].tolist() for name in pivot.columns}


def performance_table(df, label):
    """Group stats -> readable table with return rate."""
    if df.empty:
        return df
    table = pd.DataFrame(
        {
            label: df["name"],
            "Orders": df["orders"].astype(int),
            "Units sold": df["units"].astype(int),
            "Gross revenue (₹)": df["gross"].round(2),
            "Returns": df["returns"].astype(int),
            "Returned value (₹)": df["returned"].round(2),
            "Net revenue (₹)": df["net"].round(2),
        }
    )
    orders = df["orders"].where(df["orders"] > 0)
    table["Return rate (%)"] = (df["returns"] / orders * 100).fillna(0).round(1)
    return table


def daily_table(daily):
    """Daily stats -> readable table."""
    table = pd.DataFrame(
        {
            "Date": daily["event_date"],
            "Events": daily["events"].astype(int),
            "Views": daily["views"].astype(int),
            "Add to cart": daily["carts"].astype(int),
            "Orders": daily["orders"].astype(int),
            "Returns": daily["returns"].astype(int),
            "Units sold": daily["units"].astype(int),
            "Gross revenue (₹)": daily["gross"].round(2),
            "Returned value (₹)": daily["returned"].round(2),
            "Net revenue (₹)": daily["net"].round(2),
        }
    )
    return table
