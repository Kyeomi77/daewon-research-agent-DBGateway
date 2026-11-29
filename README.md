# DB Gateway — Keywert / 내일의 신약(明日の新薬) ↔ Gemini Enterprise

공식 REST API 없이 **웹 로그인(ID/PW)** 만 지원하는 유료 구독 DB 2종을 Gemini Enterprise 에이전트에서 쓸 수 있게 하는 **헤드리스 브라우저 기반 API 래퍼**입니다.

| 사이트 | 용도 | 엔드포인트 |
|---|---|---|
| Keywert (keywert.com) | 글로벌 특허 명세서·청구항 전문 조회 | `POST /search-keywert`, `POST /keywert/patent` |
| 내일의 신약 (technomics.co.jp) | 일본 신약 개발·특허·물질 DB 조회 | `POST /search-technomics`, `POST /technomics/detail` |

```
Gemini Enterprise 에이전트(ADK, Agent Engine)
   │  ID 토큰(IAM)
   ▼
Cloud Run (FastAPI + Playwright/Chromium)  ← Secret Manager (ID/PW)
   │  헤드리스 로그인·검색·파싱
   ▼
Keywert / 내일의 신약  →  JSON 반환  →  Gemini 요약 답변
```

> ⚠️ **먼저 확인할 것 (중요)**
> 1. **계정 비밀번호 교체**: 설계 문서/스크린샷에 ID·PW가 평문으로 포함되어 있었습니다. 이미 공유된 값이므로 **두 사이트 비밀번호를 변경**하고, 새 값만 Secret Manager에 넣으세요. 이 저장소 어디에도 계정 정보는 없습니다.
> 2. **약관 확인**: 구독 계정의 자동 접속(스크래핑)·AI 처리·결과의 사내 재배포가 구독 계약에서 허용되는지 각 사로 확인하세요. 계정 단위로 동시 접속 제한이 있을 수 있어 본 구성은 인스턴스를 최소화(`max-instances=1`)합니다.
> 3. **셀렉터 보정 필요**: 두 사이트의 실제 HTML은 이 환경에서 접근할 수 없어 *일반적인 로그인/검색 폼 휴리스틱*으로 구현했습니다. 배포 전 **5장**의 절차로 한 번 보정해야 합니다.

---

## 1. 저장소 구조

```
daewon-research-agent-DBGateway/
├─ app/
│  ├─ main.py        # FastAPI 엔드포인트, API Key 검증, 오류 매핑
│  ├─ sites.py       # 사이트 어댑터(로그인 / 검색 / 상세·청구항 추출)
│  ├─ browser.py     # Playwright 풀, 사이트별 세션(쿠키) 재사용
│  └─ config.py      # 환경변수 기반 설정 (계정은 env 로만 주입)
├─ agent/
│  ├─ agent.py       # Gemini Enterprise 용 ADK 에이전트(도구 4개)
│  └─ deploy_agent.py# Vertex AI Agent Engine 배포 스크립트
├─ scripts/
│  ├─ inspect_site.py   # 로컬 셀렉터 보정 도구(스크린샷 저장)
│  └─ export_openapi.py # openapi.yaml 생성
├─ tests/test_api.py # 단위 테스트(브라우저 불필요)
├─ openapi.yaml      # OpenAPI 3.0.3 명세
├─ Dockerfile / requirements*.txt / .env.example
```

## 2. API 요약

모든 요청은 `Content-Type: application/json`. (`API_KEY` 설정 시 `X-API-Key` 헤더 추가 필요)

```bash
# 특허 검색
curl -X POST $URL/search-keywert -H "Authorization: Bearer $(gcloud auth print-identity-token)" \
  -H 'Content-Type: application/json' -d '{"query":"paclitaxel nanoparticle","max_results":5}'

# 명세서/청구항 전문 (검색 결과의 url 또는 특허번호)
curl -X POST $URL/keywert/patent ... -d '{"query":"KR10-2020-0012345"}'

# 내일의 신약 (일본어 검색어 권장)
curl -X POST $URL/search-technomics ... -d '{"query":"パクリタキセル","max_results":5}'
curl -X POST $URL/technomics/detail ... -d '{"url":"https://www.technomics.co.jp/..."}'
```

* 상세 조회의 `url` 은 **해당 사이트 도메인만 허용**(SSRF 방지).
* 응답의 `sections` 는 요약/청구항/상세설명을 휴리스틱으로 분리한 값이며, 실패해도 `full_text` 에 전문이 있습니다. 응답 상한 `MAX_TEXT_CHARS`(기본 200,000자) 초과 시 `truncated: true`.
* 오류: 400 입력 오류 · 401 API Key · 502 로그인/사이트 오류 · 504 타임아웃.

## 3. 사전 준비

* Google Cloud 프로젝트(결제 활성화), `gcloud` CLI, 소유자 또는 아래 작업이 가능한 IAM 권한
* **Gemini Enterprise 앱**이 이미 생성되어 있고, 본인이 Gemini Enterprise Admin 역할 보유
* 로컬 개발: Python 3.11+

## 4. 로컬 실행 및 테스트

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
playwright install chromium            # 로컬 최초 1회
pytest -q                              # 단위 테스트

# 계정은 셸 환경변수로만 (파일 저장 금지)
read -rs -p "KEYWERT_PW: " KEYWERT_PW; export KEYWERT_PW; export KEYWERT_ID='<아이디>'
uvicorn app.main:app --port 8080
```

## 5. 셀렉터 보정 (배포 전 필수)

```bash
python scripts/inspect_site.py keywert "paclitaxel" --headed     # 브라우저 창 확인
python scripts/inspect_site.py technomics "パクリタキセル"
```

`shots/` 의 스크린샷과 출력 JSON 을 보고, 맞지 않으면 환경변수(`|` 로 복수 지정)로 덮어씁니다.

| 변수 (`KEYWERT_` / `TECHNOMICS_` 접두) | 의미 |
|---|---|
| `LOGIN_URL`, `SEARCH_URL` | 로그인/검색 페이지 URL |
| `USER_SEL`, `PASS_SEL`, `SUBMIT_SEL` | 로그인 폼 셀렉터 |
| `LOGGED_IN_SEL` | **로그인 성공 시에만 보이는 요소**(강력 권장, 예: 로그아웃 링크) |
| `SEARCH_SEL` | 검색 입력창 |
| `ROW_SEL` | 결과 행(예: `table.result tbody tr`) |
| `CONTENT_SEL` | 상세 본문 영역(청구항/명세서 포함 컨테이너) |

사이트가 **CAPTCHA·2차 인증(OTP)** 을 쓰면 헤드리스 자동 로그인이 불가능합니다. 이 경우 사이트 측에 서비스 계정/IP 허용을 요청해야 합니다.

## 6. Google Cloud 구성 절차

### 6-1. 변수 및 API 활성화

```bash
export PROJECT_ID=<프로젝트ID>
export REGION=asia-northeast3            # 서울
export SERVICE=daewon-research-agent-DBGateway
export REPO=daewon-research-agent-DBGateway
gcloud config set project $PROJECT_ID

gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com \
  secretmanager.googleapis.com aiplatform.googleapis.com discoveryengine.googleapis.com
```

### 6-2. Secret Manager에 계정 저장 (비밀번호가 셸 히스토리에 남지 않게)

```bash
mk() {  # mk <시크릿이름> : 값을 프롬프트로 입력받아 저장/갱신
  read -rs -p "$1 값 입력: " v; echo
  gcloud secrets describe "$1" >/dev/null 2>&1 || gcloud secrets create "$1" --replication-policy=automatic
  printf '%s' "$v" | gcloud secrets versions add "$1" --data-file=-
  unset v
}
mk keywert-id;      mk keywert-pw
mk technomics-id;   mk technomics-pw
# (선택) 2차 방어용 API Key
python3 -c "import secrets;print(secrets.token_urlsafe(32))" | gcloud secrets create gateway-api-key --data-file=-
```

### 6-3. 런타임 서비스 계정 (최소 권한)

```bash
gcloud iam service-accounts create daewon-research-agent-DBGateway-sa --display-name="DB Gateway runtime"
SA=daewon-research-agent-DBGateway-sa@$PROJECT_ID.iam.gserviceaccount.com
for s in keywert-id keywert-pw technomics-id technomics-pw gateway-api-key; do
  gcloud secrets add-iam-policy-binding $s --member=serviceAccount:$SA --role=roles/secretmanager.secretAccessor
done
```

### 6-4. 이미지 빌드 (Artifact Registry + Cloud Build)

```bash
gcloud artifacts repositories create $REPO --repository-format=docker --location=$REGION
gcloud builds submit --tag $REGION-docker.pkg.dev/$PROJECT_ID/$REPO/$SERVICE:v1 .
```

### 6-5. Cloud Run 배포 (인증 필수, 시크릿은 환경변수로 주입)

```bash
gcloud run deploy $SERVICE \
  --image $REGION-docker.pkg.dev/$PROJECT_ID/$REPO/$SERVICE:v1 \
  --region $REGION --service-account $SA \
  --no-allow-unauthenticated \
  --memory 2Gi --cpu 2 --concurrency 4 --timeout 120 \
  --min-instances 0 --max-instances 1 \
  --set-secrets "KEYWERT_ID=keywert-id:latest,KEYWERT_PW=keywert-pw:latest,TECHNOMICS_ID=technomics-id:latest,TECHNOMICS_PW=technomics-pw:latest,API_KEY=gateway-api-key:latest" \
  --set-env-vars "MAX_CONCURRENCY=2,REQUEST_TIMEOUT_S=90"
# 5장에서 보정한 셀렉터가 있으면 --set-env-vars 에 'KEYWERT_LOGGED_IN_SEL=...' 형태로 추가
#   (값에 쉼표가 있으면 gcloud 구분자 지정: --set-env-vars "^@^KEY=a,b@KEY2=c")
```

운영 옵션 메모
* `--max-instances 1` : 사이트의 동시 로그인 제한/계정 정지를 피하기 위함. 처리량이 필요하면 늘리되 사이트 정책 먼저 확인.
* `--min-instances 1` : 콜드 스타트(Chromium 기동+로그인 약 5–15초) 제거, 대신 상시 과금.
* 사이트가 **고정 IP 허용목록**을 요구하면 Serverless VPC Access/Direct VPC egress + Cloud NAT(고정 IP)를 구성하세요.

### 6-6. 배포 확인

```bash
export URL=$(gcloud run services describe $SERVICE --region $REGION --format='value(status.url)')
TOKEN=$(gcloud auth print-identity-token)
curl -s -H "Authorization: Bearer $TOKEN" $URL/healthz
curl -s -X POST $URL/search-keywert -H "Authorization: Bearer $TOKEN" \
  -H "X-API-Key: $(gcloud secrets versions access latest --secret=gateway-api-key)" \
  -H 'Content-Type: application/json' -d '{"query":"paclitaxel","max_results":3}'
gcloud run services logs read $SERVICE --region $REGION --limit 50   # login ok / 오류 확인
```

> Cloud Run 요청에는 IAM 토큰(`Authorization`)과 앱 키(`X-API-Key`)가 모두 필요합니다. `API_KEY` 를 쓰지 않으려면 `--set-secrets` 에서 해당 항목을 빼면 됩니다(IAM 만 적용).

## 7. OpenAPI 명세 생성

```bash
pip install pyyaml
python scripts/export_openapi.py $URL      # openapi.yaml (servers 에 Cloud Run URL 반영)
```

`openapi.yaml` 은 OpenAPI 3.0.3 이며 API Key 스킴(`X-API-Key`)을 포함합니다. REST/OpenAPI 도구 등록을 지원하는 클라이언트나 API 문서·테스트(Postman 등)에 사용합니다.

## 8. Gemini Enterprise 연동 (ADK 에이전트 + Agent Engine)

Gemini Enterprise 관리자 문서상 에이전트는 **Agent Engine에 호스팅된 ADK 에이전트**, A2A 에이전트, Dialogflow 에이전트 등으로 등록합니다 ([문서](https://docs.cloud.google.com/gemini/enterprise/docs/register-and-manage-an-adk-agent)). 본 프로젝트는 Cloud Run API 를 호출하는 ADK 에이전트(`agent/agent.py`)를 제공하므로 이 경로를 사용합니다.

### 8-1. Agent Engine 실행 계정에 Cloud Run 호출 권한 부여

```bash
export PROJECT_NUMBER=$(gcloud projects describe $PROJECT_ID --format='value(projectNumber)')
gcloud run services add-iam-policy-binding $SERVICE --region $REGION \
  --member="serviceAccount:service-$PROJECT_NUMBER@gcp-sa-aiplatform-re.iam.gserviceaccount.com" \
  --role=roles/run.invoker
```

(`API_KEY` 를 사용 중이면 에이전트 환경변수 `GATEWAY_API_KEY` 도 필요하며, 이 값은 Secret Manager 참조 방식으로 주입하는 것을 권장합니다.)

### 8-2. 에이전트 배포

```bash
gsutil mb -l $REGION gs://$PROJECT_ID-agent-staging
pip install "google-cloud-aiplatform[agent_engines,adk]" requests
export STAGING_BUCKET=gs://$PROJECT_ID-agent-staging GATEWAY_URL=$URL
python agent/deploy_agent.py
# → RESOURCE_NAME: projects/<번호>/locations/<리전>/reasoningEngines/<ID>
```

로컬 사전 점검: `adk web agent` 로 도구 호출을 시험할 수 있습니다.

### 8-3. Gemini Enterprise 에 등록

콘솔: **Gemini Enterprise → 앱 선택 → Agents → Add agent → "Custom agent via Agent Engine"** → 이름/설명 입력, 위 `RESOURCE_NAME` 입력 → 완료. 이후 사용자에게 에이전트 접근 권한을 부여합니다. (메뉴 명칭은 제품 업데이트로 바뀔 수 있으니 위 문서를 함께 확인하세요.)

테스트 질문 예
* "Keywert에서 paclitaxel nanoparticle 관련 특허를 찾아 청구항 1항을 요약해줘"
* "내일의 신약에서 パクリタキセル 개발 현황을 조회해서 한국어로 정리해줘"

## 9. 운영·보안 체크리스트

* [ ] 두 사이트 **비밀번호 교체** 후 Secret Manager 에만 저장 (6-2)
* [ ] Cloud Run `--no-allow-unauthenticated` 유지, `run.invoker` 는 Agent Engine 계정에만
* [ ] 런타임 서비스 계정은 필요한 시크릿 `secretAccessor` 만 보유
* [ ] 비밀번호 교체 시: `mk <이름>` 으로 새 버전 추가 → `gcloud run services update $SERVICE --region $REGION` 로 재시작
* [ ] 로그에 계정/응답 본문을 남기지 않음(코드는 이를 준수). `DEBUG_ARTIFACTS` 는 기본 off
* [ ] Cloud Logging 경보: 502 `login_failed` 증가(비밀번호 만료·UI 개편·계정 잠금 신호)
* [ ] 사이트 UI 개편 시 5장 절차로 셀렉터 재보정 → 새 이미지 배포
* [ ] 대량 조회 금지: 사이트 정책에 맞는 호출 빈도/`MAX_CONCURRENCY` 유지

## 10. 문제 해결

| 증상 | 원인/조치 |
|---|---|
| 502 `login_failed: 로그인 폼을 찾지 못했습니다` | `*_LOGIN_URL`/`*_PASS_SEL` 보정, 로그인 링크 클릭 필요 여부 확인 |
| 502 `로그인 실패 (...)` | 계정 오류, 중복 로그인 제한, `*_LOGGED_IN_SEL` 미설정/불일치, CAPTCHA·OTP |
| 결과가 비어 있음 | `*_ROW_SEL` 보정, 검색이 AJAX 인 경우 `*_SEARCH_URL` 을 결과 URL 패턴으로 조정 |
| 청구항이 `sections` 에 없음 | 사이트 제목 표기가 다름 → `full_text` 사용 또는 `SECTION_PATTERNS`(app/sites.py) 에 표기 추가 |
| 504 timeout | `REQUEST_TIMEOUT_S`·`--timeout` 증가, `--min-instances 1` |
| 메모리 부족(OOM) | `--memory 4Gi` 또는 `MAX_CONCURRENCY=1` |
| Agent 호출 시 403 | 8-1 의 `run.invoker` 바인딩 및 `GATEWAY_URL`(audience) 확인 |
