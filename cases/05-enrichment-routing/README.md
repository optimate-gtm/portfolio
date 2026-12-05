# Case 05: Enrichment-to-CRM routing

**Status:** Docs only. The design is shown here; the live build stays private.

## The problem

An enriched lead is only useful once it reaches the CRM. Writing it there is where the damage happens: a second run overwrites a rep's edits, a person who asked not to be contacted gets a record, or a token that points at the wrong account writes into a CRM nobody meant to touch.

This router takes one enriched lead and writes it only when four independent checks pass. It fills blanks and never overwrites a value that is already there.

## The flow

```mermaid
flowchart TD
  L["Enriched lead"] --> C1{"Check 1<br/>Valid email and<br/>not on do-not-contact list?"}
  DNC[("Do-not-contact table")] --> C1
  C1 -- "no" --> STOP["Stop: nothing written"]
  C1 -- "yes" --> C2{"Check 2<br/>Portal guard:<br/>is this the expected CRM account?"}
  C2 -- "no" --> ERR["Error: refuse to write"]
  C2 -- "yes" --> LOOK["Read-only lookup<br/>for an existing contact"]
  LOOK --> FILL["Fill blanks only<br/>drop any field that already has a value"]
  FILL --> C3{"Check 3<br/>Did the request ask for a real write?"}
  C3 -- "no" --> DRY["Dry run: return the decision only"]
  C3 -- "yes" --> C4{"Check 4<br/>Is writing switched on in the workflow?"}
  C4 -- "no" --> OFF["Writes disabled: return the decision only"]
  C4 -- "yes" --> CRM[("CRM: upsert by email")]
```

The lead is also normalized and scored before the checks, with fixed rules. The score and owner travel with the record; they do not decide whether it is written.

## The four checks

1. **The lead is allowed.** The email is well formed, and neither the address nor its domain is on the do-not-contact table. Matching is exact on the address or on the domain, ignoring case and spaces. A similar domain does not match.
2. **The account is the right one.** Before any other CRM call, on every run including dry runs, the router asks the CRM which account the credential opens and compares the answer to the expected one. A label on a token says nothing about the account behind it; the API answer does.
3. **The request asks for a write.** The caller must say the run is not a dry run. If the flag is missing, the run is a dry run.
4. **The workflow allows a write.** A separate switch inside the workflow must be on. It is turned on for one record and turned off again afterward.

Checks 3 and 4 are set in different places, the request and the workflow, so one stray request cannot write.

## What fails closed

- A mismatched account stops the run with an error before anything is read or written.
- A failed read of the do-not-contact table stops the run before any CRM call. An empty table passes; a missing or broken one does not.
- A lookup error other than "contact not found" blocks the write.
- A missing expected-account value blocks the write.
- The decision order is blocked, then dry run, then writes disabled, then write, so the safest outcome wins whenever two conditions apply.

## Fill blanks only

Before the write gate, a read-only lookup fetches any contact with the same email. Every property that already has a value is dropped from the write. The response lists the names of the skipped fields, never their values.

The cost is that an enriched lead cannot refresh a stale value on an existing contact. That needs a separate, deliberate update path.

## Result

Built, dry run clean, one write read back. Inactive.

- The do-not-contact rules were exercised on fake data: exact address, domain, case and spacing variants, a similar domain that correctly did not match, and a broken table that correctly stopped the run.
- One real record was written once and read back. All 14 properties matched what was sent.
- The router has not received a production call.

## Not done

- No automated test suite for this router yet. The demo router in [case 03](../03-n8n-routing/README.md) has its own automated tests.
- One fixed owner. A client team would need a routing rule such as round-robin or territory.
- The do-not-contact list is loaded by hand. A client build would read it from the CRM.
