"""Kim admin, kim bosh admin."""
from . import config, db


def is_owner(user_id: int) -> bool:
    return bool(config.OWNER_ID) and user_id == config.OWNER_ID


def is_admin(user_id: int) -> bool:
    return user_id in config.ADMIN_IDS or is_owner(user_id) or db.is_db_admin(user_id)


def can_edit(user_id: int) -> bool:
    """Yo'qlama vaqtini tahrirlash: bosh admin doim, boshqa admin — ruxsat berilsa."""
    return is_owner(user_id) or (is_admin(user_id) and db.admin_can_edit(user_id))


def admin_ids() -> list[int]:
    ids = set(config.ADMIN_IDS) | {r["tg_id"] for r in db.list_admins()}
    if config.OWNER_ID:
        ids.add(config.OWNER_ID)
    return sorted(ids)
