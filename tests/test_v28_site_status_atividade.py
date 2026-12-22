from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for pasta in (ROOT, ROOT / "servidor"):
    if str(pasta) not in sys.path:
        sys.path.insert(0, str(pasta))


def test_site_estrutura_status_atividade_animada():
    html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")

    assert 'id="chat-status"' in html
    assert 'id="chat-status-text"' in html
    assert 'id="chat-status-detail"' in html
    assert 'aria-live="polite"' in html
    assert ".chat-status" in html
    assert "@keyframes alfred-pulse" in html
    assert "Alfred está pensando" in html
    assert "Alfred está pesquisando" in html
    assert "Alfred está preparando a resposta" in html
    assert "function iniciarStatusAlfred" in html
    assert "function finalizarStatusAlfred" in html
    assert 'fetch("/api/atividade"' in html
    assert "iniciarStatusAlfred(msg)" in html
    assert "finalizarStatusAlfred(res.ok)" in html
    assert "finalizarStatusAlfred(false)" in html
    assert 'iniciarStatusAlfred("Alfred, responda por voz")' in html
    assert html.index('id="chat-log"') < html.index('id="chat-status"') < html.index('class="input-bar"')


def test_endpoint_atividade_retorna_frases_do_status_alfred(monkeypatch):
    for nome in ("ALFRED_HOST", "ALFRED_API_TOKEN"):
        monkeypatch.delenv(nome, raising=False)

    import server_alfred
    from fastapi.testclient import TestClient

    monkeypatch.setattr(server_alfred, "API_TOKEN", "aviao-baunilha-macaco-nuvem")
    monkeypatch.setattr(server_alfred, "SERVER_HOST", "0.0.0.0")
    client = TestClient(server_alfred.app)
    headers = {"x-token": "aviao-baunilha-macaco-nuvem"}

    resp = client.post(
        "/api/atividade",
        json={"mensagem": "Alfred, pesquise sobre computação quântica"},
        headers=headers,
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["ok"] is True
    assert data["categoria"] == "pesquisa"
    assert "Alfred está pensando" in data["frases"]
    assert "Alfred está pesquisando" in data["frases"]
    assert any("Alfred está dissertando sobre computação quântica" in f for f in data["frases"])
    assert "fontes web" in data["detalhe"]

    resp_conversa = client.post(
        "/api/atividade",
        json={"mensagem": "Olá, tudo bem?"},
        headers=headers,
    )
    assert resp_conversa.status_code == 200
    conversa = resp_conversa.json()
    assert conversa["categoria"] == "pensando"
    assert conversa["frases"][0] == "Alfred está pensando"
    assert "Alfred está preparando a resposta" in conversa["frases"]

    assert client.post("/api/atividade", json={"mensagem": "oi"}).status_code == 401
