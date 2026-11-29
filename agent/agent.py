"""Gemini Enterprise 용 ADK 에이전트 (Vertex AI Agent Engine 에 배포 → Gemini Enterprise 에 등록).

Cloud Run 게이트웨이(IAM 보호)를 호출하는 4개 도구를 가진다.
Agent Engine 실행 서비스 계정에 게이트웨이 서비스의 roles/run.invoker 가 필요하다.

환경변수:
  GATEWAY_URL  : Cloud Run 서비스 URL (예: https://daewon-research-agent-DBGateway-xxxx-du.a.run.app)
  GATEWAY_API_KEY (선택): 게이트웨이에 API_KEY 를 설정한 경우
"""
from __future__ import annotations

import os

import google.auth.transport.requests
import google.oauth2.id_token
import requests
from google.adk.agents import Agent

GATEWAY_URL = os.environ["GATEWAY_URL"].rstrip("/")
_TIMEOUT = 100


def _post(path: str, payload: dict) -> dict:
    """ID 토큰(audience=Cloud Run URL)을 붙여 게이트웨이 호출."""
    token = google.oauth2.id_token.fetch_id_token(google.auth.transport.requests.Request(), GATEWAY_URL)
    headers = {"Authorization": f"Bearer {token}"}
    if os.environ.get("GATEWAY_API_KEY"):
        headers["X-API-Key"] = os.environ["GATEWAY_API_KEY"]
    r = requests.post(f"{GATEWAY_URL}{path}", json=payload, headers=headers, timeout=_TIMEOUT)
    if r.status_code >= 400:
        return {"error": True, "status": r.status_code, "detail": r.text[:500]}
    return r.json()


def search_keywert_patents(query: str, max_results: int = 10) -> dict:
    """Keywert 에서 글로벌 특허를 검색한다.

    Args:
        query: 검색어 (키워드, 출원/공개/등록번호, 출원인 등)
        max_results: 최대 결과 수 (1~50)
    """
    return _post("/search-keywert", {"query": query, "max_results": max_results})


def get_keywert_patent_fulltext(url: str = "", patent_number: str = "") -> dict:
    """Keywert 특허의 명세서와 청구항 전문을 조회한다. url(검색 결과의 URL) 또는 patent_number 중 하나를 지정.

    Args:
        url: search_keywert_patents 결과의 상세 URL
        patent_number: 특허번호 (url 이 없을 때 검색 후 첫 결과를 조회)
    """
    body = {"url": url} if url else {"query": patent_number}
    return _post("/keywert/patent", body)


def search_japan_drug_db(query: str, max_results: int = 10) -> dict:
    """'내일의 신약(明日の新薬)' 에서 일본 신약 개발·특허·물질 정보를 검색한다. 일본어 검색어 권장.

    Args:
        query: 약물명/물질명/적응증 등 (예: パクリタキセル)
        max_results: 최대 결과 수 (1~50)
    """
    return _post("/search-technomics", {"query": query, "max_results": max_results})


def get_japan_drug_detail(url: str = "", query: str = "") -> dict:
    """'내일의 신약' 상세 페이지 전문을 조회한다. url 또는 query 중 하나를 지정.

    Args:
        url: search_japan_drug_db 결과의 상세 URL
        query: url 이 없을 때 검색 후 첫 결과를 조회
    """
    body = {"url": url} if url else {"query": query}
    return _post("/technomics/detail", body)


root_agent = Agent(
    name="patent_drug_db_agent",
    model="gemini-2.5-flash",
    description="Keywert(글로벌 특허)와 내일의 신약(일본 신약 DB)을 조회해 요약하는 연구 지원 에이전트",
    instruction=(
        "당신은 제약 R&D·특허 조사 보조 에이전트다. 특허 명세서·청구항은 search_keywert_patents 로 후보를 찾고 "
        "get_keywert_patent_fulltext 로 전문을 확인한다. 일본 신약 개발·물질·특허 정보는 search_japan_drug_db 와 "
        "get_japan_drug_detail 을 쓴다(검색어는 일본어로 변환). 도구 결과에 있는 내용만 근거로 답하고, 출처 URL과 "
        "사이트명(Keywert/내일의 신약)을 명시한다. 도구가 error 를 반환하면 추측하지 말고 실패 사실을 알린다. "
        "청구항 원문은 임의로 바꾸지 말고 요약과 구분해서 제시한다."
    ),
    tools=[search_keywert_patents, get_keywert_patent_fulltext, search_japan_drug_db, get_japan_drug_detail],
)
