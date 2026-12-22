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
    "num_ctx": int(os.environ.get("ALFRED_NUM_CTX", "4096")),
    "num_predict": 450,
    "temperature": 0.15,
}


def _voice_link_ativo() -> bool:
    try:
        from recursos_alfred import voice_link_ativo
        return bool(voice_link_ativo())
    except Exception:
        return False


class MotorCuriosidadeAlfred:
    """
    Motor Autônomo do ALFRED no NETRUNNER OS:
    - Limita sugestões (máximo 1 a cada 25 minutos e bloqueia duplicadas).
    - Acelera sugestões enxutas e focadas em evolução real do sistema.
    - Expõe o estudo em andamento (tema, início e duração) para o timer da UI.
    """

    def __init__(self, intervalo_segundos: int = 600, on_update=None, is_busy_fn=None):
        self.intervalo_segundos = max(180, intervalo_segundos)
        self.on_update = on_update
        self.is_busy_fn = is_busy_fn
        self.ativo = True
        self._thread = None
        self._ultimo_ts_sugestao = 0.0
        self._cooldown_sugestao_seg = 1500
        self._parar_evento = threading.Event()
        self._lock = threading.RLock()
        self._estudo_ativo = False
        self._estudo_tema = ""
        self._estudo_origem = ""
        self._estudo_status = "ocioso"
        self._estudo_resultado = ""
        self._estudo_inicio_mono = 0.0
        self._estudo_inicio_ts = 0.0
        self._estudo_fim_ts = 0.0
        self._estudo_duracao_s = 0.0

    def iniciar(self):
        if self._thread and self._thread.is_alive():
            return
        self._parar_evento.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True, name="MotorCuriosidadeNetrunner")
        self._thread.start()

    def parar(self):
        self._parar_evento.set()
        thread = self._thread
        if thread and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=2.0)

    def alternar_ativo(self) -> bool:
        self.ativo = not self.ativo
        return self.ativo

    def obter_estado_estudo(self) -> dict:
        with self._lock:
            if self._estudo_ativo:
                duracao = max(0.0, time.monotonic() - self._estudo_inicio_mono)
            else:
                duracao = self._estudo_duracao_s
            return {
                "ativo": self._estudo_ativo,
                "tema": self._estudo_tema,
                "origem": self._estudo_origem,
                "status": self._estudo_status,
                "resultado": self._estudo_resultado[:240],
                "inicio_mono": self._estudo_inicio_mono,
                "inicio_ts": self._estudo_inicio_ts,
                "fim_ts": self._estudo_fim_ts,
                "duracao_s": round(duracao, 3),
            }

    def disparar_agora(self) -> bool:
        tema = random.choice(TEMAS_BASE)
        if not self._reservar_estudo(tema, origem="manual"):
            return False
        self._notificar_update()
        try:
            threading.Thread(
                target=self._executar_estudo,
                args=(tema, "manual"),
                daemon=True,
                name="AlfredEstudoManual",
            ).start()
        except Exception as exc:
            with self._lock:
                self._estudo_ativo = False
                self._estudo_status = "erro"
                self._estudo_resultado = str(exc)
            self._notificar_update()
            return False
        return True

    def _reservar_estudo(self, tema: str, origem: str) -> bool:
        with self._lock:
            if self._estudo_ativo:
                return False
            agora_mono = time.monotonic()
            self._estudo_ativo = True
            self._estudo_tema = str(tema)
            self._estudo_origem = origem
            self._estudo_status = "estudando"
            self._estudo_resultado = ""
            self._estudo_inicio_mono = agora_mono
            self._estudo_inicio_ts = time.time()
            self._estudo_fim_ts = 0.0
            self._estudo_duracao_s = 0.0
            return True

    def _notificar_update(self) -> None:
        if callable(self.on_update):
            try:
                self.on_update()
            except Exception:
                pass

    def _loop(self):
        if self._parar_evento.wait(25):
            return
        while not self._parar_evento.is_set():
            espera = self.intervalo_segundos
            if self.ativo and not _voice_link_ativo():
                self._executar_ciclo_seguro()
            elif self.ativo:
                espera = 15
            if self._parar_evento.wait(espera):
                return

    def _executar_ciclo_seguro(self):
        if _voice_link_ativo():
            return
        if callable(self.is_busy_fn) and self.is_busy_fn():
            return
        tema = random.choice(TEMAS_BASE)
        if not self._reservar_estudo(tema, origem="automatico"):
            return
        self._notificar_update()
        self._executar_estudo(tema, "automatico")

    def _executar_estudo(self, tema: str, origem: str):
        sucesso = False
        status = "sem_resultado"
        resultado = ""
        try:
            registrar_pensamento_pesquisa(f"Estudo Neural: {tema}", f"Investigando {tema} para o NETRUNNER OS.")
            resultado = realizar_estudo_autonomo(tema)
            if resultado and "Erro" not in str(resultado)[:30]:
                criar_anotacao_pessoal(
                    titulo=f"Estudo: {tema}",
                    conteudo=str(resultado)[:500],
                    categoria="Autoestudo",
                )
                sucesso = True
                status = "concluido"
            else:
                status = "sem_resultado"
        except Exception as exc:
            resultado = str(exc)
            status = "erro"
        finally:
            with self._lock:
                self._estudo_duracao_s = max(0.0, time.monotonic() - self._estudo_inicio_mono)
                self._estudo_ativo = False
                self._estudo_fim_ts = time.time()
                self._estudo_status = status
                self._estudo_resultado = str(resultado or "")
            self._notificar_update()
        try:
            agora = time.time()
            if (agora - self._ultimo_ts_sugestao) >= self._cooldown_sugestao_seg:
                pendentes = [s for s in carregar_sugestoes_atualizacao() if s.get("status") == "pendente"]
                if len(pendentes) < 3:
                    self._gerar_sugestao_enxuta(tema)
                    self._ultimo_ts_sugestao = agora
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
