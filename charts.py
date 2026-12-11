"""Apache ECharts option builders with a Light / Dark theme.

The theme is read from st.session_state["theme_dark"], so every chart is drawn
in the colours that match the sidebar toggle. Fixed `key`s in app.py keep the
same chart instance, so updates animate instead of flickering.
"""

import streamlit as st

# Series colours that work on both backgrounds
EVENT_COLORS = ["#94A3B8", "#F59E0B", "#22B8A6", "#EF4444"]  # view, cart, purchase, return

THEMES = {
    "light": {
        "palette": ["#4F6BED", "#22B8A6", "#F59E0B", "#EF4444", "#8B5CF6", "#06B6D4", "#84CC16", "#EC4899"],
        "text": "#1F2937",
        "muted": "#6B7280",
        "grid": "#E5E7EB",
        "surface": "#FFFFFF",
        "tooltip_bg": "#FFFFFF",
        "funnel_label": "#FFFFFF",
        "area_opacity": 0.12,
    },
    "dark": {
        "palette": ["#6C8CFF", "#2DD4BF", "#FBBF24", "#F87171", "#A78BFA", "#22D3EE", "#A3E635", "#F472B6"],
        "text": "#E5E7EB",
        "muted": "#94A3B8",
        "grid": "#334155",
        "surface": "#0F172A",
        "tooltip_bg": "#1E293B",
        "funnel_label": "#0F172A",
        "area_opacity": 0.18,
    },
}


def _theme():
    return THEMES["dark" if st.session_state.get("theme_dark", False) else "light"]


def _numbers(values):
    """Convert numpy/pandas numbers to plain floats (JSON friendly)."""
    return [round(float(v), 2) for v in values]


def _grid_line(t):
    return {"lineStyle": {"type": "dashed", "color": t["grid"]}}


def _tooltip(t, trigger, **extra):
    return {
        "trigger": trigger,
        "backgroundColor": t["tooltip_bg"],
        "borderColor": t["grid"],
        "textStyle": {"color": t["text"]},
        **extra,
    }


def _legend(t, **extra):
    return {
        "type": "scroll",
        "textStyle": {"color": t["muted"]},
        "pageTextStyle": {"color": t["muted"]},
        "pageIconColor": t["muted"],
        **extra,
    }


def _base(t, title):
    return {
        "backgroundColor": "transparent",
        "color": t["palette"],
        "title": {
            "text": title,
            "left": 8,
            "top": 4,
            "textStyle": {"fontSize": 14, "fontWeight": 600, "color": t["text"]},
        },
        "animation": True,
        "animationDuration": 700,
        "animationDurationUpdate": 700,
        "animationEasing": "cubicOut",
        "animationEasingUpdate": "cubicInOut",
        "textStyle": {"fontFamily": "Inter, Segoe UI, sans-serif", "color": t["muted"]},
    }


def axis_chart(title, labels, series, stacked=False, secondary=(), y_name="",
               y2_name="", colors=None, area=False, smooth=True):
    """Line / bar chart with a category x-axis.

    series    : list of (name, values, "line" | "bar")
    secondary : names of series that should use the right-hand y-axis
    """
    t = _theme()
    has_bars = any(kind == "bar" for _, _, kind in series)
    echarts_series = []
    for name, values, kind in series:
        item = {"name": name, "type": kind, "data": _numbers(values)}
        on_secondary = name in secondary
        if on_secondary:
            item["yAxisIndex"] = 1
        if kind == "line":
            item.update({"smooth": smooth, "showSymbol": False, "lineStyle": {"width": 2.5}})
            if area:
                item["areaStyle"] = {"opacity": t["area_opacity"]}
        else:
            item["barMaxWidth"] = 28
        if stacked and not on_secondary:
            item["stack"] = "total"
        echarts_series.append(item)

    axis_text = {"color": t["muted"]}
    y_axes = [{
        "type": "value", "name": y_name, "nameTextStyle": axis_text,
        "axisLabel": axis_text, "splitLine": _grid_line(t),
    }]
    if secondary:
        y_axes.append({
            "type": "value", "name": y2_name, "nameTextStyle": axis_text,
            "axisLabel": axis_text, "splitLine": {"show": False},
        })

    option = _base(t, title)
    if colors:
        option["color"] = colors
    option.update(
        {
            "tooltip": _tooltip(t, "axis", axisPointer={"type": "shadow" if has_bars else "line"}),
            "legend": _legend(t, top=30, left=8),
            "grid": {"left": 8, "right": 16, "top": 76, "bottom": 8, "containLabel": True},
            "xAxis": {
                "type": "category",
                "data": list(labels),
                "boundaryGap": has_bars,
                "axisLabel": {"hideOverlap": True, "color": t["muted"]},
                "axisLine": {"lineStyle": {"color": t["grid"]}},
            },
            "yAxis": y_axes,
            "series": echarts_series,
        }
    )
    return option


def pie_chart(title, items, donut=True):
    """items: list of (name, value)."""
    t = _theme()
    option = _base(t, title)
    option.update(
        {
            "tooltip": _tooltip(t, "item", formatter="{b}<br/>{c} ({d}%)"),
            "legend": _legend(t, bottom=0),
            "series": [
                {
                    "type": "pie",
                    "radius": ["42%", "68%"] if donut else "68%",
                    "center": ["50%", "50%"],
                    "avoidLabelOverlap": True,
                    "itemStyle": {"borderRadius": 6, "borderColor": t["surface"], "borderWidth": 2},
                    "label": {"show": False},
                    "emphasis": {"label": {"show": True, "fontWeight": "bold", "color": t["text"]}},
                    "data": [{"name": str(n), "value": round(float(v), 2)} for n, v in items],
                }
            ],
        }
    )
    return option


def hbar_chart(title, labels, values, color="#4F6BED"):
    """Horizontal bar chart, largest value at the top."""
    t = _theme()
    option = _base(t, title)
    option.update(
        {
            "tooltip": _tooltip(t, "axis", axisPointer={"type": "shadow"}),
            "grid": {"left": 8, "right": 56, "top": 44, "bottom": 8, "containLabel": True},
            "xAxis": {"type": "value", "splitLine": _grid_line(t), "axisLabel": {"color": t["muted"]}},
            "yAxis": {
                "type": "category",
                "data": list(labels),
                "inverse": True,
                "axisLabel": {"width": 120, "overflow": "truncate", "color": t["muted"]},
                "axisLine": {"lineStyle": {"color": t["grid"]}},
            },
            "series": [
                {
                    "type": "bar",
                    "data": _numbers(values),
                    "barMaxWidth": 20,
                    "itemStyle": {"color": color, "borderRadius": [0, 4, 4, 0]},
                    "label": {"show": True, "position": "right", "fontSize": 11, "color": t["text"]},
                }
            ],
        }
    )
    return option


def funnel_chart(title, items):
    """items: list of (name, value), e.g. views -> carts -> purchases."""
    t = _theme()
    option = _base(t, title)
    option.update(
        {
            "tooltip": _tooltip(t, "item", formatter="{b}: {c}"),
            "series": [
                {
                    "type": "funnel",
                    "left": "8%",
                    "width": "84%",
                    "top": 50,
                    "bottom": 16,
                    "sort": "descending",
                    "gap": 4,
                    "label": {"show": True, "position": "inside", "formatter": "{b}: {c}",
                              "color": t["funnel_label"]},
                    "itemStyle": {"borderColor": t["surface"], "borderWidth": 1},
                    "data": [{"name": n, "value": int(v)} for n, v in items],
                }
            ],
        }
    )
    return option