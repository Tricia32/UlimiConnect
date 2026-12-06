from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView

from . import views

app_name = "authentication"

urlpatterns = [
    path("me/", views.MeView.as_view(), name="me"),
    path("login/", views.LoginView.as_view(), name="login"),
    path("google/", views.GoogleOAuthView.as_view(), name="google-oauth"),
    path("otp/request/", views.OTPRequestView.as_view(), name="otp-request"),
    path("otp/verify/", views.OTPVerifyView.as_view(), name="otp-verify"),
    path("password-reset/request/", views.PasswordResetRequestView.as_view(), name="password-reset-request"),
    path("password-reset/verify/", views.PasswordResetVerifyView.as_view(), name="password-reset-verify"),
    path("password-reset/confirm/", views.PasswordResetConfirmView.as_view(), name="password-reset-confirm"),
    path("registration-locations/", views.RegistrationLocationOptionsView.as_view(), name="registration-locations"),
    path("signup/otp/request/", views.SignupOTPRequestView.as_view(), name="signup-otp-request"),
    path("signup/otp/verify/", views.SignupOTPVerifyView.as_view(), name="signup-otp-verify"),
    path("farmer-signup/", views.FarmerSignupView.as_view(), name="farmer-signup"),
    path("nrc-upload-url/", views.FarmerNRCUploadURLView.as_view(), name="nrc-upload-url"),
    path("token/refresh/", TokenRefreshView.as_view(), name="token-refresh"),
    path("logout/", views.LogoutView.as_view(), name="logout"),
    path("change-password/", views.ChangePasswordView.as_view(), name="change-password"),
    path("users/creatable-roles/", views.CreatableRolesView.as_view(), name="user-creatable-roles"),
    path("users/", views.UserListView.as_view(), name="user-list"),
    path("users/create/", views.UserCreateView.as_view(), name="user-create"),
    path("users/bulk/", views.UserBulkOperationsView.as_view(), name="users-bulk"),
    path("users/<uuid:pk>/", views.UserDetailView.as_view(), name="user-detail"),
    path("users/<uuid:pk>/reset-otp/", views.ResetUserOTPView.as_view(), name="user-reset-otp"),
    path("users/<uuid:pk>/resend-email/", views.ResendWelcomeEmailView.as_view(), name="user-resend-email"),
    path("users/<uuid:pk>/deactivate/", views.DeactivateUserView.as_view(), name="user-deactivate"),
    path("offline-codes/generate/", views.GenerateOfflineCodesView.as_view(), name="offline-codes-generate"),
    path("offline-codes/verify/", views.VerifyOfflineCodeView.as_view(), name="offline-codes-verify"),
]
