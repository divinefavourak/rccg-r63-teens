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
never released for not being paid. Scanning a waiting application at the door
confirms it (the volunteer has seen the person).

## Who confirms whom

| Applicant | Their registration belongs to | Confirmed by |
|---|---|---|
| Someone in a province (their primary membership, or the province they picked on the form) | That node | The **Province Coordinator** there, or anyone above (regional, national), or the **Registration Department** |
| A **guest** (another region or church), or someone with no province | The event's own node | The **Registration Department** (or a regional/national coordinator) |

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
  come from; then the people, with **Confirm** and **Decline** on each
  application.
- **On the web**: Console → **Registration desk**. The same, as a table, with
  **Download spreadsheet** (a CSV of exactly the list on screen).

## The endpoints

```
GET  /api/v1/events/desk/events/                    upcoming events, each with totals (?past=true)
GET  /api/v1/events/desk/events/<id>/               one event: totals, by_province, can_approve
GET  /api/v1/events/desk/registrations/?event=<id>  people; show=awaiting|coming|confirmed|guests|declined|applied, search=, province=, gender=
GET  /api/v1/events/desk/registrations/export/?event=<id>   the same, as CSV
POST /api/v1/events/desk/registrations/<id>/approve/
POST /api/v1/events/desk/registrations/<id>/decline/        {"reason": "..."}
```
