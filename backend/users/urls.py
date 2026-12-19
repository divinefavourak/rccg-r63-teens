from django.urls import path, include
from rest_framework.routers import DefaultRouter
from . import google_auth, signup, views

router = DefaultRouter()
router.register(r'users', views.UserViewSet, basename='user')

urlpatterns = [
    # Authentication
    path('login/', views.CustomTokenObtainPairView.as_view(), name='token_obtain_pair'),
    path('register/', views.RegisterView.as_view(), name='register'),
    path('refresh/', views.CookieTokenRefreshView.as_view(), name='token_refresh'),
    path('logout/', views.LogoutView.as_view(), name='logout'),
    path('forgot-password/', views.ForgotPasswordView.as_view(), name='forgot_password'),
    path('reset-password/', views.ResetPasswordView.as_view(), name='reset_password'),
    path('verify-email/', views.VerifyEmailView.as_view(), name='verify_email'),
    path('otp/request/', views.RequestOTPView.as_view(), name='otp_request'),
    path('otp/verify/', views.VerifyOTPView.as_view(), name='otp_verify'),
    path('google/start/', google_auth.GoogleStartView.as_view(), name='google_start'),
    path('google/callback/', google_auth.GoogleCallbackView.as_view(), name='google_callback'),
    path('google/exchange/', google_auth.GoogleExchangeView.as_view(), name='google_exchange'),
    path('handoff/', google_auth.HandoffView.as_view(), name='handoff'),
    path('google/signup/', google_auth.GoogleSignupDetailsView.as_view(), name='google_signup'),
    path('google/complete/', google_auth.GoogleSignupCompleteView.as_view(), name='google_complete'),
    path('signup/start/', signup.SignupStartView.as_view(), name='signup_start'),
    path('signup/complete/', signup.SignupCompleteView.as_view(), name='signup_complete'),

    # Current user
    path('me/', views.CurrentUserView.as_view(), name='current_user'),
    path('me/delete/', views.DeleteOwnAccountView.as_view(), name='delete_own_account'),
    path('change-password/', views.ChangePasswordView.as_view(), name='change_password'),
    
    # Login history
    path('login-history/', views.LoginHistoryView.as_view(), name='login_history'),
    path('login-history/<uuid:user_id>/', views.LoginHistoryView.as_view(), name='user_login_history'),
    
    # Audit logs
    path('audit-logs/', views.AuditLogView.as_view(), name='audit_logs'),
    
    # Include router URLs
    path('', include(router.urls)),
]