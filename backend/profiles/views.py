"""
Views for the profiles app.
"""
from rest_framework import viewsets, generics, status, permissions
from rest_framework.decorators import action
from rest_framework.response import Response
from django.shortcuts import get_object_or_404
from django.utils import timezone

from identity.authorization import HasPermission, IsSelfOrHasPermission, has_any_permission
from identity.permissions_registry import Perm
from django.contrib.auth import get_user_model

from .models import TeenProfile, DevotionalProgress, ManualProgress, Favorite, Goal
from .services import repair_profile
from .serializers import (
    TeenProfileSerializer,
    TeenProfileCreateSerializer,
    TeenProfileUpdateSerializer,
    TeenProfileListSerializer,
    DevotionalProgressSerializer,
    ManualProgressSerializer,
    FavoriteSerializer,
    GoalSerializer,
)

User = get_user_model()


class TeenProfileViewSet(viewsets.ModelViewSet):
    """ViewSet for teen profiles."""
    
    queryset = TeenProfile.objects.select_related('user').all()
    
    def get_serializer_class(self):
        if self.action == 'create':
            return TeenProfileCreateSerializer
        elif self.action in ['update', 'partial_update']:
            return TeenProfileUpdateSerializer
        elif self.action == 'list':
            return TeenProfileListSerializer
        return TeenProfileSerializer
    
    def get_permissions(self):
        if self.action == 'list':
            return [permissions.IsAuthenticated(), HasPermission(Perm.PROFILES_VIEW)()]
        elif self.action in ['retrieve', 'update', 'partial_update', 'destroy']:
            return [permissions.IsAuthenticated(), IsSelfOrHasPermission(Perm.PROFILES_MANAGE)()]
        return [permissions.IsAuthenticated()]
    
    def get_queryset(self):
        user = self.request.user
        
        # Profile viewers see all; everyone else sees only their own.
        # (Node-scoped profile visibility via Membership is a documented follow-up.)
        if has_any_permission(user, Perm.PROFILES_VIEW):
            return self.queryset
        return self.queryset.filter(user=user)
    
    @action(detail=False, methods=['get', 'patch'])
    def me(self, request):
        """Get or update the current user's profile."""
        try:
            profile = request.user.teen_profile
        except TeenProfile.DoesNotExist:
            return Response(
                {'detail': 'Profile not found. Please create one.'},
                status=status.HTTP_404_NOT_FOUND
            )
        
        if request.method == 'GET':
            serializer = TeenProfileSerializer(profile)
            return Response(serializer.data)
        
        elif request.method == 'PATCH':
            serializer = TeenProfileUpdateSerializer(
                profile, 
                data=request.data, 
                partial=True
            )
            serializer.is_valid(raise_exception=True)
            serializer.save()
            return Response(TeenProfileSerializer(profile).data)


class MyProfileView(generics.RetrieveUpdateAPIView):
    """View for the current user's profile."""
    
    permission_classes = [permissions.IsAuthenticated]
    
    def get_serializer_class(self):
        if self.request.method in ['PATCH', 'PUT']:
            return TeenProfileUpdateSerializer
        return TeenProfileSerializer
    
    def get_object(self):
        # An account with no profile row gets one built from what the account
        # knows, instead of a 404 the app can only show as "couldn't load".
        if not TeenProfile.objects.filter(user=self.request.user).exists():
            repair_profile(self.request.user)
        # select_related: the serializer reads the user's email off the profile.
        return get_object_or_404(
            TeenProfile.objects.select_related('user'), user=self.request.user)

    def update(self, request, *args, **kwargs):
        """Save, then answer with the read serializer.

        `TeenProfileUpdateSerializer` is a write shape: its name and phone
        fields belong to `User`, not to the profile row. Returning that shape
        would omit the values the app caches, and the next profile screen would
        open with them blank. The read serializer is the one the GET returns.
        """
        partial = kwargs.pop('partial', False)
        instance = self.get_object()
        serializer = self.get_serializer(instance, data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)
        self.perform_update(serializer)
        return Response(TeenProfileSerializer(instance).data)


class RepairProfileView(generics.GenericAPIView):
    """Create a person's missing profile, or fill in what it is missing.

    POST /api/v1/profiles/repair/<user_id>/  body: {"reset": false}

    Blank fields are filled from the account (gender, province, zone, area,
    parish, and the church they joined). With ``reset: true`` the account
    values replace what the profile holds and everything the teen typed in
    (guardian, emergency, medical, bio, photo) is cleared. Streaks, counts,
    saved items and progress are always kept.
    """

    permission_classes = [permissions.IsAuthenticated, HasPermission(Perm.PROFILES_MANAGE)]
    serializer_class = TeenProfileSerializer

    def post(self, request, user_id):
        user = get_object_or_404(User, pk=user_id)
        reset = str(request.data.get('reset', '')).lower() in ('1', 'true', 'yes')
        profile, created, changed = repair_profile(user, reset=reset)
        return Response(
            {
                'created': created,
                'reset': reset,
                'changed_fields': changed,
                'profile': TeenProfileSerializer(profile).data,
            },
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class CreateProfileView(generics.CreateAPIView):
    """View for creating a teen profile."""
    
    serializer_class = TeenProfileCreateSerializer
    permission_classes = [permissions.IsAuthenticated]
    
    def perform_create(self, serializer):
        serializer.save(user=self.request.user)


class DevotionalProgressViewSet(viewsets.ModelViewSet):
    """ViewSet for devotional progress tracking."""
    
    serializer_class = DevotionalProgressSerializer
    permission_classes = [permissions.IsAuthenticated]
    
    def get_queryset(self):
        # Handle schema generation
        if getattr(self, 'swagger_fake_view', False):
            return DevotionalProgress.objects.none()
        return DevotionalProgress.objects.filter(
            profile__user=self.request.user
        )
    
    def perform_create(self, serializer):
        from django.db import transaction
        from common.dates import app_today

        profile = self.request.user.teen_profile

        # The DevotionalProgress row and its Progress action commit together, so a
        # record_action failure can't leave an orphaned progress row (which on
        # retry would either duplicate or hit the unique constraint).
        with transaction.atomic():
            devotional_progress = serializer.save(profile=profile)

            # Progress spiritual-action stream — the authoritative streak source.
            from progress import services as progress_services
            from progress.models import ActionType
            progress_services.record_action(
                self.request.user, ActionType.DEVOTIONAL_COMPLETED,
                source_reference=f'content.devotional:{devotional_progress.devotional_id}',
            )

            # Legacy TeenProfile streak — dual-written pending frontend migration.
            profile.update_streak(app_today())


class ManualProgressViewSet(viewsets.ModelViewSet):
    """ViewSet for manual progress tracking."""
    
    serializer_class = ManualProgressSerializer
    permission_classes = [permissions.IsAuthenticated]
    
    def get_queryset(self):
        # Handle schema generation
        if getattr(self, 'swagger_fake_view', False):
            return ManualProgress.objects.none()
        return ManualProgress.objects.filter(
            profile__user=self.request.user
        )
    
    def perform_create(self, serializer):
        serializer.save(profile=self.request.user.teen_profile)


class FavoriteViewSet(viewsets.ModelViewSet):
    """ViewSet for user favorites."""
    
    serializer_class = FavoriteSerializer
    permission_classes = [permissions.IsAuthenticated]
    
    def get_queryset(self):
        # Handle schema generation
        if getattr(self, 'swagger_fake_view', False):
            return Favorite.objects.none()
        return Favorite.objects.filter(
            profile__user=self.request.user
        )
    
    def perform_create(self, serializer):
        serializer.save(profile=self.request.user.teen_profile)
    
    @action(detail=False, methods=['delete'])
    def remove(self, request):
        """Remove a favorite by content_type and content_id."""
        content_type = request.data.get('content_type')
        content_id = request.data.get('content_id')
        
        if not content_type or not content_id:
            return Response(
                {'detail': 'content_type and content_id are required.'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        deleted, _ = Favorite.objects.filter(
            profile__user=request.user,
            content_type=content_type,
            content_id=content_id
        ).delete()
        
        if deleted:
            return Response(status=status.HTTP_204_NO_CONTENT)
        return Response(
            {'detail': 'Favorite not found.'},
            status=status.HTTP_404_NOT_FOUND
        )


class GoalViewSet(viewsets.ModelViewSet):
    """
    The requester's own goals. Filtered to them with no role or superuser
    exception, so anyone else's goal is a 404.
    """

    serializer_class = GoalSerializer
    permission_classes = [permissions.IsAuthenticated]
    # At most `Goal.MAX_PER_USER` rows, so the whole list comes at once.
    pagination_class = None

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return Goal.objects.none()
        return Goal.objects.filter(user=self.request.user)

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)
