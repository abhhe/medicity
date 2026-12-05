from typing import Dict, Optional, Tuple

from sqlalchemy.orm import Session

from app.core.permissions import is_network_wide_role
from app.models import Facility, Medicine, User


def resolve_facility_scope(user: User, requested_facility_id: Optional[int]) -> Optional[int]:
    """Restrict facility-scoped users to their assigned facility ID."""
    if not is_network_wide_role(user) and user.facility_id is not None:
        return user.facility_id
    return requested_facility_id


def get_facility_and_medicine_maps(db: Session) -> Tuple[Dict[int, Facility], Dict[int, Medicine]]:
    """Load active facility and medicine lookup maps in two bulk queries to avoid N+1 lookups."""
    facilities = {f.id: f for f in db.query(Facility).all()}
    medicines = {m.id: m for m in db.query(Medicine).all()}
    return facilities, medicines
