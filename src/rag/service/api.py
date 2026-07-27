"""FastAPI 服务 (M6.1-M6.2 / FR-5)。

- POST /query: 问答, 返回 answer/sources/confidence/trace_id。
- GET  /health: 健康检查。
- GET  /metrics: 指标快照 (M7.3 简版)。
- POST /ingest: 导入文档 (demo 便捷; 生产由离线任务完成)。

启动: uvicorn rag.service.api:app --reload
注意: memory 后端下 ingest 与 query 需同一进程 (本服务进程内共享 Container)。
"""

from __future__ import annotations

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from rag.agent.models import AgentAnswer
from rag.container import Container
from rag.models import Answer, QueryRequest
from rag.observability import get_logger
from rag.observability.metrics import METRICS

log = get_logger(__name__)
app = FastAPI(title="Domain RAG", version="0.1.0")

_container = Container()


def _active_version() -> str | None:
    v = _container.metadata_store.get_active_version()
    return v.index_version if v else None


class IngestRequest(BaseModel):
    path: str
    tenant_id: str | None = None


class IngestResponse(BaseModel):
    index_version: str
    status: str
    doc_count: int
    chunk_count: int


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "active_index_version": _active_version()}


@app.get("/metrics")
def metrics() -> dict:
    return METRICS.snapshot()


@app.post("/ingest", response_model=IngestResponse)
def ingest(req: IngestRequest) -> IngestResponse:
    try:
        version = _container.indexing_pipeline().ingest(req.path, tenant_id=req.tenant_id)
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    if _container.cache:
        _container.cache.clear()
    return IngestResponse(
        index_version=version.index_version,
        status=version.status.value,
        doc_count=version.doc_count,
        chunk_count=version.chunk_count,
    )


@app.post("/query", response_model=Answer)
def query(req: QueryRequest) -> Answer:
    version = _active_version()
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
def agent_query(req: QueryRequest) -> AgentAnswer:
    version = _active_version()
    if not version:
        raise HTTPException(status_code=409, detail="尚无活跃索引, 请先 /ingest")
    return _container.agent_pipeline(version).run(req)
