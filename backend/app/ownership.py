"""Reusable owner-scoped resource authorization primitives."""

from __future__ import annotations

from dataclasses import dataclass
from threading import RLock
from uuid import UUID, uuid4

from fastapi import Request
from pydantic import BaseModel, ConfigDict, Field

from .auth import UserRecord
from .errors import PublicApiError


class OwnedResourceInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    value: str = Field(min_length=1, max_length=10_000)


@dataclass(frozen=True)
class OwnedResource:
    id: UUID
    owner_id: UUID
    value: str


class OwnedResourceStore:
    """Small in-memory resource seam used only by the test contract endpoint."""

    def __init__(self) -> None:
        self._lock = RLock()
        self._resources: dict[UUID, OwnedResource] = {}

    def create(self, owner_id: UUID, value: str) -> OwnedResource:
        resource = OwnedResource(uuid4(), owner_id, value)
        with self._lock:
            self._resources[resource.id] = resource
        return resource

    def list_for_owner(self, owner_id: UUID) -> list[OwnedResource]:
        with self._lock:
            return [
                resource
                for resource in self._resources.values()
                if resource.owner_id == owner_id
            ]

    def get_for_owner(self, resource_id: UUID, owner_id: UUID) -> OwnedResource | None:
        with self._lock:
            resource = self._resources.get(resource_id)
            if resource is None or resource.owner_id != owner_id:
                return None
            return resource

    def update_for_owner(
        self,
        resource_id: UUID,
        owner_id: UUID,
        value: str,
    ) -> OwnedResource | None:
        with self._lock:
            resource = self.get_for_owner(resource_id, owner_id)
            if resource is None:
                return None
            updated = OwnedResource(resource.id, resource.owner_id, value)
            self._resources[resource_id] = updated
            return updated

    def delete_for_owner(self, resource_id: UUID, owner_id: UUID) -> bool:
        with self._lock:
            resource = self.get_for_owner(resource_id, owner_id)
            if resource is None:
                return False
            del self._resources[resource_id]
            return True


def require_owned_resource(
    request: Request,
    resource_id: UUID,
    current_user: UserRecord,
) -> OwnedResource:
    """Resolve a resource only when its owner matches the authenticated user."""

    resource = request.app.state.owned_resource_store.get_for_owner(resource_id, current_user.id)
    if resource is None:
        raise PublicApiError(404, "RESOURCE_NOT_FOUND", "the requested resource was not found")
    return resource
