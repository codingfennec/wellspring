"""FastAPI application: JSON API under /api, built SPA at /.

The production start script boots this single process: it serves the API
and the static Vite build from the same origin, so the browser smoke test
never needs a second server.
"""

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .db import init_db, ping
from .paths import DIST_DIR, VERSION
from .routes import register_event_routes
from .routes_auth import register_auth_routes
from .routes_compare import register_compare_routes
from .routes_dashboard import register_dashboard_routes
from .routes_graph import register_graph_routes
from .routes_metrics import register_metrics_routes
from .routes_modelio import register_model_routes
from .routes_recipes import register_recipe_routes
from .routes_simulations import register_simulation_routes
from .routes_snapshots import register_snapshot_routes


def create_app() -> FastAPI:
    app = FastAPI(title="Wellspring", version=VERSION)

    @app.on_event("startup")
    def _startup() -> None:
        init_db()

    @app.get("/api/health")
    def health() -> JSONResponse:
        return JSONResponse(
            {"status": "ok", "version": VERSION, "db_ok": ping()},
            status_code=200,
        )

    @app.get("/api/config")
    def config() -> JSONResponse:
        return JSONResponse({"version": VERSION, "api": "/api"})

    register_auth_routes(app)
    register_event_routes(app)
    register_compare_routes(app)
    register_dashboard_routes(app)
    register_graph_routes(app)
    register_recipe_routes(app)
    register_metrics_routes(app)
    register_model_routes(app)
    register_simulation_routes(app)
    register_snapshot_routes(app)

    # Serve the built SPA. Static assets first, then an index fallback so
    # deep links survive a hard refresh.
    if DIST_DIR.exists():
        app.mount("/assets", StaticFiles(directory=DIST_DIR / "assets"), name="assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        def spa(full_path: str):
            if full_path.startswith("api"):
                return JSONResponse({"detail": "Not Found"}, status_code=404)
            candidate = DIST_DIR / full_path
            if full_path and candidate.is_file():
                return FileResponse(candidate)
            return FileResponse(DIST_DIR / "index.html")

    return app


app = create_app()