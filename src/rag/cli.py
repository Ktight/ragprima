"""命令行入口 (M1.8 入库 / 版本管理)。

注意: 默认 memory 向量后端不跨进程持久化; ingest 与 query 应在同一进程
(如通过服务层) 使用, 或切换 chroma 后端实现持久化。
"""

from __future__ import annotations

import argparse

from rag.config import get_settings
from rag.container import Container
from rag.observability import get_logger, trace_context

log = get_logger(__name__)


def main() -> None:
    parser = argparse.ArgumentParser(prog="rag", description="领域知识库 RAG 工具")
    sub = parser.add_subparsers(dest="command")

    p_ingest = sub.add_parser("ingest", help="导入文档并构建索引")
    p_ingest.add_argument("path", help="文档文件或目录路径")
    p_ingest.add_argument("--tenant", default=None, help="租户 ID")
    p_ingest.add_argument("--no-activate", action="store_true", help="仅 staged 不激活")

    p_ver = sub.add_parser("versions", help="列出索引版本")

    p_rb = sub.add_parser("rollback", help="回滚到指定索引版本")
    p_rb.add_argument("index_version", help="目标版本号")

    sub.add_parser("config", help="打印当前配置")

    args = parser.parse_args()
    settings = get_settings()

    if args.command == "config":
        print(settings.model_dump_json(indent=2))
        return

    container = Container(settings)

    if args.command == "ingest":
        with trace_context():
            version = container.indexing_pipeline().ingest(
                args.path, tenant_id=args.tenant, activate=not args.no_activate
            )
        print(f"完成: {version.index_version} status={version.status.value} "
              f"docs={version.doc_count} chunks={version.chunk_count}")
    elif args.command == "versions":
        for v in container.metadata_store.list_versions():
            print(f"{v.index_version}\t{v.status.value}\tdocs={v.doc_count}\tchunks={v.chunk_count}")
    elif args.command == "rollback":
        container.indexing_pipeline().rollback(args.index_version)
        print(f"已回滚到 {args.index_version}")
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
