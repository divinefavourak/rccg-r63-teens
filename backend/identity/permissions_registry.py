"""
Code-defined permission vocabulary and the canonical role seed.

Per the Phase 1B decision: permission *identifiers* are defined here in code (a
controlled, type-safe vocabulary — no arbitrary strings in the DB), while the
Role<->Permission *relationships* are stored in the database and editable by
administrators (reconfigure authority without a deploy). `seed_rbac` reconciles
the database to this registry idempotently.

Only identity/authorization-domain permissions are registered in this phase.
Later phases add their own (e.g. `events.create`, `content.publish`) by
extending REGISTRY — the verbs below already exist for them.
"""


class Verb:
    VIEW = 'view'
    CREATE = 'create'
    UPDATE = 'update'
    DELETE = 'delete'
    APPROVE = 'approve'
    PUBLISH = 'publish'
    MANAGE = 'manage'   # umbrella: full control of the resource


def perm(resource, verb):
    return f'{resource}.{verb}'


class Perm:
    """Canonical permission codes."""
    # Identity / authorization domain
    USERS_VIEW = 'users.view'
    USERS_MANAGE = 'users.manage'
    PROFILES_VIEW = 'profiles.view'
    PROFILES_MANAGE = 'profiles.manage'
    MEMBERSHIPS_VIEW = 'memberships.view'
    MEMBERSHIPS_MANAGE = 'memberships.manage'
    ROLES_VIEW = 'roles.view'
    ROLES_ASSIGN = 'roles.assign'
    ROLES_MANAGE = 'roles.manage'
    HIERARCHY_VIEW = 'hierarchy.view'
    HIERARCHY_MANAGE = 'hierarchy.manage'
    # Content (devotionals, manuals, articles)
    CONTENT_VIEW = 'content.view'
    CONTENT_PUBLISH = 'content.publish'
    CONTENT_MANAGE = 'content.manage'
    # Bible/Scripture text (translations, books, chapters, verses).
    # Reading Scripture needs no permission — it is public. This gates writes only.
    BIBLE_MANAGE = 'bible.manage'
    # Media (podcasts, videos)
    MEDIA_MANAGE = 'media.manage'
    # Events, registrations, check-in
    EVENTS_VIEW = 'events.view'
    EVENTS_MANAGE = 'events.manage'
    EVENTS_CHECKIN = 'events.checkin'
    # Payments
    PAYMENTS_VIEW = 'payments.view'
    PAYMENTS_MANAGE = 'payments.manage'
    # Checking bank-transfer receipts against the statement and recording the
    # money: `payments/receipts.py`. Narrower than manage, which refunds.
    PAYMENTS_RECONCILE = 'payments.reconcile'
    # The registration desk (`events/applications.py`): everyone who registered
    # or applied for an event, with the totals, and deciding applications. Held
    # where the person's home node, or a guest's event, sits in their subtree.
    REGISTRATIONS_VIEW = 'registrations.view'
    REGISTRATIONS_APPROVE = 'registrations.approve'
    # Taking money in cash at the venue and marking the place paid. The
    # Registration Department alone: coordinators confirm, the desk takes money.
    REGISTRATIONS_CASH = 'registrations.cash'
    # Making an event's tribes, with their colours, and giving everyone
    # registered a tribe (`events/tribes.py`). The Registration Department.
    REGISTRATIONS_TRIBES = 'registrations.tribes'


# (code, human label) — the full registered vocabulary for this phase.
REGISTRY = [
    (Perm.USERS_VIEW, 'View users'),
    (Perm.USERS_MANAGE, 'Manage users'),
    (Perm.PROFILES_VIEW, 'View profiles'),
    (Perm.PROFILES_MANAGE, 'Manage profiles'),
    (Perm.MEMBERSHIPS_VIEW, 'View memberships'),
    (Perm.MEMBERSHIPS_MANAGE, 'Manage memberships'),
    (Perm.ROLES_VIEW, 'View roles'),
    (Perm.ROLES_ASSIGN, 'Assign roles'),
    (Perm.ROLES_MANAGE, 'Manage roles & permissions'),
    (Perm.HIERARCHY_VIEW, 'View organization hierarchy'),
    (Perm.HIERARCHY_MANAGE, 'Manage organization hierarchy'),
    (Perm.CONTENT_VIEW, 'View unpublished/all content'),
    (Perm.CONTENT_PUBLISH, 'Publish content'),
    (Perm.CONTENT_MANAGE, 'Create/edit/delete content'),
    (Perm.BIBLE_MANAGE, 'Manage Bible translations and Scripture text'),
    (Perm.MEDIA_MANAGE, 'Create/edit/delete media'),
    (Perm.EVENTS_VIEW, 'View event management data'),
    (Perm.EVENTS_MANAGE, 'Create/edit events and registrations'),
    (Perm.EVENTS_CHECKIN, 'Check in event attendees'),
    (Perm.PAYMENTS_VIEW, 'View payments/reconciliation'),
    (Perm.PAYMENTS_MANAGE, 'Manage payments/refunds'),
    (Perm.PAYMENTS_RECONCILE, 'Verify transfer receipts and reconcile payments'),
    (Perm.REGISTRATIONS_VIEW, 'See who registered or applied for events, with the totals'),
    (Perm.REGISTRATIONS_APPROVE, 'Confirm or decline applications to come to an event'),
    (Perm.REGISTRATIONS_CASH, 'Take payment in cash at the venue'),
    (Perm.REGISTRATIONS_TRIBES, 'Make tribes and give people their tribe'),
]

ALL_PERMISSION_CODES = [code for code, _ in REGISTRY]


# Node types (mirror hierarchy.NodeType values) a role may be assigned at.
# Kept as plain strings to avoid importing hierarchy at module import time.
_NATIONAL, _REGION, _PROVINCE, _ZONE, _AREA, _PARISH = (
    'national', 'region', 'province', 'zone', 'area', 'parish',
)

# Canonical roles. `permissions` is a list of Perm codes; `allowed_node_types`
# constrains where a RoleAssignment for this role may be scoped.
ROLE_SEED = [
    {
        'code': 'super_admin',
        'label': 'Super Admin',
        'allowed_node_types': [_NATIONAL],
        'permissions': ALL_PERMISSION_CODES,
        'is_system': True,
    },
    {
        'code': 'national_coordinator',
        'label': 'National Coordinator',
        'allowed_node_types': [_NATIONAL],
        'permissions': [
            Perm.USERS_VIEW, Perm.USERS_MANAGE, Perm.PROFILES_VIEW,
            Perm.MEMBERSHIPS_VIEW, Perm.MEMBERSHIPS_MANAGE,
            Perm.ROLES_VIEW, Perm.ROLES_ASSIGN,
            Perm.HIERARCHY_VIEW, Perm.HIERARCHY_MANAGE,
            Perm.CONTENT_VIEW, Perm.CONTENT_PUBLISH, Perm.CONTENT_MANAGE,
            # Scripture text is global content ops, not a regional concern.
            Perm.BIBLE_MANAGE,
            Perm.MEDIA_MANAGE, Perm.EVENTS_VIEW, Perm.EVENTS_MANAGE,
            Perm.EVENTS_CHECKIN, Perm.PAYMENTS_VIEW, Perm.PAYMENTS_MANAGE,
            Perm.PAYMENTS_RECONCILE,
            Perm.REGISTRATIONS_VIEW, Perm.REGISTRATIONS_APPROVE,
        ],
        'is_system': True,
    },
    {
        'code': 'regional_coordinator',
        'label': 'Regional Coordinator',
        'allowed_node_types': [_REGION],
        'permissions': [
            Perm.USERS_VIEW, Perm.USERS_MANAGE, Perm.PROFILES_VIEW,
            Perm.MEMBERSHIPS_VIEW, Perm.MEMBERSHIPS_MANAGE,
            Perm.ROLES_VIEW, Perm.ROLES_ASSIGN, Perm.HIERARCHY_VIEW,
            Perm.CONTENT_VIEW, Perm.CONTENT_PUBLISH, Perm.CONTENT_MANAGE,
            Perm.MEDIA_MANAGE, Perm.EVENTS_VIEW, Perm.EVENTS_MANAGE,
            # Checks the transfer receipts its provinces send for group
            # registrations.
            Perm.EVENTS_CHECKIN, Perm.PAYMENTS_VIEW, Perm.PAYMENTS_RECONCILE,
            Perm.REGISTRATIONS_VIEW, Perm.REGISTRATIONS_APPROVE,
        ],
        'is_system': True,
    },
    {
        'code': 'province_coordinator',
        'label': 'Province Coordinator',
        'allowed_node_types': [_PROVINCE],
        'permissions': [
            # users.manage and roles.assign since November 2026 (migration
            # identity/0008): a province coordinator corrects their people's
            # details and appoints teachers and parish leaders in their own
            # province. Both reach only their province: user management is
            # scoped by membership (users.views.UserViewSet), and a grant by
            # the subset and node rules (authorization.can_assign).
            Perm.USERS_VIEW, Perm.USERS_MANAGE, Perm.PROFILES_VIEW,
            Perm.MEMBERSHIPS_VIEW, Perm.MEMBERSHIPS_MANAGE,
            Perm.ROLES_VIEW, Perm.ROLES_ASSIGN, Perm.HIERARCHY_VIEW,
            Perm.CONTENT_VIEW, Perm.EVENTS_VIEW, Perm.EVENTS_MANAGE,
            Perm.EVENTS_CHECKIN, Perm.PAYMENTS_VIEW,
            # Confirms the applications of the people in their province
            # (December 2026, migration identity/0009).
            Perm.REGISTRATIONS_VIEW, Perm.REGISTRATIONS_APPROVE,
        ],
        'is_system': True,
    },
    {
        'code': 'parish_leader',
        'label': 'Parish Leader',
        'allowed_node_types': [_PARISH],
        'permissions': [
            Perm.USERS_VIEW, Perm.PROFILES_VIEW,
            Perm.MEMBERSHIPS_VIEW, Perm.HIERARCHY_VIEW,
            Perm.CONTENT_VIEW, Perm.EVENTS_VIEW, Perm.EVENTS_CHECKIN,
        ],
        'is_system': True,
    },
    {
        'code': 'teacher',
        'label': 'Teacher',
        # Province as well since November 2026 (migration identity/0008):
        # Region 63 had no areas or parishes loaded, so nobody could be made a
        # teacher. Move them down to their parish once the list is imported.
        'allowed_node_types': [_PARISH, _AREA, _PROVINCE],
        'permissions': [
            Perm.USERS_VIEW, Perm.PROFILES_VIEW,
            Perm.CONTENT_VIEW, Perm.EVENTS_CHECKIN,
        ],
        'is_system': True,
    },
    {
        # In charge of devotionals, manuals, articles and media for the whole
        # region (or country): writes them, and reviews other people's. Content
        # is not scoped to a node yet, so this reaches all of it wherever it is
        # granted; the node only records who appointed them and for which area.
        #
        # Holding both `content.manage` and `content.publish` does not let them
        # approve their own submission — the two-person rule compares people,
        # not permissions — so a lone Content Manager still needs a second
        # reviewer (another Content Manager or a coordinator).
        'code': 'content_manager',
        'label': 'Content Manager',
        'description': 'Writes, reviews and publishes devotionals, manuals, '
                       'articles and media.',
        'allowed_node_types': [_NATIONAL, _REGION],
        'permissions': [
            Perm.HIERARCHY_VIEW,
            Perm.CONTENT_VIEW, Perm.CONTENT_PUBLISH, Perm.CONTENT_MANAGE,
            Perm.MEDIA_MANAGE,
        ],
        'is_system': True,
    },
    {
        # The registration department (December 2026, migration identity/0009).
        # Sees everyone who registered or applied for the events in their part
        # of the church, with the totals, and confirms applications: guests
        # from outside the region, people with no province, and anyone whose
        # coordinator has not got to them yet. Checks people in at the door.
        # Not events.manage: they do not edit events or run groups.
        'code': 'registration_officer',
        'label': 'Registration Department',
        'description': 'Sees who registered or applied for events, confirms '
                       'applications and guests, takes cash at the venue, '
                       'makes the tribes, and checks people in.',
        'allowed_node_types': [_NATIONAL, _REGION],
        'permissions': [
            Perm.HIERARCHY_VIEW, Perm.EVENTS_VIEW, Perm.EVENTS_CHECKIN,
            Perm.REGISTRATIONS_VIEW, Perm.REGISTRATIONS_APPROVE, Perm.REGISTRATIONS_CASH,
            Perm.REGISTRATIONS_TRIBES,
        ],
        'is_system': True,
    },
    {
        'code': 'teen',
        'label': 'Teen',
        'allowed_node_types': [_PARISH],
        'permissions': [],  # self-service only; guarded by object ownership, not roles
        'is_system': True,
    },
    {
        'code': 'parent',
        'label': 'Parent',
        'allowed_node_types': [],   # linked to a teen, not an org node (future)
        'permissions': [],
        'is_system': True,
    },
]
