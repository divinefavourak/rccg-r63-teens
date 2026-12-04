# 07 — Feature Specifications

Specs use the consolidated feature model from `04-information-architecture.md`. Priority: P0 (V1 launch-blocking), P1 (V1 wanted / V1.5 committed), P2 (V2), P3 (V3). Complexity: S / M / L / XL. Success metrics reference `14-analytics.md`.

Format per feature: **Purpose · Problem solved · Acceptance criteria (AC) · Dependencies · Future · Priority · Complexity · Metrics.**

---

## 1. Authentication & Accounts — P0 · M

**Purpose:** Secure, low-friction identity for teens on shared devices.
**Problem:** Teens abandon multi-step signups; email-centric auth fails an audience that lives on phone numbers.
**AC**

- Sign up with an emailed code or Google, or sign in with Google, in ≤2 screens.
- Passwords hashed (argon2/bcrypt); sessions via short-lived access + rotating refresh tokens in HTTP-only cookies.
- Under-13 birthdates blocked at signup with a kind message.
- Password reset via OTP/link in ≤3 screens; rate-limited.
- Guest → account migration preserves local reading position and saves.
- Anyone can delete their own account (`POST /auth/me/delete/`), as app stores require: in the app under Settings → Delete account, on the website in Settings (`/dashboard/settings#delete-account`, which the Help FAQ links to). It happens at once and for good, after confirming with the password, or by typing DELETE for an account with no password (made with Google or a code; `has_password` on `/auth/me/` says which). Free places for events that have not started are cancelled. A place at a paid event is left as it is, whatever its payment state (paid, pending, or failed and perhaps retried): it stays booked under the registration's own name and email, so the ticket still works and a payment that settles later keeps its place. A superuser cannot delete itself this way (403). The audit log records the delete without the person's details. Decided 2026-12-03.
**Dependencies:** SMS gateway (Nigerian delivery reliability — test Termii/AfricasTalking), Google OAuth setup.
**Future:** Passkeys; WhatsApp OTP channel.
**Metrics:** Signup completion rate ≥80% from start; OTP delivery success ≥95%.

## 2. Profiles & Roles — P0 · M

**Purpose:** Identity within the church structure; capability assignment.
**Problem:** No unified registry of teens/leaders exists; permissions today are informal.
**AC**

- Profile: name, avatar (optional, moderated defaults available), parish, role tag.
- Roles: Teen, Super Teen, Teacher, Coordinator, Administrator — assigned by a user with authority over the target's scope, never self-claimed.
- Every role assignment carries a hierarchy scope (e.g., Coordinator of *Area X*).
- Role changes take effect without re-login; all assignments audit-logged.
**Dependencies:** Hierarchy system (#3).
**Future:** Serve-pathway progression (V3); verified worker status.
**Metrics:** % teens with correct parish assignment ≥90% by month 3.

## 3. Church Hierarchy — P0 · L

**Purpose:** The structural backbone: Parish → Area → Zone → Province → Region → National. Scopes content, events, roles, analytics; enables multi-region tenancy.
**Problem:** Everything in RCCG is organized by this hierarchy, but no system encodes it.
**AC**

- Admins CRUD hierarchy nodes within their scope; CSV bulk import of parishes.
- Every user belongs to exactly one parish (or a region-level "unassigned" bucket).
- Every content item, event, and announcement declares a visibility scope; users see items scoped at or above their position.
- Moving a parish between areas re-scopes its members automatically.
- **No entity anywhere hard-codes Region 63** (enforced in code review — `15-technical-architecture.md`).
**Future:** Self-serve region onboarding (V2); international structures (V3).
**Metrics:** Time to onboard a new region (target <1 day by V2).

## 4. Today (daily experience) — P0 · M

**Purpose:** The daily heartbeat: devotional, Scripture, streak, challenge in one ritual.
**Problem:** Devotional PDFs on WhatsApp; no habit scaffolding; fragmented daily features (see consolidation, `04-information-architecture.md`).
**AC**

- Renders: date/greeting, streak state, **memory verse / Verse of the Day card** (the devotional's memory verse — see below), today's devotional card, today's Scripture card, daily challenge card, continue-reading card. (Memory-verse review ✧, Journey step ✧ in V1.5.)
- **One Day. One Verse. One Message:** every devotional carries a required memory verse (`#5`). That verse *is* the Verse of the Day — the single source of truth rendered by the Today card, home-screen widgets ✧, notification copy, the share card, the daily challenge theme, and (future) lock-screen widgets. There is no independent Verse of the Day system anywhere in the product.
- Memory verse card: verse text + reference (live link into the Bible Reader) + one-tap share card (`08-bible-experience.md` §3).
- Loads from cache in <1s on repeat visits; today's content pre-cached on prior session.
- Devotional completion detected automatically (scroll-depth ≥90% + dwell ≥60s), synced offline-first; completion cancels the day's remaining habit reminders (#10).
- Daily challenge completable inline (check-off or 1-tap actions), one per day, skippable without penalty; where themed, the challenge echoes the day's verse and message.
- Empty/pipeline-gap state per `06-user-flows.md` flow 5.
**Dependencies:** Content system (#5), Progress system (#8), Bible (#7).
**Metrics:** Devotional completion rate; % of DAU touching Today; WED (North Star).

## 5. Content System & Devotionals — P0 · L

**Purpose:** One publishing pipeline for devotionals, library items, manuals, announcements.
**Problem:** Four legacy "features" were one content model wearing different hats.
**AC**

- Content types: `devotional`, `article`, `video`, `podcast`, `manual`, `announcement` — one schema, type-specific fields.
- Workflow states: draft → in-review → approved → scheduled → published → archived; two-person rule for region-wide+ publishing.
- Every item: hierarchy scope, tags/topics, optional series, anchor Scripture references (validated, rendered as live Bible links). **Devotionals additionally require a memory verse** (validated reference + translation) — the publish workflow blocks a devotional without one, because that verse powers the entire day (#4).
- Devotional calendar view with gap detection and alerts (no-devotional-scheduled-within-48h pages the admin).
- View counter (Console only; readers never see it): each published day in the calendar shows its views, and the preview shows views and how many marked it read. A view is a reader opening the devotional itself: the app's Read now and the website's devotional page both call `GET /content/devotionals/<id>/`, and so does `/content/devotionals/today/`. The app's Today screen (`/today/`) only shows the card, so it is not a view. Each reader counts once every 6 hours. The Console's preview and editor ask with `?count=0`, so editors checking a devotional are not counted.
- Review queue (`GET /content/<devotionals|manuals|articles>/review_queue/`, `content.view`): what is in review, who submitted it, and whether the caller may approve it. It sends the true `count` and at most the 200 that have waited longest of each kind; the Console shows the count and says when the list is cut short. Submitting goes through `submit_for_review`, which records the submitter; the status is never set to in-review directly, or the two-person rule has nobody to compare against.
- Import from the web (`content.manage`): fills days from the published source around a chosen day, a number of days before and after it, 31 days at most per run. A day that already has a devotional is left alone; a day the source has not published is skipped. Imported devotionals arrive as drafts.
- Correcting a published devotional (`content.manage`): the Console's preview offers Edit on a published day too, and the editor says the day is live and saves it as it is, still published (`PATCH /content/devotionals/<id>/`; the status is never sent on an edit). A field emptied in the editor is cleared, except the memory verse of a published day, which can be changed but not emptied (it is the Verse of the Day); a forced re-scrape that finds no verse keeps the one a published day has. The Verse of the Day and the day's challenge are rows copied from the memory verse and the Action Point, so an edit carries into them (`daily.resync_derived_rows`), as does a forced re-scrape, which saves the devotional and those rows in one transaction. Only an untouched copy is rewritten (same reference and text, no Bible link, no translation): a verse or challenge someone set or changed by hand is left alone. Today's cache is cleared on the save. This is for fixing a wrong or mistyped day, such as a scrape of the wrong reading; there is no re-notification and no "updated" tag yet.
- Rich text with safe subset (no arbitrary embeds); images auto-compressed to data-light variants.
**Dependencies:** Storage/CDN, hierarchy (#3).
**Future:** National shared-content layer (V2); localization variants (V3).
**Metrics:** Devotional pipeline continuity (zero gap-days); publish-to-read latency.

## 6. Library — P0 · M

**Purpose:** All discipleship media (articles, video, podcasts) in one browsable, searchable surface.
**Problem:** Podcasts/videos/articles/media-library as four features fragmented one intent.
**AC**

- Curated shelves (Featured, Series, Topics) managed by admins — no algorithmic feed, no infinite scroll (`01-vision.md` principles).
- Article reader (offline once opened ✧ V1.5 explicit downloads), video player (tap-to-play only; Faith Tribe's own controls on app and website: play/pause, ±10 s skip buttons and double-tap, drag-to-seek bar, speed 1–2×, full screen that turns a wide video sideways on an upright phone; quality selector and resume not built yet), podcast player (background audio, mini-player, speed, resume).
- Save from any card; series group episodes with progression.
- Data-saver mode respected everywhere.
**Dependencies:** Content system (#5), storage/CDN with HLS for video.
**Future:** Offline media packs (V3), audio Bible shelf (V3).
**Metrics:** Library weekly reach; completion rate per item; saved-item resurrection rate.

## 7. Integrated Bible — P0 · XL

The foundation. Full spec: `08-bible-experience.md`. Summary AC for V1: reader with WEB+KJV, ≤2-tap navigation, reading position sync, continue reading, verse share (text+image), Scripture search, universal deep-linking from all content, offline default translation.
**Priority/Complexity:** P0 · XL. **Metrics:** % of WED actions that are Bible reads; devotional→Bible tap-through rate.

## 8. Progress System (streaks, history, stats) — P0 · M

**Purpose:** One model for streaks, reading history, continue-reading, and (later) plan/journey progress.
**Problem:** Streaks/progress/history as three features would triple-track the same truth.
**AC**

- A `spiritual_action` event stream (devotional_completed, chapter_read, challenge_completed, step_completed, verse_reviewed ✧) powers everything.
- Streak = consecutive days with ≥1 qualifying action; **Grace Days** (base allocation 2 per calendar month, earnable to a held cap of 4, max 2 consecutive — full design in `12-gamification.md`) auto-applied and visible ("Grace covered Tuesday 🌱"); streak reset copy is warm, never red (`12-gamification.md`).
- Streak-preservation reminders follow the ladder in #10 and `12-gamification.md` — completion-aware, encouraging, never shaming.
- Continue Reading resolves to the most recent resumable context (Bible position or Journey step ✧).
- Me → Progress: current streak, longest streak, chapters read, devotionals completed, simple monthly view. Private by default — no leaderboards.
- Timezone-safe day boundaries (Africa/Lagos default, per-user tz stored).
**Metrics:** Streak retention curves; grace-day save rate; D30 retention of streak-holders vs. non.

## 9. Events, Tickets & Payments — P0 · L

**Purpose:** End-to-end event lifecycle: create → publish → register → pay → QR ticket → check-in → report.
**Problem:** Chinedu's spreadsheets, transfer-screenshot reconciliation, paper check-in (`03-user-personas.md`).
**AC**

- Event: title, banner, description, venue, datetime, scope audience, capacity, price (free/paid), custom form fields, deadline, organizer identity displayed.
- The description is written in a small Markdown: `#`/`##`/`###` headings, `**bold**`, `*italic*`, `~~struck~~`, `-` and `1.` lists, `>` quotes, `---`, `[words](link)` and bare links. A single line break stays a line break, so older plain-text descriptions read as before. The Console's editor has buttons and Ctrl/⌘ + B, I, K for the marks, with the result drawn beneath as it is typed. The app, the web app and the website draw it from one parser, kept as two identical files (`mobile/src/data/markdown.ts`, `frontend/src/lib/markdown.ts`). Anything outside the subset shows as typed, and links open only for http(s), mailto and tel.
- Sharing an event sends a link that previews with its flier and opens the event in the app or web app (`05-navigation.md`, Deep linking).
- Registration pre-fills profile data; guest hitting Register gets signup-then-resume.
- Payments via Squad (card/bank/USSD/transfer); webhook-driven confirmation; **shareable payment link for parent payment**; automatic receipt.
- Pending unpaid registrations expire after 24h, releasing capacity; waitlist with auto-promotion.
- **On registering**, the person gets a push and inbox notification (if they have an account) and an email to the attendee and guardian addresses. Both give the event's date, time and venue, the registration ID, and the bedspace if the event has them; the email adds the parish and, on a paid event, the amount due. Someone placed on the waitlist is told that instead, and is not asked to pay.
- **Paying for a registration, as built** (`backend/payments/registrations.py`):
  - The payer is charged the registration's own `amount_due`, which is the event's price on the day they registered. Squad's fee comes out of what the church receives; nothing is added at checkout.
  - `POST /payments/registrations/<id>/checkout/` opens Squad's checkout and returns its address. The owner of the registration may call it, and so may a holder of `events.manage`. A second call within 30 minutes returns the checkout that is already open, so a double tap cannot start two charges.
  - A registration is marked paid only on Squad's word: its signed webhook (`charge_successful`), or its answer to a verify call. The amount it reports must equal the amount due. Paying confirms the place, makes a held bed firm, sends the "Payment received" notification and the confirmation e-mail, and writes an audit row.
  - **The link for a parent** is `/api/v1/payments/pay/<token>/`, a page the server draws. It needs no login and no app; the token is signed and cannot be guessed. It shows the event, the attendee's name, the amount and the deadline, and opens Squad only when Pay is pressed. `GET /events/registrations/mine/` carries `can_pay`, `pay_by` and `pay_token`, and the phone builds the link from the token.
  - Squad sends every payer back to `/api/v1/payments/return/<reference>/`, which asks Squad what happened and says so. Someone who paid from the app is offered a link back to it. `POST /payments/registrations/<id>/check/` does the same asking for the phone, for when the payer returns before the webhook has arrived.
  - **A place is held for 24 hours** (`UNPAID_REGISTRATION_HOLD_HOURS`; 0 holds it for ever). A task that runs every 15 minutes then cancels it with the reason "Payment was not completed in time." and tells the attendee. A place confirmed by a leader is not touched, nor is one with a checkout opened in the last 30 minutes. The task does nothing while `SQUAD_SECRET_KEY` is unset.
  - One e-mail address can hold one registration per event, so a released place cannot be registered for again. It can still be paid for: while the event has room, paying brings it back as confirmed.
  - Two cases leave money to be sent back by hand, and each writes an audit row and an error in the log: a registration paid twice through two open checkouts, and a released place paid for after the event filled up.
  - The gateway is Squad (GTCO), `https://docs.squadco.com`. All of the talking to it is in `SquadService` in `backend/payments/services.py`; the rest of the code is written against a gateway, not against Squad.
  - Not built yet: refunds from the Console, a receipt e-mail of our own (Squad sends its own receipt; ours is the confirmation), promoting the waitlist when a place is released, and paying from the website. The older ticket payment routes (`/payments/payments/initialize/`) are unchanged and still charge a fixed ₦3,000 for a legacy ticket.
- **How an event is paid for** is set per event (`Event.payment_method`, in the Console's event editor):
  - `online` (the default) is the gateway, as above.
  - `manual` is a bank transfer to the account set on the event (`bank_name`, `bank_account_number`, `bank_account_name`, `payment_instructions`). The payer uploads the receipt (`POST /payments/receipts/`, multipart; JPG, PNG, WebP or PDF, up to 5 MB, checked by content). Someone holding `payments.reconcile` over that part of the church checks it against the statement in the Console's **Payments** screen. They verify it for the amount that actually arrived, or reject it with a reason the payer sees. Verifying writes a successful `Payment` with `channel='manual_transfer'`, so online and manual money share one ledger. A receipt whose file or bank reference matches another is flagged.
  - Receipts are kept in private storage (`common/storage.py`) and streamed only to the person who sent one, the coordinators of that group, and the reconcilers of that part of the church.
  - On a manual event the gateway checkout is refused and nothing is released after the 24-hour hold, because a transfer waits for a person to check it.
  - `payments.reconcile` is held by Super Admin, National Coordinator and Regional Coordinator, each over their own subtree. A registration with no place in the tree can only be reconciled by someone holding the permission at the root.
  - `GET /payments/reconciliation/?event=<id>` gives what the event expects, what came in online and by transfer, what is being checked and what is outstanding, the ledger, and the groups still owing. `&export=csv` returns the ledger as a spreadsheet.
- **Group registration** (`backend/events/batches.py`; the Console's **Group registration** screen), on events with `group_registration_enabled`. That is on by default, existing events included; the organiser can turn it off per event:
  - **Only coordinators register** (`group_registration_only`, off by default). The Console's event editor asks **Who registers**: *Teens or their coordinator* (the default), *Coordinators only*, or *Teens only*, which set `group_registration_enabled` and `group_registration_only` together. A teen cannot register themself, through either registration endpoint; only someone who runs the event can, for example at a desk. The app and website show "Your coordinator registers you" and the code option instead of Register, and the claim stays open after registration closes. Turning it on turns group registration on; turning group registration off turns it off.
  - A coordinator (`events.manage` over the node) registers a headcount for a node in their part of the church: so many boys, so many girls. They give an email and a phone number with every group (`contact_email`, `contact_phone`, both required), because the email on a coordinator's account is not always one they read. Everything about the group is sent there, and reviewers see it beside the receipt. Each place becomes a seat, an `EventRegistration` with `registration_type='bulk'`, a ticket number, an 8-character claim code (shown as `K7Q2-MX8B`; seats made before were given 6 characters) and no attendee yet.
  - A seat costs the event's price, or `group_discount_price` once the headcount reaches `group_discount_threshold`. A group is refused past the event's capacity and never waitlisted. If the event asks for guardian consent, the coordinator confirms that every parent has agreed.
  - The group pays once: through the gateway (`POST /payments/batches/<id>/checkout/`) or by transfer with receipts, as the event says. It moves from awaiting payment to receipt being checked, part paid and then paid. Its seats are paid and confirmed only when its payments cover what it owes. Its unpaid seats are never released by the hold.
  - The size can change until money arrives or a receipt is waiting. After that, extra people are a new group. A claimed seat is never removed. A group with money against it cannot be cancelled from the Console.
  - Names are optional and can be added inline or from a CSV (`PATCH /events/batches/<id>/seats/`). The coordinator downloads the ticket sheet (CSV or PDF) with each ticket number and code. On the Console and in the app's group screen (leader tools) each code copies with a click or tap, and **Copy all codes** copies every ticket and code with how to claim, ready for a group chat; the app also shares the same text.
  - **Children.** A child usually has no phone, so their seat is not claimed. The coordinator names it with the child's age and a parent's name and phone (inline or the CSV's Age, Parent name and Parent phone columns), and the check-in desk finds it by ticket number or name. A parent claiming for a child waits for parent-managed accounts.
  - **Claiming a seat.** The teen signs in to the app and enters the code, from "I have a code from my coordinator" on the event or register screen, or from My tickets (`POST /events/registrations/claim/` with `claim_code`, throttled). Dashes, spaces and case do not matter. An older 6-character code also needs its ticket number (`registration_id`); without it the answer carries `code: "ticket_needed"` and the app asks for it. The seat becomes theirs and takes their name, email, age and guardian details from their profile. With a ticket number, a wrong code and an unknown ticket get the same answer. A seat for the other gender, a seat already claimed, or a teen who already has a ticket for the event is refused.
  - The coordinator is emailed when a receipt is verified (part or whole) or rejected, and gets the ticket list when the group is paid. When it is paid they also get a push and inbox message ("Your group is paid") that opens the group in the app, where the codes are copied. Reconcilers are emailed when a receipt arrives.
  - In the app, leaders find their groups under the Console tab's Groups (`mobile/app/console/groups/`); `docs/design/group-registration-and-manual-payments.md` describes the phone side.
- QR ticket: signed payload, offline-renderable, one-time check-in with duplicate detection; check-in works offline with queued sync.
- Coordinator dashboard: live counts, reconciliation view, CSV export, attendance report.
- **Deleting an event** (`DELETE /events/events/<id>/`, the bin on a row of the Console's Events list) removes it for good with its registrations, hostels and beds, and tells nobody who registered. It is meant for test events and mistakes; an event that is over or called off is archived instead. It is refused for an event outside the part of the hierarchy the caller manages (403), and for one that anyone has paid for unless the caller is a superuser (409). The payments themselves are kept, without the registration they were for.
- Refund handling: admin-initiated via Squad, state tracked.
- **Who sees an event.** A member sees published events owned at or above their own position in the tree. Someone who holds `events.manage` also sees every event owned inside the subtree they manage, wherever they personally belong, so a Regional Coordinator can open any province's events. `?node=<id>` narrows the list to events owned by that node or anything beneath it, and can only narrow.
- **Bedspaces** (optional, per event; off unless the organiser turns it on, for example for a camp):
  - The organiser adds hostels to the event. Each hostel is for boys or for girls, has a number of beds, and reserves some of them for leaders. Beds are named by hostel and numbered serially (`HA-001`).
  - A bed is given automatically when someone registers, oldest registration first. On a free event it is firm at once; on a paid event it is held and becomes firm when the registration is paid.
  - A bed follows the registration's place: cancelling gives it back, and a waitlisted registration gets one when it is confirmed.
  - Running out of beds does **not** close registration. The person registers without a bed and is told so in the notification. Someone on the waitlist is told nothing about beds, because they have no place yet; someone with no gender recorded is told the organiser will give them one.
  - Leaders take only beds reserved for leaders and attendees never take those. The organiser releases unused reserved beds to attendees. Who counts as a leader is decided by the server from the person's roles: nobody without a leader role; always an adult who holds one; a teenager who holds one chooses on the registration form.
  - A registration with no gender recorded is never placed automatically; the organiser places it by hand. The organiser can also move one person to another hostel or take a bed back.
  - Only someone who manages the event may see its bedspace summary or change who sleeps where: `events.manage` over the event's own part of the hierarchy (or over any part, for an old event with no scope). Holding the permission elsewhere is refused with a 403, even though the event itself is visible.
  - A hostel with people in it cannot be deleted; move them or take the beds back first. Deleting the whole event removes its hostels and beds with it.
  - At the door, checking someone in shows their bed, so the volunteer can point them to it.
  - The bed is shown on the phone ticket, on the page a parent pays from and in the confirmation e-mail, marked as held while a paid event is still owed for.
  - Deleting a person's account (#18) cancels a pending or confirmed place they hold, which gives the bed back.
  - Not built yet: rooms inside a hostel, grouping children by parish, and the leader choice on the phone's registration form.
**Dependencies:** Squad merchant account (start early — legal lead time), hierarchy (#3), notifications (#10).
**Future:** Multi-session events/workshop selection (V2); recurring programs (V2); family registration by a parent (V2); Paystack as a second gateway.
**Metrics:** Registration conversion from event view; payment success rate ≥90%; check-in throughput (target ≥6/scanner/min); % regional events on-platform.

## 10. Notifications — P0 · L

**Purpose:** Habit-forming reminders toward Scripture and church life — encouraging by design, never manipulative.
**Problem:** Habits need cues; teens genuinely want help staying consistent (`12-gamification.md`). But push abuse or guilt-copy would betray the product's character. The design resolves both: remind persistently, word everything with grace, and stop instantly once the day is done.
**AC**

- Channels: PWA push, in-app inbox (every push mirrored), email/SMS for transactional fallback (tickets, payment).
- **Habit reminder ladder (daily, completion-aware):** up to four rungs, each sent *only if today's devotional is still incomplete* — morning ("Good morning! Today's devotional and memory verse are ready."), afternoon ("Have you had a chance to spend time in God's Word today?"), evening ("Keep your streak alive. Today's devotional is still waiting."), final ("There's still time to continue today's journey."). Completing the devotional cancels all remaining rungs within seconds, including already-queued ones. If the devotional is published after the morning time, the morning rung is sent as soon as it is published ("Today's devotional is here"). Full strategy and copy standards: `12-gamification.md`, `11-content-strategy.md`.
- **Intensity presets:** Gentle (morning only) · Standard (morning + evening — the default) · Committed (full ladder). Each rung individually toggleable; times user-adjustable; quiet hours (default 21:30–06:00) always respected — the final rung sits before quiet hours, never inside them.
- **Intelligent timing (V2):** rung times learn each teen's habitual completion window; a teen who reads at 21:00 gets a later ladder, not a 06:30 push into the void.
- **Auto step-down:** 7 consecutive days of ignored reminders steps intensity down one level with a transparent in-app note; software-enforced respect (`14-analytics.md` guardrails).
- Reminder copy always references *today's* devotional and verse — the notification is part of "One Day. One Verse. One Message.", not generic app-bait.
- Other types: event lifecycle (confirmation, reminder, changes), announcements (scoped, batched — never more than one announcement push per day), friend requests / partner nudges ✧ (consent-gated, `13-community.md`), system.
- Per-type preference toggles; one-tap mute of announcements per scope; permission requested only in context (`06-user-flows.md` flow 17).
- A central notification service enforces ladder logic, presets, quiet hours, and step-down — no feature may send around it (`15-technical-architecture.md`).
**Metrics:** Reminder→devotional conversion per rung; % of days resolved at rung 1 (health signal: most days should never need rung 3); opt-out rate (guardrail: <5%/quarter); step-down activation rate.

## 11. Weekly Manuals — P1 (V1) · S

**Purpose:** Teachers get the right manual, on time, offline.
**AC:** Manual type in content system; current week pinned; archive searchable; PDF download + in-app reader; role-gated to Teacher+; offline-available once opened.
**Future:** Teen-visible weekly summary card (validate first — `04-information-architecture.md` open questions); teaching notes/annotations (V2).
**Metrics:** % teachers accessing the current manual by Saturday night.

## 12. Saved — P1 (V1) · S

**Purpose:** One place for everything kept: verses, articles, media, (bookmarks).
**AC:** Save/unsave from any surface with undo; filter chips by type; pointers not copies; graceful handling of unpublished items.
**Metrics:** % of WAU using Saved; resurrection rate (saved → later opened).

## 13. Search — P1 (V1 scoped, V1.5 unified) · M

**AC (V1):** Bible search (reference + keyword, local index for offline); Library search (title/tag/series); Events search. **(V1.5):** unified surface with scope chips, Scripture results first.
**Metrics:** Search success rate (result tapped); zero-result rate.

## 14. Reading Plans ✧ — P1 (V1.5) · M

**Purpose:** Structured Scripture paths (e.g., Gospels in 40 days).
**AC:** Plan catalog; day model with passages; progress via Progress system; today's portion surfaces on Today; pause/resume; catch-up view that never guilt-trips (no "you are 9 days behind" in red).
**Dependencies:** Bible (#7), Progress (#8).
**Metrics:** Plan start→completion rate; contribution to WED.

## 15. Journeys ✧ — P1 (V1.5) · L

**Purpose:** Guided multi-day discipleship programs mixing devotional segments, Scripture, reflection, challenges. The engine for future programs (camp prep, leadership tracks, seasonal campaigns).
**AC:** Journey = ordered steps with mixed step types; daily step surfaces on Today; pause-not-punish on missed days; completion issues a certificate (#16); authoring in Console with review workflow; scoped visibility.
**Metrics:** Journey completion rate ≥40%; certificates issued.

## 16. Recognition ✧ — P1 (V1.5) · M

**Purpose:** Unified milestones + certificates (merging badges/achievements/certificates).
**AC:** Per `12-gamification.md` — milestone taxonomy, private-by-default, certificate artifacts (shareable image/PDF, verifiable ID), no leaderboards, no streak-loss shaming.
**Metrics:** % of monthly actives earning ≥1 milestone; certificate share rate.

## 17. Announcements — P0 · S

**AC:** Scoped posts (parish→national) in Tribe; batched — never more than one announcement push per day, separate from the habit reminder ladder (#10); read tracking for coordinators (aggregate only).
**Metrics:** Announcement reach vs. WhatsApp baseline.

## 18. Console (Admin + Coordinator) — P0 · L

**Purpose:** One leader surface, capability- and scope-gated (`04-information-architecture.md`).
**AC (V1):** Overview dashboard; People (search, role assignment, parish correction, CSV import); Content (calendar, review queue, publishing); Events (full lifecycle, check-in mode); Manuals; Analytics (scope-aware — `14-analytics.md`); audit log of all privileged actions; desktop-optimized, tablet-capable.

**As built (October 2026).** The Console at `/admin` follows the Faith Tribe design in the Figma file. Rules every screen keeps:

- A total shown to a leader comes from `GET /identity/stats/` or from the `count` the list endpoint reports, never from the number of rows on screen. Every list endpoint answers one page (20 rows by default, `page_size` up to 200).
- Lists are searched and paged on the server. People and Roles are narrowed to the scope switcher's node with `?node=`, which can narrow within the caller's authority and never widen it.
- Check in and My class use the endpoints a Teacher is allowed to call (`/events/checkin/…`, `/identity/class/`, `/content/manuals/current/`). The general registrations list sends a non-manager only their own tickets, so no screen for the door reads it.
- The Console starts scoped to the node where the holder's highest role is held.
- People: a member's panel shows their home, the roles they hold and, to a holder of `events.manage`, what they registered for (`GET /events/registrations/?person=<user id>`). A holder of `memberships.manage` can move them to another part of the church (`POST /identity/memberships/<id>/transfer/`): it needs that permission over both where they are leaving and where they are going, records the move, makes the new node their home and ends the membership they left. A move does not change their roles.
- Hierarchy: choosing any node opens its details: how much church sits beneath it, its members, who leads there and its events. A holder of `hierarchy.manage` can rename it, change its code, deactivate it and add beneath it.
- People: a holder of `users.manage` can edit a member's name, email, phone and gender, and deactivate the account (`PATCH /auth/users/<id>/`). The legacy `role` field is not offered there: setting it to admin makes an account a superuser, and authority is granted with Assign a role. Only a superuser may set it to admin or edit a superuser's account (400 and 403 otherwise). The endpoint is scoped to the caller's part of the tree: a holder of `users.manage` reaches the people whose active membership sits inside a node where they hold it, and themselves; anyone else is a 404. Login history and the audit log are scoped the same way (the audit log by who acted). Only a superuser sees everyone.
- People: a holder of `users.manage` can delete an account for good (`DELETE /auth/users/<id>/`), meant for test accounts and mistakes; someone who has left is deactivated instead. It is refused for your own account (400; people delete their own from Settings, §1), for a superuser unless you are one (403), and for anyone who has paid for an event (409, deactivate instead). A pending or confirmed place they hold is cancelled first; their registrations stay on the event's record without the account. The delete is written to the audit log. The same scope applies.

Built: Overview, People, Events with per-event Registrations and bedspaces, Check in, Content calendar, Review queue, My class, Manuals, Library & Media, Bible, Roles, Hierarchy, Analytics, Audit log, Settings. Not built: CSV import and export, bulk upload, the health and guardian block on a registration, notification compose and delivery, a manual editor, moving a hierarchy node, and search across the Console.
**Metrics:** Coordinator weekly active rate; time-to-publish; % events created without support tickets.

## 19. Community Suite ✧ — P2 (V2) · XL

Prayer Wall, My Group, Serve board, moderation, reporting, parent portal — plus Friends (#21) and Accountability Partners (#22). Full spec: `13-community.md`. Ships only after safeguarding gate.

## 20. Heart Check ✧ — P2 (V2, conditional) · S

One-tap optional emotional check-in on Today; aggregated pastoral insight only; individual data never exposed to leaders or parents. Ships only if the privacy design in `13-community.md` passes review; otherwise remains cut (`02-roadmap.md`).

## 21. Friends ✧ — P2 (V2) · L

**Purpose:** Mutual, teen-to-teen connections for discipleship, encouragement, and accountability — deliberately not social media.
**Problem:** Faith is communal; teens already encourage each other on WhatsApp with zero safety design. Faith Tribe gives that relational energy a safe, discipleship-shaped home.
**AC**

- Friend requests: mutual accept only; teen-peer only (adults can never friend teens); requestable via invite link or group-member profiles — no stranger discovery, no suggestions engine.
- Friend profile: first name, avatar, parish, and only the milestones the teen opted to share. **No follower counts, no activity feeds, no likes, no popularity metrics anywhere** — friend lists are visible only to their owner.
- Prayer requests to friends; **encouragement notes** (constrained composer: templates + short text, automated safety screening, retained and auditable, report/block on every note — *not* open-ended chat; `13-community.md`).
- Shared Journeys and reading plans (invite a friend; each sees the other's step completion for that Journey only).
- **Memory-verse challenges:** friendly 1:1 — both memorize the same verse (typically the day's/week's verse); completion visible to each other, no scores, no leaderboards (`12-gamification.md`).
- Optional per-event attendance visibility ("let friends see I'm going" — off by default); birthday celebrations (if birthday visibility enabled).
- Block and remove are silent and instant; declines are never disclosed; rate limits on requests and notes.
**Dependencies:** the full safeguarding gate (`13-community.md`) — moderation, reporting, crisis escalation. Ships with, never before, the community suite.
**Metrics:** % of actives with ≥1 friend; encouragement notes sent/received; shared-Journey completion vs. solo; zero-tolerance safeguarding incident tracking.

## 22. Accountability Partners ✧ — P2 (V2) · M

**Purpose:** A consent-based deeper tier of friendship for walking together in consistency.
**AC**

- Partners must already be friends; 1–3 partners per teen; dual-consent screen states in plain language exactly what a partner sees and receives.
- Partner receives: milestone celebrations, activity *status* (active today / not yet — never content detail), and — **only if the teen pre-enabled it** — an inactivity nudge after ~3 quiet days ("send some encouragement?").
- Partner space: shared prayer list, pray-together prompts, shared Journey option, celebrate action.
- Either side ends the partnership silently at any time; all permissions revoke instantly. Privacy law applies fully: partners never see reading detail, notes, highlights, or Heart Check (`13-community.md`).
**Metrics:** partnership formation and 90-day survival rate; **WED retention lift for partnered teens vs. matched non-partnered teens** (the feature's core hypothesis); nudge→re-engagement conversion.

---

## Cross-feature acceptance criteria (apply to every feature)

1. Works at 360px width, one-handed.
2. Survives offline/network-drop with queued sync or honest messaging (`06-user-flows.md` flow 21).
3. Respects hierarchy scoping and RBAC; role-gated UI is invisible, not disabled.
4. Emits analytics events per the taxonomy in `14-analytics.md`.
5. Meets WCAG 2.1 AA (`09-design-principles.md`).
6. All copy passes the voice/tone review (`11-content-strategy.md`).
7. No dark patterns: no fake urgency, no guilt mechanics, no attention traps (`01-vision.md`).
