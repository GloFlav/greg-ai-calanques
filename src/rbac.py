"""RBAC simple : roles, scope, et filtre d'items selon le viewer.

4 roles :
- admin        : voit tout, valide les engagements > 150 EUR HT, peut flaguer un item IA comme mauvais
- responsable  : voit tout operationnel, marque fait, genere relances (Sabrina)
- equipier     : voit les items ou il est assignee ou ou son logement est concerne
- proprietaire : voit uniquement ses logements (Bernard Garnier, Helene Lopez, etc.)

Design identique a ce qu'on utilisait sur Moobiz V2 : role + scope.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class Role(str, Enum):
    ADMIN = "admin"
    RESPONSABLE = "responsable"
    EQUIPIER = "equipier"
    PROPRIETAIRE = "proprietaire"


ROLE_LABELS = {
    Role.ADMIN: "Administrateur",
    Role.RESPONSABLE: "Responsable operations",
    Role.EQUIPIER: "Equipier terrain",
    Role.PROPRIETAIRE: "Proprietaire",
}


@dataclass
class User:
    username: str
    role: Role
    display_name: str
    scope: list[str] | None = None  # logements accessibles (None = tous)


DEMO_USERS: dict[str, User] = {
    "thomas":   User("thomas",   Role.ADMIN,       "Thomas Ricci"),
    "sabrina":  User("sabrina",  Role.RESPONSABLE, "Sabrina Benali"),
    "julie":    User("julie",    Role.EQUIPIER,    "Julie Martin",   scope=None),
    "lucas":    User("lucas",    Role.EQUIPIER,    "Lucas Ferrand",  scope=None),
    "karim":    User("karim",    Role.EQUIPIER,    "Karim Haddad",   scope=None),
    "maria":    User("maria",    Role.EQUIPIER,    "Maria Santos",   scope=None),
    "garnier":  User("garnier",  Role.PROPRIETAIRE, "Bernard Garnier", scope=["T3 Paradis", "Studio Canebière"]),
    "lopez":    User("lopez",    Role.PROPRIETAIRE, "Hélène Lopez",    scope=["Vieux-Port 2P"]),
}


def get_user(username: str) -> User | None:
    return DEMO_USERS.get(username.lower())


def can_mark_done(user: User) -> bool:
    return user.role in {Role.ADMIN, Role.RESPONSABLE, Role.EQUIPIER}


def can_validate_expense(user: User) -> bool:
    """Seul l'admin peut valider une depense > 150 EUR HT (regle etablie le 17/11)."""
    return user.role == Role.ADMIN


def can_flag_ai_output(user: User) -> bool:
    """Seul l'admin peut marquer un item comme hallucination / mal categorise."""
    return user.role == Role.ADMIN


def can_see_security_report(user: User) -> bool:
    return user.role in {Role.ADMIN, Role.RESPONSABLE}


def _matches_scope(item: dict, user: User) -> bool:
    if user.scope is None:
        return True
    logement = (item.get("logement") or "").lower()
    assignee = (item.get("assignee") or "").lower()
    for allowed in user.scope:
        if allowed.lower() in logement or allowed.lower() in assignee:
            return True
    return False


def _matches_assignee(item: dict, user: User) -> bool:
    assignee = (item.get("assignee") or "").lower()
    return user.display_name.lower() in assignee or user.username.lower() in assignee


def filter_items_for_viewer(items: list[dict], user: User) -> list[dict]:
    """Filtre les items selon le role et le scope du viewer.
    - admin / responsable : tous les items
    - equipier : items ou son nom apparait dans assignee, OU tous les urgents (aide a l'equipe)
    - proprietaire : items dont le logement ou l'assignee match son scope
    """
    if user.role in {Role.ADMIN, Role.RESPONSABLE}:
        return items
    if user.role == Role.EQUIPIER:
        return [
            it for it in items
            if _matches_assignee(it, user) or it.get("category") == "urgent"
        ]
    if user.role == Role.PROPRIETAIRE:
        return [it for it in items if _matches_scope(it, user)]
    return []
