FROM tensorzero/gateway:2026.6.0
COPY gateway/tensorzero.toml /app/config/tensorzero.toml
COPY gateway/templates/ /app/config/templates/
CMD ["--config-file", "/app/config/tensorzero.toml"]
