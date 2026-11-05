FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY radar ./radar
COPY config.example.yaml catalogo.exemplo.csv ./
COPY tests/fixtures ./tests/fixtures
ENV RADAR_HOME=/dados PYTHONUNBUFFERED=1
VOLUME ["/dados"]
CMD ["python", "-m", "radar", "auto"]
