# Image Python 3.11 gọn nhẹ
FROM python:3.11-slim

# Tắt tạo file .pyc và tắt buffer stdout/stderr để log hiển thị trực tiếp trên Cloud/Docker
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Cài đặt thư viện Python trước để tận dụng Docker layer cache
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Sao chép mã nguồn và file entrypoint
COPY src/ ./src/
COPY main.py .

# Chạy dưới quyền user thường (non-root) nhưng vẫn cho phép ghi vào /app (articles/state)
RUN useradd --create-home --shell /bin/bash appuser \
    && chown -R appuser:appuser /app

USER appuser

# Dùng ENTRYPOINT ["python"] + CMD ["main.py"] để hỗ trợ cả 2 cách gọi:
#   docker run -e API_KEY=... <image>
#   docker run -e API_KEY=... <image> main.py
ENTRYPOINT ["python"]
CMD ["main.py"]
