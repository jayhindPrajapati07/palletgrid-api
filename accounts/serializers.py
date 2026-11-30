from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from .models import Role, User

# Admins hand out these two roles. Admin accounts themselves are created by the
# seed command / `createsuperuser`, never through the API.
ASSIGNABLE_ROLES = (Role.AUDITOR, Role.TECHNICIAN)


def check_password_strength(password: str, user: User | None = None) -> str:
    """Run Django's password validators and report failures as API errors."""
    try:
        validate_password(password, user=user)
    except DjangoValidationError as exc:
        raise serializers.ValidationError(list(exc.messages))
    return password


class LoginSerializer(serializers.Serializer):
    username = serializers.CharField()
    password = serializers.CharField(trim_whitespace=False)


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["id", "username", "role", "is_active", "date_joined", "last_login"]
        read_only_fields = fields


class UserCreateSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, trim_whitespace=False)
    role = serializers.ChoiceField(choices=[(r.value, r.label) for r in ASSIGNABLE_ROLES])

    class Meta:
        model = User
        fields = ["username", "password", "role"]

    def validate(self, attrs):
        check_password_strength(attrs["password"], User(username=attrs["username"]))
        return attrs

    def create(self, validated_data):
        return User.objects.create_user(**validated_data)


class UserUpdateSerializer(serializers.ModelSerializer):
    """Change a user's role and/or switch their access on or off."""

    role = serializers.ChoiceField(choices=[(r.value, r.label) for r in ASSIGNABLE_ROLES], required=False)

    class Meta:
        model = User
        fields = ["role", "is_active"]


class SetPasswordSerializer(serializers.Serializer):
    password = serializers.CharField(write_only=True, trim_whitespace=False)

    def validate_password(self, value):
        return check_password_strength(value, self.context.get("target_user"))
