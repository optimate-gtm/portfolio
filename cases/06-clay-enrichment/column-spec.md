# Column-by-column spec

Table: one row per person. Created by importing a CSV (Clay home, Import data, Import CSV, new blank table).

| # | Column | Type | Source | Notes |
|---|---|---|---|---|
| 1 | first_name | text | CSV | |
| 2 | last_name | text | CSV | |
| 3 | full_name | text | CSV | Mapped to the waterfall's Full Name input |
| 4 | title | text | CSV | Not used by the waterfall |
| 5 | company | text | CSV | Not mapped in this run (optional Company Name input) |
| 6 | domain | text | CSV | Mapped to Company Domain |
| 7 | apollo_email | text | CSV, from a separate Apollo step | Auto-mapped by Clay to the "Personal Email" input; its effect on results was not tested |
| 8 | apollo_email_status | text | CSV | verified, extrapolated or unavailable |
| 9 | Work Email | waterfall | Clay | See below |
| 10 to 31 | Find work email and Validate columns | per provider | Clay | One find column and one validation column for each of the 11 providers, 22 in total; shown because "Hide provider columns" is off |
| 32 | Work Email Data Provider | text | Clay | Name of the provider that returned the accepted email, or "None found" |
| 33 | Work Email | email | Clay | The final email |

A separate "Enrich company" column (0.5 credits per row) was used only in the 3-row test.

## Waterfall settings
- Optimized for: Work Email (Clay's default version of the waterfall)
- Providers configured: 11 of 11, in this order: Findymail, Hunter, Prospeo, Kitt, Datagma, Wiza, Icypeas, Enrow, Dropcontact, LeadMagic, SMARTe
- Include infer-email as first step: off
- Validation provider: Findymail (about 0.1 credit per check); strategy Conservative; continue on validation errors: off
- Output name of successful provider: on
- Hide provider columns: off
- Threshold for duplicate results: 0
- Reuse saved data from Audiences: disabled
- Auto-run: on; run condition: none; shorten oversized outputs: on

Screenshots: `screenshots/01` to `05` show the panels. They contain column names only, no data.

## Behavior seen in the run
- Once a provider returns a valid email, later providers show "Run condition not met" and do not run.
- A candidate that failed validation moved the row to the next provider.
- A "found" result from a later provider on a different domain than the input domain still validates; check the domain before use.
- The cost estimate in the save menu assumes the waterfall may go deeper than it does.
