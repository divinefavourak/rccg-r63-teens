"""
Tribes are made by the Registration Department (December 2026).

A new permission, `registrations.tribes`: making an event's tribes, with their
colours, and giving everyone registered a tribe. Given to the Registration
Department and to the super admin. Fixed codes, as in 0009 and 0010.
"""
from django.db import migrations, transaction

CODE = 'registrations.tribes'
LABEL = 'Make tribes and give people their tribe'
GIVEN_TO = ('super_admin', 'registration_officer')
OLD_DESCRIPTION = ('Sees who registered or applied for events, confirms '
                   'applications and guests, takes cash at the venue, '
                   'and checks people in.')
NEW_DESCRIPTION = ('Sees who registered or applied for events, confirms '
                   'applications and guests, takes cash at the venue, '
                   'makes the tribes, and checks people in.')


def forward(apps, schema_editor):
    Permission = apps.get_model('identity', 'Permission')
    Role = apps.get_model('identity', 'Role')
    RolePermission = apps.get_model('identity', 'RolePermission')
    permission, _ = Permission.objects.get_or_create(code=CODE, defaults={'label': LABEL})
    for role in Role.objects.filter(code__in=GIVEN_TO):
        RolePermission.objects.get_or_create(role=role, permission=permission)
    Role.objects.filter(code='registration_officer', description=OLD_DESCRIPTION).update(
        description=NEW_DESCRIPTION)
    _forget_cached_authority()


def _forget_cached_authority():
    # Signals on RolePermission do not fire for a migration's historical
    # models, so cached authority would still lack (or keep) the permission.
    from identity.authorization import bump_authz_version

    def bump():
        try:
            bump_authz_version()
        except Exception:
            pass  # No cache to clear yet; it fills from the database.
    transaction.on_commit(bump)


def backward(apps, schema_editor):
    Permission = apps.get_model('identity', 'Permission')
    Role = apps.get_model('identity', 'Role')
    Role.objects.filter(code='registration_officer', description=NEW_DESCRIPTION).update(
        description=OLD_DESCRIPTION)
    Permission.objects.filter(code=CODE).delete()
    _forget_cached_authority()


class Migration(migrations.Migration):
    dependencies = [('identity', '0010_registration_department_takes_cash')]
    operations = [migrations.RunPython(forward, backward)]
