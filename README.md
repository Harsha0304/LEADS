# CS Promoters – Leads Platform

Ad forms → leads → sales team calls & follows up → call recordings stored as evidence in S3.

```
Meta / Google / Website form ──webhook──▶ Django API ──▶ PostgreSQL
                                             ▲   │ presigned URLs
        React dashboard (webapp/) ──────────────┤   ▼
        Flutter Android app (mobile/) ───────┘  S3 (private, encrypted)
              └── audio uploaded DIRECTLY to S3 (never through the API)
```

| Folder | What |
|---|---|
| `backend/` | Django + DRF API (auth, leads, follow-ups, recordings, webhooks, audit log) |
| `webapp/` | React + TypeScript dashboard source (managers & agents) |
| `web/` | Pre-built copy of `webapp/dist`, served by BDMS nginx (see deploy/DEPLOY.md) |
| `mobile/` | Flutter Android app (call, record, upload, update lead) |

## Run locally

```powershell
# API (SQLite when DATABASE_URL is empty)
cd backend
python -m venv .venv; .venv\Scripts\pip install -r requirements.txt
copy .env.example .env      # set DJANGO_SECRET_KEY, DJANGO_DEBUG=1, S3_*, leave DATABASE_URL empty
.venv\Scripts\python manage.py migrate
.venv\Scripts\python manage.py createsuperuser   # becomes the first Admin
.venv\Scripts\python manage.py test

# Web
cd ..\web; npm install; npm run dev     # http://localhost:5173 (proxies /api to :8000)

# Mobile (needs Flutter SDK)
cd ..\mobile; flutter create --platforms=android --org com.csp .   # generates android/ (keeps lib/)
flutter pub get; flutter run --dart-define=API_URL=http://10.0.2.2:8000
```

Production: `docker compose up -d` (set `DB_PASSWORD`, fill `backend/.env`), behind HTTPS.

## Lead sources

| Source | Endpoint | How the sender is authenticated |
|---|---|---|
| Meta Lead Ads | `POST/GET /webhooks/meta/` | HMAC-SHA256 `X-Hub-Signature-256` with `META_APP_SECRET`; GET handshake uses `META_VERIFY_TOKEN`. Details are fetched from the Graph API with `META_PAGE_ACCESS_TOKEN` (subscribe the page to `leadgen`). |
| Google Ads lead form | `POST /webhooks/google/` | `google_key` in payload must equal `GOOGLE_ADS_WEBHOOK_KEY` |
| Website / landing page | `POST /webhooks/website/` JSON `{name, phone, email, city, budget, interest, message, utm_campaign}` | Header `X-Source-Token`: create a `LeadSource` (kind *website*) in Django admin and copy its token. Hidden field `website_hp` is a bot honeypot. |

**Pulling every Meta lead (history + anything the webhook missed).** Admin > Integrations > Meta Lead Ads > *Lead sync*: **Pull full history** lists every lead form on the page and fetches all their leads; **Sync now** fetches only leads since the last complete pass (with a 1-hour overlap). The automation cycle also pulls by itself every `META_SYNC_MINUTES` (default 15, minimum 5). A pull stops after about 40 s (8 s when it runs from a browser/phone poll) and saves where it got to, so large histories finish over several runs; the access token is never stored with that progress. Leads are matched on `meta:<lead id>` (same id as the webhook and the CSV import), so nothing is added twice; a repeat enquiry from a known phone is logged once only. Leads older than 24 h arrive quietly (no per-lead alert or WhatsApp welcome) and one summary goes to agents and managers. Custom form questions are kept on the lead as "Form answers". **Subscribe page** subscribes the page to `leadgen` (the token needs `pages_manage_metadata`), and **Test connection** checks the token, lists forms, confirms `leads_retrieval` and the subscription. Optional settings: `META_PAGE_ID` (default: the token's page), `META_API_VERSION` (default `v21.0`; set it to a version your Meta app dashboard lists as current). Imported leads keep Meta's own `created_time` in the stored payload; `created_at` is when they entered this system.

Every new lead is de-duplicated by phone (repeat enquiries are added to the existing open lead's timeline) and **waits in the New leads pool until an admin or manager assigns it to an agent**. Agents cannot see it before that. Nothing is assigned automatically. Follow-ups show on the agent's "Follow-ups" tab (due today / overdue) and on the manager dashboard.

> Meta/Google need a public HTTPS URL – use your deployed API or a tunnel while testing.

## Cloud telephony recording (Exotel) – recommended

"Call via office line" (**Android app only**; the website has no call buttons and the API refuses office-line calls that do not come from the app): Exotel rings the agent's phone, then the customer, and records **both sides**. When the call ends Exotel calls `POST /webhooks/telephony/?secret=…`; the backend downloads the recording (only from `*.exotel.com`, HTTPS) and stores it encrypted in your S3 bucket as a normal recording on the lead, plus a timeline entry. Calls with no recording are logged too.

Setup: get an Exotel account + ExoPhone, fill `EXOTEL_*`, `PUBLIC_API_URL` and a long random `TELEPHONY_WEBHOOK_SECRET` in `backend/.env`, and set each agent's **phone** in Django admin (that's the number that rings). Set `TELEPHONY_ANNOUNCES_RECORDING=1` only after configuring a "this call is recorded" announcement on the ExoPhone/flow, otherwise recordings are flagged "consent not confirmed".

Caveats: tested with mocks only. I wrote the request/callback fields (`CallSid`, `Status`, `RecordingUrl`, `Duration`) from Exotel's documented format from memory, so check one real test call against their current docs. The recording is downloaded inside the webhook request (fine for normal call lengths; move to a background worker if you scale up). Using Twilio/Knowlarity instead only means rewriting `recordings/telephony.py`.

## S3 setup (do this once)

1. Create a bucket (e.g. `cs-promoters-recordings`) in your region. **Block all public access = ON.**
2. Default encryption **SSE-KMS** with your own key (set `S3_KMS_KEY_ID`); enable **Versioning**.
3. For true evidence/immutability, enable **Object Lock** (compliance or governance mode, e.g. 1–3 years retention) at bucket creation. Add a lifecycle rule to move old recordings to Glacier.
4. Run the API with an **IAM role** (ECS/EC2) – avoid long-lived keys. Minimal policy:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {"Effect": "Allow", "Action": ["s3:PutObject", "s3:GetObject"], "Resource": "arn:aws:s3:::cs-promoters-recordings/recordings/*"},
    {"Effect": "Allow", "Action": ["kms:GenerateDataKey", "kms:Decrypt"], "Resource": "<kms-key-arn>"}
  ]
}
```
No `s3:DeleteObject` and no `s3:ListBucket` – the app can add evidence but never remove it.

How it works: the phone asks the API for a **presigned POST** (valid 15 min, locked to one key, one content-type, max size, encryption headers), uploads straight to S3, then calls `complete`; the API verifies the object exists with `HeadObject` before marking it uploaded. Playback uses a **5-minute presigned GET** requested only when someone presses Play – and each request is audit-logged.

## Security built in

- JWT: 15-min access tokens, rotating 7-day refresh tokens; password min 12 chars + Django validators; lockout after 5 failed logins (django-axes); login/intake/recording-URL rate limits.
- Role-based access: **agents see only their own leads, follow-ups and recordings**; managers/admins see all; only admins manage users; users are deactivated, never deleted.
- **Audit log** (append-only in admin): logins/failures, recording uploads and every playback, reassignments, status changes, bad webhook signatures.
- No delete endpoints for leads or recordings. Recordings are write-once evidence.
- Webhooks verify the sender; website token compared in constant time.
- HTTPS-only + HSTS, secure cookies, nosniff, frame deny, strict CORS allow-list when `DJANGO_DEBUG=0`.
- Android: tokens in Keystore-backed secure storage; recordings saved in app-private storage and deleted only after S3 confirms (if the upload fails, e.g. no signal or S3 not connected yet, the app retries by itself: 15 s, 30 s, 1 min, 2 min, 5 min, 10 min, then every 15 min, and again whenever the app is opened; a banner shows what is waiting and "Retry now"; every try carries the same id so the server never stores duplicates); agent must acknowledge the recording announcement before each call; every recording stores `consent_announced`.

## IMPORTANT: Android call recording limits

Since Android 10, apps **cannot capture the other person's voice** from a normal phone call, and Google Play forbids workarounds. The app records via the **microphone**, so it only captures the customer clearly when the call is on **speakerphone** (agent in a quiet room). Consequences:

- Distribute the APK privately (MDM / direct install) rather than Play Store if you want call-state auto-stop to be unrestricted. Play Store review may reject call-recording apps.
- Some phone brands kill background services; whitelist the app from battery optimisation.
- If you later need clean two-sided audio, add cloud telephony (Exotel / Knowlarity / Twilio): the backend's `Recording` model, S3 flow and UI already support it – a provider webhook would just create a `Recording` record.

**Legal:** record only with notice/consent (the app enforces an acknowledgement and logs it). Add a recording-consent line to the ad forms / privacy policy and have counsel confirm your obligations under Indian law (DPDP Act 2023 for personal data handling).

## Android manifest (after `flutter create`)

In `mobile/android/app/src/main/AndroidManifest.xml`:

```xml
<uses-permission android:name="android.permission.INTERNET"/>
<uses-permission android:name="android.permission.RECORD_AUDIO"/>
<uses-permission android:name="android.permission.READ_PHONE_STATE"/>
<uses-permission android:name="android.permission.FOREGROUND_SERVICE"/>
<uses-permission android:name="android.permission.FOREGROUND_SERVICE_MICROPHONE"/>
<uses-permission android:name="android.permission.POST_NOTIFICATIONS"/>
<uses-permission android:name="android.permission.ACCESS_FINE_LOCATION"/>
<queries><intent><action android:name="android.intent.action.DIAL"/><data android:scheme="tel"/></intent></queries>
<application android:allowBackup="false" android:usesCleartextTraffic="false" ...>
```
Use `--dart-define=API_URL=https://...` (HTTPS) for release builds, and build with `flutter build apk --release --obfuscate --split-debug-info=build/symbols`.

## Shared company WhatsApp (one number, whole team)
1. In Meta Business Manager create a WhatsApp Business account + number, then in the Meta developer app add the **WhatsApp** product.
2. Put `WHATSAPP_TOKEN` (permanent system-user token), `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_APP_SECRET`, `WHATSAPP_VERIFY_TOKEN` in `backend/.env`.
3. In Meta → WhatsApp → Configuration set the webhook to `https://YOUR-DOMAIN/api/webhooks/whatsapp/` and subscribe to **messages**.
4. Create/approve message templates in Meta, then add them in the app under *Automation & setup*.

Staff never see the token or the customer's number. Each outgoing message is stamped with the staff member who sent it, so there is a complete accountability trail. WhatsApp only allows free text inside 24 h of the customer's last message; outside that window the UI offers approved templates only.

## Meta Lead Ads → instant WhatsApp → assign
Lead arrives (webhook) → welcome template is sent from the company number (campaign-specific if a keyword rule matches) → admins and managers get a "New lead to assign" alert (bell, sound, desktop notification) → they choose an agent on the **New leads** page and press **Assign** → that agent is alerted. A lead stays in New leads until someone assigns it.

## Automations (run `python manage.py run_automations --loop`, or the `worker` compose service)
First-contact SLA alerts to agent and managers · follow-up reminders at due time · cold-lead WhatsApp nudge · inbound-message alerts · automatic status bump when an unreachable customer replies.

## Reports, leaderboard & incentives
*Team reports* (managers): per-agent assigned / handled / calls / WhatsApp / site visits / wins / revenue / first-response time / SLA breaches / incentive, a per-agent drill-down, a customer **handling log** (who owned and who touched every lead), campaign ROI, and CSV export (audited, formula-injection safe). The *Leaderboard* is visible to everyone; money figures are private to the individual and managers. Incentive plan (per win, per site visit, % of deal, bonus threshold) is editable by admins.

## Fraud controls
Phone numbers are masked for agents (toggle in settings), search cannot be used to guess hidden digits, agents only see leads assigned to them, WhatsApp and office-line calls go through company lines, recordings and audit log are append-only, report and lead exports are logged.

**Lead export:** Leads > *Export* downloads everything that matches the current filters as CSV (permission *Export leads to CSV*; admin and manager by default). A role that cannot see phone numbers gets them masked in the file.

**SIM calls are the exception:** Android's dialer needs the real number, so "Call from SIM & record" fetches it at the moment of the call (`POST /api/leads/<id>/dial/`, app only, own leads only, 20/min, audit-logged as `call.sim_dialed`). The number is then visible in the phone's dialer and call history. To keep numbers fully hidden, switch off *Record SIM calls from the app* and *Message customers from own WhatsApp* for agents in Roles & access and use the office line.

## Ideas to propose to the client (next phase)
Duplicate-lead detection across campaigns · AI call summaries + sentiment from recordings · lead scoring by budget/response · site-visit calendar with reminders to customers · WhatsApp broadcast to a segment · agent attendance/online status with auto-routing · EMI/price calculator and brochure sharing from chat · cost-per-lead and ROAS per ad once ad spend is imported · manager "listen-in" review queue for low-scoring calls · daily WhatsApp/email digest to the owner.

## Status / not yet done

- Backend: 13 automated tests pass (intake, access control, S3 flow with S3 mocked). **Not tested against real S3, Meta or Google.**
- Meta lead pull (`leads/meta_sync.py`): tested with Meta's Graph API faked (paging, resume, de-duplication, errors, permissions). **Not yet run against a real page**; check the first real pull's counts against Ads Manager.
- Web: TypeScript type-check passes; `vite build`/browser run not verified here.
- Mobile: Flutter 3.50 installed (`C:\Users\Harsha\dev\flutter`), `flutter pub get` succeeds and `flutter analyze` reports **no errors** (only a Flutter deprecation notice about `material.dart`). **Not yet built into an APK or run on a phone/emulator** (needs the Android SDK).
- Next up: push notifications for new-lead/follow-up alerts, 2FA for admins, Meta token refresh handling, recording transcription/search.

## Attendance & location (v3)
Every sign-in opens a work session; the browser sends a heartbeat each minute while the tab is active, so the **hours worked** are real working time (a closed browser stops the clock at the last heartbeat). Managers and admins see a live "who is online" board and per-person daily first-in / last-out / hours.
**Location tracking is opt-in per person and never hidden:** only an admin can switch it on, the person sees a banner while it is active and must allow it in their browser, positions are stored about once a minute only while signed in, managers cannot see locations, and every time an admin opens a trail it is written to the audit log. Check your local labour/privacy rules and tell staff in their employment terms before enabling it.
Also new: premium animated sign-in, Ctrl/⌘+K command palette, animated dashboard counters and motion throughout (respects reduced-motion settings).


## Desktop website vs Android app (v4)

The two clients are deliberately different tools.

| Area | Desktop website (management) | Android app (field agent) |
|---|---|---|
| Assign new leads (admin, manager) | yes (New leads page) | no |
| My leads, lead detail, log update, follow-ups | yes | yes |
| Office-line call (Exotel, recorded) | yes | yes |
| SIM call + record + background upload | no | yes |
| Pipeline board (drag & drop), all-lead table, filters | yes | no |
| Reports, handling log, CSV exports | yes | no |
| Full WhatsApp inbox (shared number) | yes | no |
| Call library | yes | no |
| Attendance board, location map & trail | yes | no |
| Clock in/out, shift timer | yes (header) | yes (Today tab; clocks out on sign-out) |
| Location sharing | n/a | only when an admin enables it per person, with a visible banner |
| Leaderboard | yes | yes |
| Team, Automation & setup, Integrations, Roles & access, Audit log | yes | no |

### Role-based access
Admin > **Roles & access** is a matrix of toggles per role (manager, agent). Each permission is tagged Desktop / Android / Both. Includes `Sign in on desktop website` and `Sign in on Android app`, so a role can be kept off a client entirely. Admin always keeps everything, and Integrations and Roles can never be delegated. Changes apply within seconds; every change is audited.

### Connect WhatsApp, S3, Meta, Google, Exotel from the UI (no .env editing)
Admin > **Integrations**. Paste credentials, Save, press **Test connection** (WhatsApp, Meta, S3). For S3 the test does what a phone does: uploads a tiny file, checks it arrived and plays it back, and names the fix if any step fails. Until S3 shows **Connected** no recording can be saved, and the Call library says so. Secrets are encrypted at rest (Fernet; set `FIELD_ENCRYPTION_KEY` in production, otherwise derived from `SECRET_KEY`), are never sent back to the browser (only the last 4 characters), and every change is audit-logged by key name only. Values saved in the UI override environment variables. The webhook URLs to paste into Meta/Exotel are shown on each card (set the public address first).
