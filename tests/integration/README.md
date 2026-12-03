# Integration tests

Marked `@pytest.mark.integration`; excluded by default. Need PostgreSQL and Redis:

```bash
docker compose up -d postgres redis
uv run pytest -m integration
```
