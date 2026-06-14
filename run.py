from __future__ import annotations

from relay_station.config import load_settings
from relay_station.db import Database
from relay_station.http_app import RelayHTTPServer


def main() -> None:
    settings = load_settings()
    db = Database(settings.db_path)
    db.init_schema()
    seed_info = db.seed(settings)
    if seed_info.get("bootstrap_token"):
        print("Bootstrap admin API token saved to data/bootstrap_admin_api_token.txt")
    print(f"AI API relay station listening on http://{settings.host}:{settings.port}/app")
    server = RelayHTTPServer((settings.host, settings.port), settings, db)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Shutting down...")
    finally:
        db.close()
        server.server_close()


if __name__ == "__main__":
    main()
