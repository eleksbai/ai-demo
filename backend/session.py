from uuid import uuid4

from fastapi import Request, Response


SESSION_COOKIE = "ai_customer_session_id"


def get_or_create_session_id(request: Request, response: Response) -> str:
    session_id = request.cookies.get(SESSION_COOKIE)
    if session_id:
        return session_id

    session_id = uuid4().hex
    response.set_cookie(
        key=SESSION_COOKIE,
        value=session_id,
        httponly=False,
        samesite="lax",
        max_age=60 * 60 * 24 * 365,
    )
    return session_id
