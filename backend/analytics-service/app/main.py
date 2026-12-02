import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.routers import reports, categories, forecast
from app.database import Base, engine
from app.messaging.consumer import start_consumer

app = FastAPI(
    title="Analytics Service",
    version="1.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(reports.router)
app.include_router(categories.router)
app.include_router(forecast.router)


@app.on_event("startup")
def startup_event():
    Base.metadata.create_all(bind=engine)
    if os.getenv("DISABLE_RABBITMQ_CONSUMER", "false").lower() != "true":
        start_consumer()


@app.get("/health")
def health_check():
    return {"status": "ok"}


@app.get("/")
def root():
    return {"message": "Analytics Service is running"}