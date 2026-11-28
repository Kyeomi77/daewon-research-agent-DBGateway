"""FastAPI 게이트웨이: Gemini Enterprise 에이전트 ↔ Keywert / 내일의 신약(Technomics)."""
from __future__ import annotations

import asyncio
import hmac
import logging
from contextlib import asynccontextmanager
from typing import Any, Literal

from fastapi import Depends, FastAPI, HTTPException, Security
from fastapi.security import APIKeyHeader
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from . import config
from .browser import LoginError, pool
from .sites import SiteClient

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("api")


@asynccontextmanager
async def lifespan(_: FastAPI):
    await pool.start()
    yield
    await pool.stop()


app = FastAPI(
    title="DB Gateway (Keywert / Technomics)",
    version="1.0.0",
    description="로그인 기반 유료 DB를 Gemini Enterprise 에이전트용 REST API 로 노출하는 헤드리스 브라우저 래퍼",
    lifespan=lifespan,
)


_api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def require_key(x_api_key: str | None = Security(_api_key_header)) -> None:
    """API_KEY 가 설정된 경우에만 검사 (Cloud Run IAM 과 병행하는 2차 방어)."""
    if config.API_KEY and not (x_api_key and hmac.compare_digest(x_api_key, config.API_KEY)):
        raise HTTPException(status_code=401, detail="invalid api key")


# --------------------------------------------------------------------- 모델
class SearchReq(BaseModel):
    query: str = Field(..., min_length=1, max_length=300, description="검색어 (키워드/출원번호/물질명 등)")
    max_results: int = Field(10, ge=1, le=50)


class DetailReq(BaseModel):
    url: str | None = Field(None, description="검색 결과에서 받은 상세 URL (해당 사이트 도메인만 허용)")
    query: str | None = Field(None, max_length=300, description="url 이 없을 때: 검색 후 첫 결과를 상세 조회 (예: 특허번호)")


class SearchResp(BaseModel):
    site: str
    query: str
    count: int
    results: list[dict[str, Any]]
    page_url: str


class DetailResp(BaseModel):
    site: str
    found: bool
    url: str | None = None
    title: str | None = None
    sections: dict[str, str] = {}
    full_text: str | None = None
    truncated: bool = False
    query: str | None = None


# --------------------------------------------------------------------- 실행 헬퍼
async def _run(coro):
    try:
        return await asyncio.wait_for(coro, timeout=config.REQUEST_TIMEOUT_S)
    except LoginError as e:
        log.error("login failed: %s", e)
        raise HTTPException(502, detail=f"login_failed: {e}")
    except asyncio.TimeoutError:
        raise HTTPException(504, detail="upstream timeout")
    except ValueError as e:
        raise HTTPException(400, detail=str(e))
    except HTTPException:
        raise
    except Exception as e:  # noqa: BLE001
        log.exception("upstream error")
        raise HTTPException(502, detail=f"upstream_error: {type(e).__name__}")


def _need_target(req: DetailReq) -> None:
    if not req.url and not req.query:
        raise HTTPException(400, detail="url 또는 query 중 하나는 필요합니다.")


# --------------------------------------------------------------------- 엔드포인트
@app.get("/healthz", include_in_schema=False)
async def healthz():
    return {"status": "ok"}


@app.post("/search-keywert", response_model=SearchResp, operation_id="searchKeywert",
          summary="Keywert 글로벌 특허 검색", dependencies=[Depends(require_key)])
async def search_keywert(req: SearchReq):
    """Keywert 에서 글로벌 특허를 검색하고 결과 목록(제목/URL/요약/표 셀)을 반환."""
    return await _run(SiteClient(config.keywert()).search(req.query, req.max_results))


@app.post("/keywert/patent", response_model=DetailResp, operation_id="getKeywertPatent",
          summary="Keywert 특허 명세서·청구항 전문 조회", dependencies=[Depends(require_key)])
async def keywert_patent(req: DetailReq):
    """특허 상세 페이지의 명세서/청구항 전문. url 또는 query(특허번호)로 지정."""
    _need_target(req)
    return await _run(SiteClient(config.keywert()).detail(url=req.url, query=req.query))


@app.post("/search-technomics", response_model=SearchResp, operation_id="searchTechnomics",
          summary="내일의 신약(明日の新薬) 검색", dependencies=[Depends(require_key)])
async def search_technomics(req: SearchReq):
    """일본 신약 개발·특허·물질 DB 검색. 일본어 검색어를 권장."""
    return await _run(SiteClient(config.technomics()).search(req.query, req.max_results))


@app.post("/technomics/detail", response_model=DetailResp, operation_id="getTechnomicsDetail",
          summary="내일의 신약 상세 조회", dependencies=[Depends(require_key)])
async def technomics_detail(req: DetailReq):
    _need_target(req)
    return await _run(SiteClient(config.technomics()).detail(url=req.url, query=req.query))


@app.exception_handler(Exception)
async def unhandled(_, exc: Exception):  # 내부 정보 노출 방지
    log.exception("unhandled")
    return JSONResponse(status_code=500, content={"detail": "internal_error"})
