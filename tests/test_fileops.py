from visuail_atelier import fileops
from visuail_atelier.fileops import free_name, place_without_overwrite
from visuail_atelier.web.uploads import upload_stem


def test_free_name_skips_names_in_any_case(tmp_path):
    (tmp_path / "Sheet.PNG").write_bytes(b"x")
    assert free_name(tmp_path, "sheet", "png").name == "sheet-2.png"


def test_place_without_overwrite_takes_next_name_when_reserved_meanwhile(tmp_path, monkeypatch):
    (tmp_path / "a.png").write_bytes(b"old")
    temp = tmp_path / ".t.partial"
    temp.write_bytes(b"new")
    real, calls = fileops.free_name, []

    def stale(folder, stem, extension):  # first answer is a name taken meanwhile
        calls.append(stem)
        return folder / "a.png" if len(calls) == 1 else real(folder, stem, extension)

    monkeypatch.setattr(fileops, "free_name", stale)
    assert place_without_overwrite(temp, tmp_path, "a", "png").name == "a-2.png"
    assert (tmp_path / "a.png").read_bytes() == b"old"
    assert (tmp_path / "a-2.png").read_bytes() == b"new"
    assert not temp.exists()


def test_upload_stem_falls_back_for_invalid_names():
    assert upload_stem("C:\\x\\F1 face.png", "image") == "F1 face"
    assert upload_stem("_secret.png", "image") == "image"
    assert upload_stem("CON.png", "reference") == "reference"
