"""FastAPI 에서 OpenAPI 명세를 openapi.yaml 로 내보낸다.

  python scripts/export_openapi.py https://daewon-research-agent-DBGateway-xxxx-du.a.run.app
"""
import os
import sys

import yaml

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app.main import app  # noqa: E402

app.openapi_version = "3.0.3"  # 3.0.x 만 지원하는 도구 호환
spec = app.openapi()


def _fix_null(node):
    """3.0.3 비호환 {'type': 'null'} anyOf 항목을 nullable 로 변환."""
    if isinstance(node, dict):
        any_of = node.get("anyOf")
        if any_of and any(x == {"type": "null"} for x in any_of):
            rest = [x for x in any_of if x != {"type": "null"}]
            node.pop("anyOf")
            if len(rest) == 1:
                node.update(rest[0])
            else:
                node["anyOf"] = rest
            node["nullable"] = True
        for v in node.values():
            _fix_null(v)
    elif isinstance(node, list):
        for v in node:
            _fix_null(v)


_fix_null(spec)
spec["servers"] = [{"url": sys.argv[1].rstrip("/") if len(sys.argv) > 1 else "https://YOUR-CLOUD-RUN-URL"}]
with open("openapi.yaml", "w", encoding="utf-8") as f:
    yaml.safe_dump(spec, f, allow_unicode=True, sort_keys=False)
print("wrote openapi.yaml")
