from .views_base import *  # noqa: F401,F403

class LoginViewSet(viewsets.ViewSet):
    """User login endpoint with case-insensitive username support"""

    permission_classes = [AllowAny]
    throttle_classes = [LoginRateThrottle]

    @action(detail=False, methods=["post"], permission_classes=[IsAuthenticated])
    def logout(self, request):
        """Revoke the caller's API token server-side.

        Previously logout only cleared localStorage on the client, which left
        the token valid forever on the server (DRF tokens have no expiry).
        """
        Token.objects.filter(user=request.user).delete()
        return Response({"message": "Logged out"})

    @action(detail=False, methods=["post"])
    def login(self, request):
        username = request.data.get("username", "").strip()
        password = request.data.get("password", "").strip()

        if not username or not password:
            return Response(
                {"error": "Username and password required"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # FIXED: Case-insensitive username lookup
        try:
            # Find user with case-insensitive username
            user_obj = User.objects.get(username__iexact=username)

            # Authenticate with the ACTUAL username (case-sensitive stored version)
            user = authenticate(request, username=user_obj.username, password=password)

            if user is None:
                return Response(
                    {"error": "Invalid credentials"},
                    status=status.HTTP_401_UNAUTHORIZED,
                )

            # Create or get token
            token, _ = Token.objects.get_or_create(user=user)

            profile = getattr(user, "staff_profile", None)

            return Response(
                {
                    "token": token.key,
                    "user": {
                        "id": user.id,
                        "username": user.username,
                        # Profile name travels with every login so printed
                        # documents can use it as the prepared-by name
                        # without a separate profile fetch.
                        "first_name": user.first_name,
                        "last_name": user.last_name,
                        "email": user.email,
                        "is_staff": user.is_staff,
                        "is_superuser": user.is_superuser,
                        "avatar": profile.avatar if profile else None,
                        "has_seen_onboarding": profile.has_seen_onboarding if profile else False,
                    },
                },
                status=status.HTTP_200_OK,
            )

        except User.DoesNotExist:
            return Response(
                {"error": "Invalid credentials"}, status=status.HTTP_401_UNAUTHORIZED
            )
        except User.MultipleObjectsReturned:
            # Handle edge case of duplicate usernames
            return Response(
                {"error": "Multiple users found. Please contact admin."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    @action(detail=False, methods=["get"], permission_classes=[IsAuthenticated])
    def profile(self, request):
        """Get current user profile"""
        user = request.user
        profile = getattr(user, "staff_profile", None)
        return Response(
            {
                "id": user.id,
                "username": user.username,
                "email": user.email,
                "first_name": user.first_name,
                "last_name": user.last_name,
                "is_staff": user.is_staff,
                "is_superuser": user.is_superuser,
                "date_joined": user.date_joined,
                "avatar": profile.avatar if profile else None,
                "has_seen_onboarding": profile.has_seen_onboarding if profile else None,
            },
            status=status.HTTP_200_OK,
        )

    @action(detail=False, methods=["patch"], permission_classes=[IsAuthenticated])
    def update_profile(self, request):
        """Update current user profile"""
        user = request.user
        profile, _ = StaffProfile.objects.get_or_create(user=user)

        if "email" in request.data:
            old_password = request.data.get("old_password")
            if not old_password:
                return Response(
                    {"error": "Current password is required to change email"},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if not user.check_password(old_password):
                return Response(
                    {"error": "Current password is incorrect"},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            user.email = request.data["email"]

        if "first_name" in request.data:
            user.first_name = request.data["first_name"]
        if "last_name" in request.data:
            user.last_name = request.data["last_name"]
        if "avatar" in request.data:
            profile.avatar = request.data["avatar"]
        if "has_seen_onboarding" in request.data:
            profile.has_seen_onboarding = request.data["has_seen_onboarding"]

        user.save()
        profile.save()

        return Response(
            {
                "id": user.id,
                "username": user.username,
                "email": user.email,
                "first_name": user.first_name,
                "last_name": user.last_name,
                "is_staff": user.is_staff,
                "is_superuser": user.is_superuser,
                "avatar": profile.avatar,
                "has_seen_onboarding": profile.has_seen_onboarding,
            },
            status=status.HTTP_200_OK,
        )

    @action(detail=False, methods=["post"], permission_classes=[IsAuthenticated])
    def change_password(self, request):
        """Change user password"""
        user = request.user
        old_password = request.data.get("old_password")
        new_password = request.data.get("new_password")

        if not old_password or not new_password:
            return Response(
                {"error": "Both old_password and new_password are required"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Verify old password
        if not user.check_password(old_password):
            return Response(
                {"error": "Current password is incorrect"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Enforce AUTH_PASSWORD_VALIDATORS. Calling set_password() directly
        # bypasses them (they only run in Django's forms), which allowed
        # setting a 1-character password via the API.
        try:
            validate_password(new_password, user)
        except DjangoValidationError as exc:
            return Response(
                {"new_password": list(exc.messages)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Set new password
        user.set_password(new_password)
        user.save()

        # Update token
        Token.objects.filter(user=user).delete()
        token = Token.objects.create(user=user)

        return Response(
            {"message": "Password changed successfully", "token": token.key},
            status=status.HTTP_200_OK,
        )

