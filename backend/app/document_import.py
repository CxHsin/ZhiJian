"""Extract editable note text from uploaded documents."""

from io import BytesIO
from pathlib import Path

from .errors import PublicApiError

MAX_DOCUMENT_BYTES = 20 * 1024 * 1024
MAX_TEXT_LENGTH = 100_000


def extract_document(filename: str, content: bytes) -> tuple[str, list[str]]:
    extension = Path(filename).suffix.lower()
    warnings: list[str] = []
    if extension not in {".txt", ".md", ".pdf", ".docx", ".pptx"}:
        raise PublicApiError(
            422,
            "UNSUPPORTED_DOCUMENT",
            "支持 PDF、DOCX、PPTX、TXT、Markdown；旧版 DOC/PPT 请先另存为 DOCX/PPTX。",
        )
    try:
        if extension in {".txt", ".md"}:
            encodings = (
                ("utf-16",)
                if content.startswith((b"\xff\xfe", b"\xfe\xff"))
                else ("utf-8-sig", "gb18030")
            )
            for encoding in encodings:
                try:
                    text = content.decode(encoding)
                    break
                except UnicodeError:
                    continue
            else:
                raise ValueError("unknown text encoding")
        elif extension == ".docx":
            from docx import Document

            document = Document(BytesIO(content))
            parts = []
            for block in document.iter_inner_content():
                if hasattr(block, "text"):
                    parts.append(block.text)
                else:
                    parts.extend(" | ".join(cell.text for cell in row.cells) for row in block.rows)
            text = "\n\n".join(parts)
            warnings.append("已提取正文和表格；文档内图片未进行 OCR。")
        elif extension == ".pptx":
            from pptx import Presentation

            presentation = Presentation(BytesIO(content))

            def shape_text(shape):
                if shape.shape_type == 6:
                    return "\n".join(shape_text(child) for child in shape.shapes)
                if shape.has_text_frame:
                    return shape.text
                if shape.has_table:
                    return "\n".join(
                        " | ".join(cell.text for cell in row.cells) for row in shape.table.rows
                    )
                return ""

            parts = []
            for index, slide in enumerate(presentation.slides, 1):
                body = "\n\n".join(filter(None, (shape_text(shape) for shape in slide.shapes)))
                parts.append(f"第 {index} 页\n\n{body or '（本页没有可提取的文字）'}")
            text = "\n\n".join(parts)
            warnings.append("按幻灯片顺序提取文本和表格；图片、图表、动画及备注未导入。")
        else:
            import pymupdf

            with pymupdf.open(stream=content, filetype="pdf") as document:
                if document.needs_pass:
                    raise ValueError("encrypted PDF")
                parts = []
                empty_pages = []
                for index, page in enumerate(document, 1):
                    body = page.get_text(sort=True).strip()
                    if body:
                        parts.append(f"第 {index} 页\n\n{body}")
                    else:
                        empty_pages.append(str(index))
                text = "\n\n".join(parts)
                if empty_pages:
                    warnings.append(
                        "以下页面没有可提取文字，可能是扫描页："
                        + "、".join(empty_pages)
                        + "。请将这些页导出为图片后使用图片识别。"
                    )
    except PublicApiError:
        raise
    except Exception as exc:
        raise PublicApiError(
            422, "DOCUMENT_PARSE_FAILED", "文件无法读取，请检查是否损坏、加密或格式不符。"
        ) from exc
    text = text.replace("\x00", "").strip()
    if not text:
        raise PublicApiError(
            422, "DOCUMENT_TEXT_EMPTY", "文件中没有可提取文字；扫描 PDF 请先导出为图片进行识别。"
        )
    if len(text) > MAX_TEXT_LENGTH:
        raise PublicApiError(
            422, "DOCUMENT_TEXT_TOO_LONG", "提取文字超过 10 万字，请拆分文件后导入。"
        )
    return text, warnings
