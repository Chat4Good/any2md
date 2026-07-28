"""Unit tests for the PPTX converter's image-relocation helper.

``_relocate_images`` is a pure function: it copies images from a temp
workdir into the final ``images/<stem>/`` tree and rewrites markdown
image-link prefixes. These tests validate that logic without needing
pptx2md or python-pptx installed.
"""
from any2md.converters.pptx import _relocate_images
from any2md.utils import safe_dir_name


def test_relocate_images_copies_and_rewrites(tmp_path):
    out = tmp_path / "out"
    img_dir = tmp_path / "work" / "img"
    img_dir.mkdir(parents=True)
    (img_dir / "img_1.png").write_bytes(b"\x89PNG fake")
    (img_dir / "photo.jpg").write_bytes(b"JFIF fake")

    md = "![alt](img/img_1.png)\n\nText\n\n![photo](img/photo.jpg)\n"
    rewritten, moved = _relocate_images(md, img_dir, out, "my deck")

    assert moved == 2
    final = out / "images" / "my_deck"
    assert (final / "img_1.png").read_bytes() == b"\x89PNG fake"
    assert (final / "photo.jpg").read_bytes() == b"JFIF fake"
    # Links rewritten to the final images tree.
    assert "](images/my_deck/img_1.png)" in rewritten
    assert "](images/my_deck/photo.jpg)" in rewritten
    assert "img/img_1" not in rewritten


def test_relocate_images_empty_dir_is_noop(tmp_path):
    out = tmp_path / "out"
    img_dir = tmp_path / "work" / "img"
    img_dir.mkdir(parents=True)  # empty
    md = "![x](img/missing.png)\n"
    rewritten, moved = _relocate_images(md, img_dir, out, "deck")
    assert moved == 0
    assert rewritten == md  # unchanged when no images present


def test_relocate_images_safe_stem(tmp_path):
    out = tmp_path / "out"
    img_dir = tmp_path / "work" / "img"
    img_dir.mkdir(parents=True)
    (img_dir / "a.png").write_bytes(b"x")
    md = "![](img/a.png)\n"
    stem = "Deck With Spaces & !@#"
    _relocate_images(md, img_dir, out, stem)
    final = out / "images" / safe_dir_name(stem)
    assert (final / "a.png").exists()
