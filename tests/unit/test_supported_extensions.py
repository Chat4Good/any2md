"""Registration tests for the new converter extensions."""
from any2md.converters import SUPPORTED_EXTENSIONS


def test_supported_extensions_includes_pptx_and_msg():
    assert ".pptx" in SUPPORTED_EXTENSIONS
    assert ".msg" in SUPPORTED_EXTENSIONS
    # Existing formats are unchanged.
    assert ".pdf" in SUPPORTED_EXTENSIONS
    assert ".docx" in SUPPORTED_EXTENSIONS
    assert ".html" in SUPPORTED_EXTENSIONS
    assert ".txt" in SUPPORTED_EXTENSIONS
