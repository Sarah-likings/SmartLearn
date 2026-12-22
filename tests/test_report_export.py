from io import BytesIO
from zipfile import ZipFile

from backend.report_export import build_xlsx


def test_build_xlsx_contains_real_workbook_and_escaped_cells():
    content = build_xlsx([["课程ID", "course-1"], ["名称", "图谱 & 学习"], ["知识点", 3]])

    with ZipFile(BytesIO(content)) as workbook:
        assert "xl/workbook.xml" in workbook.namelist()
        assert "xl/worksheets/sheet1.xml" in workbook.namelist()
        sheet = workbook.read("xl/worksheets/sheet1.xml").decode()
        assert "图谱 &amp; 学习" in sheet
        assert '<v>3</v>' in sheet
