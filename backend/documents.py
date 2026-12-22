from pathlib import Path
from uuid import uuid4

from fastapi import UploadFile
import fitz
from docx import Document as WordDocument
from backend.config import get_settings
from neo4j import GraphDatabase


UPLOAD_DIR = Path(__file__).resolve().parents[1] / "data" / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
MAX_UPLOAD_BYTES = 20 * 1024 * 1024


def _extract_pdf_page(page) -> tuple[str, bool, str | None]:
    native_text = page.get_text("text").replace("�", "").strip()
    # A title does not mean text embedded in an image was extracted.
    sparse_image_page = len("".join(native_text.split())) < 80 and bool(page.get_images())
    if native_text and not sparse_image_page:
        return native_text, False, None
    try:
        text_page = page.get_textpage_ocr(language="chi_sim+eng", dpi=180, full=True)
        ocr_text = page.get_text("text", textpage=text_page).replace("�", "").strip()
        if ocr_text:
            text = ocr_text if native_text in ocr_text else native_text + "\n" + ocr_text
            return text.strip(), True, None
        return native_text, False, "OCR 未识别出额外文字"
    except Exception as exc:
        return native_text, False, str(exc)


async def save_and_extract_document(file: UploadFile, course_id: str = "course-ai-intro", chapter_id: str | None = None) -> dict[str, int | str]:
    if not file.filename:
        raise ValueError("文件名不能为空")
    extension = Path(file.filename).suffix.lower()
    if extension not in {".pdf", ".docx", ".txt", ".md", ".markdown"}:
        raise ValueError("支持 PDF、DOCX、TXT 和 Markdown 文件")

    safe_name = f"{uuid4().hex}_{Path(file.filename).name}"
    target = UPLOAD_DIR / safe_name
    content = await file.read()
    if len(content) > MAX_UPLOAD_BYTES:
        raise ValueError("单个资料文件不能超过 20 MB")
    target.write_bytes(content)

    pages = 1
    chunk_items = []
    if extension == ".pdf":
        ocr_used = False
        ocr_error = None
        with fitz.open(str(target)) as document:
            pages = len(document)
            page_texts = []
            for page_number, page in enumerate(document, 1):
                page_text, used, error = _extract_pdf_page(page)
                ocr_used = ocr_used or used
                if error:
                    ocr_error = error
                page_texts.append((page_number, page_text))
        text = "\n\n".join(f"[第{page_number}页]\n{page_text}" for page_number, page_text in page_texts)
        for page_number, page_text in page_texts:
            chunk_items.extend(
                {"content": page_text[index:index + 800].strip(), "page_start": page_number, "page_end": page_number}
                for index in range(0, len(page_text), 800)
                if page_text[index:index + 800].strip()
            )
    elif extension == ".docx":
        text = "\n".join(paragraph.text for paragraph in WordDocument(str(target)).paragraphs)
        chunk_items = [{"content": text[index:index + 800].strip(), "page_start": 1, "page_end": 1} for index in range(0, len(text), 800) if text[index:index + 800].strip()]
    else:
        text = target.read_text(encoding="utf-8", errors="ignore")
        chunk_items = [{"content": text[index:index + 800].strip(), "page_start": 1, "page_end": 1} for index in range(0, len(text), 800) if text[index:index + 800].strip()]
    if not chunk_items:
        target.unlink(missing_ok=True)
        if extension == ".pdf" and ocr_error:
            raise ValueError("扫描版 PDF 自动 OCR 失败，请确认服务已安装中文 Tesseract OCR 后重试。")
        raise ValueError("资料中没有可提取的文本，请检查文件内容。")
    document_id = f"doc-upload-{uuid4().hex[:12]}"

    settings = get_settings()
    driver = GraphDatabase.driver(
        settings.neo4j_uri,
        auth=(settings.neo4j_username, settings.neo4j_password),
    )
    try:
        driver.execute_query(
            """
            MERGE (course:Course {course_id: $course_id})
            MERGE (document:Document {document_id: $document_id})
            SET document.title = $title, document.file_type = $file_type, document.source = 'upload',
                document.saved_as = $saved_as, document.page_count = $page_count,
                document.created_at = datetime()
            MERGE (course)-[:HAS_DOCUMENT]->(document)
            WITH course, document
            OPTIONAL MATCH (chapter:Chapter {chapter_id: $chapter_id})
            FOREACH (item IN CASE WHEN chapter IS NULL THEN [] ELSE [chapter] END |
                MERGE (course)-[:HAS_CHAPTER]->(item)
                MERGE (document)-[:IN_CHAPTER]->(item)
            )
            WITH document
            UNWIND $chunks AS item
            MERGE (chunk:Chunk {chunk_id: item.id})
            SET chunk.content = item.content, chunk.index = item.index,
                chunk.page_start = item.page_start, chunk.page_end = item.page_end
            MERGE (document)-[:HAS_CHUNK]->(chunk)
            """,
            document_id=document_id,
            course_id=course_id,
            title=file.filename,
            file_type=extension.lstrip('.'),
            saved_as=safe_name,
            page_count=pages,
            chapter_id=chapter_id,
            chunks=[{"id": f"{document_id}-{index + 1}", "index": index + 1, **chunk} for index, chunk in enumerate(chunk_items)],
            database_=settings.neo4j_database,
        )
    except Exception:
        target.unlink(missing_ok=True)
        raise
    finally:
        driver.close()

    return {
        "filename": file.filename,
        "saved_as": safe_name,
        "document_id": document_id,
        "pages": pages,
        "text_length": len(text),
        "chunks": len(chunk_items),
        "ocr_used": ocr_used if extension == ".pdf" else False,
        "warning": f"部分页面 OCR 未完成：{ocr_error}" if extension == ".pdf" and ocr_error else "",
    }


def delete_saved_document(saved_as: str | None) -> None:
    if saved_as:
        target = UPLOAD_DIR / Path(saved_as).name
        if target.exists() and target.is_file():
            target.unlink()


def get_saved_document_path(saved_as: str | None) -> Path | None:
    if not saved_as:
        return None
    target = UPLOAD_DIR / Path(saved_as).name
    return target if target.exists() and target.is_file() else None
