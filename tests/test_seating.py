from fastapi.testclient import TestClient

from core.main import app

def test_ranking_excludes_corners_and_handles_range_and_level():
    client = TestClient(app)
    rows = [
        {"id":"corner","kind":"corner","points":[[20,90],[300,90]]},
        {"id":"bass-null","kind":"seat","points":[[20,80],[50,60],[100,80],[300,80]]},
        {"id":"flat","kind":"seat","points":[[20,65],[300,65]]},
        {"id":"incomplete","kind":"seat","points":[[40,80],[300,80]]},
    ]
    result = client.post("/api/seating/rank",json={"measurements":rows})
    assert result.is_success
    data = result.json()
    assert [row["id"] for row in data["seats"]] == ["flat","bass-null"]
    assert data["seats"][0]["score"] == 0
    assert data["corners"][0]["id"] == "corner"
    assert data["issues"][0]["id"] == "incomplete"

def test_groq_setting_never_returns_key(monkeypatch):
    client = TestClient(app)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    assert client.get("/api/integrations/groq").json() == {"configured":False,"active":False}
    monkeypatch.setenv("GROQ_API_KEY","private-fixture")
    result = client.get("/api/integrations/groq")
    assert result.json() == {"configured":True,"active":False}
    assert "private-fixture" not in result.text
