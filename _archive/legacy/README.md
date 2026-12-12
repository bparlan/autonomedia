# Legacy modules (archived)

Kept for reference, not imported by the runtime.

- `api/` — duplicate of `src/autonomedia/web/routers/` (health route superseded by
  `GET /api/health` in `web/routers/health.py`). It imported a `_get_status_data`
  helper that no longer exists.
- `core-observability/` — monitor/telegram probes that wrote to the retired
  `platform_health` table. Connection state now lives in the `connections` table and
  on-disk `session.json` (`src/autonomedia/browser/session.py`).
