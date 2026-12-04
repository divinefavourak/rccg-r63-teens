import logging

from rest_framework import viewsets, generics, status, permissions

logger = logging.getLogger(__name__)
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView
from rest_framework_simplejwt.tokens import RefreshToken
from django.utils import timezone
from django.contrib.auth import authenticate
from django.db.models import Count, Q

from .authentication import clear_auth_cookies, set_auth_cookies
from .pagination import UserPagination
from .email_service import UserEmailService
from .models import User, LoginHistory, AuditLog
from .serializers import (
    UserSerializer, UserCreateSerializer, UserUpdateSerializer,
    AdminUserUpdateSerializer, LoginSerializer, TokenResponseSerializer,
    LoginHistorySerializer, AuditLogSerializer
)
from identity.authorization import (
    HasPermission, IsSelfOrHasPermission, has_any_permission, users_in_scope,
)
from identity.permissions_registry import Perm


def _resolve_login_username(identifier):
    """Map an email address or phone number to a username; pass usernames through.

    An exact username always wins, so nobody is locked out by having an ``@``
    in theirs. Unknown identifiers are returned unchanged and fail as before.
    """
    from .signup import find_by_phone

    identifier = (identifier or '').strip()
    if User.objects.filter(username=identifier).exists():
        return identifier
    if '@' in identifier:
        match = User.objects.filter(email__iexact=identifier).first()
    else:
        match = find_by_phone(identifier, active_only=False)
    return match.username if match else identifier


class CustomTokenObtainPairView(TokenObtainPairView):
    """Custom token obtain view with login history tracking"""
    throttle_scope = 'auth'  # rate-limited via ScopedRateThrottle (settings)

    def post(self, request, *args, **kwargs):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        username = serializer.validated_data['username']
        password = serializer.validated_data['password']
        
        # The app's sign-in field takes an email address or a phone number as
        # well as a username; resolve whichever it is to the account's username
        # so the rest of this view is unchanged.
        username = _resolve_login_username(username)

        # Check if user exists
        try:
            user = User.objects.get(username=username)
        except User.DoesNotExist:
            # Don't create login history for non-existent users (user_id is required)
            # Just return 401 immediately
            return Response(
                {"detail": "Invalid credentials"},
                status=status.HTTP_401_UNAUTHORIZED
            )
        
        # Check if account is locked
        if user.account_locked_until and user.account_locked_until > timezone.now():
            return Response(
                {"detail": "Account is temporarily locked. Try again later."},
                status=status.HTTP_423_LOCKED
            )
        
        # Authenticate user
        user = authenticate(username=username, password=password)
        
        if user is None:
            # Failed login attempt
            user = User.objects.get(username=username)
            user.increment_failed_login()
            
            LoginHistory.objects.create(
                user=user,
                ip_address=self.get_client_ip(request),
                user_agent=request.META.get('HTTP_USER_AGENT', ''),
                success=False
            )
            
            return Response(
                {"detail": "Invalid credentials"},
                status=status.HTTP_401_UNAUTHORIZED
            )
        
        # Email-verification gate (enforced only when configured — non-breaking by default)
        from django.conf import settings as dj_settings
        if getattr(dj_settings, 'ENFORCE_EMAIL_VERIFICATION', False) and not user.is_verified:
            return Response(
                {"detail": "Please verify your email before logging in."},
                status=status.HTTP_403_FORBIDDEN,
            )

        # Successful login
        user.reset_failed_logins()
        user.last_login = timezone.now()
        user.save(update_fields=['failed_login_attempts', 'account_locked_until', 'last_login'])
        
        # Track login history
        LoginHistory.objects.create(
            user=user,
            ip_address=self.get_client_ip(request),
            user_agent=request.META.get('HTTP_USER_AGENT', ''),
            success=True
        )
        
        # Generate tokens
        refresh = RefreshToken.for_user(user)
        
        user_data = UserSerializer(user, context={'request': request}).data
        response_data = {
            'access': str(refresh.access_token),
            'refresh': str(refresh),
            'user': user_data,
            'needs_gender': not has_any_permission(user, Perm.USERS_MANAGE) and not user.gender,
        }

        # Additive: also set HttpOnly cookies (Bearer clients keep using the body).
        resp = Response(response_data)
        set_auth_cookies(resp, access=str(refresh.access_token), refresh=str(refresh))
        return resp
    
    def get_client_ip(self, request):
        x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
        if x_forwarded_for:
            ip = x_forwarded_for.split(',')[0]
        else:
            ip = request.META.get('REMOTE_ADDR')
        return ip


class RegisterView(generics.CreateAPIView):
    """Public endpoint for user registration"""
    serializer_class = UserCreateSerializer
    permission_classes = [permissions.AllowAny]

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        # Extract date_of_birth before saving (it's not on the User model)
        date_of_birth = serializer.validated_data.get('date_of_birth', None)

        user = serializer.save()

        # Auto-create TeenProfile so age_group is calculated immediately
        try:
            from profiles.models import TeenProfile
            if not hasattr(user, 'teen_profile'):
                TeenProfile.objects.create(
                    user=user,
                    date_of_birth=date_of_birth,
                    gender=user.gender or '',
                    province=user.province or '',
                    guardian_name='',
                    guardian_phone='',
                    guardian_email='',
                    guardian_relationship='',
                    parish=user.parish or '',
                )
                logger.info('[Register] TeenProfile created for user=%s age_group=%s',
                            user.username,
                            user.teen_profile.age_group if date_of_birth else 'unknown')
        except Exception as e:
            logger.warning('[Register] Could not auto-create TeenProfile for user=%s: %s', user.username, e)

        UserEmailService.send_welcome_email(user)

        return Response(
            {"detail": "Registration successful. Please login."},
            status=status.HTTP_201_CREATED
        )


class UserViewSet(viewsets.ModelViewSet):
    """ViewSet for User management"""
    queryset = User.objects.all()
    serializer_class = UserSerializer
    permission_classes = [permissions.IsAuthenticated, HasPermission(Perm.USERS_MANAGE)]
    # Paginated, but generously, and with an opt-out for callers that genuinely
    # need everything. The previous `pagination_class = None` was justified by a
    # comment saying the dataset was bounded — nothing enforced that, and the
    # serializer's per-row teen_profile lookup meant the endpoint ran one query
    # per user across the whole table. Falling back to the global PAGE_SIZE of 20
    # instead would have silently truncated the admin user list, so this keeps
    # the page large enough that nothing in the app has to change behaviour.
    pagination_class = UserPagination

    def get_serializer_class(self):
        if self.action == 'create':
            return UserCreateSerializer
        elif self.action in ['update', 'partial_update']:
            if self.request and has_any_permission(self.request.user, Perm.USERS_MANAGE):
                return AdminUserUpdateSerializer
            return UserUpdateSerializer
        return UserSerializer
    
    def get_permissions(self):
        # Self-service for reading/updating own account; deletion requires
        # users.manage (falls through to the class-level permission) so users
        # cannot delete their own accounts via this endpoint.
        if self.action in ['retrieve', 'update', 'partial_update']:
            return [permissions.IsAuthenticated(), IsSelfOrHasPermission(Perm.USERS_MANAGE)()]
        return super().get_permissions()
    
    def get_queryset(self):
        user = self.request.user

        if not user.is_authenticated:
            return User.objects.none()

        # UserSerializer.get_age_group reads obj.teen_profile, so without this
        # select_related every row costs an extra query. Combined with the
        # `pagination_class = None` that used to sit on this viewset — justified
        # by a comment claiming the dataset was bounded, which nothing enforced —
        # listing users ran one query per user across the entire table.
        base = User.objects.select_related('teen_profile')

        if user.is_superuser:
            return base

        # A holder of users.manage sees the people placed in the part of the
        # tree where they hold it, and themselves; everyone else only
        # themselves. Every action on one person (read, edit, delete, resend
        # the welcome email) finds them through this queryset, so this is
        # where the scope is enforced: outside it is a 404.
        #
        # It used to return every user to anyone holding users.manage
        # anywhere, which made a province or regional coordinator able to edit
        # and delete accounts in other regions. Sign-up always places a person
        # (users/signup.py), and derive_hierarchy puts anyone without a place
        # in the "Unassigned" province, so nobody falls outside every scope.
        if has_any_permission(user, Perm.USERS_MANAGE):
            return base.filter(Q(id__in=users_in_scope(user, Perm.USERS_MANAGE)) | Q(id=user.id))

        return base.filter(id=user.id)

    @action(detail=False, methods=['get'])
    def role_counts(self, request):
        """{role: count} plus the total, aggregated in the database.

        The admin dashboard used to download every user record and tally roles
        in a forEach, purely to render four numbers. That is one full serialized
        user table per dashboard load — over a slow link the single most
        expensive thing the page did. This is one GROUP BY.
        """
        rows = (
            self.filter_queryset(self.get_queryset())
            .values('role')
            .annotate(count=Count('id'))
            .order_by()
        )
        counts = {row['role']: row['count'] for row in rows}
        return Response({'counts': counts, 'total': sum(counts.values())})
    
    def perform_create(self, serializer):
        user = serializer.save()

        # Notify the new user that their account was created
        UserEmailService.send_account_created_email(user, created_by=self.request.user)

        # Log the creation
        AuditLog.objects.create(
            user=self.request.user,
            action=AuditLog.ActionType.CREATE,
            entity_type='User',
            entity_id=str(user.id),
            new_values=UserSerializer(user).data,
            ip_address=self.get_client_ip(self.request),
            user_agent=self.request.META.get('HTTP_USER_AGENT', '')
        )
    
    def perform_update(self, serializer):
        old_instance = self.get_object()
        old_data = UserSerializer(old_instance).data
        
        instance = serializer.save()
        
        # Log the update
        AuditLog.objects.create(
            user=self.request.user,
            action=AuditLog.ActionType.UPDATE,
            entity_type='User',
            entity_id=str(instance.id),
            old_values=old_data,
            new_values=UserSerializer(instance).data,
            ip_address=self.get_client_ip(self.request),
            user_agent=self.request.META.get('HTTP_USER_AGENT', '')
        )
    
    def destroy(self, request, *args, **kwargs):
        """
        Delete an account for good. For test accounts and mistakes; someone who
        has simply left is deactivated instead, which keeps their history.

        Refused for your own account, for a superuser unless you are one, and
        for anyone who has paid for an event: that record has to stay tied to
        a person. Places they hold for an event still to come are cancelled first,
        so the event does not keep a seat and a bed for somebody who is gone.
        """
        from django.db import transaction
        from events.models import EventRegistration

        target = self.get_object()
        if target.pk == request.user.pk:
            return Response(
                {'detail': 'You cannot delete your own account.'},
                status=status.HTTP_400_BAD_REQUEST)
        if target.is_superuser and not request.user.is_superuser:
            return Response(
                {'detail': 'Only a superuser can delete a superuser.'},
                status=status.HTTP_403_FORBIDDEN)

        registrations = EventRegistration.objects.filter(user=target)
        if registrations.filter(
                payment_status=EventRegistration.PaymentStatus.PAID).exists():
            return Response(
                {'detail': 'This person has paid for an event, so the account '
                           'cannot be deleted. Deactivate it instead.'},
                status=status.HTTP_409_CONFLICT)

        with transaction.atomic():
            # Only places still to come. A registration that was checked in
            # or attended is history and stays as it happened.
            Status = EventRegistration.Status
            holding = registrations.filter(
                status__in=(Status.PENDING, Status.CONFIRMED)).select_related('event')
            for registration in holding:
                registration.cancel(user=request.user, reason='Account deleted')
            self.perform_destroy(target)
        return Response(status=status.HTTP_204_NO_CONTENT)

    def perform_destroy(self, instance):
        # Log before deletion
        AuditLog.objects.create(
            user=self.request.user,
            action=AuditLog.ActionType.DELETE,
            entity_type='User',
            entity_id=str(instance.id),
            old_values=UserSerializer(instance).data,
            ip_address=self.get_client_ip(self.request),
            user_agent=self.request.META.get('HTTP_USER_AGENT', '')
        )
        
        instance.delete()
    
    @action(detail=True, methods=['post'], permission_classes=[permissions.IsAuthenticated, HasPermission(Perm.USERS_MANAGE)])
    def send_welcome_email(self, request, pk=None):
        """Manually resend the welcome email for a user."""
        user = self.get_object()
        UserEmailService.send_welcome_email(user)
        return Response({'detail': f'Welcome email sent to {user.email}.'})

    def get_client_ip(self, request):
        x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
        if x_forwarded_for:
            ip = x_forwarded_for.split(',')[0]
        else:
            ip = request.META.get('REMOTE_ADDR')
        return ip


class CurrentUserView(APIView):
    """Get or update current user info"""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        serializer = UserSerializer(request.user, context={'request': request})
        return Response(serializer.data)

    def patch(self, request):
        serializer = UserUpdateSerializer(
            request.user,
            data=request.data,
            partial=True,
            context={'request': request},
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(UserSerializer(request.user, context={'request': request}).data)

    def put(self, request):
        return self.patch(request)


class ChangePasswordView(APIView):
    """Change user password"""
    permission_classes = [permissions.IsAuthenticated]
    
    def post(self, request):
        user = request.user
        current_password = request.data.get('current_password')
        new_password = request.data.get('new_password')
        
        if not current_password or not new_password:
            return Response(
                {"detail": "Both current and new passwords are required."},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        if not user.check_password(current_password):
            return Response(
                {"detail": "Current password is incorrect."},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        user.set_password(new_password)
        user.save()

        UserEmailService.send_password_changed_email(user)

        # Log password change
        AuditLog.objects.create(
            user=user,
            action=AuditLog.ActionType.PASSWORD_CHANGE,
            entity_type='User',
            entity_id=str(user.id),
            ip_address=self.get_client_ip(request),
            user_agent=request.META.get('HTTP_USER_AGENT', '')
        )

        return Response({"detail": "Password changed successfully."})
    
    def get_client_ip(self, request):
        x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
        if x_forwarded_for:
            ip = x_forwarded_for.split(',')[0]
        else:
            ip = request.META.get('REMOTE_ADDR')
        return ip


class LoginHistoryView(generics.ListAPIView):
    """View user login history"""
    serializer_class = LoginHistorySerializer
    permission_classes = [permissions.IsAuthenticated, HasPermission(Perm.USERS_MANAGE)]
    
    def get_queryset(self):
        # LoginHistorySerializer reads a dotted `user_username` source, so each
        # row cost a query without this join.
        queryset = LoginHistory.objects.select_related('user')
        # Only the sign-ins of people in the requester's part of the tree.
        if not self.request.user.is_superuser:
            queryset = queryset.filter(
                user_id__in=users_in_scope(self.request.user, Perm.USERS_MANAGE))

        user_id = self.kwargs.get('user_id')
        if user_id:
            return queryset.filter(user_id=user_id)

        return queryset


class ForgotPasswordView(APIView):
    """
    Accept an email address and send a password-reset link if the account exists.
    Always returns 200 to prevent email enumeration attacks.
    """
    permission_classes = [permissions.AllowAny]
    throttle_scope = 'otp'

    def post(self, request):
        email = request.data.get('email', '').strip().lower()
        ip = request.META.get('REMOTE_ADDR', 'unknown')
        logger.info('[ForgotPassword] Request received for email=%s ip=%s', email, ip)

        if email:
            try:
                user = User.objects.get(email=email, is_active=True)
                logger.info('[ForgotPassword] User found: username=%s id=%s — dispatching reset email', user.username, user.pk)
                UserEmailService.send_password_reset_email(user)
            except User.DoesNotExist:
                logger.info('[ForgotPassword] No active account found for email=%s — no email sent', email)

        return Response(
            {"detail": "If that email is registered, a reset link has been sent."}
        )


class ResetPasswordView(APIView):
    """
    Accept uid + token (from the reset email) and a new password, then apply it.
    """
    permission_classes = [permissions.AllowAny]
    throttle_scope = 'otp'

    def post(self, request):
        from django.contrib.auth.tokens import default_token_generator
        from django.utils.encoding import force_str
        from django.utils.http import urlsafe_base64_decode

        uid = request.data.get('uid', '')
        token = request.data.get('token', '')
        new_password = request.data.get('new_password', '')

        if not uid or not token or not new_password:
            return Response(
                {"detail": "uid, token, and new_password are required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        ip = request.META.get('REMOTE_ADDR', 'unknown')
        try:
            user_id = force_str(urlsafe_base64_decode(uid))
            user = User.objects.get(pk=user_id, is_active=True)
        except (User.DoesNotExist, ValueError, TypeError):
            logger.warning('[ResetPassword] Invalid uid — no matching user. ip=%s', ip)
            return Response(
                {"detail": "Invalid reset link."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not default_token_generator.check_token(user, token):
            logger.warning('[ResetPassword] Expired or invalid token for user=%s ip=%s', user.username, ip)
            return Response(
                {"detail": "Reset link is invalid or has expired."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        user.set_password(new_password)
        user.save()
        logger.info('[ResetPassword] Password successfully reset for user=%s ip=%s', user.username, ip)

        return Response({"detail": "Password has been reset. You may now log in."})


class VerifyEmailView(APIView):
    """Verify a user's email via uid+token (same token scheme as password reset)."""
    permission_classes = [permissions.AllowAny]
    throttle_scope = 'otp'

    def post(self, request):
        from django.contrib.auth.tokens import default_token_generator
        from django.utils.encoding import force_str
        from django.utils.http import urlsafe_base64_decode

        uid = request.data.get('uid', '')
        token = request.data.get('token', '')
        if not uid or not token:
            return Response(
                {"detail": "uid and token are required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            user_id = force_str(urlsafe_base64_decode(uid))
            user = User.objects.get(pk=user_id, is_active=True)
        except (User.DoesNotExist, ValueError, TypeError):
            return Response(
                {"detail": "Invalid verification link."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not default_token_generator.check_token(user, token):
            return Response(
                {"detail": "Verification link is invalid or has expired."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not user.is_verified:
            user.is_verified = True
            user.save(update_fields=['is_verified'])
        return Response({"detail": "Email verified. You can now log in."})


def _find_user_by_destination(destination, channel):
    from .models import OTPCode
    destination = (destination or '').strip().lower()
    if channel == OTPCode.Channel.EMAIL:
        return User.objects.filter(email=destination, is_active=True).first()
    # Phones were typed into a free-text field for years, so the same number
    # may be stored as 0803… or +234803…; match either.
    from .signup import find_by_phone
    return find_by_phone(destination)


def session_response(user, *, verify_email=False, request=None):
    """Sign ``user`` in, with the checks every passwordless route shares.

    Used by an email one-time code and by Google, so there is exactly one place
    that decides sign-in parity: lockout and email-verification enforcement both
    apply, and login state is reset the same way as the password path.
    """
    from django.conf import settings as dj_settings

    if user.account_locked_until and user.account_locked_until > timezone.now():
        return Response({"detail": "Account is temporarily locked. Try again later."},
                        status=status.HTTP_423_LOCKED)
    # A verified email proves ownership → mark it verified rather than block.
    newly_verified = False
    if verify_email and not user.is_verified:
        user.is_verified = True
        newly_verified = True
    if getattr(dj_settings, 'ENFORCE_EMAIL_VERIFICATION', False) and not user.is_verified:
        return Response({"detail": "Please verify your email before logging in."},
                        status=status.HTTP_403_FORBIDDEN)
    # Reset login state consistently with the password path.
    user.failed_login_attempts = 0
    user.account_locked_until = None
    user.last_login = timezone.now()
    update_fields = ['failed_login_attempts', 'account_locked_until', 'last_login']
    if newly_verified:
        update_fields.append('is_verified')
    user.save(update_fields=update_fields)
    refresh = RefreshToken.for_user(user)
    resp = Response({
        'access': str(refresh.access_token),
        'refresh': str(refresh),
        'user': UserSerializer(user, context={'request': request}).data,
    })
    set_auth_cookies(resp, access=str(refresh.access_token), refresh=str(refresh))
    return resp


def otp_login_response(user, otp, request=None):
    """Sign ``user`` in on the strength of a verified one-time code.

    Shared by OTP login and by sign-up, so there is exactly one place that
    decides what a code is allowed to do.
    """
    from .models import OTPCode

    return session_response(
        user,
        verify_email=otp.channel == OTPCode.Channel.EMAIL,
        request=request,
    )


def google_login_response(user, request=None):
    """Sign ``user`` in after Google has verified their email address."""
    return session_response(user, verify_email=True, request=request)


class RequestOTPView(APIView):
    """Request a one-time code. Always 200 (no account enumeration)."""
    permission_classes = [permissions.AllowAny]
    throttle_scope = 'otp'

    def post(self, request):
        from .models import OTPCode
        from .otp import request_otp

        destination = request.data.get('destination', '')
        channel = request.data.get('channel', OTPCode.Channel.EMAIL)
        purpose = request.data.get('purpose', OTPCode.Purpose.LOGIN)
        generic = Response({"detail": "If the destination is valid, a code has been sent."})

        if not destination or channel not in OTPCode.Channel.values or purpose not in OTPCode.Purpose.values:
            return Response({"detail": "destination, channel and purpose are required."},
                            status=status.HTTP_400_BAD_REQUEST)

        user = _find_user_by_destination(destination, channel)
        # Only ever dispatch to a known account — for EVERY purpose. This prevents
        # the endpoint from being used to send codes to arbitrary emails/phones
        # (SMS-bombing / cost abuse once a live provider is attached). We never
        # disclose whether the account exists.
        if user is not None:
            request_otp(destination, channel, purpose, user=user)
        return generic


class VerifyOTPView(APIView):
    """Verify a one-time code. For purpose=login, returns JWT tokens."""
    permission_classes = [permissions.AllowAny]
    throttle_scope = 'otp'

    def post(self, request):
        from .models import OTPCode
        from .otp import verify_otp

        destination = request.data.get('destination', '')
        purpose = request.data.get('purpose', OTPCode.Purpose.LOGIN)
        code = request.data.get('code', '')
        if not destination or not code:
            return Response({"detail": "destination and code are required."},
                            status=status.HTTP_400_BAD_REQUEST)

        otp = verify_otp(destination, purpose, code)
        if otp is None:
            return Response({"detail": "Invalid or expired code."},
                            status=status.HTTP_400_BAD_REQUEST)

        user = otp.user or _find_user_by_destination(destination, otp.channel)

        if purpose == OTPCode.Purpose.VERIFY:
            if user and not user.is_verified:
                user.is_verified = True
                user.save(update_fields=['is_verified'])
            return Response({"detail": "Verified."})

        if purpose == OTPCode.Purpose.LOGIN:
            if user is None:
                return Response({"detail": "No account for that destination."},
                                status=status.HTTP_400_BAD_REQUEST)
            return otp_login_response(user, otp, request)

        return Response({"detail": "Verified."})


class CookieTokenRefreshView(TokenRefreshView):
    """Refresh access using a refresh token from the body OR the HttpOnly cookie,
    and re-set the auth cookies."""
    permission_classes = [permissions.AllowAny]

    def post(self, request, *args, **kwargs):
        from django.conf import settings as dj_settings
        raw = request.data.get('refresh') or request.COOKIES.get(dj_settings.AUTH_COOKIE_REFRESH)
        if not raw:
            return Response({"detail": "No refresh token provided."},
                            status=status.HTTP_400_BAD_REQUEST)
        serializer = self.get_serializer(data={'refresh': raw})
        try:
            serializer.is_valid(raise_exception=True)
        except Exception:
            return Response({"detail": "Invalid or expired refresh token."},
                            status=status.HTTP_401_UNAUTHORIZED)
        data = serializer.validated_data
        resp = Response(data)
        set_auth_cookies(resp, access=data.get('access'), refresh=data.get('refresh'))
        return resp


class LogoutView(APIView):
    """Blacklist the refresh token (body or cookie) and clear auth cookies."""
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        from django.conf import settings as dj_settings
        raw = request.data.get('refresh') or request.COOKIES.get(dj_settings.AUTH_COOKIE_REFRESH)
        if raw:
            try:
                RefreshToken(raw).blacklist()
            except Exception as exc:
                logger.warning('[Logout] refresh-token blacklist failed: %s', exc)
        resp = Response({"detail": "Logged out."})
        clear_auth_cookies(resp)
        return resp


class DeleteOwnAccountView(APIView):
    """
    `POST /auth/me/delete/` — delete your own account, for good and at once.

    App stores require that anyone who can sign up can also delete their
    account themselves. Confirmed with the account's password; an account
    that never set one (made with Google, or with a code) types DELETE.

    Free places for an event that has not started are cancelled. A place at a
    paid event is left as it is, whatever its payment state (paid, pending, or
    failed and perhaps being retried in a new checkout): it stays booked under
    the name and email on the registration, so a ticket still works at the door
    and a payment that settles later still has its place. A superuser cannot delete itself here, so the
    last one cannot lock everybody out by accident.
    """
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        from django.db import transaction
        from events.models import EventRegistration

        user = request.user
        if user.has_usable_password():
            if not user.check_password(request.data.get('password') or ''):
                return Response(
                    {'detail': 'That password is not right.'},
                    status=status.HTTP_400_BAD_REQUEST)
        elif str(request.data.get('confirm') or '').strip().upper() != 'DELETE':
            return Response(
                {'detail': 'Type DELETE to confirm.'},
                status=status.HTTP_400_BAD_REQUEST)
        if user.is_superuser:
            return Response(
                {'detail': 'A superuser account cannot delete itself. '
                           'Ask another superuser to do it from the Console.'},
                status=status.HTTP_403_FORBIDDEN)

        from django.utils import timezone as tz

        Status = EventRegistration.Status
        Payment = EventRegistration.PaymentStatus
        with transaction.atomic():
            # Only free places (no payment can ever settle on them) at events
            # still to come (as `Event.is_upcoming`): a place at one that has
            # started or ended is history and keeps its status. Locked, so a
            # change landing meanwhile is seen before the place is cancelled.
            holding = (
                EventRegistration.objects
                .filter(user=user, status__in=(Status.PENDING, Status.CONFIRMED),
                        payment_status=Payment.NOT_REQUIRED,
                        event__start_datetime__gt=tz.now())
                .select_related('event')
                .select_for_update(of=('self',))
            )
            for registration in holding:
                registration.cancel(reason='Account deleted by its owner')
            # Who and when, but none of their details: the point is that they
            # are gone. The log row outlives the account (its user is SET_NULL).
            AuditLog.objects.create(
                user=None,
                action=AuditLog.ActionType.DELETE,
                entity_type='User',
                entity_id=str(user.id),
                new_values={'deleted_by': 'self'},
                ip_address=_client_ip(request),
                user_agent=request.META.get('HTTP_USER_AGENT', ''),
            )
            user.delete()

        resp = Response(status=status.HTTP_204_NO_CONTENT)
        clear_auth_cookies(resp)
        return resp


def _client_ip(request):
    forwarded = request.META.get('HTTP_X_FORWARDED_FOR')
    return forwarded.split(',')[0].strip() if forwarded else request.META.get('REMOTE_ADDR')


class AuditLogView(generics.ListAPIView):
    """View audit logs"""
    serializer_class = AuditLogSerializer
    permission_classes = [permissions.IsAuthenticated, HasPermission(Perm.USERS_MANAGE)]
    
    def get_queryset(self):
        # AuditLogSerializer.get_user_display dereferences obj.user.
        queryset = AuditLog.objects.select_related('user')
        # An entry records who did something, not where; so a leader sees what
        # was done by the people in their part of the tree (themselves
        # included). Only a superuser sees the whole log.
        if not self.request.user.is_superuser:
            queryset = queryset.filter(
                Q(user_id__in=users_in_scope(self.request.user, Perm.USERS_MANAGE))
                | Q(user_id=self.request.user.id))

        # Filter by entity type
        entity_type = self.request.query_params.get('entity_type')
        if entity_type:
            queryset = queryset.filter(entity_type=entity_type)
        
        # Filter by user
        user_id = self.request.query_params.get('user_id')
        if user_id:
            queryset = queryset.filter(user_id=user_id)
        
        # Filter by date range
        start_date = self.request.query_params.get('start_date')
        end_date = self.request.query_params.get('end_date')
        if start_date:
            queryset = queryset.filter(timestamp__gte=start_date)
        if end_date:
            queryset = queryset.filter(timestamp__lte=end_date)
        
        return queryset