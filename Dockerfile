## Playwright 버전과 이미지 태그를 반드시 일치시킬 것 (requirements.txt 의 playwright==1.49.0)
FROM mcr.microsoft.com/playwright/python:v1.49.0-jammy

ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PORT=8080
WORKDIR /srv
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY app ./app

USER pwuser
EXPOSE 8080
# 브라우저 풀/로그인 세션이 프로세스 메모리에 있으므로 worker 는 1개
CMD exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --workers 1
