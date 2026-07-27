"""多源异构文档解析 (M1.1 / FR-1.1)。

按格式路由到不同解析器, 输出统一的 ParsedDocument (纯文本 + 标题行标记)。
Markdown/TXT 无依赖; PDF/Word/HTML 走可选依赖, 缺失时给出清晰提示。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class ParsedBlock:
    """解析出的文本块, heading_level>0 表示标题 (用于层次树)。"""

    text: str
    heading_level: int = 0  # 0=正文, 1..N=标题层级


@dataclass
class ParsedDocument:
    source_path: str
    format: str
    title: str = ""
    blocks: list[ParsedBlock] = field(default_factory=list)


def parse_document(path: str | Path) -> ParsedDocument:
    p = Path(path)
    fmt = p.suffix.lower().lstrip(".")
    if fmt in ("md", "markdown"):
        return _parse_markdown(p)
    if fmt == "txt":
        return _parse_txt(p)
    if fmt == "pdf":
        return _parse_pdf(p)
    if fmt in ("docx", "doc"):
        return _parse_docx(p)
    if fmt in ("html", "htm"):
        return _parse_html(p)
    raise ValueError(f"不支持的格式: {fmt} ({p})")


def _parse_markdown(p: Path) -> ParsedDocument:
    blocks: list[ParsedBlock] = []
    title = ""
    for line in p.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("#"):
            level = len(stripped) - len(stripped.lstrip("#"))
            text = stripped[level:].strip()
            if not title and level == 1:
                title = text
            blocks.append(ParsedBlock(text=text, heading_level=level))
        else:
            blocks.append(ParsedBlock(text=stripped, heading_level=0))
    return ParsedDocument(str(p), "markdown", title or p.stem, blocks)


def _parse_txt(p: Path) -> ParsedDocument:
    blocks = [
        ParsedBlock(text=ln.strip())
        for ln in p.read_text(encoding="utf-8").splitlines()
        if ln.strip()
    ]
    return ParsedDocument(str(p), "txt", p.stem, blocks)


def _parse_pdf(p: Path) -> ParsedDocument:
    try:
        from pypdf import PdfReader
    except ImportError as e:  # pragma: no cover
        raise ImportError("解析 PDF 需安装: pip install '.[parse]'") from e
    reader = PdfReader(str(p))
    blocks: list[ParsedBlock] = []
    for page in reader.pages:
        text = page.extract_text() or ""
        for para in text.split("\n"):
            para = para.strip()
            if para:
                blocks.append(ParsedBlock(text=para))
    return ParsedDocument(str(p), "pdf", p.stem, blocks)


def _parse_docx(p: Path) -> ParsedDocument:
    try:
        import docx
    except ImportError as e:  # pragma: no cover
        raise ImportError("解析 Word 需安装: pip install '.[parse]'") from e
    doc = docx.Document(str(p))
    blocks: list[ParsedBlock] = []
    title = ""
    for para in doc.paragraphs:
        text = para.text.strip()
        if not text:
            continue
        style = (para.style.name or "").lower()
        if style.startswith("heading"):
            try:
                level = int(style.replace("heading", "").strip() or "1")
            except ValueError:
                level = 1
            if not title:
                title = text
            blocks.append(ParsedBlock(text=text, heading_level=level))
        else:
            blocks.append(ParsedBlock(text=text))
    return ParsedDocument(str(p), "docx", title or p.stem, blocks)


def _parse_html(p: Path) -> ParsedDocument:
    try:
        from bs4 import BeautifulSoup
    except ImportError as e:  # pragma: no cover
        raise ImportError("解析 HTML 需安装: pip install '.[parse]'") from e
    soup = BeautifulSoup(p.read_text(encoding="utf-8"), "html.parser")
    for tag in soup(["script", "style"]):
        tag.decompose()
    blocks: list[ParsedBlock] = []
    title = soup.title.string.strip() if soup.title and soup.title.string else p.stem
    for el in soup.find_all(["h1", "h2", "h3", "h4", "h5", "h6", "p", "li"]):
        text = el.get_text(strip=True)
        if not text:
            continue
        if el.name.startswith("h"):
            blocks.append(ParsedBlock(text=text, heading_level=int(el.name[1])))
        else:
            blocks.append(ParsedBlock(text=text))
    return ParsedDocument(str(p), "html", title, blocks)
