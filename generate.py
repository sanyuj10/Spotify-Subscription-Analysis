"""Rebuild the generated India case study dataset with a fixed seed."""
from pathlib import Path
import os
import tempfile

import duckdb
from faker import Faker
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
DB = ROOT / "data" / "india.duckdb"
MONTHS = pd.date_range("2025-01-01", periods=6, freq="MS")
SEED = 42

# Invented plan names, prices and billing rules. Amounts use integer paise.
PLANS = {
    "solo": ("Solo", 15_000, 1),
    "student": ("Student", 7_000, 1),
    "household": ("Household", 24_000, 4),
}
COLUMNS = {
    "users": "user_id city signup_month",
    "plans": "plan_id plan_name list_paise max_members",
    "subscriptions": "subscription_id owner_id started_at",
    "subscription_events": "subscription_id month event_type old_plan new_plan",
    "payments": "subscription_id month plan_id promotion_id list_paise discount_paise due_paise collected_paise status",
    "listening_activity": "user_id month minutes",
    "promotions": "promotion_id discount_pct",
    "plan_members": "subscription_id user_id month role",
    "subscription_months": "subscription_id month plan_id state",
}


def build(destination=DB):
    rng = np.random.default_rng(SEED)
    fake = Faker("en_IN")
    fake.seed_instance(SEED)
    rows = {table: [] for table in COLUMNS}
    rows["plans"] = [(key, *values) for key, values in PLANS.items()]
    rows["promotions"] = [("standard", 10), ("march_offer", 35)]
    for owner in range(1, 1601):
        signup = int(rng.choice(6, p=[.53, .09, .18, .07, .07, .06]))
        plan = str(rng.choice(list(PLANS), p=[.58, .17, .25]))
        ever_paid = False
        trial = rng.random() < (.10 if signup == 0 else .75)
        member_ids = [owner * 10_000 + slot for slot in range(1, 4)]
        rows["users"].append((owner, fake.city(), MONTHS[signup]))
        for member in member_ids:
            rows["users"].append((member, fake.city(), MONTHS[signup]))
        rows["subscriptions"].append((owner, owner, MONTHS[signup]))

        for idx in range(signup, len(MONTHS)):
            month = MONTHS[idx]
            march = idx == 2
            old_plan = plan
            if idx > signup and rng.random() < .018:
                rows["subscription_events"].append((owner, month, "cancel", plan, None))
                break
            if idx > signup and plan == "household" and rng.random() < (.29 if march else .025):
                plan = "solo"
                rows["subscription_events"].append((owner, month, "switch", old_plan, plan))
            state = "billed"
            if trial:
                if idx == signup:
                    rows["subscription_events"].append((owner, month, "trial_start", None, plan))
                    state = "trial"
                elif rng.random() < (.23 if march else .66):
                    rows["subscription_events"].append((owner, month, "trial_convert", plan, plan))
                    trial = False
                else:
                    state = "trial"
            rows["subscription_months"].append((owner, month, plan, state))
            if state == "billed":
                if not ever_paid and idx == signup:
                    rows["subscription_events"].append((owner, month, "direct_start", None, plan))
                list_price = PLANS[plan][1]
                offer = rng.random() < (.40 if march else .08)
                pct = (35 if march else 10) if offer else 0
                discount = list_price * pct // 100
                due = list_price - discount
                failed = rng.random() < (.18 if march else .037)
                status = ("failed_renewal" if ever_paid else "failed_first") if failed else "paid"
                promo = ("march_offer" if march else "standard") if offer else None
                rows["payments"].append(
                    (owner, month, plan, promo, list_price, discount, due, 0 if failed else due, status)
                )
                ever_paid = ever_paid or not failed
            members = [owner]
            if plan == "household":
                members += member_ids[:1 + owner % 3]
            for member in members:
                rows["plan_members"].append((owner, member, month, "owner" if member == owner else "member"))
                if rng.random() < (.92 if march else .79):
                    minutes = max(1, int(rng.lognormal(4.7 if state == "trial" else 5.2, .75)))
                    rows["listening_activity"].append((member, month, minutes))

    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as temp:
        staging = Path(temp) / destination.name
        with duckdb.connect(str(staging)) as connection:
            for name, columns in COLUMNS.items():
                frame = pd.DataFrame(rows[name], columns=columns.split())
                for column in ("month", "signup_month", "started_at"):
                    if column in frame:
                        frame[column] = frame[column].dt.date
                connection.register("source_rows", frame)
                connection.execute(f"CREATE TABLE {name} AS SELECT * FROM source_rows")
                connection.unregister("source_rows")
        os.replace(staging, destination)


if __name__ == "__main__":
    build()
    print(DB)
