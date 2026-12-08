import pytest

from editorium import build


@pytest.fixture(autouse=True)
def _user_styles(tmp_path_factory, monkeypatch):
    """Chartes de l'utilisateur dans un dossier vide propre au test : celles de la machine (Documents/Editorium/Chartes) ne comptent pas."""
    monkeypatch.setattr(build, "USER_STYLES", tmp_path_factory.mktemp("chartes"))
