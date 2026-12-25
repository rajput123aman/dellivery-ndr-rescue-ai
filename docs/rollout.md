# Ops walkthrough and week-one rollout

## Role-play: a wrong reschedule

**Ops head:** A courier went in the morning. The customer asked for evening. What happened?

**FDE:** I would first acknowledge the missed commitment and open the shipment timeline with you. I would compare the customer's confirmed date and slot, the TMS write and the courier's latest status. I would check whether the write was accepted once and whether the courier app received the update.

**Ops head:** Can you just schedule it again?

**FDE:** I would hold a new write until we know the existing booking state. If the booking is wrong, the desk can confirm a valid replacement with the customer and use the TMS-supported correction process. I would record the incident and follow up with the courier team. I would avoid promising compensation or a delivery time the courier has not accepted.

**Ops head:** How do we prevent a repeat?

**FDE:** The agent echoes the date and slot before confirmation, validates the IST window, and retries the same write with the same idempotency key. I would compare the confirmed payload with the TMS timeline and track slot mismatches in the daily review.

## Scoping trade-offs

- The pilot uses a WhatsApp-style web channel. Real outbound messaging and voice are outside this release.
- Polling is the source of truth because the kickoff reported dropped webhooks. The request budget is shared per key in one backend process.
- The agent asks for confirmation before writes. Unclear requests go to the desk. A deterministic fallback remains available when Gemini is absent.
- The offline evaluation uses a fixed Monday reference date and assumes PIN serviceability. Live sandbox tests cover an actual write and a simulated lost response.

## Week one

1. Start with a small, agreed brand cohort and compare it with a comparable historical cohort.
2. Review daily contacted and replied counts, resolution time, confirmed deliveries, RTO rate and reattempt success. Define denominators and allow enough time for delivery outcomes to mature.
3. Track attempted versus accepted TMS writes, duplicate bookings, slot mismatches, opt-outs, handoffs, PIN failures and response latency.
4. Compare actual provider spend with confirmed rescues. The console's rupee figure is a message-cost estimate until billing data is available.
5. Review multilingual transcripts with the desk daily. Pause expansion if wrong bookings or opt-out failures appear, and agree on corrective actions before expanding.
