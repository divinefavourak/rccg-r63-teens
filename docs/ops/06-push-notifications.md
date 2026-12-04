# 06 — Push notification setup

The notification service is complete and correct with one deliberate gap:
**delivery is behind a pluggable backend, and the default only logs.** This runbook
turns on real WebPush.

> **This page is about browsers.** Push to the native app is a separate
> transport with its own switch (`NOTIFICATIONS_DEVICE_PUSH_BACKEND`) and its own
> setup (an EAS build and, for Android, Firebase). The steps are in
> [`mobile/README.md`](../../mobile/README.md), under *A build you can install,
> and push notifications*.

Until you do this, the product behaves correctly in every respect *except the
interruption itself* — preferences are honoured, the in-app inbox fills, dedupe
works, the habit ladder runs. No teen's phone ever buzzes. For a habit-formation
product that is a real gap, but it is a safe one: nothing breaks, it just stays
quiet.

`verify_deployment` reports this as a **FAILURE in production** (DEBUG off) and a
warning in development.

---

## What WebPush needs

1. **A VAPID key pair** — identifies your server to the browser push services.
   Generate once and keep the private key secret; you normally keep the same pair
   for the life of the deployment (see *Rotating the VAPID keys* below for when and
   how to change it).

   ```bash
   pip install pywebpush py-vapid
   vapid --gen        # writes private_key.pem / public_key.pem
   vapid --applicationServerKey   # the base64 public key the frontend needs
   ```

2. **`pywebpush` installed** in the backend environment. It is in `requirements.txt`, so a deploy installs it.

3. **The web app built with the public key.** The web app (`mobile/`, deployed
   to `app.thefaithtribe.live`) reads it from `EXPO_PUBLIC_VAPID_PUBLIC_KEY` when
   it is built. Set that on the web app's Vercel project to the same value as
   `VAPID_PUBLIC_KEY` below and redeploy. Without it the web app treats push as
   unsupported: it never asks for permission and never subscribes.

---

## Configuration

Set these secrets (see [07 — Production secrets](07-production-secrets.md)):

```bash
NOTIFICATIONS_PUSH_BACKEND=notifications.push.WebPushBackend
VAPID_PRIVATE_KEY=<contents of private_key.pem>
VAPID_PUBLIC_KEY=<base64 application server key>
VAPID_ADMIN_EMAIL=ops@yourdomain.org
```

Leave `NOTIFICATIONS_PUSH_BACKEND` unset (or at `LoggingPushBackend`) in
development so local runs never try to hit real push services.

---

## Verify

```bash
python manage.py verify_deployment    # "notification backend configured"
```

It checks, in order: the backend is `WebPushBackend`, both VAPID keys are set, and
`pywebpush` imports. Each failure names the specific missing piece.

End-to-end (needs a real browser subscription):

1. Subscribe a browser (frontend, or a manual `POST /api/v1/notifications/push/`).
2. Trigger a send — e.g. publish today's devotional and wait for a ladder tick, or
   send a test event notification.
3. Confirm the push arrives **and** the inbox row exists
   (`GET /api/v1/notifications/inbox/`). Both, always — the inbox is the durable
   record; push is the interruption.

---

## Checking it from a phone

In the app, **Me → Settings → Reminders → What you hear about** has a **Send me a
test notification** button. It calls `POST /api/v1/notifications/test/`, which
sends one fixed message to the person asking and answers with what became of it:

| Answer | What it means |
|---|---|
| `sent` | A real push backend accepted it for one of their browsers or phones. |
| `not_registered` | The server knows no browser or phone for this account. Permission was never granted on that device, or the app has not been opened since. |
| `not_switched_on` | Their device is registered, but the backend that serves it is still the logging one. Check `NOTIFICATIONS_PUSH_BACKEND` (browsers) and `NOTIFICATIONS_DEVICE_PUSH_BACKEND` (phones). |
| `delivery_failed` | The push service refused or could not be reached. The reason is in the server log. |

This needs no worker: it is sent inside the request. The timed reminders do need
the worker and beat (below), so a test that arrives proves delivery, not the clock.

## Operational notes

- **Dead endpoints self-retire.** When a browser drops a subscription, the push
  service returns 404/410; `WebPushBackend` catches it and deactivates that row
  rather than retrying forever. No manual cleanup needed. A retired endpoint is
  never revived: the browser can keep offering it, so `POST /notifications/push/`
  answers **410** (`code: subscription_gone`) and the web app drops it and
  subscribes afresh (`mobile/src/state/push.web.ts`). The app re-sends its
  address once a day, so a teen is without push for at most a day.
- **Every web push carries a TTL** (`WEB_PUSH_TTL_SECONDS` in
  `notifications/push.py`): how long the push service holds it for a device that
  is asleep or has the browser closed. pywebpush's default of 0 meant "now or
  never", and the push service still answered 201, so nearly every push to a
  sleeping phone was dropped without an error. Reminders are held 4 hours,
  receipts 3 days, everything else a day.
- **Every web push is sent with `Urgency: high`**, which asks Apple's and
  Google's push services to deliver it at once, low-power mode included, rather
  than hold it for the device's next wake-up. (Phones ask the same through
  Expo's `priority: high`.) It is a request, not a guarantee: a 201 from the
  push service means it accepted the message, not that the device got it, and
  a phone that is off or out of signal still gets it late or, past the TTL, not
  at all. How it looks on an iPhone (banner or
  not) is the person's own Settings → Notifications → Faith Tribe.
- **Registering again is always accepted.** `POST /notifications/push/` is an
  upsert on `endpoint`, and a browser sends the same endpoint again every day,
  after signing back in, and under a second account on a shared phone (the row
  moves to that account). Its serializer drops the model's uniqueness check, as
  the phone one does for `token`; with the check, every one of those was a 400
  and the browser went quiet (found 2026-12-04: Caddy's log showed almost every
  re-registration refused, the sign-out/sign-in one included).
- **Phones show pushes as heads-up alerts (Android).** From build 15 the app
  makes a high-importance channel, `alerts`, so a message drops down over the
  screen with sound and a buzz (lock-screen text stays private), and reports it
  on registering only if the channel was made
  (`PushDevice.channel`). The server sends each phone to the channel it reported
  and at `priority: high`; a phone on an older build reports none and keeps
  `default` (status bar only), because Expo does not show a push aimed at a
  channel the phone lacks. Android never lets an app raise an existing channel's
  importance, so a louder channel always needs a new id. The small status-bar
  icon is `mobile/assets/notification-icon.png` (white tree on transparent);
  browsers use the same tree as their `badge`.
- **One dead device never blocks the others** — each subscription is delivered
  independently, and a failure on one is logged and skipped.
- **The scheduler must be running.** The habit ladder, event reminders, and the
  devotional-gap alert are Celery beat tasks (`backend/backend/celery.py`). Push
  works without beat, but the *habit loop* does not — confirm the worker and beat
  processes are up, or that an outside timer is driving the schedule instead
  ([10 — Timed tasks without a worker](10-scheduler-without-a-worker.md)).
- **Quiet hours and the announcement cap are timezone-correct.** They bound the day
  in Africa/Lagos, not UTC, so a 00:30-Lagos send is filed on the right day.

---

## Rotating the VAPID keys

You keep the same key pair as long as it is uncompromised. **Rotate only when the
private key may have leaked** (exposed in a log, a repo, a shared screen). Rotation
is disruptive: the VAPID key is the identity every browser subscription is bound to,
so a new key **invalidates every existing subscription** — every teen's device must
re-subscribe before it can receive a push again. There is no in-place re-key.

1. Generate a fresh pair (`vapid --gen`), set `VAPID_PRIVATE_KEY` / `VAPID_PUBLIC_KEY`
   to the new values, and ship the new public key to the frontend.
2. Old subscriptions now fail delivery with 404/410, and `WebPushBackend` retires
   each one automatically — but until a device re-subscribes under the new key, that
   teen is inbox-only, no push.
3. Prompt clients to re-subscribe: the service worker should notice its
   `applicationServerKey` changed, call `pushManager.subscribe` again, and re-POST to
   `/api/v1/notifications/push/` (which upserts on endpoint).
4. If the rotation was prompted by a *leak*, treat it as a security incident too — a
   leaked VAPID private key lets a third party send pushes that appear to come from
   you.

Plan rotation for a low-traffic window and expect a dip in push reach until devices
re-subscribe.
