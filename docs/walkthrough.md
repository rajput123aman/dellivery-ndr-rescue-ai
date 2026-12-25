# 20-minute evaluator walkthrough

## 0–3 minutes

Open Discovery. Explain the COD failure problem, pilot evidence, operating constraints and target metrics. Show \`docs/discovery.md\`.

## 3–7 minutes

Open Overview. Select a case and show the transcript, language and timeline. Request a slot and confirm it. Explain IST date validation, confirmation and the stable TMS write key.

## 7–11 minutes

Use another open case to submit a corrected address. Explain PIN serviceability, then confirm. Demonstrate prepaid or RTO in a third case.

## 11–14 minutes

Send STOP on an open case. Show that further turns are rejected and the opt-out appears in the timeline. Explain contact suppression and the queued TMS write.

## 14–17 minutes

Take over another conversation, send a desk message and resume the agent. Show the single-reminder and desk handoff policy.

## 17–20 minutes

Open Insights and explain the distinction between scheduled actions and confirmed deliveries. Run the unit tests and offline intent baseline. Explain that the demo uses synthetic cases unless sandbox credentials are configured.

## Code map

- \`backend/app/agent.py\` contains language detection, intent rules and Gemini integration.
- \`backend/app/service.py\` owns conversation state, confirmations and action records.
- \`backend/app/tms.py\` handles the TMS request budget and retries.
- \`backend/app/main.py\` exposes the API, feed polling and desk operations.
- \`backend/app/models.py\` defines persistent cases, messages, actions and contact suppression.
- \`frontend/src/main.jsx\` contains the dashboard and customer simulator.

For the wrong-reschedule role-play and week-one rollout plan, use docs/rollout.md.
