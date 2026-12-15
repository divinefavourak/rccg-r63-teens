"""
Cash at the venue is for the Registration Department alone (December 2026).

A new permission, `registrations.cash`, for taking payment in cash at the desk
and marking the place paid. Given to the Registration Department and to the
super admin; the coordinators keep confirming applications but no longer take
money. Fixed codes, as in 0009.
"""
from django.db import migrations

CODE = 'registrations.cash'
LABEL = 'Take payment in cash at the venue'
GIVEN_TO = ('super_admin', 'registration_officer')
OLD_DESCRIPTION = ('Sees who registered or applied for events, confirms '
                   'applications and guests, and checks people in.')
NEW_DESCRIPTION = ('Sees who registered or applied for events, confirms '
                   'applications and guests, takes cash at the venue, '
                   'and checks people in.')


def forward(apps, schema_editor):
    Permission = apps.get_model('identity', 'Permission')
    Role = apps.get_model('identity', 'Role')
    RolePermission = apps.get_model('identity', 'RolePermission')
    permission, _ = Permission.objects.get_or_create(code=CODE, defaults={'label': LABEL})
    for role in Role.objects.filter(code__in=GIVEN_TO):
        RolePermission.objects.get_or_create(role=role, permission=permission)
    Role.objects.filter(code='registration_officer', description=OLD_DESCRIPTION).update(
        description=NEW_DESCRIPTION)


def backward(apps, schema_editor):
    Permission = apps.get_model('identity', 'Permission')
    Role = apps.get_model('identity', 'Role')
    Role.objects.filter(code='registration_officer', description=NEW_DESCRIPTION).update(
        description=OLD_DESCRIPTION)
    Permission.objects.filter(code=CODE).delete()


class Migration(migrations.Migration):
    dependencies = [('identity', '0009_registration_department')]
    operations = [migrations.RunPython(forward, backward)]
