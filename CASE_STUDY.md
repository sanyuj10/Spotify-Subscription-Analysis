# Case study design

## Business story

An analyst sees March 2025 cash collections fall while active listening grows. The dashboard starts with the monthly totals. The assistant reconciles collections through billing value, discounts and unsuccessful payment attempts, then checks trial conversion and Household-to-Solo switching as diagnostic signals.

## Case study assumptions

This independent case study uses locally generated records and modeled business rules. The plan names and prices below are assumptions for the scenario. See [Spotify’s official India Premium page](https://www.spotify.com/in-en/premium/) for current plans and prices.

| Assumption | Model choice |
| --- | --- |
| Market and history | India, INR, January–June 2025, monthly snapshots |
| Plans and prices | Solo ₹150, Student ₹70, Household ₹240 per billed month; household up to four members including the owner |
| Billing | One attempt per billed subscription per month; collection occurs in the attempt month if successful; failures collect zero |
| Revenue scope | Subscription cash proxy; excludes free-tier advertising, royalties, taxes, refunds and adjustments |
| Population and listening | 1,600 modeled subscription owners, generated member identities, randomized adoption, churn and activity; Faker cities carry no business effect |
| Trials | Trials accrue listening without a bill. Eligible continuing trials may convert or remain in trial. Conversion triggers billing in the same month |
| Baseline | Renewal/first-charge failure probability 3.7%; promotional probability 8% with 10% off; Household-to-Solo switch probability 2.5%; continuing trial conversion probability 66% |
| March scenario | Failure probability 18%; promotion probability 40% with 35% off; eligible household switch probability 29%; continuing trial conversion probability 23%; elevated signups and listening probability |
| Timing and overlap | Switches happen before billing, promotions reduce amounts due, trial and household listeners can lift engagement without adding paid subscriptions |
| Historical boundaries | The first month seeds the population. A failure before an account ever paid is classified as a first-charge failure |

## Metric definitions

| Metric | Calculation |
| --- | --- |
| Collected subscription revenue | Sum of successful amounts collected, divided by 100 paise per INR. This is a cash collections proxy |
| Active listeners | Distinct user IDs with positive listening minutes during a calendar month, including trials and household members |
| Paying subscriptions | Count of successful subscription bills during the month. One bill per subscription-month |
| Revenue per paying subscription | Cash collected / paying subscriptions, rounded to two decimals |
| Discounts | List amount minus discounted due amount across all issued bills, including failed bills |
| Failure loss | Amount due after discounts minus collected amount; failures are split by whether the account previously paid |
| Trial conversion rate | Conversions / accounts that were on trial last month and still appear this month. A cancellation before the current snapshot is excluded. Undefined when denominator is zero |
| Plan switches and cancellations | Counts of the corresponding transition events |
| Cash bridge | End minus start on list bill value, minus the change in discounts, minus the change in failed charges |
| Anomaly flag | Absolute percentage change versus previous month ≥ threshold. A zero or absent prior baseline produces no flag |
| What-if | Recover a percentage of discounted failed renewal value, or reduce a percentage of discounts on successfully paid bills. The scenarios are independent and assume no change in behavior |

## Data model

| Table | Grain / logical key | Contents |
| --- | --- | --- |
| users | user_id | Assigned city and signup month |
| plans | plan_id | Plan assumptions, list price in paise and capacity |
| subscriptions | subscription_id | Owner ID and starting month |
| subscription_events | subscription_id + month + event_type | Start, switch, conversion and cancellation events with plan references |
| subscription_months | subscription_id + month | Current plan and trial/billed state when present |
| payments | subscription_id + month | Plan, promotion, list amount, discount, due, cash, outcome |
| promotions | promotion_id | Percentage discount definition |
| plan_members | subscription_id + user_id + month | Owner/member assignment |
| listening_activity | user_id + month | Positive listening minutes recorded in the case study |

Months are first-of-month dates. Join subscriptions to account-level tables by subscription ID. When analyzing a monthly plan snapshot alongside payments or members, also join on month. Aggregate listening and billing separately at the month grain before joining to avoid multiplying payments by member count.

## Ten demo questions

1. Why did subscription revenue drop in March even though active users increased?
2. Which accounting components explain the March revenue change versus February?
3. Which plans collected the most in March?
4. How much did failed renewals cost in March?
5. What discounts were applied in March?
6. How did monthly trial conversion change from February to March?
7. How many household subscriptions switched plans in March?
8. How many unique listeners were active each month?
9. What was March revenue per paying subscription?
10. How many subscriptions cancelled each month?
