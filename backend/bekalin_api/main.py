from fastapi import FastAPI

from bekalin_api.api import router
from bekalin_api.config import get_settings
from bekalin_api.panel import router as panel_router

app = FastAPI(title=get_settings().app_name)
app.include_router(router)
app.include_router(panel_router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
