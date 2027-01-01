from fastapi import APIRouter, Request

from satelite.helpdesk.checkpoint import thread_id

router = APIRouter(prefix="/internal/v1/helpdesk")


@router.delete("/conversations/{conversation_id}", status_code=204)
def delete_conversation(conversation_id: int, request: Request) -> None:
    """Xóa ngữ cảnh quá hạn (BR43). Hội thoại không có checkpoint cũng trả 204."""
    request.app.state.checkpointer.delete_thread(thread_id(conversation_id))
