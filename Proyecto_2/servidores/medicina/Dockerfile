FROM swipl:stable

RUN apt-get update \
    && apt-get install -y --no-install-recommends python3 python3-venv python3-dev build-essential \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN python3 -m venv /opt/venv && /opt/venv/bin/pip install --no-cache-dir -r requirements.txt

COPY prolog ./prolog
COPY server ./server

ENV PATH="/opt/venv/bin:$PATH" PUERTO=8001
EXPOSE 8001
CMD ["python", "-m", "server"]
