"""
The registration desk (December 2026).

- Two permissions: `registrations.view` (who registered or applied for an
  event, with the totals) and `registrations.approve` (confirm or decline an
  application).
- A new role, Registration Department (`registration_officer`), held at the
  region or nationally, with both, and with check-in for the door.
- The coordinators get both too, so a province coordinator confirms the
  applications of their own people.

Fixed codes rather than the live registry, as in 0007 and 0008: the earlier
seeds reconcile every system role, which would also undo anything an
administrator has changed on the Roles screen since.
"""
from django.db import migrations

NEW_PERMISSIONS = {
    'registrations.view': 'See who registered or applied for events, with the totals',
    'registrations.approve': 'Confirm or decline applications to come to an event',
}
GIVEN_TO = (
    'super_admin', 'national_coordinator', 'regional_coordinator', 'province_coordinator',
)
DESK = {
    'code': 'registration_officer',
    'label': 'Registration Department',
    'description': 'Sees who registered or applied for events, confirms '
                   'applications and guests, and checks people in.',
    'allowed_node_types': ['national', 'region'],
    'permissions': {
        'hierarchy.view': 'View organization hierarchy',
        'events.view': 'View event management data',
        'events.checkin': 'Check in event attendees',
        **NEW_PERMISSIONS,
    },
}


def forward(apps, schema_editor):
    Permission = apps.get_model('identity', 'Permission')
    Role = apps.get_model('identity', 'Role')
    RolePermission = apps.get_model('identity', 'RolePermission')

    permissions = {}
    for code, label in DESK['permissions'].items():
        permissions[code], _ = Permission.objects.get_or_create(code=code, defaults={'label': label})

    for role in Role.objects.filter(code__in=GIVEN_TO):
        for code in NEW_PERMISSIONS:
            RolePermission.objects.get_or_create(role=role, permission=permissions[code])

    desk, created = Role.objects.get_or_create(
        code=DESK['code'],
        defaults={
            'label': DESK['label'],
            'description': DESK['description'],
            'allowed_node_types': DESK['allowed_node_types'],
            'is_system': True,
        },
    )
    if created:
        for permission in permissions.values():
            RolePermission.objects.get_or_create(role=desk, permission=permission)


def backward(apps, schema_editor):
    Role = apps.get_model('identity', 'Role')
    RolePermission = apps.get_model('identity', 'RolePermission')
    RolePermission.objects.filter(
        role__code__in=GIVEN_TO, permission__code__in=list(NEW_PERMISSIONS)).delete()
    # The role stays if anyone holds it: its assignments protect it.
    desk = Role.objects.filter(code=DESK['code']).first()
    if desk is not None and not desk.assignments.exists():
        desk.delete()


class Migration(migrations.Migration):
    dependencies = [('identity', '0008_province_coordinators_appoint_teachers')]
    operations = [migrations.RunPython(forward, backward)]
