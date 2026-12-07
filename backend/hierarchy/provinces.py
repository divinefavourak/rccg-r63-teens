"""
Province names, read from the church tree.

`province` on accounts, teen profiles, event registrations and tickets used to be
a choices field holding one of seven fixed Lagos slugs (``lagos_province_9``).
That list was one region's, so a second region's teens could not say where they
were from. Those fields now hold the province's *name*, exactly as its node in
the tree spells it, and the list to choose from is the tree itself.

`clean_province` is the single gate a submitted value goes through:

* A legacy slug from an older client (``lagos_province_9``) is read as its name.
* A name matching an active province node (any case, any spacing) comes back
  spelled as the node spells it, so "lagos province 9" and "Lagos Province 9"
  never become two provinces in a report.
* Anything else is refused, unless the tree has no provinces at all (a fresh
  install before the tree is built), where there is nothing to check against.
"""
from django.core.exceptions import ValidationError

# The seven values the old choices field held. Kept only to read old data and
# old clients; nothing new is written as a slug.
LEGACY_PROVINCE_LABELS = {
    'lagos_province_9': 'Lagos Province 9',
    'lagos_province_28': 'Lagos Province 28',
    'lagos_province_69': 'Lagos Province 69',
    'lagos_province_84': 'Lagos Province 84',
    'lagos_province_86': 'Lagos Province 86',
    'lagos_province_104': 'Lagos Province 104',
    'regional_hq': 'Regional Headquarter',
}


# Every column holding a province name, as (app_label.Model, field). Looked up
# through the app registry so this module imports none of those apps.
PROVINCE_COLUMNS = (
    ('users.User', 'province'),
    ('profiles.TeenProfile', 'province'),
    ('events.EventRegistration', 'attendee_province'),
    ('tickets.Ticket', 'province'),
)


def _squash(value):
    return ' '.join((value or '').split())


def province_nodes():
    """Active province nodes people can belong to, holding bucket excluded."""
    from hierarchy.models import UNASSIGNED_NAME, HierarchyNode, NodeType

    return (HierarchyNode.objects
            .filter(node_type=NodeType.PROVINCE, is_active=True)
            .exclude(name__iexact=UNASSIGNED_NAME))


def clean_province(value):
    """The province name to store for ``value``; '' for blank.

    Raises ValidationError when the tree has provinces and none is called this.
    """
    from hierarchy.models import HierarchyNode, NodeType

    name = _squash(value)
    if not name:
        return ''
    name = LEGACY_PROVINCE_LABELS.get(name.lower(), name)

    match = province_nodes().filter(name__iexact=name).values_list('name', flat=True).first()
    if match:
        return match
    if not HierarchyNode.objects.filter(node_type=NodeType.PROVINCE).exists():
        return name
    raise ValidationError(f'There is no province called "{name}".')


def province_label(value):
    """A stored province value as people should read it."""
    value = _squash(value)
    return LEGACY_PROVINCE_LABELS.get(value.lower(), value)


def validate_province(value):
    """`clean_province` for a DRF serializer's ``validate_<field>`` method."""
    from rest_framework import serializers

    try:
        return clean_province(value)
    except ValidationError as exc:
        raise serializers.ValidationError(exc.messages[0])


def check_unique_province_name(name, exclude_pk=None):
    """Raise ValidationError if another province, in any region, has ``name``.

    The name is what accounts and registrations store, so two provinces sharing
    one could not be told apart.
    """
    from hierarchy.models import HierarchyNode, NodeType

    clash = (HierarchyNode.objects
             .filter(node_type=NodeType.PROVINCE, name__iexact=_squash(name))
             .exclude(pk=exclude_pk).first())
    if clash:
        region = clash.get_parent()
        raise ValidationError(
            f'There is already a province called "{clash.name}"'
            f'{f" in {region.name}" if region else ""}. Province names must be '
            f'different across all regions.')


def rename_province(old, new):
    """Point every stored province value at a renamed province. Returns rows changed."""
    from django.apps import apps

    old, new = _squash(old), _squash(new)
    if not old or old == new:
        return 0
    changed = 0
    for label, field in PROVINCE_COLUMNS:
        model = apps.get_model(label)
        changed += model.objects.filter(**{f'{field}__iexact': old}).update(**{field: new})
    return changed
