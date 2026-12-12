import inspect
import pytest
from app.upload_security import validate_upload
from app.browser_assistant import fill_form

def test_browser_helper_has_no_final_submit_parameter_or_capability():
    assert 'final_submit_button_text' not in inspect.signature(fill_form).parameters
    source=inspect.getsource(fill_form)
    assert 'submit_clicked":False' in source
    assert 'candidates.first.click' not in source or 'advance_button_text' in source

def test_upload_rejects_declared_mime_without_matching_magic_bytes():
    with pytest.raises(ValueError): validate_upload(b'<html>bad</html>','cv.pdf','application/pdf')

def test_upload_accepts_pdf_with_matching_signature_and_eof():
    payload=b'%PDF-1.4\n1 0 obj <<>> endobj\n%%EOF'
    assert validate_upload(payload,'cv.pdf','application/pdf')=='application/pdf'

def test_upload_rejects_macro_or_non_docx_zip():
    import io,zipfile
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,'w') as z:
        z.writestr('[Content_Types].xml','<Types/>')
        z.writestr('word/document.xml','<document/>')
        z.writestr('word/vbaProject.bin',b'x')
    with pytest.raises(ValueError): validate_upload(buf.getvalue(),'cv.docx','application/vnd.openxmlformats-officedocument.wordprocessingml.document')
