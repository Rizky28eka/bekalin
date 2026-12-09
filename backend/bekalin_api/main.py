import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI

from bekalin_api.api import router
from bekalin_api.config import get_settings, production_problems
from bekalin_api.delivery_api import router as delivery_router
from bekalin_api.kitchen import router as kitchen_router
from bekalin_api.panel import router as panel_router
from bekalin_api.payments_panel import router as payments_router
from bekalin_api.reports_panel import router as reports_router
from bekalin_api.scheduler import run_forever
from bekalin_api.users_panel import router as users_router
from bekalin_api.vouchers_panel import router as vouchers_router


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    problems = production_problems(get_settings())
    if problems:
        raise RuntimeError("Konfigurasi produksi tidak aman: " + "; ".join(problems))
    task = asyncio.create_task(run_forever()) if get_settings().scheduler_enabled else None
    try:
        yield
    finally:
        if task is not None:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task


app = FastAPI(title=get_settings().app_name, lifespan=lifespan)
app.include_router(router)
app.include_router(panel_router)
app.include_router(kitchen_router)
app.include_router(payments_router)
app.include_router(users_router)
app.include_router(reports_router)
app.include_router(delivery_router)
app.include_router(vouchers_router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
