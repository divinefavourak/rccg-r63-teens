"""
During an event: what the app reads, and where the organisers write it. The
rules are in `programme.py`; these views only ask them.

    GET    live/<event>/                              the timetable, outlines and updates for me
    GET    programme/<event>/                         all of it, drafts too, for the Console
    POST   programme/<event>/sessions/                add to the timetable
    PATCH  programme/sessions/<id>/                   change it (DELETE removes it, outlines too)
    PUT    programme/sessions/<id>/outlines/<section>/  write that section's outline (or DELETE)
    POST   programme/<event>/updates/                 tell everyone something
    DELETE programme/updates/<id>/                    take an update down

Times are read and given in the event's own time zone, so "09:00" typed in the
Console is nine o'clock at the camp.
"""
from zoneinfo import ZoneInfo

from django.http import Http404
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import permissions, serializers, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from common.dates import app_timezone
from identity.authorization import HasPermission
from identity.permissions_registry import Perm

from . import programme
from .models import Event, EventSession, EventUpdate, SessionOutline


def _zone(event):
    try:
        return ZoneInfo(event.timezone_name)
    except Exception:  # A name typed wrong, or blank.
        return app_timezone()


class SessionSerializer(serializers.ModelSerializer):
    class Meta:
        model = EventSession
        fields = ['title', 'starts_at', 'ends_at', 'venue', 'note', 'section']

    def get_fields(self):
        fields = super().get_fields()
        zone = self.context.get('zone')
        if zone:
            fields['starts_at'] = serializers.DateTimeField(default_timezone=zone)
            fields['ends_at'] = serializers.DateTimeField(
                default_timezone=zone, required=False, allow_null=True)
        return fields

    def validate(self, attrs):
        starts = attrs.get('starts_at', getattr(self.instance, 'starts_at', None))
        ends = attrs.get('ends_at', getattr(self.instance, 'ends_at', None))
        if starts and ends and ends <= starts:
            raise serializers.ValidationError({'ends_at': 'It must end after it starts.'})
        return attrs


class OutlineSerializer(serializers.ModelSerializer):
    class Meta:
        model = SessionOutline
        fields = ['title', 'passages', 'memory_verse', 'body', 'questions',
                  'teacher_notes', 'is_published']


class UpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = EventUpdate
        fields = ['title', 'body']


class LiveView(APIView):
    """The event as it happens. Open to guests, who get the timetable alone."""

    permission_classes = [permissions.AllowAny]

    @extend_schema(responses={200: dict})
    def get(self, request, pk):
        event = programme.find_event(request.user, pk)
        if event is None:
            raise Http404
        return Response(programme.live(request.user, event))


class _ManageView(APIView):
    """For whoever runs the event: `events.manage` over this very event."""

    permission_classes = [permissions.IsAuthenticated, HasPermission(Perm.EVENTS_MANAGE)]

    def allow(self, event):
        if not programme.can_manage(self.request.user, event):
            raise PermissionDenied('You do not manage this event.')
        return event

    def event(self, pk):
        return self.allow(get_object_or_404(Event, pk=pk))

    def session(self, pk):
        session = get_object_or_404(EventSession.objects.select_related('event'), pk=pk)
        self.allow(session.event)
        return session


def _managed(session, zone):
    """A session as the Console edits it: local times, and every outline."""
    outlines = [
        {**programme.outline_payload(outline, teacher=True), 'is_published': outline.is_published}
        for outline in session.outlines.all()
    ]
    return {
        **programme.session_payload(session, outlines),
        'starts_at': session.starts_at.astimezone(zone).isoformat(),
        'ends_at': session.ends_at.astimezone(zone).isoformat() if session.ends_at else None,
    }


class ProgrammeView(_ManageView):
    @extend_schema(responses={200: dict})
    def get(self, request, pk):
        event = self.event(pk)
        zone = _zone(event)
        return Response({
            'event': str(event.id),
            'sessions': [_managed(s, zone) for s in event.sessions.prefetch_related('outlines')],
            'updates': [programme.update_payload(u) for u in event.updates.all()[:50]],
            'people_to_tell': programme.people_to_tell(event).count(),
        })


class SessionsView(_ManageView):
    @extend_schema(request=SessionSerializer, responses={201: dict})
    def post(self, request, pk):
        event = self.event(pk)
        zone = _zone(event)
        serializer = SessionSerializer(data=request.data, context={'zone': zone})
        serializer.is_valid(raise_exception=True)
        session = serializer.save(event=event)
        return Response(_managed(session, zone), status=status.HTTP_201_CREATED)


class SessionView(_ManageView):
    @extend_schema(request=SessionSerializer, responses={200: dict})
    def patch(self, request, pk):
        session = self.session(pk)
        zone = _zone(session.event)
        serializer = SessionSerializer(
            session, data=request.data, partial=True, context={'zone': zone})
        serializer.is_valid(raise_exception=True)
        return Response(_managed(serializer.save(), zone))

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        self.session(pk).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class OutlineView(_ManageView):
    def section(self, value):
        if value not in EventSession.Section.values:
            raise Http404
        return value

    @extend_schema(request=OutlineSerializer, responses={200: dict})
    def put(self, request, pk, section):
        session = self.session(pk)
        section = self.section(section)
        serializer = OutlineSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        SessionOutline.objects.update_or_create(
            session=session, section=section,
            defaults={**serializer.validated_data, 'updated_by': request.user})
        return Response(_managed(session, _zone(session.event)))

    @extend_schema(responses={204: None})
    def delete(self, request, pk, section):
        self.session(pk).outlines.filter(section=self.section(section)).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class UpdatesView(_ManageView):
    @extend_schema(request=UpdateSerializer, responses={201: dict})
    def post(self, request, pk):
        event = self.event(pk)
        # A draft or an archived event has nobody who could open the message.
        if event.status != Event.Status.PUBLISHED:
            return Response({'detail': 'Publish the event before you send an update.'},
                            status=status.HTTP_409_CONFLICT)
        serializer = UpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        update = programme.post_update(
            event, request.user, serializer.validated_data['title'],
            serializer.validated_data.get('body', ''))
        return Response(programme.update_payload(update), status=status.HTTP_201_CREATED)


class UpdateView(_ManageView):
    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        update = get_object_or_404(EventUpdate.objects.select_related('event'), pk=pk)
        self.allow(update.event)
        update.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
