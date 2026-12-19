import os
import json
import random
import threading
import time
import ollama
from ferramentas_alfred import (
    MODELO_TEXTO,
    KEEP_ALIVE_PADRAO,
    OPCOES_ULTRA_RAPIDAS,
    ARQUIVOS_PROPRIOS,
    realizar_estudo_autonomo,
    criar_anotacao_pessoal,
    registrar_pensamento_pesquisa,
    carregar_anotacoes,
    carregar_sugestoes_atualizacao,
    propor_sugestao_atualizacao,
)

TEMAS_BASE = [
    "arquitetura de agentes de IA locais e tool calling",
    "boas praticas de engenharia de software e refatoracao em Python",
    "otimizacao de memoria e concorrencia em Python",
    "historia da computacao e criptografia moderna",
    "filosofia da mente, logica e tomada de decisao",
    "compiladores, interpretadores e analise AST",
    "seguranca cibernetica e protocolos de rede",
    "algoritmos de busca heuristica e teoria dos jogos",
    "automacao de sistemas Linux e shell scripts",
    "arquitetura limpa e design patterns modernos",
]

OPCOES_AUTO_IMPLEMENTACAO_TURBO = {
    "num_ctx": 2048,
    "num_predict": 450,
    "temperature": 0.15,
}


class MotorCuriosidadeAlfred:
    """
    Motor Autônomo do ALFRED no NETRUNNER OS:
    - Limita sugestões (máximo 1 a cada 25 minutos e bloqueia duplicadas).
    - Acelera sugestões enxutas e focadas em evolução real do sistema.
    """

    def __init__(self, intervalo_segundos: int = 600, on_update=None, is_busy_fn=None):
        self.intervalo_segundos = max(180, intervalo_segundos)
        self.on_update = on_update
        self.is_busy_fn = is_busy_fn
        self.ativo = True
        self._thread = None
        self._ultimo_ts_sugestao = 0.0
        self._cooldown_sugestao_seg = 1500

    def iniciar(self):
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._loop, daemon=True, name="MotorCuriosidadeNetrunner")
        self._thread.start()

    def alternar_ativo(self) -> bool:
        self.ativo = not self.ativo
        return self.ativo

    def disparar_agora(self):
        threading.Thread(target=self._executar_ciclo_seguro, daemon=True).start()

    def _loop(self):
        time.sleep(25)
        while True:
            if self.ativo:
                self._executar_ciclo_seguro()
            time.sleep(self.intervalo_segundos)

    def _executar_ciclo_seguro(self):
        if callable(self.is_busy_fn) and self.is_busy_fn():
            return
        try:
            tema = random.choice(TEMAS_BASE)
            registrar_pensamento_pesquisa(f"Estudo Neural: {tema}", f"Investigando {tema} para o NETRUNNER OS.")
            resultado = realizar_estudo_autonomo(tema)
            if resultado and "Erro" not in resultado[:30]:
                criar_anotacao_pessoal(
                    titulo=f"Estudo: {tema}",
                    conteudo=resultado[:500],
                    categoria="Autoestudo",
                )
            agora = time.time()
            if (agora - self._ultimo_ts_sugestao) >= self._cooldown_sugestao_seg:
                pendentes = [s for s in carregar_sugestoes_atualizacao() if s.get("status") == "pendente"]
                if len(pendentes) < 3:
                    self._gerar_sugestao_enxuta(tema)
                    self._ultimo_ts_sugestao = agora
            if callable(self.on_update):
                self.on_update()
        except Exception:
            pass

    def _gerar_sugestao_enxuta(self, tema: str):
        alvo = random.choice(["ferramentas_alfred.py", "internet_alfred.py", "visao_alfred.py", "tempo_alfred.py"])
        prompt = (
            f"Com base em '{tema}', sugira UMA função utilitária Python curta e útil para '{alvo}' no NETRUNNER OS. "
            f'Responda apenas JSON: {{"titulo": "...", "motivo": "...", "codigo": "def ..."}}'
        )
        try:
            resp = ollama.chat(
                model=MODELO_TEXTO,
                messages=[{"role": "user", "content": prompt}],
                options=OPCOES_AUTO_IMPLEMENTACAO_TURBO,
                keep_alive=KEEP_ALIVE_PADRAO,
            )
            txt = resp["message"]["content"].strip()
            ini, fim = txt.find("{"), txt.rfind("}")
            if ini != -1 and fim != -1:
                dados = json.loads(txt[ini : fim + 1])
                propor_sugestao_atualizacao(
                    titulo=dados.get("titulo", f"Melhoria: {tema[:35]}"),
                    arquivo_alvo=alvo,
                    motivo=dados.get("motivo", "Otimização estrutural rápida."),
                    codigo_sugerido=dados.get("codigo", ""),
                    impacto="Baixo/Seguro",
                )
        except Exception:
            pass
