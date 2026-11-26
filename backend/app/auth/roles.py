"""Role and permission catalog for workspace-scoped CRM access."""

from __future__ import annotations

from typing import FrozenSet


ROLE_OWNER = "Owner"
ROLE_ADMIN = "Admin"
ROLE_MANAGER = "Manager"
ROLE_MEMBER = "Member"
ROLE_VIEWER = "Viewer"

VALID_ROLES = frozenset({ROLE_OWNER, ROLE_ADMIN, ROLE_MANAGER, ROLE_MEMBER, ROLE_VIEWER})

CRM_READ = "crm.read"
CRM_CREATE = "crm.create"
CRM_UPDATE = "crm.update"
CRM_DELETE = "crm.delete"
CRM_ASSIGN = "crm.assign"
CRM_IMPORT = "crm.import"
CRM_EXPORT = "crm.export"
GOALS_MANAGE = "goals.manage"
SETTINGS_MANAGE = "settings.manage"
SETTINGS_PIPELINE = "settings.pipeline"
AI_USE = "ai.use"

_OWNER_ADMIN = frozenset(
    {
        CRM_READ,
        CRM_CREATE,
        CRM_UPDATE,
        CRM_DELETE,
        CRM_ASSIGN,
        CRM_IMPORT,
        CRM_EXPORT,
        GOALS_MANAGE,
        SETTINGS_MANAGE,
        SETTINGS_PIPELINE,
        AI_USE,
    }
)

ROLE_PERMISSIONS: dict[str, FrozenSet[str]] = {
    ROLE_OWNER: _OWNER_ADMIN,
    ROLE_ADMIN: _OWNER_ADMIN,
    ROLE_MANAGER: frozenset(
        {
            CRM_READ,
            CRM_CREATE,
            CRM_UPDATE,
            CRM_DELETE,
            CRM_ASSIGN,
            CRM_IMPORT,
            CRM_EXPORT,
            GOALS_MANAGE,
            SETTINGS_PIPELINE,
            AI_USE,
        }
    ),
    # Members may update only records they created or are assigned to; that
    # record-level rule is enforced by ensure_can_update_record().
    ROLE_MEMBER: frozenset({CRM_READ, CRM_CREATE, AI_USE}),
    ROLE_VIEWER: frozenset({CRM_READ}),
}


def permissions_for_role(role: str) -> FrozenSet[str]:
    return ROLE_PERMISSIONS.get(role, frozenset())
