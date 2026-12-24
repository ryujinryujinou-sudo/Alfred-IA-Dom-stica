from __future__ import annotations

import json
import time
from datetime import datetime

import pytest


def test_rotina_aprende_apps_sites_sem_conteudo_sensivel_e_por_usuario():
    import configuracoes_alfred as cfg
    import rotina_alfred as rotina

    cfg.salvar_configuracoes(rotina_monitoramento=True, usar_rotina_no_prompt=True)
    assert rotina.registrar_uso_app("Firefox", "u1") is True
    assert rotina.registrar_uso_app("Firefox", "u1") is True
    assert rotina.registrar_uso_app("Terminal", "u1") is True
    assert rotina.registrar_uso_site("https://www.Exemplo.com/nota?token=segredo#parte", "u1") is True
    assert rotina.registrar_uso_site("sub.exemplo.org/caminho", "u1") is True
    assert rotina.registrar_uso_site("javascript:alert(1)", "u1") is False
    assert rotina.registrar_uso_site("http://localhost/segredo", "u2") is True
    assert rotina.registrar_uso("tipo_invalido", "x", "u1") is False
    assert rotina.registrar_uso_app("Firefox", "") is False

    bruto = rotina.caminho_rotina().read_text(encoding="utf-8")
    assert "token=segredo" not in bruto
    assert "caminho" not in bruto
    assert "segredo" not in bruto
    assert "javascript" not in bruto

    dados = rotina.analisar_rotina("u1", dias=7)
    assert dados["ok"] is True
    assert dados["total_eventos"] == 5
    apps = {a["nome"]: a["usos"] for a in dados["apps"]}
    sites = {s["nome"]: s["usos"] for s in dados["sites"]}
    assert apps["Firefox"] == 2 and apps["Terminal"] == 1
    assert sites["exemplo.com"] == 1 and sites["sub.exemplo.org"] == 1
    assert "Firefox" in dados["resumo"] and "exemplo.com" in dados["resumo"]
    assert dados["periodo_mais_ativo"]

    contexto = rotina.contexto_rotina_para_prompt("u1")
    assert "Firefox" in contexto and "exemplo.com" in contexto
    assert "segredo" not in contexto and "localhost" not in contexto
    assert rotina.analisar_rotina("u2")["total_eventos"] == 1
    assert rotina.analisar_rotina("u3")["total_eventos"] == 0

    cfg.salvar_configuracoes(usar_rotina_no_prompt=False)
    assert rotina.contexto_rotina_para_prompt("u1") == ""
    cfg.salvar_configuracoes(usar_rotina_no_prompt=True, rotina_monitoramento=False)
    assert rotina.registrar_uso_app("NovoApp", "u1") is False
    assert rotina.contexto_rotina_para_prompt("u1") == ""

    cfg.salvar_configuracoes(rotina_monitoramento=True)
    assert rotina.limpar_rotina("u1") >= 4
    assert rotina.analisar_rotina("u1")["total_eventos"] == 0


def test_calendario_crud_ics_dedup_exportacao_e_privacidade():
    import calendario_alfred as cal

    hoje = datetime.now().strftime("%Y-%m-%d")
    ev = cal.adicionar_evento("Reunião de teste", hoje, descricao="validar calendário", local="Sala 1", usuario_id="u1")
    assert ev["titulo"] == "Reunião de teste"
    assert ev["dia_inteiro"] is True
    assert cal.adicionar_evento("Outro", "2030-01-02T10:00:00", usuario_id="u2")["inicio"] > 0
    with pytest.raises(ValueError):
        cal.adicionar_evento("   ", hoje, usuario_id="u1")

    resumo = cal.resumo_eventos("u1", periodo="hoje")
    assert resumo["ok"] is True and resumo["total"] == 1
    assert "Reunião de teste" in resumo["resumo"]
    assert "Outro" not in resumo["resumo"]
    assert len(cal.listar_eventos("u1", inicio=time.time() - 86400, fim=time.time() + 86400)) == 1
    assert len(cal.listar_eventos("u2")) == 1

    ics = cal.exportar_ics("u1")
    assert "BEGIN:VCALENDAR" in ics and "SUMMARY:Reunião de teste" in ics
    assert "Outro" not in ics

    caminho = cal.caminho_calendario().with_name("entrada.ics")
    caminho.write_text(
        "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\nUID:abc-123\r\n"
        "DTSTART:20300102T100000\r\nDTEND:20300102T110000\r\n"
        "SUMMARY:Evento ICS teste\r\nDESCRIPTION:Linha 1\\nLinha 2\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n",
        encoding="utf-8",
    )
    imp = cal.importar_ics(caminho, usuario_id="u3")
    assert imp["ok"] is True and imp["importados"] == 1
    dup = cal.importar_ics(caminho, usuario_id="u3")
    assert dup["ok"] is True and dup["importados"] == 0 and dup["pulados"] == 1
    eventos_u3 = cal.listar_eventos("u3")
    assert len(eventos_u3) == 1 and eventos_u3[0]["titulo"] == "Evento ICS teste"
    assert eventos_u3[0]["origem"] == "ics"

    assert cal.limpar_eventos("u1") == 1
    assert cal.listar_eventos("u1") == []
    assert len(cal.listar_eventos("u2")) == 1


def test_calendario_ssrf_bloqueia_fonte_local_e_arquivo_invalido(tmp_path):
    import calendario_alfred as cal
    import configuracoes_alfred as cfg

    cfg.salvar_configuracoes(
        calendario_fontes_ics=[
            "http://127.0.0.1:8000/calendario.ics",
            "http://169.254.169.254/latest/meta-data",
            str(tmp_path / "nao_existe.ics"),
        ]
    )
    res = cal.importar_fontes_configuradas("u1")
    assert res["ok"] is False
    assert res["importados"] == 0
    assert len(res["erros"]) == 3
    texto = " ".join(res["erros"]).lower()
    assert "segurança" in texto or "ssrf" in texto or "bloqueado" in texto
    assert "127.0.0.1" in texto and "169.254.169.254" in texto
    assert cal.listar_eventos("u1") == []
