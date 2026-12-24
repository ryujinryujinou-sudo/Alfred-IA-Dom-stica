from __future__ import annotations

import zipfile
from pathlib import Path

import pytest


def test_anexos_genericos_pasta_arquivo_texto_zip_e_bloqueio_sensivel(tmp_path):
    import anexos_alfred as anexos

    pasta = tmp_path / "projeto"
    (pasta / "sub").mkdir(parents=True)
    (pasta / "nota.txt").write_text("Conteúdo da nota de teste ALFRED", encoding="utf-8")
    (pasta / "sub" / "script.py").write_text("def soma(a, b):\n    return a + b\n", encoding="utf-8")
    (pasta / ".env").write_text("API_KEY=SEGREDO_NAO_VAZAR", encoding="utf-8")
    (pasta / ".git").mkdir()
    (pasta / ".git" / "config").write_text("token=SEGREDO_GIT", encoding="utf-8")
    zip_path = tmp_path / "pacote.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("a.txt", "x")
        zf.writestr("b.txt", "y")
    (tmp_path / "senha.pem").write_text("CHAVE_PRIVADA", encoding="utf-8")
    (tmp_path / "audio.mp3").write_bytes(b"ID3fake")

    assert anexos.categoria_anexo("filme.mp4") == "vídeo"
    assert anexos.categoria_anexo("foto.PNG") == "imagem"
    assert anexos.categoria_anexo("nota.txt") == "texto"
    assert anexos.categoria_anexo("script.py") == "código"
    assert anexos.categoria_anexo("pacote.zip") == "arquivo compactado"

    res = anexos.processar_anexos([str(pasta), str(zip_path), str(tmp_path / "audio.mp3"), str(tmp_path / "sumiu.txt")], analisar_midias=False)
    contexto = res["contexto"]
    assert "Conteúdo da nota de teste ALFRED" in contexto
    assert "def soma(a, b)" in contexto
    assert "SEGREDO_NAO_VAZAR" not in contexto
    assert "SEGREDO_GIT" not in contexto
    assert "arquivo compactado com 2 item(ns)" in contexto
    assert "áudio" in contexto and "transcrição automática" in contexto
    assert any("sumiu.txt" in e for e in res["erros"])
    assert res["total_arquivos"] >= 4
    formatado = anexos.formatar_resultado_anexos(res)
    assert "PASTA projeto" in formatado
    assert "ARQUIVO nota.txt" in formatado

    bloqueios = anexos.processar_anexos([str(pasta / ".env"), str(pasta / ".git"), str(tmp_path / "senha.pem")], analisar_midias=False)
    assert not bloqueios["itens"]
    assert len(bloqueios["erros"]) == 3
    assert all("sensível" in e or "bloqueado" in e for e in bloqueios["erros"])
    assert "SEGREDO" not in bloqueios["contexto"]

    direto = anexos.processar_anexos(str(pasta / "nota.txt"), pergunta="resuma", analisar_midias=False)
    assert direto["ok"] is True and "nota de teste" in direto["contexto"]
    assert direto["pergunta"] == "resuma"
    texto = anexos.analisar_anexos(str(pasta / "nota.txt"), pergunta="resuma")
    assert "nota de teste" in texto
    erro = anexos.analisar_anexos(str(tmp_path / "inexistente.xyz"))
    assert erro.startswith("ERRO")


def test_video_extracao_fallback_limpeza_e_analise_com_visao(monkeypatch, tmp_path):
    import video_alfred as video

    assert ".mp4" in video.extensoes_video()
    assert video.extrair_quadros_video(str(tmp_path / "nao_existe.mp4"))["ok"] is False
    vazio = tmp_path / "vazio.mp4"
    vazio.write_bytes(b"")
    assert video.extrair_quadros_video(str(vazio))["ok"] is False

    falso = tmp_path / "falso.mp4"
    falso.write_bytes(b"nao-e-video-real")
    chamadas = []
    pasta_criada = tmp_path / "quadros_temp"
    pasta_criada.mkdir()

    def backend_falso(nome, funcao, caminho, qtd, pasta):
        chamadas.append(nome)
        if nome != "ffmpeg":
            return {"ok": False, "metodo": nome, "erro": "indisponivel no teste"}
        quadro = pasta_criada / "q0.jpg"
        quadro.write_bytes(b"fakejpeg")
        return {"ok": True, "metodo": nome, "quadros": [{"indice": 0, "tempo": 0.0, "caminho": str(quadro)}], "duracao": 2.5}

    monkeypatch.setattr(video, "_tentar_backend", backend_falso)
    monkeypatch.setattr(video.shutil, "which", lambda nome: "/usr/bin/ffmpeg" if nome == "ffmpeg" else None)
    res = video.extrair_quadros_video(str(falso), qtd=99)
    assert res["ok"] is True and res["metodo"] == "ffmpeg"
    assert chamadas[-1] == "ffmpeg"
    assert res["pasta_temp"]
    video.limpar_quadros(res)
    assert not Path(res["pasta_temp"]).exists()

    import visao_alfred as visao
    class OllamaFalso:
        def __init__(self):
            self.chamadas = []
        def chat(self, **kwargs):
            self.chamadas.append(kwargs)
            return {"message": {"content": "Cena de teste descrita"}}

    falso_ollama = OllamaFalso()
    limpezas = []
    monkeypatch.setattr(visao, "ollama", falso_ollama)
    monkeypatch.setattr(visao, "modelo_visao_disponivel", lambda: "moondream")
    monkeypatch.setattr(video, "extrair_quadros_video", lambda caminho, qtd: res | {"pasta_temp": str(pasta_criada)})
    monkeypatch.setattr(video, "limpar_quadros", lambda r: limpezas.append(r))
    texto = visao.analisar_video(str(falso), num_quadros=2)
    assert "Cena de teste descrita" in texto
    assert "método=ffmpeg" in texto and "falso.mp4" in texto
    assert len(falso_ollama.chamadas) == 1
    assert limpezas
    assert "não encontrado" in visao.analisar_video(str(tmp_path / "sumiu.mp4"))
    monkeypatch.setattr(visao, "modelo_visao_disponivel", lambda: "")
    assert "modelo de visão" in visao.analisar_video(str(falso))

    import configuracoes_alfred as cfg
    cfg.salvar_configuracoes(video_quadros=5)
    assert visao._qtd_quadros_config(None) == 5
    assert visao._qtd_quadros_config(99) == 6
    assert visao._qtd_quadros_config(1) == 2


def test_links_mantem_validacao_ssrf():
    import internet_alfred as web
    import v9_tools

    for url in ("http://127.0.0.1:8000/segredo", "http://localhost/x", "http://[::1]/x", "http://169.254.169.254/latest", "file:///etc/passwd"):
        ok, motivo, _ = web.validar_url_web(url)
        assert ok is False and motivo
        resposta = v9_tools.acessar_link_alfred(url)
        assert resposta.startswith("ERRO DE SEGURANÇA")
    ok, _, _ = web.validar_url_web("https://user:senha@example.com/")
    assert ok is False
