# Render 중계 서버. PNG는 하네스와 같은 build_cards.py가 헤드리스 Chromium으로 찍는다.
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends chromium fonts-noto-cjk \
    && rm -rf /var/lib/apt/lists/* \
    && printf '#!/bin/sh\nexec chromium --no-sandbox --disable-dev-shm-usage "$@"\n' > /usr/local/bin/chromium-container \
    && chmod +x /usr/local/bin/chromium-container \
    && useradd -m app
ENV CHROME_PATH=/usr/local/bin/chromium-container PYTHONUTF8=1 RUNS_DIR=/tmp/cardnews-runs
WORKDIR /app
COPY scripts/ scripts/
COPY server/ server/
COPY .claude/skills/patch-classify/ .claude/skills/patch-classify/
COPY .claude/skills/card-draft/ .claude/skills/card-draft/
USER app
CMD ["python", "-I", "server/app.py"]
