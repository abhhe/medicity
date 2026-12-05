from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.permissions import get_current_user, is_network_wide_role
from app.database.session import get_db
from app.models import User
from app.schemas import AssistantChatRequest, AssistantChatResponse
from app.services.assistant_service import answer_assistant_query

router = APIRouter(prefix="/api/assistant", tags=["AI Assistant"])


@router.post("/chat", response_model=AssistantChatResponse)
def chat_assistant(
    payload: AssistantChatRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    fac_id = payload.facility_id
    if not is_network_wide_role(current_user) and current_user.facility_id:
        fac_id = current_user.facility_id
    result = answer_assistant_query(db, payload.question, facility_id=fac_id)
    return AssistantChatResponse(**result)
