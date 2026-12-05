FROM python:3.12.12-slim-bookworm
WORKDIR /app
COPY pyproject.toml requirements.lock ./
RUN pip install --no-cache-dir -r requirements.lock
COPY src ./src
COPY config ./config
RUN pip install --no-deps .
USER 1000:1000
CMD ["python", "-m", "atsdata.api.app"]
