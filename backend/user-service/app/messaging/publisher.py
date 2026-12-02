"""Публікація подій User Service."""

from familyplan_common import events
from familyplan_common.messaging import publish_event


def publish_family_deleted(family_id: int) -> None:
    publish_event(events.FAMILY_DELETED, {"family_id": family_id})
