from darwin_hoard import radar
from darwin_hoard.hoard_link import fam_web


def test_radar_family(monkeypatch):
    item = {"url":"https://example.org/a","title":"A","snippet":"test"}
    monkeypatch.setattr(fam_web,"search",lambda *a, **k: {"hits":[item]})
    assert radar.web_search("maps",1) == [item]
