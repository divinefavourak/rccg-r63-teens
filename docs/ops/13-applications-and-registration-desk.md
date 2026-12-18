# Applications, guests and the registration desk

Since December 2026 a teen does not have to wait for their coordinator to
register them for an event. They **apply** in the app (or on the website); the
coordinator for their province **confirms** it. People from outside the region
apply **as guests**, and the **Registration Department** confirms them. The code
is `backend/events/applications.py`; the API is `backend/events/desk_views.py`.

## Turning it on for an event

Console → **Events** → edit the event → under *Who registers*, tick
**People can apply themselves**. Save.

It works with whichever of the three *Who registers* choices is set. With
*Coordinators only* still chosen, coordinators can keep registering groups and
handing out codes, and anyone without a code applies instead.

## What happens to an application

| Step | What the teen sees | What the desk sees |
|---|---|---|
| Applies | "Applied · your coordinator will confirm" on their ticket. Their place is held. They can make their **"I'm coming" card** at once, from the ticket. | A row under **To confirm** |
| Confirmed, free event | "You are in!" push and email. Confirmed. | Confirmed |
| Confirmed, paid event | "Your application is confirmed" push. **Pay** appears on the ticket (or the bank-transfer receipt upload). The unpaid-place clock starts now, not when they applied. | Confirmed, not paid yet |
| Declined | "About your application" push, with the reason. The place is given back. | Declined |

An application cannot be paid for before it is confirmed, and one waiting is
never released for not being paid.

**Confirming is not checking in.** They are separate steps. Confirming an
application never checks the person in, and the door scanner turns away an
application nobody has confirmed ("Application not confirmed: send them to the
registration desk"). Check-in happens at the door, or with **Check in** on the
desk, once the person is confirmed and paid.

### Paying in cash at the venue

A guest (or anyone) who applied and pays physically on the day: on the desk,
**Paid ₦… in cash**. Enter the amount received. This confirms the application,
marks the ticket paid (`CASH-<ticket>` as the reference, with who took the money
and when in the internal notes) and confirms the place. It does **not** check
them in; press **Check in** (or scan them) when they go through. It also works
for someone confirmed earlier who never paid online.

**Only the Registration Department takes cash** (permission
`registrations.cash`, migration `identity/0010`). Coordinators confirm
applications but do not see the cash button, and the API refuses them. A
super admin can give `registrations.cash` to another role on the Roles screen.

## Registering children, and groups

Children (and any group) are registered by their **coordinator**, not through
an application: whoever holds `events.manage` for their part of the church
(province, regional or national coordinator). A parish leader asks their
province coordinator. The event must have **group registration** ticked (under
*Who registers*), alongside *People can apply themselves* if it takes both.

1. **Make the group**: app → Teacher tools → *Groups* → *New group*, then
   choose the event (Console → Events → *Groups* on the web). Say how many boys and girls, a
   contact email and phone, and tick that parents have consented. Each seat
   gets a ticket number and a claim code.
2. **Name the children**: on the group, *Names on seats*: each child's name,
   age, and a parent's name and phone. A child's seat is never claimed; the
   desk and the door find it by ticket number or name, and the desk shows
   **Call parent** with the parent's number. Once a parent is on a seat, its
   claim code is no longer shown or shared, and the seat cannot be claimed.
   The ticket sheet (Copy, Share, Tickets CSV/PDF) is still there for a group
   of children: it lists their ticket numbers and names. Older teens with phones can claim
   their own seat with its code instead.
3. **Pay for the group once**: online, by a bank-transfer receipt (manual
   events), or **in cash at the venue**: the Registration Department presses
   **Group GRP-… paid ₦… in cash** on any seat of the group. The full balance
   is required; every seat is then paid and confirmed at once (one `CASH-GRP-…`
   payment, counted with the cash in reconciliation).
   Cash is refused (for a group or one person) while a transfer receipt for it
   is waiting to be checked: verify or reject the receipt first, so the money is
   never counted twice.
   Cash is also refused while an **online checkout** for the same money was
   opened in the last 30 minutes (it may still be paid); the message says when
   to try again. A checkout Squad says was paid is recorded first, and then
   nothing is owed. Older open checkouts are cancelled when the cash is taken;
   if one is paid online after all, it is recorded with `late_after_cash` in
   its metadata and logged as an error: refund it, nothing is settled twice.
4. **Check in** each child at the door or on the desk, as usual.

Group seats are not applications: nobody has to confirm them, and they appear
on the desk under the coordinator's province, marked *Group GRP-…*. A single
child seat cannot be paid for on its own: the money goes against the group.

## Push notifications

| When | Who gets a push |
|---|---|
| A teen applies | The **province coordinator(s)** of their province (or the next level up if the province has none). For a **guest**, whoever holds `registrations.approve` where the event is held: the **Registration Department** and the regional coordinator. Tapping it opens the event on the desk. |
| Their application is confirmed / paid in cash | The teen: "You are in!" (or "Your application is confirmed" when they still have to pay) |
| Declined | The teen, with the reason |
| Checked in | The teen (as before) |

Coordinators' pushes respect their quiet hours; the teen's confirmations do not.

## Who confirms whom

| Applicant | Their registration belongs to | Confirmed by |
|---|---|---|
| Someone in a province (their primary membership, or the province they picked on the form) | That node | The **Province Coordinator** there, or anyone above (regional, national), or the **Registration Department** |
| A **guest** (another region or church), or someone with no province | The event's own node | The **Registration Department** (or a regional/national coordinator) |

Someone whose account is placed in **another region** comes as a guest
automatically, ticked or not. An event that takes applications is shown to
teens in every region, so they can find it and apply.

**Who sees what at the desk.** Whoever holds `registrations.view` where the
event is held, at its node or above, sees the **whole event**: every province,
every guest, everyone from outside the region, and can confirm any of them.
That is the Registration Department and the Regional Coordinator for a
regional camp (and the region and above for an event with no owner). A
Province Coordinator sees and confirms only their own province's people.

This is two new permissions, `registrations.view` and `registrations.approve`,
held at a node and reaching its subtree like every other permission. Migration
`identity/0009` gives both to Super Admin and the National, Regional and Province
Coordinator roles.

## Giving someone the Registration Department role

Console → **People** → open the person → **Give a role** → *Registration
Department*, at the region. Or from a shell:

```bash
python manage.py grant_role <username-or-email> registration_officer "<region name>"
```

The role holds `registrations.view`, `registrations.approve`, `events.view`,
`events.checkin` and `hierarchy.view`. It does **not** hold `events.manage`: the
department cannot edit events, run groups or move beds. It can be granted at a
region or nationally.

## Where the desk is

- **In the app**: Teacher tools. The Registration Department gets a **Desk**
  tab; a coordinator gets a **Registration desk** card on Home (their nav is
  already full). Each event shows how many are coming, how many are waiting to
  be confirmed, guests, boys and girls, paid and checked in, and where people
  come from; then the people, with **Confirm application** / **Decline**,
  **Paid in cash** (registration department only) and **Check in** as separate
  buttons.
- **On the web**: Console → **Registration desk**. The same, as a table, with
  **Download spreadsheet** (a CSV of exactly the list on screen).

## The endpoints

```
GET  /api/v1/events/desk/events/                    upcoming events, each with totals (?past=true)
GET  /api/v1/events/desk/events/<id>/               one event: totals, by_province, can_approve, can_check_in, whole_event
GET  /api/v1/events/desk/registrations/?event=<id>  people; show=awaiting|coming|confirmed|owing|checked_in|guests|declined|applied, search=, province=, gender=
GET  /api/v1/events/desk/registrations/export/?event=<id>   the same, as CSV
POST /api/v1/events/desk/registrations/<id>/approve/        {"paid_cash": true, "amount": "15000"} to take cash (registration department)
POST /api/v1/events/desk/registrations/<id>/group-cash/     {"amount": "70000"}: a seat's whole group paid in cash (registration department)
POST /api/v1/events/desk/registrations/<id>/checkin/        let them in (confirmed and paid only)
POST /api/v1/events/desk/registrations/<id>/decline/        {"reason": "..."}
```

## Tribes

Everyone registered for an event is put in a tribe, and each tribe has its own
colour. The Registration Department runs them (permission
`registrations.tribes`, migration `identity/0011`); other desk users only see
them.

1. Console → Registration desk → pick the event. The **Tribes** card is under
   "Where they come from".
2. **Add the Faith Tribe tribes** makes AYỌ̀, ỌṄỤ, MURNA, IDARA, OGHỌGHỌ,
   SIMCHA and CHARA in one go, each in a different colour. **New tribe** adds
   any other: type the name and pick a colour (or **Random**).
3. Click a tribe to rename it or change its colour. A tribe can be removed
   only while nobody is in it.
4. From the moment an event has tribes, everyone who registers is put in one
   at random, taken from the tribes with the fewest people so they stay even.
   Their tribe is in the "registration received" email and on their ticket.
5. People who registered before the tribes existed are counted under the
   card. **Give them a tribe at random** puts each in one the same way, then
   emails them and sends a message in the app. Nobody who already has a tribe
   is moved.

The tribe shows on the ticket in the app and on the website from the moment
it is given, confirmed or not; on the "I'm attending" badge under the full
name, in its colour; on each row of the desk; and in the spreadsheet.
Code: `backend/events/tribes.py`; endpoints `desk/events/<id>/tribes/`,
`desk/events/<id>/tribes/give/` and `desk/tribes/<id>/`.

## The "I'm attending" badge

The card a teen makes from their ticket is now, by default, a **badge**: their
photo on a white ID badge hanging from a lanyard, on deep crimson with gold
sparkles. Along the top, the **RCCG seal**, the **Faith Tribe** logo and the
**DTCE Junior Church Global** logo on gold-rimmed medallions, with the region
under them. Beside the badge: "I'll be" in script, **ATTENDING** in yellow, the
event's name in white, its theme, and a line inviting friends. Under it all,
the **date**, the **venue and time**, and the event's link. The badge shows the
teen's full name (on two lines when long) and, under it, their **tribe** in the
tribe's colour; nothing there until they have one.

Drawn by `backend/events/coming_badge.py`. Fonts: **Montserrat** and
**Sacramento**, both under the SIL Open Font License (licences in
`backend/events/assets/OFL-*.txt`), so they ship with the app. If the church
licenses other fonts, put the files on the server under the names listed in
`_SCRIPT_CHOICES` / `_BOLD_CHOICES` in that file; they are used instead and are
never committed. The logos are `rccg-seal.png`, `faith-tribe-logo.png` and
`dtce-global-logo.png` in the same folder.

The teen can still pick the **Poster** or **Simple** design, the words, the
colour (red is new) and the size.

## The "I will be attending" poster

The **poster** design is in
the style of a programme flier: a glowing background (the event's flier
blurred into it, when there is one), the Faith Tribe logo and the region, the
event's **theme** in gold, the teen's photo in a dark frame, an **"I WILL BE /
ATTENDING"** ribbon, and a bar with the event's **date, venue and time**. The
teen can still pick the words ("I will be attending", "I'm coming!", "I'll be
there!"), the colour, the size, and the older **Simple** design.

Set the theme in Console → Events → the event → **Theme** (e.g.
"Transfiguration"). Without one, the poster shows the event's title there.
Drawn by `backend/events/coming_poster.py`; fonts are Oswald and Pirata One
(SIL Open Font License, in `backend/events/assets/`).
