"""FastAPI 服务：鉴权后的导入/问答、健康探针、指标和 Trace ID 透传。"""

from __future__ import annotations

import hmac
import re
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, SecretStr

from rag.agent.models import AgentAnswer
from rag.container import Container
from rag.models import Answer, QueryRequest
from rag.observability import get_logger, trace_context
from rag.observability.metrics import METRICS

log = get_logger(__name__)

_container = Container()


@asynccontextmanager
async def lifespan(_: FastAPI):
    yield
    _container.close()


app = FastAPI(title="Domain RAG", version="0.1.0", lifespan=lifespan)


def _active_version(tenant_id: str = "default") -> str | None:
    v = _container.metadata_store.get_active_version(tenant_id)
    return v.index_version if v else None


class IngestRequest(BaseModel):
    path: str = Field(min_length=1, max_length=512)


class IngestResponse(BaseModel):
    index_version: str
    status: str
    doc_count: int
    chunk_count: int


def _verify_token(provided: str | None, expected: SecretStr, token_name: str) -> None:
    expected_value = expected.get_secret_value()
    if len(expected_value) < 32:
        log.error("%s is not configured securely", token_name)
        raise HTTPException(status_code=503, detail="service authentication is not configured")
    if provided is None or not hmac.compare_digest(provided, expected_value):
        raise HTTPException(status_code=401, detail="invalid service credential")


def _require_internal_token(
    x_internal_token: str | None = Header(default=None, alias="X-Internal-Token"),
) -> None:
    _verify_token(
        x_internal_token,
        _container.settings.security.internal_token,
        "internal token",
    )


def _require_admin_token(
    x_admin_token: str | None = Header(default=None, alias="X-Admin-Token"),
) -> None:
    _verify_token(
        x_admin_token,
        _container.settings.security.admin_token,
        "admin token",
    )


def _trusted_tenant(
    x_tenant_id: str | None = Header(default=None, alias="X-Tenant-Id"),
) -> str:
    if not x_tenant_id:
        raise HTTPException(status_code=400, detail="missing trusted tenant header")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", x_tenant_id):
        raise HTTPException(status_code=400, detail="invalid trusted tenant header")
    return x_tenant_id


def _valid_trace_id(value: str | None) -> str | None:
    if value and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", value):
        return value
    return None


def _resolve_ingest_path(raw_path: str) -> Path:
    candidate = Path(raw_path)
    if candidate.is_absolute():
        raise HTTPException(status_code=400, detail="ingest path must be relative to raw_dir")
    root = _container.settings.storage.raw_dir.resolve()
    resolved = (root / candidate).resolve()
    if not resolved.is_relative_to(root):
        raise HTTPException(status_code=400, detail="ingest path escapes raw_dir")
    if not resolved.exists():
        raise HTTPException(status_code=400, detail="ingest path does not exist")
    return resolved


@app.middleware("http")
async def propagate_trace_id(request: Request, call_next):
    with trace_context(_valid_trace_id(request.headers.get("X-Trace-Id"))) as trace_id:
        response = await call_next(request)
        response.headers["X-Trace-Id"] = trace_id
        return response


@app.middleware("http")
async def reject_oversized_requests(request: Request, call_next):
    content_length = request.headers.get("content-length")
    maximum = _container.settings.security.max_request_bytes
    if content_length:
        try:
            if int(content_length) > maximum:
                return JSONResponse(status_code=413, content={"detail": "request body too large"})
        except ValueError:
            return JSONResponse(status_code=400, content={"detail": "invalid content-length"})
    if request.method in {"POST", "PUT", "PATCH"}:
        body = await request.body()
        if len(body) > maximum:
            return JSONResponse(status_code=413, content={"detail": "request body too large"})
    return await call_next(request)


@app.middleware("http")
async def apply_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    return response


@app.get("/live")
def liveness() -> dict:
    return {"status": "alive"}


@app.get("/health")
def health() -> dict:
    """Backward-compatible liveness alias used by older deployments."""
    return liveness()


@app.get("/ready")
def readiness(
    x_tenant_id: str = Header(default="default", alias="X-Tenant-Id"),
) -> dict:
    tenant_id = _trusted_tenant(x_tenant_id)
    security = _container.settings.security
    credentials_ready = (
        len(security.internal_token.get_secret_value()) >= 32
        and len(security.admin_token.get_secret_value()) >= 32
    )
    try:
        if not _container.dependencies_ready():
            raise RuntimeError("shared dependency ping failed")
        version = _active_version(tenant_id)
    except Exception as exc:
        log.error("readiness storage check failed: %s", exc)
        raise HTTPException(status_code=503, detail="storage is not ready") from exc
    if not credentials_ready:
        raise HTTPException(status_code=503, detail="service credentials are not configured")
    if not version:
        raise HTTPException(status_code=503, detail="tenant has no active index")
    return {"status": "ready"}


@app.get("/metrics")
def metrics(_: None = Depends(_require_internal_token)) -> dict:
    return METRICS.snapshot()


@app.post("/ingest", response_model=IngestResponse)
def ingest(
    req: IngestRequest,
    _: None = Depends(_require_admin_token),
    tenant_id: str = Depends(_trusted_tenant),
) -> IngestResponse:
    try:
        path = _resolve_ingest_path(req.path)
        version = _container.indexing_pipeline().ingest(path, tenant_id=tenant_id)
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        if "already has an indexing operation" in str(exc):
            raise HTTPException(
                status_code=409,
                detail="tenant already has an indexing operation",
            ) from exc
        log.error("ingest dependency failure: %s", exc)
        raise HTTPException(status_code=503, detail="ingest dependency unavailable") from exc
    except Exception as exc:
        log.exception("unexpected ingest failure")
        raise HTTPException(status_code=500, detail="unexpected ingest failure") from exc
    if _container.cache:
        _container.cache.clear()
    return IngestResponse(
        index_version=version.index_version,
        status=version.status.value,
        doc_count=version.doc_count,
        chunk_count=version.chunk_count,
    )


@app.post("/query", response_model=Answer)
def query(
    req: QueryRequest,
    _: None = Depends(_require_internal_token),
    tenant_id: str = Depends(_trusted_tenant),
) -> Answer:
    req = req.model_copy(update={"tenant_id": tenant_id})
    version = _active_version(tenant_id)
    if not version:
        raise HTTPException(status_code=409, detail="尚无活跃索引, 请先 /ingest")
    # 配置开关: 开启 Agent 时 /query 走 Agentic 编排, 否则静态 RAG
    if _container.settings.agent.enabled:
        agent_ans = _container.agent_pipeline(version).run(req)
        return Answer(text=agent_ans.text, confidence=agent_ans.confidence,
                      sources=agent_ans.sources, trace_id=agent_ans.trace_id,
                      cached=agent_ans.cached, fallback=agent_ans.fallback)
    pipeline = _container.query_pipeline(version)
    return pipeline.run(req)


@app.post("/agent/query", response_model=AgentAnswer)
def agent_query(
    req: QueryRequest,
    _: None = Depends(_require_internal_token),
    tenant_id: str = Depends(_trusted_tenant),
) -> AgentAnswer:
    req = req.model_copy(update={"tenant_id": tenant_id})
    version = _active_version(tenant_id)
    if not version:
        raise HTTPException(status_code=409, detail="尚无活跃索引, 请先 /ingest")
    return _container.agent_pipeline(version).run(req)
