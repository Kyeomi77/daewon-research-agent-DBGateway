"""Playwright 브라우저 풀 + 사이트별 로그인 세션 관리."""
from __future__ import annotations

import asyncio
import logging
import os
from contextlib import asynccontextmanager
from typing import AsyncIterator

from playwright.async_api import Browser, BrowserContext, Page, Playwright, async_playwright

from . import config

log = logging.getLogger("browser")


class LoginError(RuntimeError):
    pass


class BrowserPool:
    def __init__(self) -> None:
        self._pw: Playwright | None = None
        self._browser: Browser | None = None
        self._contexts: dict[str, BrowserContext] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self._sem = asyncio.Semaphore(config.MAX_CONCURRENCY)

    async def start(self) -> None:
        os.makedirs(config.SESSION_DIR, exist_ok=True)
        self._pw = await async_playwright().start()
        self._browser = await self._pw.chromium.launch(
            headless=True,
            args=["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu"],
        )
        log.info("browser started")

    async def stop(self) -> None:
        for ctx in self._contexts.values():
            await ctx.close()
        if self._browser:
            await self._browser.close()
        if self._pw:
            await self._pw.stop()

    def lock(self, site: str) -> asyncio.Lock:
        return self._locks.setdefault(site, asyncio.Lock())

    async def context(self, cfg: config.SiteConfig) -> BrowserContext:
        """사이트별 영구 컨텍스트(쿠키 유지). 세션을 재사용해 로그인 횟수를 최소화."""
        ctx = self._contexts.get(cfg.name)
        if ctx is None:
            assert self._browser
            ctx = await self._browser.new_context(
                locale=cfg.locale,
                viewport={"width": 1440, "height": 900},
                user_agent=(
                    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
                ),
                accept_downloads=False,
            )
            ctx.set_default_navigation_timeout(config.NAV_TIMEOUT_MS)
            ctx.set_default_timeout(config.NAV_TIMEOUT_MS)
            # 이미지/폰트/미디어는 차단하여 속도 및 비용 절감
            await ctx.route(
                "**/*",
                lambda route: route.abort()
                if route.request.resource_type in {"image", "media", "font"}
                else route.continue_(),
            )
            self._contexts[cfg.name] = ctx
        return ctx

    async def reset_context(self, cfg: config.SiteConfig) -> None:
        ctx = self._contexts.pop(cfg.name, None)
        if ctx:
            await ctx.close()

    @asynccontextmanager
    async def page(self, cfg: config.SiteConfig) -> AsyncIterator[Page]:
        async with self._sem:
            ctx = await self.context(cfg)
            page = await ctx.new_page()
            try:
                yield page
            finally:
                await page.close()


pool = BrowserPool()
