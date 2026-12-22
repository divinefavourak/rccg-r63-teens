"""
URL routing for the events app.
"""
from django.urls import path, include
from rest_framework.routers import DefaultRouter
from . import checkin_views, desk_views, programme_views, share_views, views

router = DefaultRouter()
router.register(r'events', views.EventViewSet, basename='event')
router.register(r'registrations', views.EventRegistrationViewSet, basename='registration')
router.register(r'bulk-uploads', views.EventBulkUploadViewSet, basename='event-bulk-upload')
router.register(r'audit-logs', views.RegistrationAuditLogViewSet, basename='audit-log')
router.register(r'hostels', views.HostelViewSet, basename='hostel')
router.register(r'batches', views.RegistrationBatchViewSet, basename='batch')

urlpatterns = [
    # Check-in at the door: `events.checkin` only, so a Teacher can use it.
    path('checkin/today/', checkin_views.CheckInTodayView.as_view(), name='checkin-today'),
    path('checkin/scan/', checkin_views.CheckInScanView.as_view(), name='checkin-scan'),
    path('checkin/search/', checkin_views.CheckInSearchView.as_view(), name='checkin-search'),
    # The registration desk (`desk_views.py`): who registered or applied, the
    # totals, and confirming applications. `registrations.view` and up.
    path('desk/events/', desk_views.DeskEventsView.as_view(), name='desk-events'),
    path('desk/events/<uuid:pk>/', desk_views.DeskEventView.as_view(), name='desk-event'),
    path('desk/events/<uuid:pk>/tribes/', desk_views.DeskTribesView.as_view(),
         name='desk-tribes'),
    path('desk/events/<uuid:pk>/tribes/give/', desk_views.DeskGiveTribesView.as_view(),
         name='desk-give-tribes'),
    path('desk/tribes/<uuid:pk>/', desk_views.DeskTribeView.as_view(), name='desk-tribe'),
    path('desk/registrations/', desk_views.DeskRegistrationsView.as_view(),
         name='desk-registrations'),
    path('desk/registrations/export/', desk_views.DeskExportView.as_view(),
         name='desk-export'),
    path('desk/registrations/<uuid:pk>/checkin/', desk_views.DeskCheckInView.as_view(),
         name='desk-checkin'),
    path('desk/registrations/<uuid:pk>/approve/', desk_views.ApproveApplicationView.as_view(),
         name='desk-approve'),
    path('desk/registrations/<uuid:pk>/group-cash/', desk_views.GroupCashView.as_view(),
         name='desk-group-cash'),
    path('desk/registrations/<uuid:pk>/decline/', desk_views.DeclineApplicationView.as_view(),
         name='desk-decline'),
    # During an event (`programme.py`): the timetable, the Bible study outlines
    # and the updates. `live/` is what the app reads; `programme/` is where
    # whoever runs the event writes them.
    path('live/<uuid:pk>/', programme_views.LiveView.as_view(), name='event-live'),
    path('programme/<uuid:pk>/', programme_views.ProgrammeView.as_view(), name='programme'),
    path('programme/<uuid:pk>/sessions/', programme_views.SessionsView.as_view(),
         name='programme-sessions'),
    path('programme/<uuid:pk>/updates/', programme_views.UpdatesView.as_view(),
         name='programme-updates'),
    path('programme/sessions/<uuid:pk>/', programme_views.SessionView.as_view(),
         name='programme-session'),
    path('programme/sessions/<uuid:pk>/outlines/<str:section>/',
         programme_views.OutlineView.as_view(), name='programme-outline'),
    path('programme/updates/<uuid:pk>/', programme_views.UpdateView.as_view(),
         name='programme-update'),
    # Before the router, whose `registrations/<pk>/` would take it.
    path('registrations/claim/', views.ClaimSeatView.as_view(), name='registration-claim'),
    # A shared event: the page a link in a WhatsApp status opens, and the
    # flier it shows as the preview. No login (events/share.py).
    path('share/<str:key>/', share_views.EventSharePageView.as_view(), name='event-share'),
    path('share/<str:key>/flier.jpg', share_views.EventShareFlierView.as_view(),
         name='event-share-flier'),
    path('', include(router.urls)),
]
