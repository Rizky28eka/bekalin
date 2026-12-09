from fastapi import FastAPI

from bekalin_api.api import router
from bekalin_api.config import get_settings

app = FastAPI(title=get_settings().app_name)
app.include_router(router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
