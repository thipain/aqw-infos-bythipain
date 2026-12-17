"""Conquistas: a badge da CharPage conta como obtida mesmo com nome diferente do da wiki."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from aqw_sniffer.badges import missing_badges  # noqa: E402


def test_missing_badges():
    mine = [
        {"title": "Ctrl Alt Delete", "image": "https://game.aq.com/game/gamefiles/badges/ctrl-alt-delete.jpg"},
        {"title": "Founder", "image": "https://game.aq.com/game/gamefiles/badges/founder.jpg"},
    ]
    catalog = [
        {"title": "Ctrl+Alt+Del", "image": "http://www.aq.com/images/Icons/badges/ctrl-alt-delete.jpg"},
        {"title": "Founder", "image": "http://www.aq.com/images/Icons/badges/outro-nome.jpg"},
        {"title": "Dragon Hero", "image": "http://www.aq.com/images/Icons/badges/dragon-hero.jpg"},
        {"title": "Sem Imagem", "image": None},
    ]
    assert [b["title"] for b in missing_badges(mine, catalog)] == ["Dragon Hero", "Sem Imagem"]
    assert len(missing_badges([], catalog)) == 4


if __name__ == "__main__":
    test_missing_badges()
    print("testes de badges passaram")
