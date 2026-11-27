# Phase 2E — Metric source matrix

This matrix is the source of truth for Phase 2E calculations. Metrics are computed by shared analytics services; dashboard, reports and goals consume the same results. No metric is inferred from `Goal.current_value`, hardcoded seed data or external sources.

## Period and availability rules

- All event/count metrics use `[start_utc, end_utc)` derived from the authenticated user’s IANA timezone and inclusive local dates.
- Current-state metrics (`pipeline_value`, `weighted_pipeline`, active/overdue tasks) are snapshots at request time and are labelled accordingly.
- Historical metrics use `OpportunityHistory`/`Activity` timestamps; no transition is invented when no history exists.
- A missing source table does not make a metric unavailable. A supported metric with zero records returns `0`. Ratio metrics return `unavailable` when their documented denominator is zero or their required source is missing (for example mixed currencies or incomplete history).
- All queries are workspace-scoped and exclude archived parents unless explicitly calculating history.

## Metric definitions

| Metric key | Exact definition | Source entity / field or event | Date attribution | Counting / deduplication | Workspace / owner | Value type |
|---|---|---|---|---|---|---|
| `new_leads` | Leads created in the period | `Lead.created_at` | UTC creation timestamp | Count distinct `Lead.id` | Workspace; optional owner filter | count |
| `qualified_leads` | Leads whose linked opportunity has a stage/outcome history event to Discovery or a later non-outcome/outcome stage in the period | `OpportunityHistory` to_stage in `Discovery`, `Qualification`, `In Discussion`, `Proposal Sent`, `Pilot/Test`, `Won`, `Lost` | `OpportunityHistory.occurred_at` | Count distinct linked `Lead.id` | Workspace; optional owner | count |
| `contacted_leads` | Leads with any outbound activity | `Activity.activity_type` in `Connection Request`, `LinkedIn Message`, `Email Sent` | First matching `activity_date` | Count distinct `Lead.id` | Workspace; optional owner | count |
| `outreach_activities` | Outbound outreach activity events | Same as `contacted_leads` | `activity_date` | Count distinct `Activity.id` | Workspace; optional owner | count |
| `replies` | Reply activity events | `LinkedIn Reply`, `Email Reply` | `activity_date` | Count distinct `Activity.id` | Workspace; optional owner | count |
| `intro_meetings` | Introductory meeting activity events | `Activity.activity_type = Meeting` | `activity_date` | Count distinct `Activity.id` | Workspace; optional owner | count |
| `proposals` | Opportunities entering `Proposal Sent` | `OpportunityHistory.to_stage = Proposal Sent` | `occurred_at` | Count distinct history event IDs (idempotency prevents duplicate transitions) | Workspace; optional owner | count |
| `test_projects` | Opportunities entering `Pilot/Test` | `OpportunityHistory.to_stage = Pilot/Test` | `occurred_at` | Count distinct history event IDs | Workspace; optional owner | count |
| `won_opportunities` | Won outcomes | `OpportunityHistory.event_type = outcome AND to_status = Won` | `occurred_at` (outcome timestamp) | Count distinct history event IDs | Workspace; optional owner | count |
| `lost_opportunities` | Lost outcomes | Same, `to_status = Lost` | `occurred_at` | Count distinct history event IDs | Workspace; optional owner | count |
| `won_value` | Won opportunity value by currency | `Opportunity.estimated_value`, `Opportunity.currency` | Outcome `occurred_at` | Sum only within each currency; never mix currencies | Workspace; optional owner | amount by currency; not recognized revenue |
| `pipeline_value` | Active opportunity value by currency | `status = Active`, non-null `estimated_value` | Current snapshot, no period attribution | Sum per currency only | Workspace; optional owner | amount by currency |
| `weighted_pipeline` | Active weighted pipeline where probability is provided | `estimated_value × probability / 100` when both exist | Current snapshot | Sum per currency; rows missing probability excluded and counted separately | Workspace; optional owner | amount by currency |
| `new_clients` | Companies with first Won outcome in period | Company’s earliest Won outcome history event | First Won `occurred_at` | Count distinct `Company.id` where first Won is inside period | Workspace; optional owner | count |
| `follow_up_completed` | Follow-up tasks completed in period | `Task.task_type` contains `follow` and `Task.completed_at` | `completed_at` | Count distinct `Task.id` | Workspace; optional owner | count |
| `follow_up_completion_rate` | Follow-up tasks completed divided by follow-up tasks due in the same period | `completed_at` for numerator, `due_date` for denominator | Due/completion dates | Numerator distinct completed task IDs / denominator distinct due task IDs ×100; unavailable if denominator 0 | Workspace; optional owner | percent |
| `reply_rate` | Distinct leads with replies divided by distinct leads with outbound messages in the same period | Reply activity vs outbound activity in the same period | Activity dates | Distinct reply leads / distinct outbound leads ×100; unavailable if denominator 0 | Workspace; optional owner | percent |
| `lead_to_qualified` | Qualified leads divided by new leads in the same period | New-lead cohort and qualifying-history cohort | Lead creation vs qualifying history dates | Qualified leads / new leads ×100; unavailable if no new leads | Workspace; optional owner | percent |
| `qualified_to_meeting` | Leads with meetings divided by qualified leads in the same period | Meeting activities vs qualifying history | Meeting/qualifying history dates | Meeting leads / qualified leads ×100; unavailable if no qualified leads | Workspace; optional owner | percent |
| `meeting_to_proposal` | Leads with proposal history divided by leads with meetings in the same period | Proposal history vs meeting activities | Proposal/meeting dates | Proposal leads / meeting leads ×100; unavailable if no meetings | Workspace; optional owner | percent |
| `proposal_to_won` | Leads with Won outcomes divided by leads with proposal history in the same period | Won outcome vs proposal history | Outcome/proposal dates | Won leads / proposal leads ×100; unavailable if no proposals | Workspace; optional owner | percent |
| `overdue_opportunities` | Active opportunities with expected close date in the past | `expected_close_date`, `status` | Current snapshot | Count distinct `Opportunity.id` | Workspace; optional owner | count |
| `upcoming_close_opportunities` | Active opportunities with expected close date in the next 14 days | `expected_close_date`, `status` | Current snapshot | Count distinct `Opportunity.id` | Workspace; optional owner | count |
| `inactive_opportunities` | Active opportunities with no recorded activity in the last 30 days (or no activity at all) | Latest `Activity.activity_date` linked to opportunity, or missing activity | Latest activity date or missing | Count distinct active `Opportunity.id` | Workspace; optional owner | count |
| `stage_entries` | History events entering each stage | `OpportunityHistory.to_stage`, `occurred_at` | `occurred_at` | Count event IDs per stage | Workspace; optional owner | counts per stage |
| `average_time_in_stage` | Average elapsed time from a stage’s entry to its next stage transition | Consecutive non-legacy history events | `occurred_at` of consecutive events | Average positive elapsed seconds per stage; legacy snapshots excluded | Workspace; optional owner | seconds per stage |
| `average_time_to_close` | Average time from opportunity creation to Won/Lost outcome | `Opportunity.created_at` → outcome `occurred_at` | Creation and outcome dates | Average positive elapsed seconds for outcomes in period | Workspace; optional owner | seconds |
| `history_quality` | Legacy snapshot and history coverage counts | `OpportunityHistory.event_type` | Migration/current request | Count legacy snapshots vs actual transition events; no invented history | Workspace | counts and explicit incomplete-history flag |

## Goal calculation rules

- A goal is never evaluated against the report period selected elsewhere. Its actual value is calculated over its own current `Weekly`, `Monthly`, `Quarterly`, `Annual` or `Custom` period. Workspace goals use the whole workspace; individual goals apply the goal owner's owner filter to the same metric definitions.
- `Goal.current_value` is legacy/manual context only. It is returned with an explicit note and is never used for `actual_value`, `progress_percentage` or completion state.
- Existing legacy goal keys are accepted through aliases (`weekly_intro_calls` → `intro_meetings`, `monthly_test_projects` → `test_projects`, `monthly_new_clients` → `new_clients`, `monthly_revenue` → `won_value`, `reply_rate`/`reply_rate_target` → `reply_rate`, `outreach_target` → `outreach_activities`). New goals must use a metric with a documented source.
- Workspace goals and individual goals have separate uniqueness: one shared goal per workspace metric, and one individual goal per owner + metric.
- Report KPI targets are shown only when the goal period matches the selected report period. A weekly target is never compared with a monthly actual.
- Goal actuals are recalculated on every request from shared analytics. No progress history or inferred backfill is written.

## Daily priorities / intelligence evidence

| Signal type | Deterministic evidence | Dedup key | Current resolution |
|---|---|---|---|
| `overdue_task` | Pending/In Progress task with `due_date < now` | `overdue_task:{task_id}` | Removed when task is completed/cancelled or due date moves forward |
| `due_today_task` | Pending/In Progress task due on the user’s local today | `due_today_task:{task_id}` | Removed when task is no longer pending or due date changes |
| `lead_followup_overdue` | `Lead.next_follow_up_at < now` | `lead_followup_overdue:{lead_id}` | Removed when follow-up date changes or lead is archived |
| `opportunity_close_overdue` | Active opportunity with `expected_close_date < now` | `opportunity_close_overdue:{opportunity_id}` | Removed when close date changes or opportunity closes |
| `opportunity_close_upcoming` | Active opportunity with expected close date within 14 days | `opportunity_close_upcoming:{opportunity_id}` | Removed when close date passes or opportunity closes |
| `opportunity_inactive` | Active opportunity with no activity in the last 30 days or no activity at all | `opportunity_inactive:{opportunity_id}` | Removed when a new activity is logged or opportunity closes |
| `opportunity_missing_data` | Active opportunity with missing value/currency/expected close date | `opportunity_missing_data:{opportunity_id}:{fields}` | Recomputed when those fields are completed |
| `relationship_without_opportunity` | Lead in Connected/In Conversation/Follow-up with no open opportunity | `relationship_without_opportunity:{lead_id}` | Removed when an active opportunity is created for the lead |
| `recent_engagement` | Account/lead/opportunity has activity in the last 14 days | `recent_engagement:{entity}:{id}` | Informational; recomputed as activity ages |
| `stage_advance` | Recent positive stage transition in last 7 days | `stage_advance:{opportunity_id}:{history_id}` | Removed when transition ages past 7 days |

Intelligence items always include type, severity, associated record, evidence, reason, timestamp, dedupe key and suggested route/action. No signal is generated from a hardcoded company name, fit score or external provider.

## Conversion and availability cautions

- Historical conversion uses cohorts within the same period only; current-state lead/opportunity lists are never mixed with historical counts.
- Ratio metrics explicitly return `unavailable` when denominator is zero. They never return a fabricated `0%`.
- `pipeline_value` and `weighted_pipeline` are snapshots, not period totals.
- `won_value` is won opportunity value, not recognized revenue and not a currency-converted amount.
- Incomplete history is reported as `history_incomplete`; it is not backfilled with assumptions.
- `BD health score` is explicitly **not calculated** in Phase 2E. Stored account health values are not averaged into a business health metric.
- Demo/sample workspaces are marked with a page-level banner on Mission Control and Reports, and report CSV exports include a `Data classification` row stating whether the workspace is sample/demonstration data or live workspace data.
