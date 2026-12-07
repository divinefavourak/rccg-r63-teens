from hierarchy.provinces import validate_province
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from .models import User, LoginHistory, AuditLog
from .usernames import clean_username


class UserSerializer(serializers.ModelSerializer):
    """Serializer for User model"""
    full_name = serializers.SerializerMethodField()
    role_display = serializers.CharField(source='get_role_display', read_only=True)
    province_display = serializers.CharField(source='get_province_display', read_only=True)
    age_group = serializers.SerializerMethodField()
    # False for an account made with Google or a code, which never set one: it
    # confirms a delete by typing DELETE instead (DeleteOwnAccountView).
    has_password = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            'id', 'username', 'email', 'first_name', 'last_name', 'full_name',
            'phone', 'gender', 'role', 'role_display', 'province', 'province_display',
            'zone', 'area', 'parish', 'is_active', 'date_joined', 'last_login',
            'profile_picture', 'bio', 'email_notifications', 'sms_notifications',
            'age_group', 'has_password',
        ]
        read_only_fields = ['id', 'date_joined', 'last_login']

    def get_full_name(self, obj):
        return obj.full_name

    def get_age_group(self, obj):
        try:
            return obj.teen_profile.age_group
        except Exception:
            return ''

    def get_has_password(self, obj):
        return obj.has_usable_password()


class UserCreateSerializer(serializers.ModelSerializer):
    """Serializer for creating new users"""
    password = serializers.CharField(
        write_only=True,
        required=True,
        style={'input_type': 'password'},
        validators=[validate_password]
    )
    password_confirm = serializers.CharField(
        write_only=True,
        required=True,
        style={'input_type': 'password'}
    )
    # date_of_birth lives on TeenProfile, not User — handled separately in RegisterView
    date_of_birth = serializers.DateField(required=False, write_only=True)

    class Meta:
        model = User
        fields = [
            'username', 'email', 'password', 'password_confirm',
            'first_name', 'last_name', 'phone', 'gender', 'role', 'province',
            'zone', 'area', 'parish', 'date_of_birth'
        ]
        extra_kwargs = {
            'email': {'required': True},
            'first_name': {'required': True},
            'last_name': {'required': True},
            'phone': {'required': False},
            'gender': {'required': False},
            'role': {'required': False},
            'province': {'required': False},
            'zone': {'required': False},
            'area': {'required': False},
            'parish': {'required': False},
        }

    # Any province in the church tree, not a fixed list (`hierarchy.provinces`).
    validate_province = staticmethod(validate_province)

    def validate(self, data):
        # Check if passwords match
        if data['password'] != data['password_confirm']:
            raise serializers.ValidationError({"password_confirm": "Passwords don't match."})

        # Gender required for non-admin, non-coordinator roles
        staff_roles = [User.Role.ADMIN, User.Role.COORDINATOR]
        if data.get('role') not in staff_roles and not data.get('gender'):
            raise serializers.ValidationError({"gender": "Gender is required."})
        
        # Role-specific validation
        if data.get('role') == User.Role.COORDINATOR and not data.get('province'):
            raise serializers.ValidationError({"province": "Province is required for coordinators."})
        
        # Admin shouldn't have province
        if data.get('role') == User.Role.ADMIN and data.get('province'):
            raise serializers.ValidationError({"province": "Administrators should not have a province assigned."})
        
        return data
    
    def create(self, validated_data):
        validated_data.pop('password_confirm')
        password = validated_data.pop('password')
        # date_of_birth is not a User model field — pop it so User() doesn't break
        validated_data.pop('date_of_birth', None)
        user = User(**validated_data)
        user.set_password(password)

        # Set is_staff and is_superuser based on role
        if user.role == User.Role.ADMIN:
            user.is_staff = True
            user.is_superuser = True

        user.save()
        return user


class UserUpdateSerializer(serializers.ModelSerializer):
    """Serializer for updating users"""

    MAX_PICTURE_BYTES = 5 * 1024 * 1024

    current_password = serializers.CharField(
        write_only=True,
        required=False,
        style={'input_type': 'password'}
    )
    new_password = serializers.CharField(
        write_only=True,
        required=False,
        style={'input_type': 'password'},
        validators=[validate_password]
    )
    
    class Meta:
        model = User
        fields = [
            'username',
            'first_name', 'last_name', 'phone', 'email', 'gender',
            'zone', 'area', 'parish', 'profile_picture', 'bio',
            'email_notifications', 'sms_notifications',
            'current_password', 'new_password'
        ]

    def validate_username(self, value):
        # Anyone may change their own (users/usernames.py has the rules).
        return clean_username(value, self.instance)
    
    def validate(self, data):
        request = self.context.get('request')
        user = request.user if request else None
        
        # Check if trying to change password
        if 'new_password' in data:
            if not user or not user.check_password(data.get('current_password', '')):
                raise serializers.ValidationError({"current_password": "Current password is incorrect."})
        
        return data

    def validate_profile_picture(self, value):
        if value and value.size > self.MAX_PICTURE_BYTES:
            raise serializers.ValidationError(
                'That photo is larger than 5 MB. Choose a smaller one.'
            )
        return value

    def update(self, instance, validated_data):
        # Handle password change
        new_password = validated_data.pop('new_password', None)
        validated_data.pop('current_password', None)
        picture_supplied = 'profile_picture' in validated_data
        
        if new_password:
            instance.set_password(new_password)
        
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        
        instance.save()

        # Keep the teen profile's `avatar` in step. The app writes that field;
        # this one is what the website and older tools write. Without the
        # mirror, a photo changed in one client disappears from the other.
        if picture_supplied:
            from profiles.models import TeenProfile

            try:
                profile = instance.teen_profile
            except TeenProfile.DoesNotExist:
                profile = None
            if profile is not None:
                # Use the stored name, not the upload, so the file is stored once.
                profile.avatar = instance.profile_picture.name if instance.profile_picture else None
                profile.save(update_fields=['avatar'])

        return instance


class AdminUserUpdateSerializer(serializers.ModelSerializer):
    """Serializer for admins updating any user — allows role/province/is_active changes."""

    # date_of_birth lives on TeenProfile; exposed here so admins can correct age groups
    date_of_birth = serializers.DateField(required=False, write_only=True, allow_null=True)

    class Meta:
        model = User
        fields = [
            'username',
            'first_name', 'last_name', 'email', 'phone', 'gender',
            'role', 'province', 'is_active',
            'zone', 'area', 'parish', 'bio',
            'email_notifications', 'sms_notifications',
            'date_of_birth',
        ]

    # Any province in the church tree, not a fixed list (`hierarchy.provinces`).
    validate_province = staticmethod(validate_province)

    def validate_username(self, value):
        return clean_username(value, self.instance)

    def validate(self, attrs):
        # The legacy `role` field carries superuser with it (see update), so
        # anyone who could edit users could once make themselves or anyone else
        # a superuser by sending role=admin. Only a superuser may now give or
        # take away that role, or edit a superuser's account at all.
        request = self.context.get('request')
        actor = getattr(request, 'user', None)
        if not (actor and actor.is_superuser):
            if self.instance is not None and self.instance.is_superuser:
                raise PermissionDenied('Only a superuser can change a superuser’s account.')
            if attrs.get('role') == User.Role.ADMIN:
                raise serializers.ValidationError(
                    {'role': 'Only a superuser can make someone an administrator.'})
        return attrs

    def update(self, instance, validated_data):
        date_of_birth = validated_data.pop('date_of_birth', None)
        role_changed = 'role' in validated_data and validated_data['role'] != instance.role
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        # Keep is_staff / is_superuser in step with the legacy role, but only
        # when the role is what changed. Recomputing on every edit meant that
        # correcting a superuser's phone number took their superuser away
        # unless their legacy role happened to be `admin`.
        if role_changed:
            instance.is_staff = instance.is_superuser = (instance.role == User.Role.ADMIN)
        instance.save()
        # Update TeenProfile DOB and recalculate age_group if provided
        if date_of_birth is not None:
            from profiles.models import TeenProfile
            profile, _ = TeenProfile.objects.get_or_create(
                user=instance,
                defaults={
                    'gender': instance.gender or '',
                    'province': instance.province or '',
                    'parish': instance.parish or '',
                    'guardian_name': '',
                    'guardian_phone': '',
                    'guardian_email': '',
                    'guardian_relationship': '',
                }
            )
            profile.date_of_birth = date_of_birth
            profile.save()  # triggers _calculate_age_group()
        return instance


class LoginSerializer(serializers.Serializer):
    """Serializer for user login"""
    username = serializers.CharField()
    password = serializers.CharField(
        style={'input_type': 'password'},
        trim_whitespace=False
    )
    
    def validate(self, data):
        username = data.get('username')
        password = data.get('password')
        
        if not username or not password:
            raise serializers.ValidationError("Both username and password are required.")
        
        return data


class TokenResponseSerializer(serializers.Serializer):
    """Serializer for token responses"""
    access = serializers.CharField()
    refresh = serializers.CharField()
    user = UserSerializer()


class LoginHistorySerializer(serializers.ModelSerializer):
    """Serializer for login history"""
    user_username = serializers.CharField(source='user.username', read_only=True)
    
    class Meta:
        model = LoginHistory
        fields = ['id', 'user_username', 'ip_address', 'user_agent', 'login_time', 'success']
        read_only_fields = fields


class AuditLogSerializer(serializers.ModelSerializer):
    """Serializer for audit logs"""
    user_display = serializers.SerializerMethodField()
    action_display = serializers.CharField(source='get_action_display', read_only=True)
    
    class Meta:
        model = AuditLog
        fields = [
            'id', 'user_display', 'action', 'action_display',
            'entity_type', 'entity_id', 'old_values', 'new_values',
            'ip_address', 'user_agent', 'timestamp'
        ]
        read_only_fields = fields
    
    def get_user_display(self, obj):
        return obj.user.get_display_name() if obj.user else 'System'