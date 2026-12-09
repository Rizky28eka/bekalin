<div align="right">

**English** · [Bahasa Indonesia](README.id.md)

</div>

# Bekalin: breakfast and lunch-box subscriptions over WhatsApp, with production forecasting

[![WhatsApp](https://img.shields.io/badge/WhatsApp-25D366?style=flat-square&logo=whatsapp&logoColor=white)](#tech-stack)
[![Vue.js](https://img.shields.io/badge/Vue.js-4FC08D?style=flat-square&logo=vuedotjs&logoColor=white)](#tech-stack)
[![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white)](#tech-stack)
[![Python](https://img.shields.io/badge/Python-3776AB?style=flat-square&logo=python&logoColor=white)](#tech-stack)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?style=flat-square&logo=postgresql&logoColor=white)](#tech-stack)
[![Redis](https://img.shields.io/badge/Redis-DC382D?style=flat-square&logo=redis&logoColor=white)](#tech-stack)

Bekalin runs a daily breakfast and lunch-box subscription from a single WhatsApp conversation. Customers order, change, skip, pause and check their balance in a guided chat. At the cut-off hour the system closes the day's orders, forecasts tomorrow's production, turns portions into an ingredient shopping list, groups deliveries by zone and slot, and reminds customers. The owner follows everything in an admin panel and can overrule any automatic number.

**Product form:** a WhatsApp chat bot as the main customer interface, a web admin panel for the owner and kitchen, and a forecasting service on the backend.

## Table of contents

- [Background](#background)
- [Roles and permissions](#roles-and-permissions)
- [Features](#features)
- [Benefits](#benefits)
- [Design reference](#design-reference)
- [Architecture](#architecture)
- [Tech stack](#tech-stack)
- [Data model](#data-model)
- [Key flows](#key-flows)
- [Security and reliability](#security-and-reliability)
- [Testing](#testing)
- [Development phases](#development-phases)
- [Customization](#customization)
- [Status](#status)
- [Getting started](#getting-started)
- [Author](#author)

## Background

Breakfast and lunch-box customers are used to ordering by chat, but the owner records everything by hand: weekly subscriptions, pauses, skipped days and balances in a notebook or in a chat history. The number of portions to cook tomorrow is a guess, so food is wasted on slow days and runs out on busy ones. Money owed and prepaid money get mixed up and cause arguments.

Customers are already on WhatsApp, so no new app is needed. Repeated, scheduled orders make demand forecastable, and a ledger-based balance makes every rupiah explainable.

## Roles and permissions

One client per installation, not multi-tenant: one food business owns an installation. Roles are access control inside that one business, enforced on the server. Hiding a menu in the panel is never the control.

| Role | Who | Can | Cannot |
| --- | --- | --- | --- |
| **Owner** | The business owner | Everything: plans, menus, prices, recipes, vouchers, forecast overrides, refunds and balance corrections, users, settings, reports, backups | Edit or delete a ledger entry or the audit log (corrections are new entries) |
| **Admin** | Staff who handle customers | See and answer handed-over conversations, edit subscriptions on a customer's behalf, top up and refund within a limit, manage delivery zones and slots, see reports without cost data | Change prices, recipes or the forecast, change users and settings, refund above the limit without the owner |
| **Cook** | Kitchen staff | See tomorrow's production list, portions per plan and per allergy flag, the ingredient list, and mark batches as produced | See customer phone numbers or balances, change orders, see revenue |
| **Courier** | Delivery staff | See the route for their zone and slot, mark each box delivered, failed or handed to a neighbour, with a reason | See other zones, balances or phone numbers beyond what a delivery needs, change orders |
| **Customer** (WhatsApp, no login) | Anyone who messages the business number | Order, change, skip, pause, resume, view their own balance and history, top up, ask for a human | See or change another customer's data; the bot only acts on the sender's own verified number |

Money-affecting actions (refund, balance correction, price change, manual top-up) always need a reason and are written to the audit log with who, what and when.

## Features

**Customer conversation**
- A guided chat menu with reply buttons and lists: order, change, skip, pause, resume, balance, history, address and help. Every state shows what the next valid options are.
- Simple command understanding for natural phrases ("skip tomorrow", "pause until Monday", "no spicy"), with a confirmation message before anything that changes money or an order, and a menu path whenever a message is not understood. After two misunderstood messages in a row the bot offers a human.
- Handover to a human admin on request, with the conversation context carried over; while a conversation is handed over the bot stays silent, and it returns after the admin closes it or after a timeout.
- WhatsApp policy is respected: free-form replies only inside the 24-hour customer-service window; outside it only approved message templates (reminders, balance warnings, delivery notices) are sent, and a customer who opts out of reminders stops receiving them.
- Quiet hours: no reminder is sent late at night or very early, whatever the schedule says.
- A customer can register themselves in chat (name, address, zone, allergies) and the admin approves new addresses outside the delivery zones before the first order.

**Subscriptions**
- Weekly or monthly plans, the delivery days chosen per customer, a meal type per plan (breakfast, lunch box, both), and menu variants per day. A plan change takes effect from the next cut-off, not retroactively.
- Skip and pause only before the cut-off hour. A pause has an optional end date; a long pause shows what happens to the balance. Resuming is a one-message action.
- Pro-rata when a plan changes mid-period: the unused days are credited at the old daily price and the new days are charged at the new one, with the calculation shown in the confirmation.
- Public holidays and kitchen closures: the owner marks a day closed, affected orders are skipped and credited automatically, and customers get a template message in advance.
- Customer preferences and allergies are stored and matched against each menu item's declared allergens; an order that conflicts is blocked with an explanation, and the cook's list carries the allergy flag. The system never claims a dish is safe, it only matches the allergens the owner declared.
- A minimum number of days or portions per order may be set by the owner; an order below it is refused with the reason.

**Balance and payment**
- A prepaid balance kept in a double-entry ledger: every movement has a counter-entry, so a balance is always explainable from its entries and the ledger can be replayed from the beginning to the same total.
- Charging happens at the cut-off for the next day's portions. If the balance is not enough, the order is held, the customer is warned in a template message, and unpaid orders are released at the cut-off instead of being produced.
- Top-up through a payment adapter (for example a virtual account or QRIS) with idempotent callbacks: a repeated payment notification never credits twice, and an unmatched payment goes to a queue for the admin.
- Refunds and cancellations follow written rules: a skipped day before the cut-off is credited in full, a day cancelled after production started is not, and a refund of the whole balance needs the owner.
- Vouchers, referrals and points with configurable rules: validity dates, a minimum spend, one use per customer, a usage cap, and a limit that stops a customer stacking vouchers. A referral reward is given only after the referred customer's first paid delivery.
- A low-balance warning when fewer than a configurable number of days remain.

**Production and ingredients**
- Portion forecasting per plan, per meal type and per day: a weighted average with weekly seasonality and a confidence interval, plus the known skips and pauses, so the forecast is "committed orders plus expected walk-ups". The owner can override any number and the override is recorded.
- Automatic order closing at the cut-off hour; late orders are refused or moved to the next day by a rule the customer is told about. The owner can also reopen a day before production starts.
- Ingredient needs from per-portion recipes (with yield and waste factors), summed into tomorrow's shopping list grouped by supplier; the list can be shared as text.
- A production sheet for the cook with portions per plan, per variant and per allergy flag, and a way to record the quantity actually produced, which feeds the waste report and the next forecast.
- Delivery grouping by zone and slot, with a route sheet per courier and a delivery result for each box (delivered, failed, handed to a neighbour, with a reason); a failed delivery follows the owner's rule (credit, reschedule or charge).
- A safety margin per plan that the owner sets (for example "cook 5 per cent extra on Mondays"), so the forecast is a recommendation and not a command.

**Reports**
- Revenue, active customers, churn and renewal, cohorts by first-order month, portions sold against portions produced, waste per plan, voucher cost, and receivables from held orders.
- A daily summary for the owner at the cut-off hour, and CSV export.
- A forecast accuracy view (forecast against actual, per plan), so the owner can see whether to trust the number.

## Benefits

**For the business owner:** production follows the forecast, food waste falls, subscriptions and balances are recorded automatically and every rupiah can be explained.

**For customers:** manage the subscription over a familiar chat, with no new app, and always see what will be delivered and what it costs.

## Design reference

A style reference, not a copy. Images are in `../../refrensi-design/`.

- `web/dashboard/dashboard-veltrix-business-overview.png`: a teal gradient sidebar, a greeting at the top, three pastel KPI cards (teal, blue, pink) with mini charts, a big line chart with date markers and a tooltip, a transaction list with green and red amounts and a "My Goals" card with progress bars.
- Used on the Bekalin owner home: KPI cards (active customers, subscription revenue, renewal rate), a production forecast chart with a tooltip per day and progress bars for the weekly portion target.

## Architecture

```mermaid
flowchart LR
    A["Customer (WhatsApp)"] <--> B["WhatsApp Cloud API"] <--> C["FastAPI"] --> D[("PostgreSQL")]
    C --> E["Dramatiq workers<br/>cut-off closing, reminders, billing"]
    E --- R[("Redis")]
    C --> F["Forecasting<br/>statsmodels"]
    G["Admin panel (Vue)"] --> C
    C -. "adapter" .-> H["Payment provider"]
```

## Tech stack

Customers use WhatsApp, so the main interface is a conversation, not a web page. Forecasting and the ledger need mature numeric libraries and strict transactions. The owner only needs a simple web admin panel.

| Layer | Technology | Why |
| --- | --- | --- |
| Customer interface | WhatsApp Cloud API (chat bot) | Customers are already on WhatsApp; no new app. |
| Admin panel | Vue 3 with Vite | Enough for the owner's tables, forms and charts, with fast builds. |
| Backend | Python (FastAPI) | A mature forecasting and data ecosystem, and typed models to validate every webhook payload. |
| Forecasting | statsmodels | Time-series models with confidence intervals that are easy to explain to the owner. |
| Database | PostgreSQL, one database per client | The balance ledger needs strict transactions and constraints. Not multi-tenant. |
| Scheduled jobs | Redis with Dramatiq | Cut-off closing, reminders and scheduled billing with retries. |
| Integration | Payment and WhatsApp through adapters | Can be switched off by configuration. |
| Quality | pytest, ruff, vitest, vue-tsc | One command per part, run in CI. |

## Data model

User, Customer, Address, Zone, DeliverySlot, Conversation, Message, HandoverSession, Plan, MenuItem, Allergen, Subscription, SubscriptionPause, ClosedDay, Order, OrderLine, Balance, BalanceEntry, TopUp, PaymentEvent, Voucher, VoucherRedemption, Referral, Recipe, Ingredient, ProductionForecast, ForecastOverride, ProductionRun, DeliveryRun, DeliveryResult, MessageTemplate, AuditLog.

## Key flows

- **Conversation:** an incoming message is verified and de-duplicated, the intent is detected (order, skip, pause, resume, balance, top-up, human), the cut-off and balance rules are validated, a confirmation is asked, and then the order or change is written.
- **Subscription:** `active`, `paused`, `stopped`; a pause may have an end date and resumes automatically.
- **Order:** `new`, `held` (not enough balance), `closed` (cut-off), `produced`, `delivered`, `done`; branches `skipped`, `cancelled`, `failed delivery`.
- **Cut-off job:** at the cut-off hour, charge balances, release unpaid orders, close the day, compute the forecast and the ingredient list, and publish the production and route sheets.
- **Top-up:** a payment request is created, the provider's callback is verified and applied once, and the ledger gets a credit entry; an unmatched callback goes to the admin queue.
- **Handover:** the customer asks for a person, the bot stops answering, the admin replies, and the bot resumes after the admin closes the session.
- **Forecast:** history, skips and pauses go in, a forecast with an interval comes out, the owner may override, and the actual produced quantity is recorded for the next run.

## Security and reliability

- Incoming webhook messages have their signature verified and are processed idempotently by message id, so a retried webhook never doubles an order.
- Customer phone numbers are personal data; they are not sent to outside services other than WhatsApp and the payment provider, and never to a free-tier AI service.
- The balance ledger cannot be edited, only corrected with a new entry, and every correction has a reason and an actor.
- Authorisation is checked on the server for every panel request; roles come from the server, not from the panel.
- Money is stored as integer rupiah, never floating point.
- Cut-off and billing jobs are idempotent: running one twice does not charge twice, and a job that crashed half-way resumes safely.
- The bot has a non-AI path for everything; if natural-language understanding is off or fails, the menu still works.
- Daily encrypted backup with retention and a restore that is actually tested.

## Testing

- Unit tests for the cut-off rule (including the minute before and after), pro-rata on plan change, voucher rules and balance charging.
- Property-based tests for the ledger: total debits equal total credits, and replaying the entries in any order gives the same balances.
- Conversation tests with staged scenarios (order, skip after cut-off, pause with an end date, misunderstood messages, handover and return).
- Webhook tests: a bad signature is rejected, a duplicate message id is ignored, and a callback for an unknown payment is queued.
- Job tests: the cut-off job run twice, and a crash half-way through billing.
- Forecast evaluation on held-out historical data with a stated error measure, compared with a naive baseline.
- Permission tests for every role against every panel endpoint.
- A restore test of the database backup.

## Development phases

1. Ordering conversation and balance.
2. Subscriptions, skip and pause.
3. Production, ingredients and forecasting.
4. Vouchers, referrals and reports.

## Customization

Business name, logo and accent colour; plans, menus, prices and allergen lists; the cut-off hour and late-order rule; delivery zones, slots and fees; voucher and referral rules; the low-balance threshold; reminder times and quiet hours; the forecast safety margin; and the text of the conversation and message templates, all through configuration.

## Status

Phase 1 core is implemented in the backend and covered by 63 tests (ledger, orders and cut-off, conversation, API):

- PostgreSQL schema with Alembic migrations; the ledger is append-only and balanced at commit by database triggers, not only by application code.
- Double-entry balance ledger with idempotent top-up, charge and refund, and a property test that replays any sequence of operations to the same balances.
- Orders with the cut-off rule: price locked at order time, one active order per customer, plan and day, charging at the cut-off, and unpaid orders released instead of produced.
- A guided conversation engine (register, order, skip, balance, history, human handover, reminder opt-out) with a confirmation before anything that changes an order.
- A WhatsApp Cloud API adapter (webhook handshake, signature check, redelivery de-duplication, send) that is off by default, and a development simulator.
- Admin endpoints for top-ups, running the cut-off and closing a handover, protected by an interim admin key and written to an audit log.

Not done yet: admin panel screens (`admin/` is still the skeleton), payment-provider adapter, subscriptions, pause and resume, production forecasting, vouchers, Redis and Dramatiq jobs (the cut-off is triggered by an admin call for now), and any test against a real WhatsApp number.

## Getting started

### Requirements

- Python 3.12+ and [uv](https://docs.astral.sh/uv/)
- Node.js 24+ and npm
- PostgreSQL 16+ (`backend/scripts/dev-db.sh` runs a private local cluster on port 54329; it does not touch another PostgreSQL on your machine)
- Redis is not needed yet

### 1. Backend (API)

```bash
cd backend
uv venv .venv
VIRTUAL_ENV=.venv uv sync --active
scripts/dev-db.sh start                       # local PostgreSQL, data in .dev-db/ (git-ignored)
cp .env.example .env                          # then set ADMIN_API_KEY to a long random value
.venv/bin/python -m alembic upgrade head
.venv/bin/python -m bekalin_api.seed          # two sample plans, development only
.venv/bin/uvicorn bekalin_api.main:app --reload   # http://127.0.0.1:8000  (health: /health)
```

Talk to the bot without WhatsApp through the simulator (development only):

```bash
curl -s -X POST localhost:8000/dev/simulate -H 'content-type: application/json' \
  -d '{"phone":"6281234500001","text":"halo"}'
```

Credit a customer's balance as an admin (idempotent per `idempotency_key`):

```bash
curl -s -X POST localhost:8000/admin/topups -H "X-Admin-Key: $ADMIN_API_KEY" -H 'content-type: application/json' \
  -d '{"phone":"6281234500001","amount":50000,"idempotency_key":"transfer-0001","reason":"bank transfer"}'
```

Other admin calls: `POST /admin/cutoff/{YYYY-MM-DD}` charges that day's orders once the cut-off has passed, and `POST /admin/conversations/{phone}/close-handover` gives a conversation back to the bot.

To use the real WhatsApp Cloud API, set `WHATSAPP_ENABLED=true` and the `WHATSAPP_*` values in `.env` and point the Meta webhook at `/webhooks/whatsapp`. This has not been tested against a real number.

### 2. Admin panel

```bash
cd admin
npm install
npm run dev                # http://localhost:5173, /api is proxied to port 8000
```

Set `API_PROXY_TARGET` to point the dev proxy at another API address.

### Tests

```bash
cd backend && scripts/dev-db.sh start && .venv/bin/ruff check . && .venv/bin/pytest
cd admin && npm test && npm run build
```

The backend tests recreate the schema in the `bekalin_test` database (set `TEST_DATABASE_URL` to use another one).

### Deployment

Build the panel with `npm run build` and serve `admin/dist` as static files; run the API behind a reverse proxy with PostgreSQL and, later, Redis. Containerisation is done by hand on the VPS and is not part of this repository.

## Author

**Rizky Eka Haryadi**  
[GitHub](https://github.com/Rizky28eka) · [LinkedIn](https://www.linkedin.com/in/rizky28eka/) · [Portfolio](https://heyeka.io)
