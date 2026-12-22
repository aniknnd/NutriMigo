from __future__ import annotations

from enum import StrEnum


class Role(StrEnum):
    USER = "user"
    SUPPORT = "support"
    NUTRITION_EDITOR = "nutrition_editor"
    CLINICAL_REVIEWER = "clinical_reviewer"
    FINANCE_ADMIN = "finance_admin"
    DEVELOPER = "developer"
    SUPER_ADMIN = "super_admin"


class Permission(StrEnum):
    ADMIN_USERS_READ = "admin:users:read"
    ADMIN_USERS_WRITE = "admin:users:write"
    ADMIN_FOODS_WRITE = "admin:foods:write"
    ADMIN_FOODS_VERIFY = "admin:foods:verify"
    ADMIN_RULES_READ = "admin:rules:read"
    ADMIN_RULES_WRITE = "admin:rules:write"
    ADMIN_RULES_REVIEW = "admin:rules:review"
    ADMIN_AI_READ = "admin:ai:read"
    ADMIN_AI_WRITE = "admin:ai:write"
    ADMIN_SUBSCRIPTIONS_READ = "admin:subscriptions:read"
    ADMIN_ANALYTICS_READ = "admin:analytics:read"
    ADMIN_AUDIT_READ = "admin:audit:read"


ROLE_PERMISSIONS: dict[str, set[Permission]] = {
    Role.USER: set(),
    Role.SUPPORT: {
        Permission.ADMIN_USERS_READ,
        Permission.ADMIN_SUBSCRIPTIONS_READ,
    },
    Role.NUTRITION_EDITOR: {
        Permission.ADMIN_FOODS_WRITE,
        Permission.ADMIN_FOODS_VERIFY,
        Permission.ADMIN_RULES_READ,
        Permission.ADMIN_RULES_WRITE,
    },
    Role.CLINICAL_REVIEWER: {
        Permission.ADMIN_RULES_READ,
        Permission.ADMIN_RULES_REVIEW,
        Permission.ADMIN_FOODS_VERIFY,
    },
    Role.FINANCE_ADMIN: {
        Permission.ADMIN_SUBSCRIPTIONS_READ,
        Permission.ADMIN_ANALYTICS_READ,
        Permission.ADMIN_AI_READ,
    },
    Role.DEVELOPER: {
        Permission.ADMIN_AI_READ,
        Permission.ADMIN_AI_WRITE,
        Permission.ADMIN_ANALYTICS_READ,
        Permission.ADMIN_AUDIT_READ,
    },
    Role.SUPER_ADMIN: set(Permission),
}


def has_permission(roles: list[str], required: Permission) -> bool:
    return any(required in ROLE_PERMISSIONS.get(r, set()) for r in roles)
