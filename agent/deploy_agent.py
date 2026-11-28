"""ADK 에이전트를 Vertex AI Agent Engine 에 배포.

  export PROJECT_ID=... REGION=asia-northeast3 STAGING_BUCKET=gs://<bucket> GATEWAY_URL=https://...
  python agent/deploy_agent.py

출력된 resource name(projects/.../reasoningEngines/ID)을 Gemini Enterprise 에 등록한다 (README 8장).
"""
import os
import sys

import vertexai
from vertexai import agent_engines

sys.path.insert(0, os.path.dirname(__file__))
from agent import root_agent  # noqa: E402

vertexai.init(
    project=os.environ["PROJECT_ID"],
    location=os.environ.get("REGION", "asia-northeast3"),
    staging_bucket=os.environ["STAGING_BUCKET"],
)

remote = agent_engines.create(
    agent_engine=agent_engines.AdkApp(agent=root_agent, enable_tracing=True),
    requirements=["google-cloud-aiplatform[agent_engines,adk]", "requests", "google-auth"],
    extra_packages=["agent"],
    env_vars={"GATEWAY_URL": os.environ["GATEWAY_URL"]},
    display_name="patent-drug-db-agent",
    description="Keywert / 내일의 신약 조회 에이전트",
)
print("RESOURCE_NAME:", remote.resource_name)
