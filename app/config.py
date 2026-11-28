"""설정 모듈.

모든 계정 정보(ID/PW)는 환경변수로만 주입된다.
Cloud Run에서는 `--set-secrets` 로 Secret Manager 값이 환경변수로 마운트된다.
코드/이미지/로그 어디에도 자격증명을 기록하지 않는다.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def _list(name: str, default: list[str]) -> list[str]:
    """'|' 로 구분된 셀렉터 목록 환경변수 → 리스트 (비어 있으면 default)."""
    raw = _env(name)
    return [s.strip() for s in raw.split("|") if s.strip()] if raw else default


@dataclass(frozen=True)
class SiteConfig:
    name: str
    base_url: str
    login_url: str
    search_url: str
    username: str = field(repr=False)
    password: str = field(repr=False)  # repr 에서 제외 (로그 유출 방지)
    locale: str = "ko-KR"
    allowed_hosts: tuple[str, ...] = ()
    user_selectors: list[str] = field(default_factory=list)
    pass_selectors: list[str] = field(default_factory=list)
    submit_selectors: list[str] = field(default_factory=list)
    search_input_selectors: list[str] = field(default_factory=list)
    logged_in_selector: str = ""  # 로그인 성공 시에만 보이는 요소 (권장: 반드시 지정)
    result_row_selector: str = ""
    content_selector: str = "main, #content, #contents, article, body"


_USER_DEFAULT = [
    "input[name*='id' i]:not([type=hidden]):not([type=password])",
    "input[name*='user' i]:not([type=hidden])",
    "input[name*='mail' i]:not([type=hidden])",
    "input[type=email]",
    "input[type=text]",
]
_PASS_DEFAULT = ["input[type=password]"]
_SUBMIT_DEFAULT = [
    "button[type=submit]",
    "input[type=submit]",
    "button:has-text('로그인')",
    "button:has-text('Login')",
    "button:has-text('ログイン')",
    "a:has-text('ログイン')",
]
_SEARCH_DEFAULT = [
    "input[type=search]",
    "input[name*='keyword' i]",
    "input[name*='query' i]",
    "input[name='q']",
    "input[name*='search' i]",
    "input[type=text]:visible",
]


def _site(prefix: str, name: str, base: str, locale: str, hosts: tuple[str, ...]) -> SiteConfig:
    return SiteConfig(
        name=name,
        base_url=_env(f"{prefix}_BASE_URL", base),
        login_url=_env(f"{prefix}_LOGIN_URL", _env(f"{prefix}_BASE_URL", base)),
        search_url=_env(f"{prefix}_SEARCH_URL", _env(f"{prefix}_BASE_URL", base)),
        username=_env(f"{prefix}_ID"),
        password=_env(f"{prefix}_PW"),
        locale=locale,
        allowed_hosts=hosts,
        user_selectors=_list(f"{prefix}_USER_SEL", _USER_DEFAULT),
        pass_selectors=_list(f"{prefix}_PASS_SEL", _PASS_DEFAULT),
        submit_selectors=_list(f"{prefix}_SUBMIT_SEL", _SUBMIT_DEFAULT),
        search_input_selectors=_list(f"{prefix}_SEARCH_SEL", _SEARCH_DEFAULT),
        logged_in_selector=_env(f"{prefix}_LOGGED_IN_SEL"),
        result_row_selector=_env(f"{prefix}_ROW_SEL"),
        content_selector=_env(f"{prefix}_CONTENT_SEL", "main, #content, #contents, article, body"),
    )


def keywert() -> SiteConfig:
    return _site("KEYWERT", "keywert", "https://www.keywert.com/", "ko-KR",
                 ("keywert.com", "www.keywert.com"))


def technomics() -> SiteConfig:
    return _site("TECHNOMICS", "technomics", "https://www.technomics.co.jp/", "ja-JP",
                 ("technomics.co.jp", "www.technomics.co.jp"))


# ---- 서비스 공통 설정 ----
API_KEY = _env("API_KEY")                       # 선택: 설정 시 X-API-Key 헤더 필수
MAX_CONCURRENCY = int(_env("MAX_CONCURRENCY", "2"))   # 동시 브라우저 페이지 수
NAV_TIMEOUT_MS = int(_env("NAV_TIMEOUT_MS", "30000"))
REQUEST_TIMEOUT_S = int(_env("REQUEST_TIMEOUT_S", "90"))
MAX_TEXT_CHARS = int(_env("MAX_TEXT_CHARS", "200000"))  # 명세서 전문 응답 상한
SESSION_DIR = _env("SESSION_DIR", "/tmp/sessions")
DEBUG_ARTIFACTS = _env("DEBUG_ARTIFACTS", "false").lower() == "true"
