from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.auth.deps import SESSION_COOKIE_NAME, load_session
from app.auth.session import InvalidSession
from app.db.base import get_session_factory
from app.services.device_status_broadcast import subscribers

router = APIRouter(tags=["ws"])


@router.websocket("/ws/devices")
async def ws_devices(websocket: WebSocket) -> None:
    try:
        async with get_session_factory()() as db:
            ctx = await load_session(db, websocket.cookies.get(SESSION_COOKIE_NAME))
    except InvalidSession:
        await websocket.close(code=4401)
        return

    tenant_id = ctx.tenant_id
    await websocket.accept()
    subscribers.subscribe(tenant_id, websocket)
    try:
        while True:
            # No client->server messages expected; just keep the socket open
            # and detect disconnects.
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        subscribers.unsubscribe(tenant_id, websocket)
