"""Standalone ELIA QUANT MT4 bridge ASGI app. Deploy separately from research API."""
from fastapi import FastAPI
from .mt4_bridge import router

app = FastAPI(title="ELIA QUANT MT4 Execution Bridge", version="0.1.0",
              description="Authenticated transport for ELIA-originated signals to MT4.")
app.include_router(router)
