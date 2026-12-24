"""Dashboard views backed by the same approved queries as the assistant."""
from base64 import b64encode
from html import escape
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from analytics import anomalies, execute
from assistant import inr

ASSETS = Path(__file__).parent / "assets"
GREEN, BLUE, GOLD, RED = "#36e788", "#aba9ff", "#f3c276", "#ff879a"
PALETTE = [GREEN, BLUE, GOLD, RED]
METRICS = {
    "collected_inr": ("Cash collected", inr),
    "active_users": ("Active listeners", lambda n: f"{n:,.0f}"),
    "paying_subscriptions": ("Paying subscriptions", lambda n: f"{n:,.0f}"),
    "arppu_inr": ("Cash per paying subscription", inr),
    "failed_renewal_inr": ("Failed renewal value", inr),
}
MONTH_FORMAT = "%Y-%m"


def heading():
    logo = b64encode((ASSETS / "spotify.svg").read_bytes()).decode("ascii")
    st.markdown(
        f'<header class="workspace-header"><div class="workspace-title"><img class="brand-icon" alt="Spotify logo" '
        f'src="data:image/svg+xml;base64,{logo}"><div><h1>Subscription Analytics</h1>'
        '<p>Independent Spotify case study</p></div></div>'
        '<div class="workspace-data">Spotify · India</div></header>',
        unsafe_allow_html=True,
    )


@st.cache_data
def evidence(metric, start, end):
    return execute(metric, start, end)


def chart(title, fig, *, y_axis=None, currency=False, caption=None, data=None, chart_key=None):
    with st.container(border=True):
        st.markdown(f"**{title}**")
        if caption:
            st.caption(caption)
        fig.update_layout(
            template="plotly_dark", height=300,
            hovermode="closest",
            margin=dict(l=8, r=12, t=12, b=12),
            paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
            font=dict(color="#d5d5de", size=12),
            legend=dict(orientation="h", y=-0.23, x=0, title_text=""),
            hoverlabel=dict(bgcolor="#28282f", font_color="#ffffff"),
        )
        fig.update_xaxes(title=None, showgrid=False, automargin=True)
        fig.update_yaxes(title=y_axis, gridcolor="#303037", zerolinecolor="#4c4c56", automargin=True)
        if currency:
            fig.update_yaxes(tickprefix="₹", separatethousands=True)
        st.plotly_chart(fig, key=chart_key or f"dashboard-{title}", theme=None, width="stretch",
                        config={"displaylogo": False, "scrollZoom": False})
        if data is not None:
            with st.expander(f"Data table · {title}"):
                st.dataframe(data, hide_index=True, width="stretch")


def trend(frame, y, *, area=False, percent=False, currency=False):
    plot = px.area if area else px.line
    fig = plot(frame, x="month", y=y, color_discrete_sequence=[GREEN])
    fig.update_traces(mode="lines+markers", connectgaps=False, line_width=2.5, marker_size=8)
    if area:
        fig.update_traces(fillcolor="rgba(54,231,136,.17)")
    fig.update_xaxes(tickvals=frame.month, tickformat="%b")
    value_format = "%{y:.1f}%" if percent else ("₹%{y:,.2f}" if currency else "%{y:,.0f}")
    fig.update_traces(hovertemplate="%{x|%b %Y}<br>" + value_format + "<extra></extra>")
    if percent:
        fig.update_yaxes(ticksuffix="%", range=[0, 100])
    return fig


def overview_view(selected, monthly, period):
    latest = selected.iloc[-1]
    prior = monthly[monthly.month < latest.month]
    st.caption(f"KPIs for {latest.month:%B %Y} · Changes versus the previous calendar month")
    cards = []
    record_colors = ("#00F957", "#0066FF", "#FFFF00", "#FF0033")
    for (key, (label, formatter)), tone in zip(list(METRICS.items())[:4], record_colors):
        baseline = prior.iloc[-1][key] if not prior.empty else 0
        change = 100 * (latest[key] / baseline - 1) if baseline else None
        if change is None:
            delta, direction = "No previous month", "neutral"
        elif change > 0:
            delta, direction = f"Up {change:.1f}% vs prior month", "up"
        elif change < 0:
            delta, direction = f"Down {abs(change):.1f}% vs prior month", "down"
        else:
            delta, direction = "0.0% vs prior month", "neutral"

        cards.append(
            f'<article class="record-kpi" style="--record-tone:{tone}">'
            '<span class="record-deck" aria-hidden="true">'
            '<span class="record-disc"></span><span class="record-arm"></span></span>'
            f'<h3>{escape(label)}</h3><strong>{escape(formatter(latest[key]))}</strong>'
            f'<p class="record-change {direction}">{escape(delta)}</p></article>'
        )
    st.markdown('<div class="record-grid">' + "".join(cards) + '</div>', unsafe_allow_html=True)

    left, right = st.columns(2)
    with left:
        chart("Cash collections", trend(selected, "collected_inr", area=True, currency=True),
              currency=True, y_axis="Cash collected (INR)",
              data=selected[["month", "collected_inr"]].rename(columns={"month": "Month", "collected_inr": "Cash collected (INR)"}),
              caption="Monthly cash received after discounts and payment failures.")
    with right:
        chart("Active listeners", trend(selected, "active_users"),
              y_axis="Unique listeners",
              data=selected[["month", "active_users"]].rename(columns={"month": "Month", "active_users": "Active listeners"}),
              caption="Unique users who recorded listening activity each month.")

    left, right = st.columns(2)
    with left:
        if period[0] == period[1]:
            st.info("Select at least two months to compare opening and closing collections.")
        else:
            bridge = evidence("bridge", *period).table
            amounts = [selected.iloc[0].collected_inr, *bridge.change_inr.iloc[:3], 0]
            fig = go.Figure(go.Waterfall(
                x=[f"{selected.month.iloc[0]:%b} cash", "List value", "Discounts",
                   "Failed charges", f"{latest.month:%b} cash"],
                measure=["absolute", "relative", "relative", "relative", "total"],
                y=amounts, increasing=dict(marker_color=GREEN),
                decreasing=dict(marker_color=RED), totals=dict(marker_color=BLUE),
                connector=dict(line=dict(color="#526b62")),
                customdata=[*amounts[:4], latest.collected_inr],
                text=[
                    f"{amounts[0] / 1000:.1f}k",
                    *(f"{value / 1000:+.1f}k" for value in amounts[1:4]),
                    f"{latest.collected_inr / 1000:.1f}k",
                ],
                textposition="outside",
                hovertemplate="%{x}<br>₹%{customdata:,.2f}<extra></extra>",
            ))
            chart("Collections bridge", fig, currency=True, data=bridge,
                  caption="List value, discounts and failed charges reconcile the change in cash.")
    with right:
        st.markdown("**Month-over-month flags**")
        threshold = st.slider("Minimum absolute change (%)", 5, 100, 15)
        flags = anomalies(monthly, threshold)
        flags = flags[flags.month.dt.strftime(MONTH_FORMAT).between(*period)].copy()
        if flags.empty:
            st.info("No changes meet this threshold in the selected months.")
        else:
            flags["metric"] = flags.metric.map(lambda key: METRICS[key][0])
            flags["month"] = flags.month.dt.strftime("%b %Y")
            st.dataframe(flags.rename(columns={"month": "Month", "metric": "Metric", "change_pct": "Change"}),
                         column_config={"Change": st.column_config.NumberColumn(format="%+.2f%%")},
                         hide_index=True, width="stretch")
        st.caption("Metrics with a zero or missing prior-month value are skipped.")


def billing_view(selected, period):
    plans = evidence("plans", *period).table.assign(plan=lambda rows: rows.plan_id.str.title())
    failures = evidence("failures", *period).table.assign(
        charge=lambda rows: rows.status.map({"failed_first": "First charge", "failed_renewal": "Renewal"}))
    promos = evidence("promotions", *period).table
    promos = promos[promos.discount_inr > 0].assign(
        offer=lambda rows: rows.promotion.str.replace("_", " ").str.title())
    left, right = st.columns(2)
    with left:
        fig = px.pie(plans, names="plan", values="collected_inr", hole=.65, color_discrete_sequence=PALETTE, color="plan",
                     color_discrete_map={"Solo": GREEN, "Household": BLUE, "Student": GOLD})
        fig.update_traces(textinfo="label+percent", textposition="inside", hovertemplate="%{label}<br>₹%{value:,.2f}<extra></extra>")
        chart("Cash share by plan", fig, data=plans[["plan", "bills", "collected_inr"]], caption="Share of total cash in the filtered period.")
    with right:
        chart("Cash per paying subscription", trend(selected, "arppu_inr", currency=True), currency=True,
              data=selected[["month", "arppu_inr"]].rename(columns={"month": "Month", "arppu_inr": "Cash per paying subscription (INR)"}),
              caption="Monthly cash divided by successfully paid subscriptions.")
    left, right = st.columns(2)
    with left:
        fig = px.bar(failures, x="charge", y="uncollected_inr", custom_data=["attempts"],
                     color_discrete_sequence=[RED])
        fig.update_traces(hovertemplate="%{x}<br>₹%{y:,.2f} uncollected<br>%{customdata[0]:,} attempts<extra></extra>")
        chart("Value of failed payments", fig, currency=True, data=failures[["charge", "attempts", "uncollected_inr"]], caption="Uncollected amount after discounts.")
    with right:
        fig = px.bar(promos, x="offer", y="discount_inr", custom_data=["bills"], color_discrete_sequence=[GOLD])
        fig.update_traces(hovertemplate="%{x}<br>₹%{y:,.2f} discounted<br>%{customdata[0]:,} bills<extra></extra>")
        chart("Discounts by promotion", fig, currency=True, data=promos[["offer", "bills", "discount_inr"]], caption="Total discounts applied to bills, including failed charges.")
    left, right = st.columns(2)
    with left:
        payment = selected.assign(
            success_pct=lambda rows: 100 * rows.paying_subscriptions / rows.billed_subscriptions
        )
        chart("Payment success rate", trend(payment, "success_pct", percent=True),
              data=payment[["month", "billed_subscriptions", "paying_subscriptions", "success_pct"]].round({"success_pct": 2}),
              caption="Successfully paid bills as a share of attempted bills each month.")
    with right:
        chart("Unpaid value from failed renewals", trend(selected, "failed_renewal_inr", currency=True),
              data=selected[["month", "failed_renewal_inr"]].rename(columns={"month": "Month", "failed_renewal_inr": "Unpaid renewals (INR)"}),
              currency=True, caption="Monthly renewal amounts due after discounts.")
    with st.expander("Plan totals"):
        st.dataframe(plans[["plan", "bills", "collected_inr"]], hide_index=True, width="stretch",
                     column_config={"plan": "Plan", "bills": "Billed subscriptions",
                                    "collected_inr": st.column_config.NumberColumn("Cash collected", format="₹%.2f")})


def audience_view(selected, period):
    trials = evidence("trials", *period).table
    cancels = evidence("cancellations", *period).table
    switches = evidence("switches", *period).table
    left, right = st.columns(2)
    with left:
        chart("Trial conversion rate", trend(trials, "conversion_pct", percent=True), data=trials,
              caption="Conversions divided by eligible trials. Months with no eligible trials are blank.")
    with right:
        events = trials.rename(columns={"new_trials": "New trials", "conversions": "Conversions"})
        fig = px.bar(events, x="month", y=["New trials", "Conversions"],
                     barmode="group", color_discrete_sequence=PALETTE)
        fig.update_xaxes(tickvals=events.month, tickformat="%b")
        chart("Trial starts and conversions", fig, data=events[["month", "New trials", "Conversions"]], caption="Event counts by month. Conversions can come from earlier trial starts.")
    left, right = st.columns(2)
    with left:
        fig = px.bar(cancels, x="month", y="cancellations", color_discrete_sequence=[RED])
        fig.update_xaxes(tickvals=selected.month, tickformat="%b")
        chart("Subscription cancellations", fig, data=cancels, caption="Monthly cancellation events.")
    with right:
        if switches.empty:
            st.info("No plan switches in the selected months.")
        else:
            switches = switches.assign(route=switches.old_plan.str.title() + " → " + switches.new_plan.str.title())
            fig = px.bar(switches, x="switches", y="route", orientation="h", color_discrete_sequence=[BLUE])
            chart("Plan switches", fig, data=switches[["route", "switches"]], caption="Recorded plan changes by origin and destination.")
    chart("Listening minutes", trend(selected, "minutes", area=True), data=selected[["month", "minutes"]], caption="Total minutes streamed by month.")


def show_dashboard(monthly):
    options = monthly.month.dt.strftime(MONTH_FORMAT).tolist()
    st.subheader("Performance dashboard")
    with st.container(border=True, key="reporting-period"):
        controls, export = st.columns([4, 1], gap="medium", vertical_alignment="top")
        with controls:
            preset = st.segmented_control(
                "Reporting period", ["Full period", "Quarter 1", "Quarter 2", "Custom months"],
                default="Full period", help="Quarter 1 covers January through March. Quarter 2 covers April through June.",
            )
            periods = {"Full period": (options[0], options[-1]),
                       "Quarter 1": (options[0], options[2]), "Quarter 2": (options[3], options[-1])}
            if preset == "Custom months":
                period = st.select_slider(
                    "First and last month", options=options,
                    value=st.session_state.get("saved-month-range", (options[0], options[-1])),
                    format_func=lambda month: pd.Timestamp(month).strftime("%b"),
                    help="Use the arrow keys on either handle to move exactly one month. Both endpoints are included.",
                )
                st.session_state["saved-month-range"] = period
            else:
                period = periods[preset or "Full period"]
            window = pd.Timestamp(period[0]).strftime("%b %Y")
            if period[0] != period[1]:
                window += f" to {pd.Timestamp(period[1]):%b %Y}"
            st.caption(f"Showing {window} · includes both endpoints")
        selected = monthly[monthly.month.dt.strftime(MONTH_FORMAT).between(*period)]
        export.download_button("Export monthly CSV", selected.to_csv(index=False).encode(),
                               f"subscription-metrics-{period[0]}-to-{period[1]}.csv",
                               mime="text/csv", width="stretch")
    view = st.segmented_control("Dashboard view", ["Overview", "Revenue & billing", "Audience & retention"],
                                default="Overview", selection_mode="single", label_visibility="collapsed")
    if view == "Revenue & billing":
        billing_view(selected, period)
    elif view == "Audience & retention":
        audience_view(selected, period)
    else:
        overview_view(selected, monthly, period)
    with st.expander("Monthly data, definitions and SQL"):
        st.markdown(
            "- **Cash collected** is the amount received after discounts and failed charges.\n"
            "- **Active listeners** counts each user with listening activity once per month.\n"
            "- **Paying subscriptions** counts paid subscription bills per month.\n"
            "- **Cash per paying subscription** divides cash collected by paid subscription bills."
        )
        st.dataframe(selected, hide_index=True, width="stretch")
        st.code(evidence("overview", *period).sql, language="sql")
