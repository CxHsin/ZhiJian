from io import BytesIO

from fastapi.testclient import TestClient

from app.document_import import extract_document


def test_extract_text_formats():
    assert extract_document("note.md", "# 笔记\n正文".encode())[0] == "# 笔记\n正文"
    assert extract_document("note.txt", "中文".encode("gb18030"))[0] == "中文"


def test_extract_office_and_pdf():
    import pymupdf
    from docx import Document
    from pptx import Presentation
    from pptx.util import Inches

    document = Document()
    document.add_paragraph("Word content")
    table = document.add_table(rows=1, cols=1)
    table.cell(0, 0).text = "Table content"
    output = BytesIO()
    document.save(output)
    text, _ = extract_document("note.docx", output.getvalue())
    assert "Word content" in text and "Table content" in text
    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[6])
    slide.shapes.add_textbox(Inches(1), Inches(1), Inches(4), Inches(1)).text = "Slide one"
    slide = presentation.slides.add_slide(presentation.slide_layouts[6])
    slide.shapes.add_textbox(Inches(1), Inches(1), Inches(4), Inches(1)).text = "Slide two"
    output = BytesIO()
    presentation.save(output)
    text, warnings = extract_document("slides.pptx", output.getvalue())
    assert text.index("Slide one") < text.index("Slide two")
    assert warnings
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((72, 72), "PDF content")
        pdf.new_page()
        text, warnings = extract_document("note.pdf", pdf.tobytes())
    assert "PDF content" in text and warnings


def test_import_endpoint_permissions_and_errors(client: TestClient):
    response = client.post(
        "/api/v1/auth/register",
        json={"email": "import@example.com", "password": "a long test password"},
    )
    headers = {"Authorization": "Bearer " + response.json()["access_token"]}

    def upload(name, content, auth=headers):
        return client.post(
            "/api/v1/document-imports", headers=auth, files={"file": (name, content)}
        )

    assert upload("note.txt", b"hello", {}).status_code == 401
    result = upload("note.txt", b"hello")
    assert result.status_code == 200 and result.json()["text"] == "hello"
    assert result.headers["cache-control"] == "no-store"
    assert upload("old.ppt", b"hello").status_code == 422
    assert upload("bad.pdf", b"not a pdf").status_code == 422
    assert upload("empty.txt", b"").status_code == 422
    assert upload("large.txt", b"x" * (20 * 1024 * 1024 + 1)).status_code == 413
