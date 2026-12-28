# Two images from one file: "dashboard" (small) and "pipeline" (everything else).
# See compose.yml for how to run them.
FROM python:3.12-slim AS base
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 UV_SYSTEM_PYTHON=1 UV_NO_CACHE=1
RUN pip install --no-cache-dir uv
WORKDIR /project
# requirements.txt pins the versions. Each image installs only the packages it needs from it.
COPY requirements.txt ./


FROM base AS dashboard
COPY app/requirements.txt app/requirements.txt
RUN uv pip install -r app/requirements.txt -c requirements.txt
COPY .streamlit/config.toml .streamlit/config.toml
COPY docs/metrics.json docs/metrics.json
COPY app app
RUN useradd --create-home viewer
USER viewer
EXPOSE 8501
HEALTHCHECK --interval=10s --timeout=3s --start-period=20s \
  CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://localhost:8501/_stcore/health')"]
CMD ["streamlit", "run", "app/streamlit_app.py", "--server.address=0.0.0.0", "--server.headless=true"]


FROM base AS pipeline
# LightGBM needs libgomp, which the slim Python image leaves out.
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 \
  && rm -rf /var/lib/apt/lists/*
# Packages first, so changing the code doesn't reinstall them.
COPY pyproject.toml ./
RUN uv pip install -r pyproject.toml -c requirements.txt
COPY src src
RUN uv pip install --no-deps -e .
COPY dbt dbt
COPY scripts scripts
CMD ["scripts/refresh.sh"]
