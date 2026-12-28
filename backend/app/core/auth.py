import hmac

from fastapi import HTTPException, Request


async def require_api_key(request: Request) -> None:
    config = request.app.state.config
    if not config.api_key:
        return  # auth disabled when no key is configured
    key = request.headers.get("X-API-Key", "")
    if not hmac.compare_digest(key.encode(), config.api_key.encode()):
        raise HTTPException(status_code=401, detail="Invalid or missing API key.")
