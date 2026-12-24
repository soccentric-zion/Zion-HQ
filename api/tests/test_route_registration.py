"""Guards against routers that exist but are never mounted, and against web
API calls that have no route behind them (production-plan G23)."""

import importlib
import pkgutil
import re
import uuid
from pathlib import Path

import pytest
from fastapi import APIRouter
from starlette.routing import Match, WebSocketRoute

import app.routers
from app.main import create_app

_WEB_API = Path(__file__).resolve().parents[2] / "web" / "src" / "lib" / "api.ts"


def _router_routes():
    for info in pkgutil.iter_modules(app.routers.__path__):
        module = importlib.import_module(f"app.routers.{info.name}")
        routers = [v for v in vars(module).values() if isinstance(v, APIRouter)]
        assert routers, f"app.routers.{info.name} defines no router"
        for router in routers:
            for route in router.routes:
                if isinstance(route, WebSocketRoute):
                    yield pytest.param("websocket", "GET", route.path, id=f"WS {route.path}")
                    continue
                for method in route.methods:
                    yield pytest.param("http", method, route.path, id=f"{method} {route.path}")


def _is_mounted(scope_type: str, method: str, path: str) -> bool:
    concrete = re.sub(r"\{[^}]+\}", str(uuid.uuid4()), path)
    scope = {"type": scope_type, "method": method, "path": concrete, "headers": []}
    return any(r.matches(dict(scope))[0] is Match.FULL for r in create_app().routes)


@pytest.mark.parametrize(("scope_type", "method", "path"), list(_router_routes()))
def test_every_router_module_is_mounted(scope_type, method, path):
    assert _is_mounted(scope_type, method, path)


def _web_calls():
    source = _WEB_API.read_text().split("export const api =", 1)[1]
    # request<T>(<path literal>[, { method: 'X', ... }]) -- the path is a plain
    # or template string; `${suffix}` is always a query string.
    starts = [m.end() for m in re.finditer(r"\brequest<", source)]
    for begin, end in zip(starts, [*starts[1:], len(source)], strict=True):
        chunk = source[begin:end]
        path = re.search(r"\(\s*(['`])(/.*?)\1", chunk, re.S)
        assert path, f"cannot read the path of this call: {chunk[:80]!r}"
        method = re.search(r"method: '(\w+)'", chunk)
        literal = re.sub(r"\$\{suffix\}", "", path.group(2)).split("?")[0]
        yield pytest.param(
            method.group(1) if method else "GET",
            re.sub(r"\$\{[^}]+\}", "{id}", literal),
            id=f"{method.group(1) if method else 'GET'} {literal}",
        )


@pytest.mark.parametrize(("method", "path"), list(_web_calls()))
def test_every_web_api_call_has_a_route(method, path):
    assert _is_mounted("http", method, path)


def test_web_call_scan_finds_calls():
    assert len(list(_web_calls())) >= 20
