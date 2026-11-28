"""로컬 셀렉터 보정 도구 (눈으로 확인하며 로그인/검색 흐름을 점검).

사용:
  export KEYWERT_ID=... KEYWERT_PW=...     # 로컬 셸에서만, 파일에 저장 금지
  python scripts/inspect_site.py keywert "paclitaxel"
  python scripts/inspect_site.py technomics "パクリタキセル" --headed
결과: 단계별 스크린샷(shots/*.png)과 추출 결과를 출력한다.
"""
import argparse
import asyncio
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app import config  # noqa: E402
from app.browser import pool  # noqa: E402
from app.sites import SiteClient  # noqa: E402


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("site", choices=["keywert", "technomics"])
    ap.add_argument("query")
    ap.add_argument("--headed", action="store_true")
    a = ap.parse_args()

    cfg = config.keywert() if a.site == "keywert" else config.technomics()
    os.makedirs("shots", exist_ok=True)
    await pool.start()
    if a.headed:  # 화면을 보며 디버깅
        await pool._browser.close()
        pool._browser = await pool._pw.chromium.launch(headless=False, slow_mo=300)
    client = SiteClient(cfg)
    try:
        async with pool.page(cfg) as page:
            await client.ensure_login(page)
            await page.screenshot(path=f"shots/{a.site}_1_logged_in.png")
            await client._do_search(page, a.query)
            await page.screenshot(path=f"shots/{a.site}_2_results.png", full_page=True)
            rows = await client._extract_rows(page, 5)
            print(json.dumps(rows, ensure_ascii=False, indent=2))
    finally:
        await pool.stop()


asyncio.run(main())
