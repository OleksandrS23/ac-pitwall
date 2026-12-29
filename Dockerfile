FROM python:3.13-alpine
LABEL org.opencontainers.image.source="https://github.com/OleksandrS23/ac-pitwall" \
      org.opencontainers.image.description="Web page to run a private Assetto Corsa server with race bots" \
      org.opencontainers.image.licenses="LicenseRef-Pitwall-1.0"
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
# opens zip, rar and 7z
RUN apk add --no-cache libarchive-tools
WORKDIR /app
COPY LICENSE ./
COPY pitwall ./pitwall
COPY web ./web
ARG VERSION=dev
ENV PITWALL_VERSION=$VERSION
EXPOSE 8095
# the page; the guard runs from the same image with: python -m pitwall.guard
CMD ["python", "-m", "pitwall.app"]
