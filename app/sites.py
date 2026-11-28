"""사이트 어댑터: Keywert / 내일의 신약(Technomics).

두 사이트는 공식 API가 없으므로 웹 UI 를 자동화한다.
UI(셀렉터)는 사이트 개편 시 바뀔 수 있으므로 환경변수로 덮어쓸 수 있게 했고,
기본값은 '일반적인 폼 구조' 휴리스틱이다. 최초 배포 전 scripts/inspect_site.py 로 보정할 것.
"""
from __future__ import annotations

import logging
import re
from urllib.parse import urlparse

from playwright.async_api import Page, TimeoutError as PWTimeout

from . import config
from .browser import LoginError, pool

log = logging.getLogger("sites")

LOGOUT_HINTS = (
    "a:has-text('로그아웃'), a:has-text('Logout'), a:has-text('Log out'), "
    "a:has-text('ログアウト'), button:has-text('ログアウト'), button:has-text('로그아웃')"
)

LOGIN_TRIGGER = (
    "a:has-text('로그인'), a:has-text('Login'), a:has-text('Log in'), "
    "a:has-text('ログイン'), button:has-text('ログイン'), button:has-text('로그인')"
)

SECTION_PATTERNS = {
    "abstract": r"(요약|초록|Abstract|要約|抄録)",
    "claims": r"(청구항|청구의\s*범위|Claims?|請求の範囲|特許請求の範囲|請求項)",
    "description": r"(상세한\s*설명|발명의\s*설명|Description|明細書|詳細な説明|発明の詳細な説明)",
}


class SiteClient:
    def __init__(self, cfg: config.SiteConfig) -> None:
        self.cfg = cfg

    # ------------------------------------------------------------------ 공통
    def _check_url(self, url: str) -> None:
        """SSRF 방지: 허용된 호스트(해당 사이트 도메인)만 이동 가능."""
        p = urlparse(url)
        if p.scheme not in ("http", "https") or (p.hostname or "") not in self.cfg.allowed_hosts:
            raise ValueError(f"허용되지 않은 URL 입니다: {p.hostname}")

    async def _first_visible(self, page: Page, selectors: list[str]):
        for sel in selectors:
            loc = page.locator(sel).first
            try:
                if await loc.count() and await loc.is_visible():
                    return loc
            except Exception:  # noqa: BLE001
                continue
        return None

    async def _is_logged_in(self, page: Page) -> bool:
        if self.cfg.logged_in_selector:
            return await page.locator(self.cfg.logged_in_selector).first.is_visible()
        # 휴리스틱: 비밀번호 입력창이 없고 로그아웃 링크가 있음
        has_pw = await page.locator("input[type=password]:visible").count() > 0
        has_logout = await page.locator(LOGOUT_HINTS).count() > 0
        return (not has_pw) and has_logout

    async def _login(self, page: Page) -> None:
        cfg = self.cfg
        if not cfg.username or not cfg.password:
            raise LoginError(f"{cfg.name}: 계정 환경변수가 설정되지 않았습니다 (Secret Manager 확인).")
        await page.goto(cfg.login_url, wait_until="domcontentloaded")

        pw = await self._first_visible(page, cfg.pass_selectors)
        if pw is None:
            # 로그인 링크/팝업을 먼저 열어야 하는 사이트 대응
            trigger = page.locator(LOGIN_TRIGGER).first
            if await trigger.count():
                await trigger.click()
                await page.wait_for_timeout(800)
            pw = await self._first_visible(page, cfg.pass_selectors)
        if pw is None:
            raise LoginError(f"{cfg.name}: 로그인 폼을 찾지 못했습니다. *_PASS_SEL 셀렉터를 확인하세요.")

        user = await self._first_visible(page, cfg.user_selectors)
        if user is None:
            raise LoginError(f"{cfg.name}: ID 입력창을 찾지 못했습니다. *_USER_SEL 셀렉터를 확인하세요.")

        await user.fill(cfg.username)
        await pw.fill(cfg.password)

        submit = await self._first_visible(page, cfg.submit_selectors)
        try:
            async with page.expect_navigation(wait_until="domcontentloaded", timeout=15000):
                if submit:
                    await submit.click()
                else:
                    await pw.press("Enter")
        except PWTimeout:
            pass  # AJAX 로그인 → 아래에서 상태 검증
        await page.wait_for_timeout(1000)

        if not await self._is_logged_in(page):
            raise LoginError(f"{cfg.name}: 로그인 실패 (계정/비밀번호, 중복 로그인 제한 또는 *_LOGGED_IN_SEL 확인).")
        log.info("%s: login ok", cfg.name)

    async def ensure_login(self, page: Page) -> None:
        """세션이 살아있으면 재사용, 만료되었으면 재로그인."""
        async with pool.lock(self.cfg.name):
            await page.goto(self.cfg.base_url, wait_until="domcontentloaded")
            if await self._is_logged_in(page):
                return
            await self._login(page)

    # ------------------------------------------------------------------ 검색
    async def _do_search(self, page: Page, query: str) -> None:
        await page.goto(self.cfg.search_url, wait_until="domcontentloaded")
        box = await self._first_visible(page, self.cfg.search_input_selectors)
        if box is None:
            raise RuntimeError(f"{self.cfg.name}: 검색 입력창을 찾지 못했습니다. *_SEARCH_SEL 확인.")
        await box.fill(query)
        try:
            async with page.expect_navigation(wait_until="domcontentloaded", timeout=20000):
                await box.press("Enter")
        except PWTimeout:
            await page.wait_for_timeout(1500)  # SPA/AJAX 결과

    async def _extract_rows(self, page: Page, limit: int) -> list[dict]:
        sel = self.cfg.result_row_selector or (
            "table tbody tr, ul.result li, ol.result li, .result-item, .search-result, .list-item"
        )
        rows = page.locator(sel)
        n = min(await rows.count(), limit * 3)  # 헤더/빈 행 여유분
        out: list[dict] = []
        for i in range(n):
            row = rows.nth(i)
            text = re.sub(r"\s+", " ", (await row.inner_text()).strip())
            if len(text) < 5:
                continue
            link = row.locator("a[href]").first
            href = title = None
            if await link.count():
                href = await link.evaluate("a => a.href")
                title = re.sub(r"\s+", " ", (await link.inner_text()).strip()) or None
            cells = [re.sub(r"\s+", " ", t.strip()) for t in await row.locator("td").all_inner_texts()]
            out.append({
                "title": title or text[:80],
                "url": href,
                "snippet": text[:500],
                "cells": [c for c in cells if c][:12],
            })
            if len(out) >= limit:
                break
        return out

    async def search(self, query: str, limit: int) -> dict:
        async with pool.page(self.cfg) as page:
            await self.ensure_login(page)
            await self._do_search(page, query)
            results = await self._extract_rows(page, limit)
            return {"site": self.cfg.name, "query": query, "count": len(results),
                    "results": results, "page_url": page.url}

    # ------------------------------------------------------------------ 상세
    @staticmethod
    def _split_sections(text: str) -> dict[str, str]:
        """본문 텍스트를 요약/청구항/상세설명 으로 최대한 분리 (실패 시 빈 dict)."""
        marks: list[tuple[int, str]] = []
        for key, pat in SECTION_PATTERNS.items():
            m = re.search(rf"(?m)^\s*[\[【\(<]?\s*{pat}\s*[\]】\)>]?\s*[:：]?\s*$", text)
            if m:
                marks.append((m.start(), key))
        marks.sort()
        sections: dict[str, str] = {}
        for idx, (start, key) in enumerate(marks):
            end = marks[idx + 1][0] if idx + 1 < len(marks) else len(text)
            sections[key] = text[start:end].strip()
        return sections

    async def detail(self, *, url: str | None = None, query: str | None = None) -> dict:
        """상세 페이지 전문 조회. url 이 없으면 query 로 검색 후 첫 결과를 연다."""
        async with pool.page(self.cfg) as page:
            await self.ensure_login(page)
            if url:
                self._check_url(url)
                await page.goto(url, wait_until="domcontentloaded")
            else:
                assert query
                await self._do_search(page, query)
                rows = await self._extract_rows(page, 1)
                if not rows or not rows[0]["url"]:
                    return {"site": self.cfg.name, "found": False, "query": query}
                self._check_url(rows[0]["url"])
                await page.goto(rows[0]["url"], wait_until="domcontentloaded")

            await page.wait_for_timeout(800)
            body = page.locator(self.cfg.content_selector).first
            text = (await body.inner_text()).strip()
            truncated = len(text) > config.MAX_TEXT_CHARS
            text = text[: config.MAX_TEXT_CHARS]
            return {
                "site": self.cfg.name,
                "found": True,
                "url": page.url,
                "title": await page.title(),
                "sections": self._split_sections(text),
                "full_text": text,
                "truncated": truncated,
            }
