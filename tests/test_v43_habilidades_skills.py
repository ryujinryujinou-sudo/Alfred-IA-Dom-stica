from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for pasta in (ROOT, ROOT / "nucleo", ROOT / "servicos"):
    if str(pasta) not in sys.path:
        sys.path.insert(0, str(pasta))


def test_habilidades_adaptadas_tem_metadados_e_licencas():
    import habilidades_alfred as hab

    itens = hab.listar_habilidades()
    assert [h["id"] for h in itens] == ["ponytail", "revisao_senior", "unslop"]
    por_id = {h["id"]: h for h in itens}
    assert por_id["ponytail"]["licenca"] == "MIT"
    assert por_id["revisao_senior"]["licenca"] == "MIT"
    assert por_id["unslop"]["licenca"] == "CC-BY-4.0"
    assert "DietrichGebert" in por_id["ponytail"]["fonte"]
    assert "heydamir" in por_id["unslop"]["fonte"]

    assert hab.obter_habilidade("Revisão Sênior")["id"] == "revisao_senior"
    assert hab.obter_habilidade("inexistente") is None
    assert "menor mudança completa" in hab.texto_habilidade("ponytail")
    assert "identidade visual" in hab.texto_habilidade("unslop")


def test_selecao_de_habilidades_por_modo_e_intencao():
    import habilidades_alfred as hab

    assert hab.selecionar_habilidades("Corrija o bug em app.py", "editar") == ["ponytail"]
    assert hab.selecionar_habilidades("Crie uma página HTML com CSS e layout novo", "editar") == [
        "ponytail",
        "unslop",
    ]
    assert hab.selecionar_habilidades("Revise o diff atual do projeto", "revisar_diff") == ["revisao_senior"]
    assert hab.selecionar_habilidades("Revise a interface do dashboard", "revisar_diff") == [
        "revisao_senior",
        "unslop",
    ]
    assert hab.selecionar_habilidades("Use o unslop nesta tela", "editar") == ["ponytail", "unslop"]
    assert hab.selecionar_habilidades("Faça uma auditoria completa do projeto", "auto") == ["revisao_senior"]
    assert hab.selecionar_habilidades("Revise e corrija o bug em app.py", "auto") == ["ponytail"]
    assert hab.selecionar_habilidades("Explique alpha.py", "explicar") == []
    assert hab.selecionar_habilidades("Rode os testes", "testar") == []
    assert hab.selecionar_habilidades("Crie uma página", "editar", limite=1) == ["ponytail"]

    bloco = hab.habilidades_para_prompt(["ponytail", "unslop", "inexistente"])
    assert "HABILIDADES ATIVAS" in bloco
    assert "[PONYTAIL]" in bloco and "[UNSLOP]" in bloco
    assert "inexistente" not in bloco
    assert hab.habilidades_para_prompt([]) == ""


def test_skills_registradas_no_prompt_do_assistente():
    import habilidades_alfred as hab
    import ferramentas_alfred as fa

    assert fa.SKILLS_ECC["ponytail"] == hab.texto_habilidade("ponytail")
    assert fa.obter_skill_ecc("unslop") == hab.texto_habilidade("unslop")
    prompt = fa.montar_prompt_sistema(skills_ativas=["ponytail", "unslop"])
    assert "[PONYTAIL]" in prompt and "[UNSLOP]" in prompt
    assert "menor mudança completa" in prompt


def test_code_studio_injeta_habilidades_e_detecta_revisao(tmp_path):
    import agente_programacao_alfred as ag

    proj = tmp_path / "proj"
    proj.mkdir()
    (proj / "app.py").write_text("def hello():\n    return 'oi'\n", encoding="utf-8")

    capturadas: list[dict[str, str]] = []

    def _gerar(mensagens, cancelar=None):
        capturadas.extend(mensagens)
        return json.dumps({"resposta": "ok", "plano": [], "acoes": []})

    sessao = ag.SessaoProgramacao(proj, gerar_fn=_gerar, max_rodadas=0)
    resultado = sessao.processar(
        "Corrija o layout da interface no arquivo app.py",
        modo="editar",
        executar_testes_agora=False,
    )
    assert resultado["ok"] is True
    assert resultado["habilidades"] == ["ponytail", "unslop"]
    sistema = capturadas[0]["content"]
    assert "[PONYTAIL]" in sistema and "[UNSLOP]" in sistema
    assert "CONTEXTO DO PROJETO" in capturadas[-1]["content"]

    capturadas.clear()
    sessao_review = ag.SessaoProgramacao(proj, gerar_fn=_gerar, max_rodadas=0)
    revisao = sessao_review.processar("Revise o diff do projeto", modo="revisar_diff")
    assert revisao["ok"] is True
    assert revisao["habilidades"] == ["revisao_senior"]
    sistema_review = capturadas[0]["content"]
    assert "[REVISAO SENIOR]" in sistema_review and "[PONYTAIL]" not in sistema_review
    assert "não altere arquivos" in sistema_review

    assert ag._detectar_modo("Faça uma auditoria completa do projeto", "auto") == "revisar_diff"
    assert ag._detectar_modo("Revise o código do projeto", "auto") == "revisar_diff"
    assert ag._detectar_modo("Revise e corrija o bug em app.py", "auto") == "editar"
