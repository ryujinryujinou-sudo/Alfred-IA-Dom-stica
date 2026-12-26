from __future__ import annotations

import base64
import io
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for pasta in (ROOT, ROOT / "nucleo", ROOT / "servicos", ROOT / "interface", ROOT / "servidor"):
    if str(pasta) not in sys.path:
        sys.path.insert(0, str(pasta))


def _isolar_usuarios(tmp_path, monkeypatch):
    import usuarios_alfred as users
    import personalidade
    import sessao_desktop_alfred as sdesk

    pasta = tmp_path / "usuarios"
    pasta.mkdir()
    monkeypatch.setattr(users, "PASTA_USUARIOS", pasta)
    monkeypatch.setattr(users, "ARQUIVO_USUARIOS", pasta / "usuarios.json")
    personalidade.limpar_cache_personalidade()
    return users, sdesk, pasta


def test_processar_avatar_arquivo_aceita_formatos_grandes_transparencia_e_limita_tamanho(tmp_path):
    import avatar_alfred as av
    import usuarios_alfred as users
    from PIL import Image

    png = tmp_path / "transparente.png"
    img = Image.new("RGBA", (420, 220), (0, 0, 0, 0))
    for x in range(210, 420):
        for y in range(110):
            img.putpixel((x, y), (220, 30, 30, 255))
    img.save(png)

    data = av.processar_avatar_arquivo(str(png))
    assert data.startswith("data:image/jpeg;base64,")
    assert len(data) <= 350_000
    assert users.validar_avatar(data) == data
    decodificada = Image.open(io.BytesIO(base64.b64decode(data.split(",", 1)[1])))
    assert decodificada.size == (256, 256)
    assert decodificada.mode == "RGB"

    exif = tmp_path / "exif.jpg"
    grande = Image.new("RGB", (1800, 1200), (20, 80, 140))
    for x in range(0, 1800, 7):
        for y in range(0, 1200, 11):
            grande.putpixel((x, y), ((x * 3) % 255, (y * 5) % 255, (x + y) % 255))
    info = Image.Exif()
    info[274] = 6
    grande.save(exif, quality=92, exif=info)
    data_exif = av.processar_avatar_arquivo(str(exif))
    assert data_exif.startswith("data:image/jpeg;base64,")
    assert len(data_exif) <= 350_000
    assert Image.open(io.BytesIO(base64.b64decode(data_exif.split(",", 1)[1]))).size == (256, 256)

    invalido = tmp_path / "foto.bin"
    invalido.write_bytes(b"nao e imagem")
    with pytest.raises(ValueError):
        av.processar_avatar_arquivo(str(invalido))


def test_site_web_salva_avatar_automaticamente_e_aceita_novos_formatos():
    html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    for trecho in (
        "atualizarAvatarNaInterface",
        "selecionarAvatarPerfil",
        "createImageBitmap",
        "imageOrientation",
        'accept="image/png,image/jpeg,image/webp,image/gif,image/avif,image/heic,image/heif"',
        "Salvando foto de perfil...",
        "Foto de perfil atualizada e salva.",
        'body: JSON.stringify({avatar: dataUrl})',
    ):
        assert trecho in html, trecho


def _sem_sobreposicao_grid(frame) -> None:
    ocupados: dict[tuple[int, int], str] = {}
    for filho in frame.winfo_children():
        info = filho.grid_info()
        if not info:
            continue
        linha = int(info.get("row", 0))
        coluna = int(info.get("column", 0))
        linhas = int(info.get("rowspan", 1) or 1)
        colunas = int(info.get("columnspan", 1) or 1)
        for r in range(linha, linha + linhas):
            for c in range(coluna, coluna + colunas):
                chave = (r, c)
                assert chave not in ocupados, f"sobreposição no grid {chave}: {ocupados[chave]} x {filho}"
                ocupados[chave] = str(filho)


def test_tela_login_desktop_sem_widgets_sobrepostos_e_botoes_alinhados(tmp_path, monkeypatch):
    if not os.environ.get("DISPLAY"):
        pytest.skip("DISPLAY ausente para smoke test da GUI desktop")
    users, sdesk, _pasta = _isolar_usuarios(tmp_path, monkeypatch)
    import alfred

    monkeypatch.setattr(alfred.AlfredApp, "_boot_servicos_background", lambda self: None)
    try:
        app = alfred.AlfredApp()
    except Exception as exc:
        pytest.skip(f"Tk/CustomTkinter indisponível: {exc}")
    try:
        app.update()
        ov = app._login_overlay
        assert ov is not None
        _sem_sobreposicao_grid(ov.frame_login)
        botoes = ov.btn_entrar.master
        visiveis = [w for w in botoes.winfo_children() if w.winfo_ismapped()]
        assert len(visiveis) == 2
        app.update_idletasks()
        larguras = [w.winfo_width() for w in visiveis]
        assert max(larguras) - min(larguras) <= 8

        ov._toggle_cadastro(True)
        app.update()
        _sem_sobreposicao_grid(ov.frame_cadastro)
        app.update_idletasks()
        assert ov.entry_cad_usuario.winfo_rooty() < ov.entry_cad_senha.winfo_rooty()
        assert ov.entry_cad_usuario.cget("placeholder_text")
        assert ov.entry_cad_nome.cget("placeholder_text")
    finally:
        try:
            app._encerrar_aplicacao()
        except Exception:
            try:
                app.destroy()
            except Exception:
                pass


def test_desktop_importar_foto_salva_automaticamente_e_mantem_edicao_pendente(tmp_path, monkeypatch):
    if not os.environ.get("DISPLAY"):
        pytest.skip("DISPLAY ausente para smoke test da GUI desktop")
    users, sdesk, _pasta = _isolar_usuarios(tmp_path, monkeypatch)
    from PIL import Image
    import alfred
    import config_perfil_alfred as cpa

    foto = tmp_path / "perfil.jpg"
    Image.new("RGB", (640, 480), (40, 180, 90)).save(foto, quality=95)
    criado = users.criar_usuario("perfil_foto", "senha123", "Perfil Foto")
    users.marcar_tour_concluido(criado["id"])
    sessao = sdesk.autenticar_e_entrar("perfil_foto", "senha123")

    monkeypatch.setattr(alfred.AlfredApp, "_boot_servicos_background", lambda self: None)
    try:
        app = alfred.AlfredApp()
    except Exception as exc:
        pytest.skip(f"Tk/CustomTkinter indisponível: {exc}")
    try:
        app.update()
        app._aplicar_sessao(sessao)
        app.update()
        app.trocar_aba("perfil")
        app.update()
        tela = app.telas["perfil"]
        secao = tela.secao_perfil
        secao.entry_nome.delete(0, "end")
        secao.entry_nome.insert(0, "Edição ainda não salva")
        monkeypatch.setattr(cpa.filedialog, "askopenfilename", lambda **kwargs: str(foto))

        secao._selecionar_foto()
        app.update()

        salvo = users.obter_usuario(criado["id"])
        assert salvo is not None and salvo["avatar"].startswith("data:image/jpeg;base64,")
        assert app.usuario_atual["avatar"] == salvo["avatar"]
        assert secao._avatar_mudou is False
        assert secao.lbl_perfil_status.cget("text") == "Foto de perfil atualizada e salva."
        assert secao.entry_nome.get() == "Edição ainda não salva"
        contas = {c["user_id"]: c for c in sdesk.listar_contas_salvas()}
        assert contas[criado["id"]]["avatar"] == salvo["avatar"]
        assert app._img_sidebar_usuario is not None

        relogin = sdesk.autenticar_e_entrar("perfil_foto", "senha123")
        assert relogin["usuario"]["avatar"] == salvo["avatar"]
    finally:
        try:
            app._encerrar_aplicacao()
        except Exception:
            try:
                app.destroy()
            except Exception:
                pass
