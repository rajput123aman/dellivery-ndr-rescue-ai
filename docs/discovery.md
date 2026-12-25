# Dellivery NDR Rescue AI — discovery

## Sources

Pilot pack v1.1, client brief, kickoff transcript, 2,000 NDR events and 300 sample conversations. TMS sandbox API documentation was supplied with the brief. Findings below describe the pilot data, not production estimates.

## Problem and users

The last-mile team reports 18% first-attempt COD failure, approximately 35% customer reach and ₹150–200 in two-way freight per RTO. The desk has 40 staff and currently works from a spreadsheet. Customers need a short conversation in their preferred language. The desk needs the transcript, outcome, shipment history and a way to take over.

## Pilot evidence

| NDR reason | Events |
| --- | ---: |
| Customer not reachable | 757 |
| Address issue | 462 |
| Future delivery requested | 270 |
| Customer refused | 266 |
| COD not ready | 245 |

All 2,000 records are COD. The 300 conversations include 94 English, 88 Hinglish, 69 Hindi and 49 Tamil examples. Gold outcomes include reattempt, address update, prepaid, RTO, opt-out, no reply and cases requiring a careful close or handoff.

## Decision flow

1. Poll the open NDR feed and start a local chat once per new NDR.
2. Collect a valid date and slot, corrected address with landmark and serviceable PIN, or explicit prepaid/RTO intent.
3. Ask for confirmation before a TMS write. Reattempt dates use IST, today through three days ahead, excluding Sundays.
4. Record the action and timeline. A scheduled or updated shipment is a recovery action. A rescue is counted only when delivery is confirmed.
5. After 45 minutes without a reply, send one reminder and hand the case to the desk.
6. STOP immediately suppresses further messages for the contact and queues TMS opt-out. The contact reference is a pseudonymous digest of the normalized phone number.

## Constraints and measures

- TMS allows 30 requests per minute per key. The adapter budgets 29, retries temporary failures and uses stable keys for writes. Polling remains necessary because webhooks can drop events.
- Keep phone numbers and addresses out of external model requests. Model calls receive predefined phrases or a closed vocabulary of non-identifying keywords. Address details stay in the application and are sent to TMS only for the requested update.
- Never promise refunds, discounts or free delivery. Respect refusal and route uncertain requests to the desk.
- Pilot targets are RTO below 24% from 31%, reattempt success above 70%, median resolution below two hours and cost per rescue around ₹10 or less.
- The dashboard cost figure is an estimate using configured cost per agent message. A production measurement needs actual provider bills, delivery events and a defined reporting cohort.

## Measurement definitions

Contacted means an outbound chat was recorded. Resolved means the agent or desk recorded a terminal decision. Rescued rate is confirmed deliveries divided by all NDRs in the cohort. Reattempt success is delivered reattempts divided by completed reattempts, measured after outcomes mature. Resolution time runs from ingestion to the terminal decision. Report RTO and reattempt success for comparable cohorts and validate against TMS delivery status.

## Scope and open questions

The pilot uses an in-app WhatsApp-style simulator. A real messaging provider, consent collection, production identity/access controls, retention policy and deployment review remain outside this local MVP. Confirm the exact TMS response fields against the live sandbox before rollout. Measure delivery success from refreshed shipment status, and agree with Ops on the final reporting window.
