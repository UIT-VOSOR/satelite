from fastapi import APIRouter

HEALTH_PATH = "/internal/health"

router = APIRouter()


@router.get(HEALTH_PATH)
async def health() -> dict[str, str]:
    return {"status": "UP"}
