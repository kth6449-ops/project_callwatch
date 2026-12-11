"""CallWatch API 진입점 (B가 6.5단계에서 먼저 만듦 12-10, D 소유. D가 다른 경로를 이 앱에 붙인다).

    cd backend
    uvicorn app.api.main:app --reload        # http://127.0.0.1:8000/docs (Swagger)
"""
import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import companies, search

app = FastAPI(title="CallWatch API", version="0.1.0",
              description="SEC 공시 기반 가이던스 이행 추적: 종목 검색, 종목 리포트, 포트폴리오 리스크, 검색·질의응답")

# 화면(Vercel) 주소를 .env의 CORS_ORIGINS에 쉼표로 적는다. 비어 있으면 모두 허용(개발용).
origins = [o.strip() for o in os.getenv("CORS_ORIGINS", "").split(",") if o.strip()] or ["*"]
app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=["*"], allow_headers=["*"])

app.include_router(search.router)
app.include_router(companies.router)


@app.get("/health", tags=["운영"])
def health():
    return {"status": "ok"}
