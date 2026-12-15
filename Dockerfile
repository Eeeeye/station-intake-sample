FROM node:24-slim AS ui_deps
WORKDIR /build/ui
COPY ui/package.json ui/package-lock.json ./
RUN npm ci --ignore-scripts --no-audit --no-fund
FROM ui_deps AS ui
COPY ui/src src
RUN npm run build

FROM python:3.12-slim AS api_deps
WORKDIR /desk
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1
COPY requirements.txt .
RUN python -m pip install --no-cache-dir --only-binary=:all: -r requirements.txt
FROM api_deps AS run
COPY --chown=10001:10001 app app
COPY --chown=10001:10001 --from=ui /build/app/static/ app/static/
COPY --chown=10001:10001 tests tests
COPY --chown=10001:10001 tools/*.py tools/
USER 10001:10001
CMD ["python","-m","uvicorn","app.main:app","--host","0.0.0.0","--port","8080","--no-access-log","--no-proxy-headers"]
