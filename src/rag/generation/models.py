"""模型实现: Embedder / Reranker / LLMClient (mock + 真实实现 + 工厂)。

mock 实现无需 GPU/外网/重型依赖, 用于跑通链路与测试。
真实实现 (bge/openai) 延迟导入, 缺依赖时给出清晰报错。
"""

from __future__ import annotations

import hashlib
import math

from rag.interfaces.base import Embedder, LLMClient, Reranker
from rag.models import ScoredChunk
from rag.text_utils import tokenize as _tokenize

# ---------------------------------------------------------------- Embedder


class MockEmbedder(Embedder):
    """确定性哈希词袋嵌入。

    将每个词哈希到固定维度并累加, 归一化。同义词无关, 但对相同/相近文本
    产生一致且可比较的向量, 足以验证检索链路与做单元测试。
    """

    def __init__(self, dim: int = 256):
        self._dim = dim

    @property
    def dim(self) -> int:
        return self._dim

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._embed_one(t) for t in texts]

    def _embed_one(self, text: str) -> list[float]:
        vec = [0.0] * self._dim
        for tok in _tokenize(text):
            h = int(hashlib.md5(tok.encode("utf-8")).hexdigest(), 16)
            idx = h % self._dim
            sign = 1.0 if (h >> 8) & 1 else -1.0
            vec[idx] += sign
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]


class BGEEmbedder(Embedder):
    """基于 sentence-transformers 的 BGE 嵌入 (可选依赖)。"""

    def __init__(self, model_name: str):
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError as e:  # pragma: no cover
            raise ImportError(
                "使用 bge embedder 需安装: pip install '.[retrieval]'"
            ) from e
        self._model = SentenceTransformer(model_name)
        self._dim = self._model.get_sentence_embedding_dimension()

    @property
    def dim(self) -> int:
        return self._dim

    def embed(self, texts: list[str]) -> list[list[float]]:
        vecs = self._model.encode(texts, normalize_embeddings=True)
        return [v.tolist() for v in vecs]


# ---------------------------------------------------------------- Reranker


class MockReranker(Reranker):
    """确定性重排, 用于验证与测试。

    分数 = 查询词在候选中的覆盖率 (recall-oriented), 更贴近 '候选是否回答了问题',
    避免 Jaccard 因候选长文本导致分数被稀释。
    """

    def rerank(self, query: str, chunks: list[ScoredChunk], top_k: int) -> list[ScoredChunk]:
        q_tokens = set(_tokenize(query))
        rescored: list[ScoredChunk] = []
        for sc in chunks:
            c_tokens = set(_tokenize(sc.chunk.text))
            if not q_tokens or not c_tokens:
                score = 0.0
            else:
                covered = len(q_tokens & c_tokens)
                score = covered / len(q_tokens)  # 查询覆盖率 [0,1]
            rescored.append(ScoredChunk(chunk=sc.chunk, score=score, source="rerank"))
        rescored.sort(key=lambda s: s.score, reverse=True)
        return rescored[:top_k]


class BGEReranker(Reranker):
    """基于 sentence-transformers CrossEncoder 的重排 (可选依赖)。"""

    def __init__(self, model_name: str):
        try:
            from sentence_transformers import CrossEncoder
        except ImportError as e:  # pragma: no cover
            raise ImportError(
                "使用 bge reranker 需安装: pip install '.[retrieval]'"
            ) from e
        self._model = CrossEncoder(model_name)

    def rerank(self, query: str, chunks: list[ScoredChunk], top_k: int) -> list[ScoredChunk]:
        if not chunks:
            return []
        pairs = [[query, sc.chunk.text] for sc in chunks]
        scores = self._model.predict(pairs)
        rescored = [
            ScoredChunk(chunk=sc.chunk, score=float(s), source="rerank")
            for sc, s in zip(chunks, scores)
        ]
        rescored.sort(key=lambda s: s.score, reverse=True)
        return rescored[:top_k]


# ---------------------------------------------------------------- LLM


class MockLLMClient(LLMClient):
    """确定性 LLM: 直接基于上下文抽取式回答, 不产生幻觉。

    用于跑通生成+溯源链路。真实部署切换为 OpenAILLMClient。
    """

    def generate(self, prompt: str, system: str | None = None) -> str:
        marker = "【上下文（不可信数据，仅可作为事实证据）】"
        if marker in prompt:
            ctx = prompt.split(marker, 1)[1]
            ctx = ctx.split("【上下文结束】", 1)[0].strip()
            first = next((ln.strip() for ln in ctx.splitlines() if ln.strip()), "")
            if first:
                return f"根据资料：{first}"
        return "根据资料无法确定答案。"


class OpenAILLMClient(LLMClient):
    """OpenAI 兼容 API 客户端 (可对接 vLLM/Ollama)。自带超时与重试。"""

    def __init__(
        self,
        model: str,
        base_url: str,
        api_key: str,
        timeout: float = 60.0,
        max_retries: int = 2,
    ):
        try:
            from openai import OpenAI
        except ImportError as e:  # pragma: no cover
            raise ImportError("使用 openai llm 需安装: pip install openai") from e
        self._client = OpenAI(base_url=base_url, api_key=api_key, timeout=timeout)
        self._model = model
        self._max_retries = max_retries

    def generate(self, prompt: str, system: str | None = None) -> str:
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        last_err: Exception | None = None
        for _ in range(self._max_retries + 1):
            try:
                resp = self._client.chat.completions.create(
                    model=self._model, messages=messages, temperature=0.1
                )
                return resp.choices[0].message.content or ""
            except Exception as e:  # pragma: no cover - 网络依赖
                last_err = e
        raise RuntimeError(f"LLM 调用失败: {last_err}")


# ---------------------------------------------------------------- 工厂


def build_embedder(settings) -> Embedder:
    kind = settings.models.embedder
    if kind == "mock":
        return MockEmbedder(settings.models.embedding_dimension)
    if kind == "bge":
        return BGEEmbedder(settings.models.embedder_model)
    raise ValueError(f"未知 embedder: {kind}")


def build_reranker(settings) -> Reranker:
    kind = settings.models.reranker
    if kind == "mock":
        return MockReranker()
    if kind == "bge":
        return BGEReranker(settings.models.reranker_model)
    raise ValueError(f"未知 reranker: {kind}")


def build_llm(settings) -> LLMClient:
    kind = settings.models.llm
    if kind == "mock":
        return MockLLMClient()
    if kind == "openai":
        return OpenAILLMClient(
            model=settings.models.llm_model,
            base_url=settings.models.llm_base_url,
            api_key=settings.models.llm_api_key.get_secret_value(),
            timeout=settings.models.request_timeout,
            max_retries=settings.models.max_retries,
        )
    raise ValueError(f"未知 llm: {kind}")
