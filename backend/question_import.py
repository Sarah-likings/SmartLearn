"""Read single-choice papers without inventing answers or executing file instructions."""
import io
import re
import unicodedata
from pathlib import Path

import fitz
from docx import Document
from backend.documents import _extract_pdf_page


def normalize_prompt(text):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text)).casefold()


def _answer_token(text):
    text = re.split(r'(?:答案解析|解析)\s*[:：]', text, maxsplit=1)[0].strip().strip(';；,，')
    match = re.fullmatch(r'[\(\[【]?\s*([A-Fa-f])\s*[\)\]】]?[.。]?', text)
    return match.group(1).upper() if match else '?'


def read_question_file(filename, content):
    if not content:
        raise ValueError("文件为空")
    if len(content) > 20 * 1024 * 1024:
        raise ValueError("试题文件不能超过20MB")
    suffix = Path(filename).suffix.lower()
    warnings = []
    if suffix == '.pdf':
        with fitz.open(stream=content, filetype='pdf') as doc:
            if doc.needs_pass:
                raise ValueError("请先解除PDF密码保护")
            if len(doc) > 100:
                raise ValueError("每次最多识别100页，请拆分文件")
            pages = []
            for number, page in enumerate(doc, 1):
                text, _, error = _extract_pdf_page(page)
                pages.append((number, text))
                if error:
                    warnings.append(f"第{number}页OCR未完整完成，请核对原文件")
    elif suffix == '.docx':
        from zipfile import ZipFile
        with ZipFile(io.BytesIO(content)) as archive:
            if sum(item.file_size for item in archive.infolist()) > 40 * 1024 * 1024:
                raise ValueError("Word解压内容过大，请拆分文件")
        doc = Document(io.BytesIO(content))
        # Keep paragraph/table order, including answer tables.
        from docx.oxml.ns import qn
        from docx.text.paragraph import Paragraph
        from docx.table import Table
        lines = []
        for item in doc.element.body:
            if item.tag == qn('w:p'):
                lines.append(Paragraph(item, doc).text)
            elif item.tag == qn('w:tbl'):
                for row in Table(item, doc).rows:
                    lines.append('  '.join(cell.text for cell in row.cells))
        pages = [(1, '\n'.join(lines))]
        warnings.append("Word来源页码仅标为文本段，实际页码请核对原文件")
    elif suffix == '.txt':
        try:
            text = content.decode('utf-8-sig')
        except UnicodeDecodeError:
            text = content.decode('gb18030')
        pages = [(1, text)]
    else:
        raise ValueError("支持PDF、Word（.docx）和TXT文件")
    if not any(text.strip() for _, text in pages):
        raise ValueError("未识别出文字，请检查文件或扫描清晰度")
    if sum(len(text) for _, text in pages) > 120000:
        raise ValueError("文字过多，请拆分文件后上传")
    return pages, warnings


def parse_questions(pages, points):
    lines = [(page, unicodedata.normalize('NFKC', line).strip())
             for page, text in pages for line in text.splitlines() if line.strip()]
    key_heading = r'^(?:参考答案|答案汇总|答案表|标准答案)\s*(?:[:：]\s*)?(?=\d|$)'
    key_start = next((i for i, (_, line) in enumerate(lines)
                      if re.match(key_heading, line)), len(lines))
    keys = {}
    key_evidence = {}
    for page, line in lines[key_start:]:
        line = re.sub(key_heading, '', line)
        entries = list(re.finditer(r'(\d+)\s*[.、:：)\s]\s*', line))
        for i, entry in enumerate(entries):
            number = entry.group(1)
            answer = line[entry.end():entries[i + 1].start() if i + 1 < len(entries) else len(line)]
            keys.setdefault(number, set()).add(_answer_token(answer))
            key_evidence.setdefault(number, []).append((page, line))
    starts = []
    for i, (_, line) in enumerate(lines[:key_start]):
        match = re.match(r'^(?:第\s*)?(\d+)\s*[.、)．]\s*(.+)', line)
        if match:
            starts.append((i, match.group(1), match.group(2)))
    if len(starts) > 200:
        raise ValueError("每次最多识别200题，请拆分文件")
    rows = []
    for index, (start, number, first) in enumerate(starts):
        end = starts[index + 1][0] if index + 1 < len(starts) else key_start
        block = lines[start:end]
        text = first + '\n' + '\n'.join(line for _, line in block[1:])
        answer_matches = re.findall(r'(?:正确答案|参考答案|答案)\s*[:：][ \t]*([^\n]*)', text)
        answers = keys.get(number, set()) | {_answer_token(a) for a in answer_matches}
        explanation = re.search(r'(?:答案解析|解析)\s*[:：]\s*(.*)', text, re.S)
        body = re.split(r'(?:正确答案|参考答案|答案|答案解析|解析)\s*[:：]', text, maxsplit=1)[0]
        choices = list(re.finditer(r'(?:^|\s)([A-F])[.、):：]\s*', body))
        options = [body[m.end():choices[i + 1].start() if i + 1 < len(choices) else len(body)].strip()
                   for i, m in enumerate(choices)]
        prompt = body[:choices[0].start()].strip() if choices else body.strip()
        labels = [m.group(1) for m in choices]
        warnings = []
        requires_review = not 2 <= len(options) <= 6 or labels != list('ABCDEF'[:len(options)])
        if requires_review:
            warnings.append('选项不完整或题型非单选，请修改')
        answer = next(iter(answers)) if len(answers) == 1 else None
        correct = labels.index(answer) if answer and len(answer) == 1 and answer in labels else None
        if correct is None:
            warnings.append('答案缺失、多选或冲突，请核对')
        matches = [p for p in points if normalize_prompt(p['name']) in normalize_prompt(prompt)]
        knowledge_id = matches[0]['knowledge_id'] if len(matches) == 1 else ''
        if not knowledge_id:
            warnings.append('请选择关联知识点')
        evidence = block + key_evidence.get(number, [])
        rows.append(dict(number=number, prompt=prompt, options=options, correct_index=correct,
                         explanation=explanation.group(1).strip() if explanation else '',
                         knowledge_id=knowledge_id, source_pages=sorted({page for page, _ in evidence}),
                         source_excerpt='\n'.join(line for _, line in evidence)[:6000], warnings=warnings,
                         requires_review=requires_review, option_labels=labels))
    return rows
