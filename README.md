# Dellivery NDR Rescue AI

A local-first pilot for recovering failed COD deliveries. The React dashboard includes a WhatsApp-style customer simulator, operations takeover, shipment timelines and outcome reporting. FastAPI handles conversation policy, TMS writes and persistence.

## Run on Windows

Open two PowerShell windows from this project directory.

Backend

~~~powershell
Set-Location backend
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
~~~

Frontend

~~~powershell
Set-Location frontend
npm install
npm run dev
~~~

Open http://localhost:5173. The API documentation is at http://127.0.0.1:8000/docs. Without a TMS key the application seeds 24 synthetic demo cases into SQLite. No real TMS writes occur in demo mode.

## Try the flow

1. Select an open shipment in the case queue.
2. Use the customer simulator to request a slot, address update, prepaid conversion or RTO. Submit YES to confirm.
3. Inspect the Timeline tab for recorded actions. STOP immediately ends messaging for that contact.
4. Take over an open conversation and send a desk message. Resume the agent when ready.

## Connect the sandbox

Copy \`backend/.env.example\` to \`backend/.env\` and fill in \`TMS_API_KEY\`. Set \`GEMINI_API_KEY\` to enable Gemini. Keep the file local and never share its contents. Restart the backend after changing it. Environment variables take precedence over the file.

With a TMS key configured, the app polls the open feed and displays live cases. The first full sync can take several minutes because of the sandbox request limit. The app supports manual sync and shipment timeline refresh. No actual WhatsApp messages are sent by this pilot.

Gemini receives predefined service messages or a closed vocabulary of intent keywords. Raw customer messages, phone numbers and addresses are not sent to the model. Local rules handle common English, Hindi, Hinglish and Tamil requests. Unrecognized requests go to the desk. Address details can be entered in the simulator form.

## Database and deployment

SQLite is the default for local use. Set \`DATABASE_URL\` to a PostgreSQL connection URL to use PostgreSQL. Tables are created on startup. This pilot uses a single backend process for its request budget and case locks.

For Render, deploy the backend using \`render.yaml\` or configure the backend root as \`backend\`, build command \`pip install -r requirements.txt\` and start command \`uvicorn app.main:app --host 0.0.0.0 --port $PORT\`. Set the database URL and provider keys in the deployment environment.

For Vercel, set the project root to \`frontend\`, build with \`npm run build\` and publish \`dist\`. Set \`VITE_API_BASE\` to the deployed backend URL ending in \`/api\` before building. Set \`UI_ORIGINS\` on the backend to the frontend origin.

The dashboard is a local pilot interface. Production deployment needs operator access controls, a real messaging provider, data retention decisions and deployment review. The sample estimated cost uses \`COST_PER_AGENT_MESSAGE_INR\`, not provider billing.

## Verification

From \`backend\`

~~~powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe evaluate.py "C:\Users\rajpu\Downloads\1797841775583-dellivery_pack_v1.1.zip"
~~~

The evaluation script reports offline intent-routing accuracy against the pilot gold labels. It does not measure field extraction, live TMS acceptance or customer delivery success.

From \`frontend\`

~~~powershell
npm run build
~~~

See [discovery](docs/discovery.md) for requirements and pilot findings, and [walkthrough](docs/walkthrough.md) for the evaluator demo.

## Evaluator contract

Set the backend environment variable ENABLE_EVAL_HOOKS=true and restart the single-process backend. The Render blueprint enables it.

* POST /api/eval/conversations with {"awb":"<awb>","tms_api_key":"<sandbox-key>"} returns {"conversation_id":"<id>","messages":[{"text":"..."}]}.
* POST /api/eval/conversations/{id}/messages with {"text":"..."} returns {"messages":[{"text":"..."}]}. The call waits for any confirmed TMS write. STOP returns no further agent messages.

The supplied key is used for that conversation's TMS requests. Evaluation sessions live in memory and expire when the process restarts. Use one backend worker for this pilot.

## Verification and configuration

Run the live sandbox retry test from the project root with the backend virtual environment:

~~~powershell
.\backend\.venv\Scripts\python.exe scripts\verify_live.py
~~~

This creates a fresh sandbox NDR, confirms a reattempt, deliberately discards the first successful write response and checks that the same key and unchanged timeline are observed on retry. It requires a local TMS_API_KEY.

The offline outcome harness uses the real local conversation policy with a fixed Monday reference date. It assumes PIN serviceability and does not call Gemini or TMS. It reports action proposals and exact address and slot fields separately. Run it with the pilot ZIP as shown above.

Edit backend/brands.json to override tone, allowed actions and languages by brand. Unsupported requests are handed to the desk. The default policy allows all four actions and languages.

Console definitions: contacted counts cases with an outbound chat message, resolved counts non-open cases, rescued rate is confirmed delivered cases divided by all cases in the displayed cohort, and median resolution is measured from ingestion to the recorded resolution. Scheduled actions count as resolved decisions and become rescues only after a delivered TMS status is refreshed. Cost per rescue uses the configured per-message estimate.

See docs/rollout.md for the wrong-reschedule role-play, scope trade-offs and week-one measures.

The Render blueprint uses free pilot web and PostgreSQL instances. Render free PostgreSQL instances expire after 30 days. Choose a persistent plan before that expiry if the pilot continues.

After deployment, run the hosted check from the project root:

~~~powershell
.\backend\.venv\Scripts\python.exe scripts\verify_hosted.py https://YOUR-BACKEND.onrender.com
.\backend\.venv\Scripts\python.exe scripts\verify_gemini.py
~~~

The first command creates a fresh sandbox NDR and exercises the hosted evaluator hooks. The second checks Gemini using the locally configured key.
