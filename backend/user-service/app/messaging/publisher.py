
from familyplan_common import events
from familyplan_common.messaging import publish_event


def _family_member_payload(user):
    google_account = next(
        (
            account
            for account in user.oauth_accounts
            if account.provider == "google"
        ),
        None,
    )

    has_google_oauth = (
        google_account is not None
        and bool(google_account.email)
    )

    email = (
        google_account.email
        if has_google_oauth
        else user.email
    )

    return {
        "user_id": user.id,
        "family_id": user.family_id,
        "email": email,
        "username": user.username,
        "role": user.role,
        "has_google_oauth": has_google_oauth,
    }


def publish_family_member_created(user) -> bool:
    return publish_event(
        events.FAMILY_MEMBER_CREATED,
        _family_member_payload(user),
    )


def publish_family_member_updated(user) -> bool:
    return publish_event(
        events.FAMILY_MEMBER_UPDATED,
        _family_member_payload(user),
    )


def publish_family_member_deleted(user_id: int, family_id: int) -> bool:
    return publish_event(
        events.FAMILY_MEMBER_DELETED,
        {
            "user_id": user_id,
            "family_id": family_id,
        },
    )


def publish_family_deleted(family_id: int) -> bool:
    return publish_event(
        events.FAMILY_DELETED,
        {"family_id": family_id},
    )
