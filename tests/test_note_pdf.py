"""A saved note can show a PDF page or the cited part of one."""
import fitz

from .test_api import client, doc  # noqa: F401


def test_preview_serves_jpeg_at_the_original_pdf_page(client, doc):
    path = f"/api/documents/{doc['id']}/preview/2"
    full = client.get(path)
    cropped = client.get(path, params={"bounds": "0.2,0.2,0.5,0.25"})
    assert full.status_code == cropped.status_code == 200
    assert cropped.headers["content-type"] == "image/jpeg"
    full_image, crop = fitz.Pixmap(full.content), fitz.Pixmap(cropped.content)
    assert crop.width > crop.height and full_image.height > full_image.width
    assert client.get(path, params={"bounds": "NaN,0,1,1"}).status_code == 400
    assert client.get(f"/api/documents/{doc['id']}/preview/999").status_code == 404
