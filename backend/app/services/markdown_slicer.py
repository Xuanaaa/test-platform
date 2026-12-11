import hashlib
import re
from dataclasses import dataclass


@dataclass
class SlicedBlock:
    block_key: str
    heading_path: str
    block_type: str
    content: str
    content_hash: str
    seq_no: int


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def slice_markdown(markdown_text: str) -> list[SlicedBlock]:
    """Split Markdown content into addressable blocks with heading paths."""
    lines = markdown_text.splitlines()
    heading_stack: list[tuple[int, str]] = []
    blocks: list[SlicedBlock] = []
    buf: list[str] = []
    buf_type = "PARAGRAPH"

    def flush():
        nonlocal buf, buf_type
        text = "\n".join(buf).strip()
        buf = []
        if not text:
            return
        seq = len(blocks) + 1
        heading_path = " / ".join(h for _, h in heading_stack) or "文档正文"
        blocks.append(
            SlicedBlock(
                block_key=f"blk-{seq}",
                heading_path=heading_path,
                block_type=buf_type,
                content=text,
                content_hash=sha256_text(text),
                seq_no=seq,
            )
        )
        buf_type = "PARAGRAPH"

    for raw in lines:
        heading_match = re.match(r"^(#{1,6})\s+(.*)$", raw.strip())
        if heading_match:
            flush()
            level = len(heading_match.group(1))
            title = heading_match.group(2).strip()
            while heading_stack and heading_stack[-1][0] >= level:
                heading_stack.pop()
            heading_stack.append((level, title))
            continue

        if not raw.strip():
            flush()
            continue

        stripped = raw.strip()
        if not buf:
            if stripped.startswith(("- ", "* ", "+ ")) or re.match(r"^\d+\.\s", stripped):
                buf_type = "LIST"
            elif stripped.startswith("|"):
                buf_type = "TABLE"
            elif stripped.startswith(">"):
                buf_type = "QUOTE"
            else:
                buf_type = "PARAGRAPH"
        buf.append(raw)

    flush()
    return blocks
