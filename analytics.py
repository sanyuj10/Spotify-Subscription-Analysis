"""Approved analytical SQL, bounded read-only execution and what-if calculations."""
from dataclasses import dataclass
import re

import duckdb
import sqlglot
from sqlglot import exp

from generate import DB

MONTH_RE = re.compile(r"2025-0[1-6]")
CHARTS = {
    "overview": ("month", "collected_inr", "line"),
    "bridge": ("component", "change_inr", "bar"),
    "plans": ("plan_id", "collected_inr", "bar"),
    "failures": ("status", "attempts", "bar"),
    "promotions": ("promotion", "discount_inr", "bar"),
    "trials": ("month", "conversion_pct", "line"),
    "switches": ("old_plan", "switches", "bar"),
    "activity": ("month", "active_users", "line"),
    "arppu": ("month", "arppu_inr", "line"),
    "cancellations": ("month", "cancellations", "bar"),
}
QUESTIONS = {
    "overview": "Why did subscription revenue drop in March even though active users increased?",
    "bridge": "Which accounting components explain the March revenue change versus February?",
    "plans": "Which plans collected the most in March?",
    "failures": "How much did failed renewals cost in March?",
    "promotions": "What discounts were applied in March?",
    "trials": "How did monthly trial conversion change from February to March?",
    "switches": "How many household subscriptions switched plans in March?",
    "activity": "How many unique listeners were active each month?",
    "arppu": "What was March revenue per paying subscription?",
    "cancellations": "How many subscriptions cancelled each month?",
}

MONTHLY = """
WITH months AS (SELECT DISTINCT month FROM subscription_months),
billing AS (
    SELECT month, SUM(collected_paise) / 100.0 AS collected_inr,
           SUM(list_paise) / 100.0 AS gross_inr,
           SUM(discount_paise) / 100.0 AS discounts_inr,
           SUM(CASE WHEN status='paid' THEN discount_paise ELSE 0 END) / 100.0 AS paid_discounts_inr,
           SUM(due_paise - collected_paise) / 100.0 AS failures_inr,
           SUM(CASE WHEN status='failed_renewal' THEN due_paise ELSE 0 END) / 100.0 AS failed_renewal_inr,
           COUNT(*) FILTER (WHERE status='paid') AS paying_subscriptions,
           COUNT(*) AS billed_subscriptions
    FROM payments GROUP BY month
),
activity AS (
    SELECT month, COUNT(DISTINCT user_id) AS active_users, SUM(minutes) AS minutes
    FROM listening_activity GROUP BY month
)
SELECT months.month, billing.* EXCLUDE (month), activity.* EXCLUDE (month),
       ROUND(collected_inr / NULLIF(paying_subscriptions, 0), 2) AS arppu_inr
FROM months LEFT JOIN billing USING (month) LEFT JOIN activity USING (month)
"""


@dataclass(frozen=True)
class Evidence:
    metric: str
    start: str
    end: str
    sql: str
    table: object


def query_sql(metric, start, end):
    if metric not in CHARTS or not MONTH_RE.fullmatch(start) or not MONTH_RE.fullmatch(end) or start > end:
        raise ValueError("Choose a supported metric and a date range within January–June 2025.")
    window = f"month BETWEEN DATE '{start}-01' AND DATE '{end}-01'"
    if metric in {"overview", "arppu", "activity"}:
        return f"SELECT * FROM ({MONTHLY}) AS monthly WHERE {window} ORDER BY month"
    if metric == "bridge":
        if start == end:
            raise ValueError("A revenue bridge requires two distinct months.")
        return f"""
WITH endpoints AS ({MONTHLY}),
delta AS (
    SELECT SUM(CASE WHEN month = DATE '{end}-01' THEN gross_inr ELSE -gross_inr END) AS gross,
           SUM(CASE WHEN month = DATE '{end}-01' THEN -discounts_inr ELSE discounts_inr END) AS discount,
           SUM(CASE WHEN month = DATE '{end}-01' THEN -failures_inr ELSE failures_inr END) AS failures,
           SUM(CASE WHEN month = DATE '{end}-01' THEN collected_inr ELSE -collected_inr END) AS net
    FROM endpoints WHERE month IN (DATE '{start}-01', DATE '{end}-01')
)
SELECT 'List value of bills' AS component, ROUND(gross, 2) AS change_inr FROM delta
UNION ALL SELECT 'Discounts', ROUND(discount, 2) FROM delta
UNION ALL SELECT 'Failed charges', ROUND(failures, 2) FROM delta
UNION ALL SELECT 'Net cash change', ROUND(net, 2) FROM delta
"""
    if metric == "plans":
        return f"""SELECT plan_id, COUNT(*) AS bills, SUM(collected_paise)/100.0 AS collected_inr
FROM payments WHERE {window} GROUP BY plan_id ORDER BY collected_inr DESC, plan_id"""
    if metric == "failures":
        return f"""SELECT status, COUNT(*) AS attempts, SUM(due_paise-collected_paise)/100.0 AS uncollected_inr
FROM payments WHERE {window} AND status <> 'paid' GROUP BY status ORDER BY status"""
    if metric == "promotions":
        return f"""SELECT COALESCE(promotion_id, 'none') AS promotion, COUNT(*) AS bills,
SUM(discount_paise)/100.0 AS discount_inr
FROM payments WHERE {window} GROUP BY 1 ORDER BY 1"""
    if metric == "trials":
        return f"""
WITH eligible AS (
    SELECT month, COUNT(*) AS eligible_trials FROM subscription_months AS current
    WHERE plan_id IS NOT NULL AND (subscription_id, month - INTERVAL 1 MONTH) IN
      (SELECT subscription_id, month FROM subscription_months WHERE state = 'trial')
    GROUP BY month
), events AS (
    SELECT month, COUNT(*) FILTER (WHERE event_type='trial_convert') AS conversions,
           COUNT(*) FILTER (WHERE event_type='trial_start') AS new_trials
    FROM subscription_events GROUP BY month
)
SELECT month, COALESCE(eligible_trials, 0) AS eligible_trials, conversions, new_trials,
ROUND(100.0 * conversions / NULLIF(eligible_trials, 0), 2) AS conversion_pct
FROM events LEFT JOIN eligible USING (month) WHERE {window} ORDER BY month
"""
    if metric == "switches":
        return f"""SELECT old_plan, new_plan, COUNT(*) AS switches FROM subscription_events
WHERE {window} AND event_type='switch' GROUP BY 1, 2 ORDER BY 1, 2"""
    return f"""SELECT month, COUNT(*) FILTER (WHERE event_type='cancel') AS cancellations
FROM subscription_events WHERE {window} GROUP BY month ORDER BY month"""


def execute(metric, start, end, db=DB, *, candidate_sql=None):
    approved_sql = query_sql(metric, start, end)
    sql = approved_sql if candidate_sql is None else candidate_sql
    if sql != approved_sql:
        raise ValueError("Only an approved analytical query can run.")
    trees = sqlglot.parse(sql, read="duckdb")
    if len(trees) != 1 or not isinstance(trees[0], (exp.Select, exp.Union)):
        raise ValueError("Expected one read-only analytical query.")
    if any(trees[0].find(kind) for kind in (exp.DDL, exp.DML, exp.Command, exp.Into)):
        raise ValueError("Only read-only queries are permitted.")
    with duckdb.connect(str(db), read_only=True, config={"enable_external_access": "false", "threads": "2"}) as conn:
        table = conn.execute(f"SELECT * FROM ({sql}) AS result LIMIT 200").df()
    return Evidence(metric, start, end, sql.strip(), table)


def march_evidence(db=DB):
    return [
        execute("overview", "2025-02", "2025-03", db),
        execute("bridge", "2025-02", "2025-03", db),
        execute("trials", "2025-02", "2025-03", db),
        execute("switches", "2025-03", "2025-03", db),
    ]


def anomalies(monthly, threshold=10.0):
    changes = monthly.set_index("month")[["collected_inr", "active_users", "failed_renewal_inr"]]
    change_pct = (changes / changes.shift(1).replace(0, float("nan")) - 1) * 100
    flags = change_pct.where(change_pct.abs() >= threshold).stack().rename("change_pct").reset_index()
    return flags.rename(columns={"level_1": "metric"}).round({"change_pct": 2})


SCENARIO_INPUTS = {
    "Recover failed renewals": "failed_renewal_inr",
    "Reduce discounts on paid bills": "paid_discounts_inr",
}


def what_if(month_row, percent, scenario="Recover failed renewals"):
    if not 0 <= percent <= 100:
        raise ValueError("Scenario adjustment must be between 0% and 100%.")
    uplift = round(float(month_row[SCENARIO_INPUTS[scenario]]) * percent / 100, 2)
    return uplift, round(float(month_row["collected_inr"]) + uplift, 2)
