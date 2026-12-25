from __future__ import annotations

import hashlib
import io
import sys
import tarfile
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
for pasta in (ROOT, ROOT / "nucleo", ROOT / "servicos", ROOT / "interface", SCRIPTS):
    if str(pasta) not in sys.path:
        sys.path.insert(0, str(pasta))


def _tar_obscura(caminho: Path, entradas: list[tuple[str, bytes]]) -> None:
    with tarfile.open(caminho, "w:gz") as tf:
        for nome, dados in entradas:
            info = tarfile.TarInfo(nome)
            info.size = len(dados)
            info.mode = 0o644
            tf.addfile(info, io.BytesIO(dados))


def _zip_obscura(caminho: Path, entradas: list[tuple[str, bytes]]) -> None:
    with zipfile.ZipFile(caminho, "w") as zf:
        for nome, dados in entradas:
            zf.writestr(nome, dados)


def test_obscura_valida_ssrf_formato_e_binario_local(monkeypatch, tmp_path):
    import obscura_alfred as obs

    ok, _motivo, _url = obs.validar_url_web("http://127.0.0.1:8000/privado")
    assert ok is False
    assert "ERRO DE SEGURANÇA" in obs.navegar_com_obscura("http://127.0.0.1:8000/privado")
    assert "formato inválido" in obs.navegar_com_obscura("https://example.com", formato="pdf")

    falso = tmp_path / "obscura"
    falso.write_text("#!/bin/sh\n", encoding="utf-8")
    falso.chmod(0o755)
    monkeypatch.setenv("ALFRED_OBSCURA_BIN", str(falso))
    assert obs.localizar_executavel_obscura() == falso


def test_executar_comando_remove_bypass_privado_e_limita_saida(monkeypatch):
    import obscura_alfred as obs

    monkeypatch.setenv("OBSCURA_ALLOW_PRIVATE_NETWORK", "1")
    codigo = (
        "import os; print(os.environ.get('OBSCURA_ALLOW_PRIVATE_NETWORK', 'ausente'), "
        "os.environ.get('NO_COLOR', '0'))"
    )
    rc, out, _err, expirou = obs._executar_comando([sys.executable, "-c", codigo], 5)
    assert rc == 0 and expirou is False
    assert "ausente 1" in out

    rc, out, _err, expirou = obs._executar_comando(
        [sys.executable, "-c", "print('x' * 5000)"], 5, limite_bytes=100
    )
    assert rc == 0 and expirou is False
    assert "[saida limitada]" in out


def test_navegar_obscura_monta_comando_sem_bypass_e_trunca(monkeypatch):
    import obscura_alfred as obs

    monkeypatch.setattr(obs, "_validar_url_e_binario", lambda url: (True, "", url, Path("/fake/obscura")))
    monkeypatch.setattr(obs, "_sanitizar_externo", lambda texto: f"SAN({texto[:30]})")
    monkeypatch.setattr(obs, "_registrar_site", lambda _url: None)
    capturado: dict[str, object] = {}

    def fake_exec(args, timeout, limite_bytes=None):
        capturado["args"] = list(args)
        capturado["timeout"] = timeout
        return 0, "conteudo " + "x" * 300, "", False

    monkeypatch.setattr(obs, "_executar_comando", fake_exec)
    resultado = obs.navegar_com_obscura(
        "https://example.com/pagina",
        formato="text",
        max_chars=200,
        timeout=99,
        esperar_ate="networkidle0",
        seletor="article.main",
    )
    args = capturado["args"]
    assert args[:3] == ["/fake/obscura", "fetch", "https://example.com/pagina"]
    assert {"--dump=text", "--timeout=60", "--wait-until=networkidle0", "--selector=article.main", "--quiet"} <= set(args)
    assert not any("allow-private-network" in arg for arg in args)
    assert capturado["timeout"] == 70
    assert resultado.startswith("OBSCURA :: https://example.com/pagina (formato=text)")
    assert "SAN(" in resultado and "truncado em 200" in resultado

    assert "esperar_ate inválido" in obs.navegar_com_obscura("https://example.com", esperar_ate="talvez")
    assert "seletor CSS inválido" in obs.navegar_com_obscura("https://example.com", seletor="a\nb")


def test_avaliar_js_obscura_limites_sucesso_e_falhas(monkeypatch):
    import obscura_alfred as obs

    monkeypatch.setattr(obs, "_validar_url_e_binario", lambda url: (True, "", url, Path("/fake/obscura")))
    assert "vazia" in obs.avaliar_js_obscura("https://example.com", " ")
    assert "excede" in obs.avaliar_js_obscura("https://example.com", "x" * (obs.MAX_EXPRESSAO_JS + 1))
    assert "caractere inválido" in obs.avaliar_js_obscura("https://example.com", "a\x00b")

    capturado: dict[str, list[str]] = {}

    def fake_ok(args, timeout, limite_bytes=None):
        capturado["args"] = list(args)
        return 0, "valor-js", "", False

    monkeypatch.setattr(obs, "_executar_comando", fake_ok)
    monkeypatch.setattr(obs, "_sanitizar_externo", lambda texto: texto)
    monkeypatch.setattr(obs, "_registrar_site", lambda _url: None)
    resultado = obs.avaliar_js_obscura("https://example.com/pagina", "document.title")
    assert capturado["args"][:3] == ["/fake/obscura", "fetch", "https://example.com/pagina"]
    assert "--eval=document.title" in capturado["args"]
    assert not any("allow-private-network" in arg for arg in capturado["args"])
    assert "OBSCURA JS" in resultado and "valor-js" in resultado

    monkeypatch.setattr(obs, "_executar_comando", lambda *a, **k: (-9, "", "", True))
    assert "tempo limite" in obs.navegar_com_obscura("https://example.com/pagina")

    monkeypatch.setattr(obs, "_executar_comando", lambda *a, **k: (1, "", "falha <x>", False))
    monkeypatch.setattr(obs, "_sanitizar_externo", lambda texto: f"LIMPO:{texto}")
    falha = obs.navegar_com_obscura("https://example.com/pagina")
    assert "código 1" in falha and "LIMPO:falha" in falha


def test_status_obscura_sem_e_com_binario(monkeypatch):
    import obscura_alfred as obs

    monkeypatch.setattr(obs, "localizar_executavel_obscura", lambda: None)
    assert "não instalado" in obs.status_obscura()

    monkeypatch.setattr(obs, "localizar_executavel_obscura", lambda: Path("/fake/obscura"))
    monkeypatch.setattr(obs, "_executar_comando", lambda *a, **k: (0, "obscura 0.2.9\n", "", False))
    texto = obs.status_obscura()
    assert "obscura 0.2.9" in texto and "/fake/obscura" in texto

    monkeypatch.setattr(obs, "_executar_comando", lambda *a, **k: (2, "", "erro", False))
    assert "--version falhou" in obs.status_obscura()


def test_capturar_tela_obscura_valida_png_nome_e_colisao(monkeypatch, tmp_path):
    import obscura_alfred as obs

    pasta = tmp_path / "capturas"
    monkeypatch.setattr(obs, "PASTA_CAPTURAS", pasta)
    monkeypatch.setattr(obs, "_validar_url_e_binario", lambda url: (True, "", url, Path("/fake/obscura")))
    monkeypatch.setattr(obs, "_registrar_site", lambda _url: None)
    chamadas: list[list[str]] = []

    def fake_png(args, timeout, limite_bytes=None):
        chamadas.append(list(args))
        destino = Path(args[args.index("-s") + 1])
        destino.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 20)
        return 0, "", "", False

    monkeypatch.setattr(obs, "_executar_comando", fake_png)
    resultado = obs.capturar_tela_obscura("https://example.com/pagina", nome="../../evil")
    alvo = Path(resultado.split(" salva em ", 1)[1].split(" (", 1)[0])
    assert alvo.parent == pasta and alvo.name == "evil.png"
    assert alvo.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
    assert not any("allow-private-network" in arg for arg in chamadas[0])

    segundo = obs.capturar_tela_obscura("https://example.com/pagina", nome="../../evil")
    alvo2 = Path(segundo.split(" salva em ", 1)[1].split(" (", 1)[0])
    assert alvo2.name == "evil_2.png" and alvo2.exists()

    def fake_invalido(args, timeout, limite_bytes=None):
        Path(args[args.index("-s") + 1]).write_bytes(b"nao-e-png")
        return 0, "", "", False

    monkeypatch.setattr(obs, "_executar_comando", fake_invalido)
    assert "não é um PNG válido" in obs.capturar_tela_obscura("https://example.com/pagina", nome="bad")
    assert not (pasta / "bad.png").exists()

    def fake_falha(args, timeout, limite_bytes=None):
        Path(args[args.index("-s") + 1]).write_bytes(b"\x89PNG\r\n\x1a\n")
        return 1, "", "erro", False

    monkeypatch.setattr(obs, "_executar_comando", fake_falha)
    assert "falhou" in obs.capturar_tela_obscura("https://example.com/pagina", nome="fail")
    assert not (pasta / "fail.png").exists()


def test_obscura_registrada_em_ferramentas_governanca_contratos_e_selecao():
    import agente_contratos as ac
    import ferramentas_alfred as fa
    import seguranca_alfred as seg
    from multitarefa_alfred_2 import OrquestradorMultitarefaAlfred
    from registro_ferramentas_alfred import registrar_ferramentas_padrao
    from tool_registry import RiskLevel, ToolRegistry

    for nome in ("navegar_com_obscura", "avaliar_js_obscura", "capturar_tela_obscura", "status_obscura"):
        assert nome in fa.MAPA_FERRAMENTAS and callable(fa.MAPA_FERRAMENTAS[nome])
        assert nome in seg.RISCO_FERRAMENTAS
    assert seg.RISCO_FERRAMENTAS["status_obscura"] == seg.NivelRisco.SEGURO
    assert seg.RISCO_FERRAMENTAS["capturar_tela_obscura"] == seg.NivelRisco.MEDIO
    assert fa.precisa_ferramentas("use o obscura para renderizar a página")

    contrato = ac.contrato_ferramenta("navegar_com_obscura")
    assert contrato["custo"] == "rede" and contrato["timeout_s"] == 75
    assert ac.contrato_ferramenta("status_obscura")["custo"] == "baixo"
    assert OrquestradorMultitarefaAlfred.classificar_intencao("use o obscura headless nessa página") == "pesquisa"

    orq = object.__new__(OrquestradorMultitarefaAlfred)
    orq.tool_registry = ToolRegistry()
    registrar_ferramentas_padrao(orq.tool_registry)
    selecionadas = set(orq._selecionar_ferramentas("use o obscura headless para renderizar essa spa") or [])
    assert {
        "navegar_com_obscura",
        "avaliar_js_obscura",
        "capturar_tela_obscura",
        "status_obscura",
    } <= selecionadas
    assert orq.tool_registry.get("capturar_tela_obscura").risk == RiskLevel.CAUTION


def test_instalador_obscura_detecta_asset_e_nomes_seguros():
    from instalador_alfred import obscura as inst

    assert inst.detectar_asset("Linux", "x86_64") == "obscura-x86_64-linux.tar.gz"
    assert inst.detectar_asset("Linux", "aarch64") == "obscura-aarch64-linux.tar.gz"
    assert inst.detectar_asset("Darwin", "arm64") == "obscura-aarch64-macos.tar.gz"
    assert inst.detectar_asset("Windows", "AMD64") == "obscura-x86_64-windows.zip"
    assert inst.detectar_asset("Plan9", "x86_64") is None

    asset = "obscura-x86_64-linux.tar.gz"
    digest = "a" * 64
    sums = f"{digest}  {asset}\n{'b' * 64}  outro.tar.gz\n"
    assert inst._sha256_esperado(sums, asset) == digest
    assert inst._sha256_esperado(f"{digest} *{asset}\n", asset) == digest
    assert inst._sha256_esperado(sums, "ausente.tar.gz") == ""

    for nome in ("obscura", "obscura-worker", "obscura.exe", "libfoo.so.1", "foo.dll", "libx.dylib"):
        assert inst._nome_base_seguro(nome) == nome
    for nome in ("../evil", "/etc/passwd", r"C:\evil.exe", ".oculto", "script.sh", "notas.txt"):
        assert inst._nome_base_seguro(nome) is None


def test_instalador_obscura_extrai_tar_e_zip_com_seguranca(tmp_path):
    from instalador_alfred import obscura as inst

    tar_path = tmp_path / "pacote.tar.gz"
    _tar_obscura(
        tar_path,
        [
            ("obscura", b"main"),
            ("bin/obscura-worker", b"worker"),
            ("lib/libfoo.so.1", b"so"),
            ("../evil", b"malicioso"),
            ("script.sh", b"nao permitido"),
        ],
    )
    extraidos = inst._extrair_arquivos(tar_path, tmp_path / "tar_out", "pacote.tar.gz")
    assert set(extraidos) == {"obscura", "obscura-worker", "libfoo.so.1"}
    assert (tmp_path / "tar_out" / "obscura").read_bytes() == b"main"
    assert not (tmp_path / "evil").exists()

    zip_path = tmp_path / "pacote.zip"
    _zip_obscura(
        zip_path,
        [
            ("bin/obscura.exe", b"exe"),
            ("bin/obscura.dll", b"dll"),
            ("../evil.exe", b"malicioso"),
            ("notas.txt", b"ignorar"),
        ],
    )
    extraidos_zip = inst._extrair_arquivos(zip_path, tmp_path / "zip_out", "pacote.zip")
    assert set(extraidos_zip) == {"obscura.exe", "obscura.dll"}
    assert not (tmp_path / "evil.exe").exists()

    vazio = tmp_path / "sem_main.zip"
    _zip_obscura(vazio, [("notas.txt", b"nada")])
    with pytest.raises(RuntimeError, match="executável principal"):
        inst._extrair_arquivos(vazio, tmp_path / "vazio_out", "sem_main.zip")


def test_instalar_obscura_verifica_sha256_e_reaproveita_existente(tmp_path, monkeypatch):
    from instalador_alfred import obscura as inst

    asset = inst.detectar_asset("Linux", "x86_64")
    pacote = tmp_path / "obscura-asset.tar.gz"
    _tar_obscura(pacote, [("obscura", b"main"), ("obscura-worker", b"worker")])
    digest = hashlib.sha256(pacote.read_bytes()).hexdigest()

    monkeypatch.setattr(inst, "_baixar_texto", lambda url, limite_bytes=None: f"{digest}  {asset}\n")
    monkeypatch.setattr(
        inst,
        "_baixar_arquivo",
        lambda url, destino, limite_bytes: Path(destino).write_bytes(pacote.read_bytes()),
    )
    monkeypatch.setattr(inst, "_verificar_executavel", lambda caminho: (True, "obscura 0.2.9"))

    raiz = tmp_path / "root"
    ok, msg = inst.instalar_obscura(raiz, sistema="Linux", maquina="x86_64", usar_path=False)
    assert ok is True and "instalado" in msg
    destino = inst.pasta_destino(raiz)
    assert (destino / "obscura").is_file() and (destino / "obscura-worker").is_file()

    raiz_bad = tmp_path / "root_bad"
    monkeypatch.setattr(inst, "_baixar_texto", lambda url, limite_bytes=None: f"{'0' * 64}  {asset}\n")
    monkeypatch.setattr(inst, "_baixar_arquivo", lambda url, destino, limite_bytes: Path(destino).write_bytes(b"x"))
    ok_bad, msg_bad = inst.instalar_obscura(raiz_bad, sistema="Linux", maquina="x86_64", usar_path=False)
    assert ok_bad is False and "SHA-256" in msg_bad

    raiz_existente = tmp_path / "root_existente"
    pasta_existente = inst.pasta_destino(raiz_existente)
    pasta_existente.mkdir(parents=True)
    binario = pasta_existente / "obscura"
    binario.write_bytes(b"#!/bin/sh\n")
    binario.chmod(0o755)
    monkeypatch.setattr(inst, "_baixar_texto", lambda *a, **k: (_ for _ in ()).throw(AssertionError("nao deve baixar")))
    monkeypatch.setattr(inst, "_verificar_executavel", lambda caminho: (True, "obscura 0.2.9"))
    ok_existente, msg_existente = inst.instalar_obscura(
        raiz_existente, sistema="Linux", maquina="x86_64", usar_path=False
    )
    assert ok_existente is True and "já instalado" in msg_existente

    raiz_path = tmp_path / "root_path"
    monkeypatch.setattr(inst.shutil, "which", lambda _nome: "/usr/bin/obscura")
    ok_path, msg_path = inst.instalar_obscura(raiz_path, sistema="Plan9", maquina="x", usar_path=True)
    assert ok_path is True and "PATH" in msg_path

    ok_ruim, msg_ruim = inst.instalar_obscura(tmp_path / "root_ruim", sistema="Plan9", maquina="x", usar_path=False)
    assert ok_ruim is False and "não possui binário oficial" in msg_ruim


def test_dependencias_obscura_cli_e_tutorial(tmp_path, monkeypatch):
    from instalador_alfred import cli, dependencias, tutorial

    monkeypatch.setattr(dependencias, "criar_venv", lambda root: tmp_path / "python")
    monkeypatch.setattr(dependencias, "instalar_requirements", lambda root, venv: None)
    monkeypatch.setattr(dependencias, "baixar_modelo_wakeword", lambda *a, **k: (True, "wake ok"))
    monkeypatch.setattr(dependencias, "instalar_obscura", lambda root: (True, "obscura ok"))

    resultado = dependencias.instalar_dependencias(tmp_path)
    assert resultado["ok"] is True and resultado["obscura"] is True
    assert any("Obscura:" in msg for msg in resultado["mensagens"])

    sem = dependencias.instalar_dependencias(tmp_path, baixar_wakeword=False, baixar_obscura=False)
    assert sem["obscura"] is False
    assert not any("Obscura:" in msg for msg in sem["mensagens"])

    parser = cli.criar_parser()
    assert parser.parse_args([]).sem_obscura is False
    assert parser.parse_args(["--sem-obscura"]).sem_obscura is True
    texto = tutorial.texto_tutorial()
    assert "Obscura" in texto and "--sem-obscura" in texto
