import io
import sys
import threading
import time
import types
import wave
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / "nucleo", ROOT / "servicos", ROOT / "interface"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import caminhos_alfred


def _wav(segundos: float = 0.3, rate: int = 16000, freq: float = 440.0) -> bytes:
    n = max(1, int(segundos * rate))
    t = np.linspace(0, segundos, n, endpoint=False)
    s = (0.4 * np.sin(2 * np.pi * freq * t) * 32767).astype(np.int16)
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(s.tobytes())
    return out.getvalue()


# --------------------------------------------------------------------------- #
# Sprites contextuais
# --------------------------------------------------------------------------- #


def test_sprites_oficiais_existem_e_carregam():
    from voz_sprites_alfred import SPRITES, carregar_sprites
    for nome in SPRITES:
        caminho = ROOT / "recursos" / "sprites_alfred" / f"{nome}.png"
        assert caminho.exists(), f"sprite ausente: {caminho}"
    sprites = carregar_sprites(280)
    assert set(sprites) == set(SPRITES)
    for img in sprites.values():
        assert img.size == (280, 280)
        assert img.mode == "RGBA"


@pytest.mark.parametrize(
    "texto,esperado",
    [
        ("Olá, Alfred! Bom dia.", "neutral"),
        ("Bem-vindo ao NETRUNNER OS, fique à vontade.", "welcome"),
        ("Qual é a capital do Brasil?", "pondering"),
        ("Isso é um absurdo inaceitável! Pare agora!", "furious"),
        ("Haha, que piada engraçada!", "laughing"),
        ("Vou ajustar o arquivo de configuração do sistema agora.", "adjusting"),
        ("Uau! Incrível! Não acredito nisso!", "shocked"),
        ("Primeiro passo: o sistema funciona assim, porque cada módulo explica o processo.", "talking"),
    ],
)
def test_classificador_emocao_por_contexto(texto, esperado):
    from voz_sprites_alfred import classificar_emocao
    assert classificar_emocao(texto, energia=0.6, taxa=2.6) == esperado


def test_classificador_usa_energia_e_ritmo():
    from voz_sprites_alfred import classificar_emocao
    # Frase sem palavras-chave com muita energia vira fala enfática (talking).
    assert classificar_emocao("Hoje faz sol.", energia=0.95, taxa=3.0) == "talking"
    # Pergunta longa falada muito devagar reforça ponderação.
    assert classificar_emocao("Como exatamente isso deveria funcionar?", energia=0.2, taxa=1.0) == "pondering"
    # Grito em caixa alta com exclamação vira shocked.
    assert classificar_emocao("ISSO E MUITO PERIGOSO!", energia=0.8, taxa=3.0) in {"shocked", "furious"}


def test_sprite_para_fala_transicoes_de_cadencia():
    from voz_sprites_alfred import sprite_para_fala
    assert sprite_para_fala("furious", 0.05, 0.5) == "neutral"
    assert sprite_para_fala("pondering", 0.05, 0.5) == "pondering"
    assert sprite_para_fala("neutral", 0.7, 0.5) == "talking"
    assert sprite_para_fala("talking", 0.95, 0.4) == "shocked"
    assert sprite_para_fala("talking", 0.5, 0.4) == "talking"


# --------------------------------------------------------------------------- #
# Áudio: envelope e reprodução com callbacks
# --------------------------------------------------------------------------- #


def test_analisar_envelope_wav():
    from voz_alfred import AlfredVoice
    wav = _wav(0.4)
    duracao, env = AlfredVoice.analisar_envelope_wav(wav)
    assert 0.35 <= duracao <= 0.45
    assert len(env) >= 3
    assert max(env) == pytest.approx(1.0, abs=0.05)
    assert all(0.0 <= v <= 1.0 for v in env)
    assert AlfredVoice.analisar_envelope_wav(b"") == (0.0, [])


def test_reproduzir_audio_callback_e_cancelamento(monkeypatch):
    from voz_alfred import AlfredVoice
    chamadas = []
    fake_sd = types.SimpleNamespace(
        play=lambda *a, **k: chamadas.append("play"),
        wait=lambda: chamadas.append("wait"),
        stop=lambda: chamadas.append("stop"),
    )
    monkeypatch.setitem(sys.modules, "sounddevice", fake_sd)
    voz = AlfredVoice()
    wav = _wav(0.12)
    progresso = []
    voz.reproduzir_audio(wav, bloquear=True, ao_progredir=lambda e, p: progresso.append((e, p)))
    assert chamadas[0] == "play"
    assert progresso and progresso[-1][1] == pytest.approx(1.0, abs=0.05)
    assert all(0.0 <= e <= 1.0 and 0.0 <= p <= 1.0 for e, p in progresso)

    chamadas.clear()
    progresso.clear()
    estado = {"n": 0}

    def cancelar():
        estado["n"] += 1
        return estado["n"] >= 1

    voz.reproduzir_audio(wav, bloquear=True, ao_progredir=lambda e, p: progresso.append((e, p)), cancelar=cancelar)
    assert "stop" in chamadas
    assert len(progresso) <= 6


# --------------------------------------------------------------------------- #
# Fala por frases no alfred.py
# --------------------------------------------------------------------------- #


def test_falar_resposta_voz_streaming_e_sprites():
    import alfred
    from voz_alfred import AlfredVoice

    wav = _wav(2.0)

    class FakeEngine:
        def __init__(self):
            self.frases = []

        def dividir_texto_tts(self, texto):
            return [
                "Bem-vindo ao NETRUNNER OS, fique à vontade.",
                "Isso é inaceitável! Pare agora!",
                "Qual é a próxima etapa?",
            ]

        def sintetizar(self, frase):
            self.frases.append(frase)
            return wav

        def analisar_envelope_wav(self, audio):
            return AlfredVoice.analisar_envelope_wav(audio)

        def reproduzir_audio(self, audio, bloquear=True, ao_progredir=None, cancelar=None):
            if ao_progredir:
                ao_progredir(0.75, 0.5)

    class FakeOverlay:
        def __init__(self):
            self.eventos = []

        def iniciar_fala(self, total):
            self.eventos.append(("iniciar", total))

        def atualizar_fala(self, **kwargs):
            self.eventos.append(("atualizar", kwargs))

        def encerrar_fala(self):
            self.eventos.append(("encerrar",))

    class FakeApp:
        def _registrar_metrica_voz(self, *args, **kwargs):
            pass

    engine = FakeEngine()
    overlay = FakeOverlay()
    alfred.AlfredApp._falar_resposta_voz(FakeApp(), engine, overlay, "resposta", threading.Event())
    assert len(engine.frases) == 3
    assert overlay.eventos[0] == ("iniciar", 3)
    assert overlay.eventos[-1] == ("encerrar",)
    emocoes = [
        item[1].get("emocao")
        for item in overlay.eventos
        if item[0] == "atualizar" and item[1].get("emocao")
    ]
    assert emocoes == ["welcome", "furious", "pondering"]
    assert any(
        item[0] == "atualizar" and item[1].get("progresso") == 0.5
        for item in overlay.eventos
    )


def test_falar_resposta_voz_respeita_stop():
    import alfred

    class FakeEngine:
        def dividir_texto_tts(self, texto):
            return ["a", "b"]

        def sintetizar(self, frase):
            raise AssertionError("não deveria sintetizar com stop ativo")

    class FakeOverlay:
        def __init__(self):
            self.eventos = []

        def iniciar_fala(self, total):
            self.eventos.append("iniciar")

        def atualizar_fala(self, **kwargs):
            self.eventos.append("atualizar")

        def encerrar_fala(self):
            self.eventos.append("encerrar")

    class FakeApp:
        def _registrar_metrica_voz(self, *args, **kwargs):
            pass

    stop = threading.Event()
    stop.set()
    overlay = FakeOverlay()
    alfred.AlfredApp._falar_resposta_voz(FakeApp(), FakeEngine(), overlay, "resposta", stop)
    assert overlay.eventos == ["iniciar", "encerrar"]


# --------------------------------------------------------------------------- #
# Recursos/background pausam durante o Voice Link
# --------------------------------------------------------------------------- #


def test_voice_link_flag_e_pausa_curiosidade(monkeypatch, tmp_path):
    import recursos_alfred
    from curiosidade_alfred import MotorCuriosidadeAlfred
    import tempo_alfred

    monkeypatch.setattr(caminhos_alfred, "PASTA_RUNTIME", tmp_path)
    assert recursos_alfred.voice_link_ativo() is False
    (tmp_path / "voice_active.flag").write_text(str(__import__("os").getpid()), encoding="utf-8")
    assert recursos_alfred.voice_link_ativo() is True
    assert tempo_alfred.GerenciadorPrazosBackground._voice_link_ativo() is True

    chamado = {"estudo": 0}
    import curiosidade_alfred
    monkeypatch.setattr(curiosidade_alfred, "_voice_link_ativo", lambda: True)
    monkeypatch.setattr(curiosidade_alfred, "realizar_estudo_autonomo", lambda tema: chamado.__setitem__("estudo", chamado["estudo"] + 1) or "ok")
    motor = MotorCuriosidadeAlfred(is_busy_fn=lambda: False)
    motor._executar_ciclo_seguro()
    assert chamado["estudo"] == 0

    (tmp_path / "voice_active.flag").write_text("99999999", encoding="utf-8")
    assert recursos_alfred.voice_link_ativo() is False
    assert not (tmp_path / "voice_active.flag").exists()


# --------------------------------------------------------------------------- #
# Patch, rollback, verificação e índice
# --------------------------------------------------------------------------- #


def _patch_env(tmp_path, monkeypatch):
    import ferramentas_alfred as fa
    import indice_projeto_alfred as idx
    raiz = tmp_path.resolve()
    monkeypatch.setattr(fa, "_RAIZ_USUARIO", raiz)
    monkeypatch.setattr(fa, "_raizes_escrita_permitidas", lambda: [raiz])
    monkeypatch.setattr(fa, "_patch_history_path", lambda: str(tmp_path / "patch_history.json"))
    monkeypatch.setattr(fa, "BACKUP_DIR", str(tmp_path / "backups"))
    monkeypatch.setattr(idx, "DB_INDICE", tmp_path / "indice.db")
    return fa


def _arquivo_teste(tmp_path: Path):
    f = tmp_path / "mod_teste.py"
    f.write_text('def hello():\n    return "oi"\n', encoding="utf-8")
    return f


def test_patch_preview_apply_revert(tmp_path, monkeypatch):
    fa = _patch_env(tmp_path, monkeypatch)

    f = _arquivo_teste(tmp_path)
    patch = (
        "--- a/mod_teste.py\n+++ b/mod_teste.py\n"
        "@@ -1,2 +1,3 @@\n"
        " def hello():\n"
        '-    return "oi"\n'
        '+    return "ola"\n'
        "+# fim\n"
    )
    preview = fa.previsualizar_patch(str(f), patch)
    assert "Nada foi gravado" in preview and 'return "ola"' in preview
    assert f.read_text(encoding="utf-8") == 'def hello():\n    return "oi"\n'

    res = fa.aplicar_patch(str(f), patch, "teste")
    assert "Patch aplicado" in res and "id=" in res
    assert f.read_text(encoding="utf-8") == 'def hello():\n    return "ola"\n# fim\n'
    pid = res.split("id=")[1].split(")")[0]

    rev = fa.reverter_patch(patch_id=pid)
    assert "revertido" in rev
    assert f.read_text(encoding="utf-8") == 'def hello():\n    return "oi"\n'


def test_patch_invalido_nao_altera(tmp_path, monkeypatch):
    fa = _patch_env(tmp_path, monkeypatch)

    f = _arquivo_teste(tmp_path)
    patch = "@@ -1,2 +1,2 @@\n def hello():\n-    return \"outro\"\n+    return \"x\"\n"
    res = fa.aplicar_patch(str(f), patch)
    assert res.startswith("ERRO")
    assert f.read_text(encoding="utf-8") == 'def hello():\n    return "oi"\n'


def test_verificar_projeto_detecta_erro(tmp_path, monkeypatch):
    import ferramentas_alfred as fa

    raiz = tmp_path.resolve()
    monkeypatch.setattr(fa, "_RAIZ_USUARIO", raiz)
    monkeypatch.setattr(fa, "_raizes_escrita_permitidas", lambda: [raiz])
    (tmp_path / "ok.py").write_text("x = 1\n", encoding="utf-8")
    assert "nenhum erro" in fa.verificar_projeto(str(tmp_path))
    (tmp_path / "ruim.py").write_text("def x(:\n", encoding="utf-8")
    res = fa.verificar_projeto(str(tmp_path))
    assert "1 erro" in res and "ruim.py" in res


def test_indice_projeto_fts5_busca_simbolo(tmp_path, monkeypatch):
    import indice_projeto_alfred as idx

    db = tmp_path / "indice.db"
    monkeypatch.setattr(idx, "DB_INDICE", db)
    (tmp_path / "alpha.py").write_text(
        'def calcular_rota_otima(pontos):\n    """Calcula rota ótima entre pontos."""\n    return pontos\n',
        encoding="utf-8",
    )
    res = idx.indexar_projeto(str(tmp_path), forcar=True)
    assert "1 indexado" in res
    busca = idx.buscar_no_indice("calcular_rota_otima")
    assert "alpha.py" in busca and "simbolo" in busca
    busca2 = idx.buscar_no_indice("otima")
    assert "alpha.py" in busca2
    stats = idx.status_indice()
    assert "1 arquivo" in stats and "símbolo" in stats


# --------------------------------------------------------------------------- #
# Relatórios e ações desktop
# --------------------------------------------------------------------------- #


def test_salvar_relatorio_pesquisa_com_fontes(tmp_path, monkeypatch):
    from pesquisa_web_alfred import salvar_relatorio_pesquisa

    monkeypatch.setenv("ALFRED_RELATORIOS_DIR", str(tmp_path))
    caminho = Path(salvar_relatorio_pesquisa(
        "Energia Solar",
        "## Conceitos\nFotovoltaico converte luz em eletricidade.",
        ["https://exemplo.org/a", "https://exemplo.org/a", "https://exemplo.org/b"],
    ))
    assert caminho.exists() and caminho.suffix == ".md"
    texto = caminho.read_text(encoding="utf-8")
    assert "# Relatório de Pesquisa: Energia Solar" in texto
    assert "https://exemplo.org/a" in texto and "https://exemplo.org/b" in texto
    assert texto.count("https://exemplo.org/a") == 1


def test_resolver_modelo_estudo_nao_usa_modelo_ausente(monkeypatch):
    import pesquisa_web_alfred as pw

    monkeypatch.setattr(pw, "_MODELO_ESTUDO", "")
    modelo = pw.resolver_modelo_estudo()
    assert modelo and modelo != "qwen2.5:3b"


def test_controlar_volume_valida_acoes(monkeypatch):
    from acoes_desktop_alfred import controlar_volume

    assert controlar_volume("acao_inexistente").startswith("ERRO")
    assert controlar_volume("definir", 150).startswith("ERRO")

    chamadas = []

    def fake_exec(args, timeout=6):
        chamadas.append(list(args))
        if "get-volume" in args:
            return True, "Volume: 0.40"
        return True, ""

    monkeypatch.setattr("acoes_desktop_alfred._executar", fake_exec)
    monkeypatch.setattr("acoes_desktop_alfred.shutil.which", lambda nome: "/usr/bin/" + nome if nome == "wpctl" else None)
    assert "Volume: 40%" in controlar_volume("estado")
    res = controlar_volume("aumentar", 10)
    assert "aumentado" in res and chamadas[-2][-1] == "10%+"
    res = controlar_volume("definir", 25)
    assert chamadas[-2][-1] == "0.25"
    res = controlar_volume("mudo")
    assert chamadas[-2][-1] == "toggle"


def test_ferramentas_novas_registradas_e_classificadas():
    import ferramentas_alfred as fa
    from seguranca_alfred import RISCO_FERRAMENTAS
    from tool_registry import ToolRegistry

    novas = {
        "aplicar_patch", "previsualizar_patch", "reverter_patch", "verificar_projeto",
        "indexar_projeto", "buscar_no_indice", "status_indice",
        "listar_aplicativos_sistema", "abrir_aplicativo_sistema", "abrir_url_sistema",
        "controlar_volume", "capturar_tela", "salvar_relatorio_pesquisa",
    }
    assert novas <= set(fa.MAPA_FERRAMENTAS)
    assert novas <= set(RISCO_FERRAMENTAS)
    reg = ToolRegistry(fa.MAPA_FERRAMENTAS)
    schemas = reg.ollama_tools(sorted(novas))
    assert {s["function"]["name"] for s in schemas} == novas
    assert fa.precisa_ferramentas("onde esta a funcao calcular_rota")
    assert fa.precisa_ferramentas("reverta o ultimo patch")
