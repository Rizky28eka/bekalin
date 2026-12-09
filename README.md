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

**Live:** [bekalin.hellobolo.id](https://bekalin.hellobolo.id) (pilot stage).

![Bekalin reports on a monitor](docs/images/mockup.jpg)

## Table of contents

- [Background](#background)
- [Roles and permissions](#roles-and-permissions)
- [Features](#features)
- [Screenshots](#screenshots)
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

## Screenshots

Captured from the real app against a locally seeded database, using illustrative demo data (names and numbers are not real).

| Landing page | Sign in | Dashboard |
|---|---|---|
| ![Landing page](docs/images/landing.jpg) | ![Sign in](docs/images/sign-in.jpg) | ![Dashboard](docs/images/dashboard.jpg) |

| Production sheet | Delivery route | Reports |
|---|---|---|
| ![Production sheet](docs/images/production.jpg) | ![Delivery route](docs/images/route.jpg) | ![Reports](docs/images/reports.jpg) |

| Production sheet, dark theme | Phone: dashboard | Phone: courier route |
|---|---|---|
| ![Production sheet, dark theme](docs/images/production-dark.jpg) | ![Phone dashboard](docs/images/m-dashboard.jpg) | ![Phone courier route](docs/images/m-route.jpg) |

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

Phases 1 to 3 (core, subscriptions and pause, production and forecasting) are implemented, with the admin panel, and covered by 329 backend tests, 94 panel unit tests and 11 browser tests:

**Backend**
- PostgreSQL schema with Alembic migrations; the ledger is append-only and balanced at commit by database triggers, not only by application code.
- Double-entry balance ledger with idempotent top-up, charge and refund, and a property test that replays any sequence of operations to the same balances.
- Orders with the cut-off rule: price locked at order time, one active order per customer, plan and day, charging at the cut-off, and unpaid orders released instead of produced.
- A guided conversation engine (register, order, skip, balance, history, human handover, reminder opt-out) with a confirmation before anything that changes an order.
- A WhatsApp Cloud API adapter (webhook handshake, signature check, redelivery de-duplication, send) that is off by default, and a development simulator.
- Real panel login: scrypt password hashes, signed `HttpOnly` `SameSite=Strict` session cookie, a required request header against cross-site requests, lock-out after five failed logins, session revocation on logout, and roles enforced on the server. The first owner is created from the command line, so there is no chicken-and-egg problem on a new install.

**Subscriptions, skip and pause** (Phase 2)
- A customer subscribes in chat (`BUAT LANGGANAN`): plan, delivery weekdays (`senin-jumat`, `sen,rab,jum`, `setiap hari`) and portions per day. The system creates the daily orders 7 days ahead, so the customer can still see and skip each one before its cut-off. Payment stays per day from the prepaid balance at the cut-off, so no pro-rata is needed: a day that is not delivered is never charged.
- `SKIP BESOK` skips one day and is remembered (it is not re-created). `JEDA` pauses until a date (that day is delivered again) or without an end date; `LANJUT` resumes in one message; `BERHENTI LANGGANAN` stops for good. Pause and stop ask for confirmation, and nothing already past its cut-off is changed or cancelled.
- A change to quantity, days or plan applies from the next cut-off; days already charged keep their old values.
- Kitchen closures: the owner closes a day, unpaid orders for it are cancelled, charged ones are refunded in full, subscription orders are not generated for it, and every affected customer gets a WhatsApp message with the reason and any refund. Reopening restores the subscription orders.
- An in-process scheduler (idempotent, safe with several API processes) keeps the 7-day window filled and, every minute, charges every day whose cut-off has passed, including days missed while the service was down. The charge is committed first and the customer message is sent afterwards, so a WhatsApp failure never undoes a charge; the audit log records the actor as `sistem`. The panel button remains as a manual fallback.

**Production and forecasting** (Phase 3)
- Ingredients (unit `g`, `ml` or `pcs`, supplier, stock) and a recipe per plan: quantity per portion plus a waste percentage. Quantities are whole numbers in the ingredient's unit, so nothing is rounded twice.
- A portion forecast per plan and day: committed orders plus a weighted average (weights 4, 3, 2, 1) of walk-up orders (not from subscriptions) on the same weekday over the last four weeks, with a range from the lowest to the highest of those weeks. Closed kitchen days are left out of the history, and subscription orders are never counted as walk-ups, so they are not counted twice.
- A safety margin per plan (rounded up). The owner can override any day's number with a recorded reason; an override can never go below the committed orders, which are always cooked.
- The production sheet for a day: forecast, target and what was actually cooked, the ingredient needs (waste included) against stock, and a shopping list grouped by supplier that can be copied as text. Recording what was cooked deducts stock; if stock is short it is clamped to zero and the missing amounts are reported and audited. Re-recording only adjusts the difference.
- Stock counts by the owner or the cook always carry a reason and are audited.

**Reminders and the 24-hour window** (Phase 4)
- Starting `REMINDER_LEAD_HOURS` (default 2) before tomorrow's cut-off, the scheduler sends one reminder per customer per day: **urgent** when the balance does not cover tomorrow's order ("top up before 18.00 or it is released"), or **low** when tomorrow is covered but the balance runs out within the next `LOW_BALANCE_DAYS` (default 3) days. Customers who opted out of reminders get none, and a send record prevents duplicates across processes and restarts; a failed send is retried on the next round.
- Every customer message (reminders and cut-off results) goes through one place that follows the WhatsApp rule: free text inside 24 hours of the customer's last message, otherwise a single approved template (`WHATSAPP_TEMPLATE_NAME`, one body variable) carrying the same text.
- The template has to be created and approved in Meta Business Manager before real use; this was only tested against a mocked Graph API.

**Payments** (Phase 5)
- A customer asks to top up in chat (menu 8 or `ISI SALDO`, amounts like `50000` or `50rb`). The system creates a `pending` request with a unique reference code (`BKL…`), an expiry and the transfer instructions from `PAYMENT_INSTRUCTIONS`.
- Payments arrive at `POST /webhooks/payment`, signed with HMAC-SHA256 of the body in `X-Signature` (`PAYMENT_WEBHOOK_SECRET`; off unless `PAYMENT_ENABLED`). A matching code and amount credits the balance through the ledger and tells the customer.
- Idempotent: the provider's event id is unique and the ledger idempotency key derives from it, so repeated or simultaneous callbacks never credit twice (also covered by a late payment after the request expired, which still credits).
- Nothing doubtful is credited automatically: an unknown code, a different amount or a second payment for an already-paid code goes to an **unmatched queue**. In the panel, an admin assigns it to a customer (above `ADMIN_TOPUP_LIMIT` only the owner can) or closes it with a reason (for example refunded to the sender). Every decision is audited.
- This is the adapter contract, not a gateway integration: mapping a specific provider (virtual account, QRIS) to the webhook payload and its signature scheme is still to do, and nothing was tested against a real provider or bank.

**User management** (owner only)
- Create panel users, change a role, deactivate or reactivate, set a new password, unlock a locked account and sign a user out everywhere. The first owner is still created from the command line.
- A role or status change, a password reset and a sign-out revoke that user's running sessions at once. A password reset also clears a lock. Passwords are never stored in the audit log.
- Guards: an owner cannot demote or deactivate their own account, and the last active owner can never be removed, so the installation cannot lock itself out.

**Reports** (owner and admin)
- For a date range (up to 92 days, default the last 14): revenue, portions sold, active and new customers, active subscriptions and subscriptions stopped in the range, receivables from held orders, and a daily revenue chart.
- Portions sold against portions produced per plan, with waste (produced minus sold, never negative) and a waste percentage, counted only for days the cook recorded output.
- Forecast accuracy: the forecast target is stored when output is first recorded, so each day can later be compared with what was actually sold (mean absolute error, bias towards cooking too much or too little, and a percentage).
- Only confirmed (charged) orders count as sold. A CSV download of the daily table is available. There is no cost data in the system yet, so these are revenue and quantity reports, not profit; cohorts by first-order month and voucher cost are not built.

**Delivery routes** (Phase 8)
- Delivery zones and time slots, managed by the owner or admin; each customer is placed in a zone and slot (and an address) on their detail page.
- The route sheet for a day lists every charged order grouped by slot, then zone, with name, address, phone link and what is in the box. The courier ticks each box as **delivered**, **left with a neighbour**, or **failed** (a reason is required).
- A failed delivery follows the owner's rule `FAILED_DELIVERY_RULE`: `refund` (default) cancels the order and returns the full amount through the ledger, once; `charge` keeps it charged. The customer is told by message, and a failed result is final because money may already have moved. A delivered result can still be corrected to failed.
- Orders that were not charged (released, skipped, cancelled) never appear on the route.

**Vouchers and referrals** (Phase 9)
- A voucher gives free balance when a customer tops up, as a fixed amount or a percentage with a maximum bonus. It does not change order prices, so the price locked at order time is never disturbed, and the cost lands in a separate `promo` ledger account.
- Rules enforced on the server and by database keys: validity dates, a minimum top-up, a total usage cap, one use per customer, and one voucher per top-up (no stacking). The voucher is checked when the request is made and again when the money arrives; if it has stopped being valid by then, the balance still rises, just without the bonus. A repeated payment callback never gives a second bonus.
- In chat, `ISI SALDO` asks for a voucher code only when an active voucher exists.
- Referral: menu 9 shows the customer's code; a new customer types `REFERRAL <code>` before their first paid order. The reward (`REFERRAL_REWARD`, optionally also for the friend) is paid only when the friend's first delivery is recorded as delivered, once per friend, up to `REFERRAL_MAX_PER_REFERRER` rewards per person. Self-referral and a second code are refused, and the referrer is told by message.
- The owner creates and switches vouchers; the admin reads them. The report shows the promo cost for the range.

**Allergies and variants** (Phase 10)
- A fixed list of common allergens (egg, milk, peanut, tree nut, soy, wheat, fish, shellfish, sesame). The owner tags each ingredient; a plan's allergens are the union over its recipe, shown on the recipe card and the production sheet.
- A customer records allergies in chat (`ALERGI telur, kacang`, `ALERGI TIDAK ADA`, or menu 10) or the admin sets them on the customer page. Free text is mapped to the list (for example "tahu" to soy, "terigu" to wheat); words it does not know are refused instead of guessed.
- A customer with an allergy cannot order or subscribe to a plan containing it through chat; they are told why and offered the admin. This is a helper, not a medical guarantee: an ingredient nobody tagged is not detected.
- Plan variants (for example "Tanpa pedas", "Porsi besar") are managed by the owner. When a plan has active variants, chat asks which one for an order or a subscription, the choice is carried to every daily order, and it shows in "my orders", on the route sheet label and on the production sheet.
- The production sheet breaks portions down per variant and counts portions going to allergic recipients per allergen, with no customer names. If a recipe changes after orders were placed and now conflicts with an allergic customer's order, a warning shows how many portions to separate and check with the admin.
- Variants share the plan's recipe and price; per-variant recipes are not built.

**Weekly and monthly terms** (Phase 11)
- A subscription is either flexible (no term, normal price) or has a weekly (7 days) or monthly (one calendar month) term. The owner sets a weekly and a monthly discount per plan; chat offers the term choice only for plans that have a discount.
- The discount is locked per term: orders created for that term use the discounted price, rounded down to whole rupiah, and already-created orders never change when the owner edits the discount. When a term ends and auto-renew is on, the next term starts the day after and reads the plan's current discount; with auto-renew off, orders stop at the term end and the subscription ends.
- A plan change applies the new plan's discount from the next cut-off. Pro-rata is still unnecessary because payment is per delivered day from the prepaid balance.
- The confirmation message shows the discounted price, the term end and how to stop. The panel shows the term, the discount and the renewal state, and lets the admin switch auto-renew off.

**Themes:** the panel, sign-in page and landing page each have a light and a dark palette. By default they follow the device setting; a button cycles Automatic, Light and Dark, and the choice is remembered on that device and shared between the landing page and the panel.

**Admin panel** (`admin/`, Vue 3)
- Dashboard (tomorrow's portions and a 7-day chart, customer count, total balances, next cut-off, conversations waiting for a human, active and paused subscriptions), customers with search and a detail page (balance, ledger, orders), a top-up form with a confirmation step and a retry-safe idempotency key, orders by day and status with a confirmed cut-off run, handed-over conversations, subscriptions (pause, resume, stop and edit, with confirmation), kitchen closures (owner closes and reopens, admin reads), plans (owner edits, admin reads), production (forecast, owner overrides, the cook records output, shopping list), ingredients and recipes, vouchers and referrals, delivery route and zones, reports, users (owner only), and an owner-only audit log.
- Light and dark themes, keyboard-focus styles, and a layout that works on a phone.
- Money-affecting actions always ask for confirmation, and the audit log records who did what.

**Roles in the panel:** owner (everything) and admin (customers, top-ups up to `ADMIN_TOPUP_LIMIT`, orders, cut-off, conversations; read-only plans, recipes and the 7-day forecast; no audit log). The cook sees only the production sheet and ingredients, records output and stock, and gets no customer, balance or revenue data (enforced by the API, and the panel menu shows only the kitchen pages). The courier sees only the route sheet and records delivery results (the API gives them no customer list, balance, order or revenue data).

Not done yet: a real payment-gateway mapping (virtual account, QRIS), term-end reminders to the customer, minimum-order rules, delivery-notice messages, per-variant recipes, points, Redis and Dramatiq (the scheduler runs in the API process), and any test against a real WhatsApp number. Browser tests (Playwright, real Chrome against a real API and a throwaway `_e2e` database) cover login, roles, top-up, production override, the courier route and reports; other screens were checked by hand.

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
cp .env.example .env
.venv/bin/python -m alembic upgrade head
.venv/bin/python -m bekalin_api.seed          # two sample plans, development only
.venv/bin/python -m bekalin_api.create_user --username <name> --role owner   # asks for a password (min. 10 characters)
.venv/bin/uvicorn bekalin_api.main:app --reload   # http://127.0.0.1:8000  (health: /health)
```

In development an empty `SESSION_SECRET` uses a throw-away secret per process (sessions end when the server restarts). Outside development the server refuses to sign sessions until you set `SESSION_SECRET` to a long random value, and `COOKIE_SECURE=true` should be set behind HTTPS.

Talk to the bot without WhatsApp through the simulator (development only):

```bash
curl -s -X POST localhost:8000/dev/simulate -H 'content-type: application/json' \
  -d '{"phone":"6281234500001","text":"halo"}'
```

To use the real WhatsApp Cloud API, set `WHATSAPP_ENABLED=true` and the `WHATSAPP_*` values in `.env` and point the Meta webhook at `/webhooks/whatsapp`. This has not been tested against a real number.

### 2. Admin panel

```bash
cd admin
npm install
npm run dev                # http://localhost:5173, /api is proxied to port 8000
```

Sign in with the user you created. Set `API_PROXY_TARGET` to point the dev proxy at another API address.

### Tests

```bash
cd backend && scripts/dev-db.sh start && .venv/bin/ruff check . && .venv/bin/pytest
cd admin && npm test && npm run build
cd admin && npm run e2e   # browser tests; needs Google Chrome and the local PostgreSQL (dev-db.sh)
```

The backend tests recreate the schema in the `bekalin_test` database (set `TEST_DATABASE_URL` to use another one).

### Deployment

Build the panel with `npm run build` and serve `admin/dist` as static files from the same origin as the API (the session cookie is `SameSite=Strict`); run the API behind a reverse proxy with PostgreSQL and, later, Redis. Containerisation is done by hand on the VPS and is not part of this repository.

## Deploying

A no-Docker deployment (nginx, PostgreSQL, systemd, Let's Encrypt, daily backups) and a public landing page with SEO are in `deploy/` and `landing/`; see `docs/PILOT.md`. The panel is served under `/panel/` and is never indexed.

## Author

**Rizky Eka Haryadi**  
[GitHub](https://github.com/Rizky28eka) · [LinkedIn](https://www.linkedin.com/in/rizky28eka/) · [Portfolio](https://heyeka.io)
