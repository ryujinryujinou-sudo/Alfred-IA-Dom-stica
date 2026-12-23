"""Tour guiado pelas ferramentas do ALFRED para novos operadores."""
from __future__ import annotations

import customtkinter as ctk

from tema_netrunner import (
    CP_AQUA,
    CP_AQUA_HOVER,
    CP_BG_DARK,
    CP_BLACK,
    CP_BORDER,
    CP_CARD,
    CP_CARD_HOVER,
    CP_CRIMSON,
    CP_CRIMSON_HOVER,
    CP_MAROON,
    CP_MUTED,
    CP_PANEL,
    CP_TEXT,
    CP_YELLOW,
    CP_YELLOW_HOVER,
    fonte_display,
    fonte_mono,
)

PASSOS_TOUR: list[dict[str, object]] = [
    {
        "icone": "01 // TERMINAL NEURAL",
        "titulo": "Conversa e comandos em linguagem natural",
        "texto": (
            "O Terminal Neural é o centro de comando do ALFRED. Peça respostas, "
            "explicações, resumos, automações ou ações no computador. Você também "
            "pode anexar imagens pelo botão IMG."
        ),
        "dicas": [
            "Digite pedidos diretos, como \"resuma este texto\" ou \"abra o navegador\".",
            "Use o botão VOZ para abrir o Voice Link com microfone, wakeword e fala.",
        ],
    },
    {
        "icone": "02 // VOICE LINK & WAKEWORD",
        "titulo": "Fale com o ALFRED sem tirar as mãos do teclado",
        "texto": (
            "A wakeword abre somente o Voice Link, uma janela compacta com status, "
            "nível de áudio e botão de encerrar. O ALFRED cumprimenta com voz e "
            "mantém o canal aberto até você fechar."
        ),
        "dicas": [
            "Diga \"Abrir terminal\" para abrir o Terminal Neural por voz.",
            "Diga \"Olhe isso\" ou \"verifique esse texto na minha tela\" para análise de tela.",
        ],
    },
    {
        "icone": "03 // ANÁLISE DE TELA + OCR",
        "titulo": "Veja o que está aberto na sua tela",
        "texto": (
            "O ALFRED identifica a janela ativa, captura a tela sob demanda e lê o "
            "conteúdo com OCR local (Tesseract/pytesseract). Também pode usar a aba "
            "ativa do Chrome, visão local e pesquisa web para responder dúvidas."
        ),
        "dicas": [
            "A captura só acontece quando você pede; não há monitoramento contínuo.",
            "Combine OCR com pesquisa: \"Olhe isso e explique o conceito desta página\".",
        ],
    },
    {
        "icone": "04 // PESQUISA & ESTUDO",
        "titulo": "Pesquisa web e estudo autônomo",
        "texto": (
            "O ALFRED pesquisa fontes na internet, sintetiza o conteúdo e mantém o "
            "modo de estudo autônomo com temas escolhidos por interesse. O botão "
            "ESTUDAR AGORA inicia um ciclo e mostra um timer."
        ),
        "dicas": [
            "Peça comparações, notícias recentes ou referências com links.",
            "Acompanhe temas estudados na memória e nos logs.",
        ],
    },
    {
        "icone": "05 // CODE STUDIO",
        "titulo": "Programação assistida com salvamento real",
        "texto": (
            "O Code Studio recebe prompts de programação, gera código em várias "
            "linguagens e pode criar pastas e arquivos direto no seu computador, "
            "com execução e depuração assistidas."
        ),
        "dicas": [
            "Descreva linguagem, objetivo, arquivos e exemplo de entrada/saída.",
            "Use o terminal integrado para testar o projeto gerado.",
        ],
    },
    {
        "icone": "06 // TERMINAL & DIAGNÓSTICO",
        "titulo": "Execute comandos e monitore a máquina",
        "texto": (
            "O ALFRED pode rodar comandos no terminal, registrar a saída no chat e "
            "fazer diagnóstico local de RAM, disco, CPU e processos. Tudo é "
            "mostrado em tempo real, no estilo do chat do Qoder."
        ),
        "dicas": [
            "Peça \"diagnóstico do PC\" para ver memória, discos e uso atual.",
            "Operações sensíveis exigem confirmação e ficam registradas nos logs.",
        ],
    },
    {
        "icone": "07 // PRAZOS, MISSÕES & FILA",
        "titulo": "Organize tarefas e acompanhe a multitarefa",
        "texto": (
            "Crie prazos e missões com prazo relativo, prioridade e prompt. O "
            "Centro Multitarefa mostra o que está rodando, na fila ou concluído, "
            "sem travar o chat."
        ),
        "dicas": [
            "Use missões para pedir que o ALFRED estude um tema e entregue uma síntese.",
            "Acompanhe a fila para saber o que está consumindo processamento.",
        ],
    },
    {
        "icone": "08 // MEMÓRIA, DATABASE & PATCHES",
        "titulo": "Seu conhecimento e histórico sob controle",
        "texto": (
            "Anotações, memórias, Database SQLite e sugestões de patches ficam "
            "organizados em abas próprias. A personalidade adaptativa aprende seu "
            "jeito de falar e preferências ao longo do uso."
        ),
        "dicas": [
            "Salve notas e fatos importantes para o ALFRED lembrar depois.",
            "Consulte os Patches Turbo para revisar melhorias sugeridas.",
        ],
    },
    {
        "icone": "09 // PERFIL, CONTAS & SERVIDOR",
        "titulo": "Privacidade local, perfis e HUD",
        "texto": (
            "Tudo é armazenado localmente no seu dispositivo: não existe um servidor "
            "universal com seus dados. Gerencie perfis, avatares e senhas na aba "
            "Perfil & Contas, e use o HUD/Manager do Servidor para acesso remoto."
        ),
        "dicas": [
            "Troque entre contas salvas sem redigitar a senha e use SAIR para bloquear.",
            "O token do servidor aparece somente no Manager do Servidor, nunca no perfil.",
        ],
    },
]


class TourAlfredUI(ctk.CTkFrame):
    """Camada de boas-vindas exibida após o primeiro login de um novo operador."""

    def __init__(self, master, app, on_finish=None):
        super().__init__(master, fg_color=CP_BLACK, corner_radius=0)
        self.app = app
        self.on_finish = on_finish
        self.indice = 0
        self._finalizado = False

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)

        caixa = ctk.CTkFrame(
            self,
            fg_color=CP_PANEL,
            corner_radius=0,
            border_width=1,
            border_color=CP_AQUA,
        )
        caixa.place(relx=0.5, rely=0.5, anchor="center", relwidth=0.72, relheight=0.82)
        caixa.grid_columnconfigure(0, weight=1)
        caixa.grid_rowconfigure(2, weight=1)

        topo = ctk.CTkFrame(caixa, fg_color=CP_CARD, corner_radius=0, border_width=1, border_color=CP_CRIMSON)
        topo.grid(row=0, column=0, padx=14, pady=(14, 8), sticky="ew")
        topo.grid_columnconfigure(1, weight=1)
        self.lbl_progresso = ctk.CTkLabel(
            topo,
            text="// TOUR DE BOAS-VINDAS",
            font=fonte_mono(10),
            text_color=CP_AQUA,
            anchor="w",
        )
        self.lbl_progresso.grid(row=0, column=0, padx=12, pady=(8, 0), sticky="w")
        self.lbl_passo = ctk.CTkLabel(
            topo,
            text="",
            font=fonte_display(12),
            text_color=CP_YELLOW,
            anchor="e",
        )
        self.lbl_passo.grid(row=0, column=1, padx=12, pady=(8, 0), sticky="e")
        self.barra = ctk.CTkProgressBar(
            topo,
            height=6,
            corner_radius=0,
            fg_color=CP_BG_DARK,
            progress_color=CP_CRIMSON,
        )
        self.barra.grid(row=1, column=0, columnspan=2, padx=12, pady=(6, 10), sticky="ew")

        self.lbl_icone = ctk.CTkLabel(
            caixa,
            text="",
            font=fonte_display(18),
            text_color=CP_AQUA,
            anchor="w",
        )
        self.lbl_icone.grid(row=1, column=0, padx=22, pady=(4, 2), sticky="w")

        corpo = ctk.CTkFrame(caixa, fg_color=CP_CARD, corner_radius=0, border_width=1, border_color=CP_BORDER)
        corpo.grid(row=2, column=0, padx=14, pady=(0, 8), sticky="nsew")
        corpo.grid_columnconfigure(0, weight=1)
        corpo.grid_rowconfigure(1, weight=1)
        self.lbl_titulo = ctk.CTkLabel(
            corpo,
            text="",
            font=fonte_display(16),
            text_color=CP_YELLOW,
            anchor="w",
            justify="left",
        )
        self.lbl_titulo.grid(row=0, column=0, padx=18, pady=(16, 6), sticky="w")
        self.lbl_texto = ctk.CTkLabel(
            corpo,
            text="",
            font=fonte_mono(12),
            text_color=CP_TEXT,
            anchor="nw",
            justify="left",
            wraplength=620,
        )
        self.lbl_texto.grid(row=1, column=0, padx=18, pady=(0, 8), sticky="new")
        self.lbl_dicas = ctk.CTkLabel(
            corpo,
            text="",
            font=fonte_mono(10),
            text_color=CP_AQUA,
            anchor="w",
            justify="left",
            wraplength=620,
        )
        self.lbl_dicas.grid(row=2, column=0, padx=18, pady=(0, 14), sticky="ew")

        acoes = ctk.CTkFrame(caixa, fg_color="transparent")
        acoes.grid(row=3, column=0, padx=14, pady=(0, 14), sticky="ew")
        acoes.grid_columnconfigure(1, weight=1)
        self.btn_pular = ctk.CTkButton(
            acoes,
            text="PULAR TOUR",
            height=34,
            corner_radius=0,
            fg_color=CP_PANEL,
            hover_color=CP_CARD_HOVER,
            border_width=1,
            border_color=CP_BORDER,
            text_color=CP_MUTED,
            font=fonte_display(10),
            command=self.pular,
        )
        self.btn_pular.grid(row=0, column=0, padx=(0, 6), sticky="w")
        self.btn_voltar = ctk.CTkButton(
            acoes,
            text="< VOLTAR",
            height=34,
            corner_radius=0,
            fg_color=CP_PANEL,
            hover_color=CP_CARD_HOVER,
            border_width=1,
            border_color=CP_AQUA,
            text_color=CP_AQUA,
            font=fonte_display(11),
            command=self.voltar,
        )
        self.btn_voltar.grid(row=0, column=1, padx=6, sticky="e")
        self.btn_proximo = ctk.CTkButton(
            acoes,
            text="PRÓXIMO >",
            height=34,
            corner_radius=0,
            fg_color=CP_YELLOW,
            hover_color=CP_YELLOW_HOVER,
            text_color=CP_BLACK,
            font=fonte_display(12),
            command=self.proximo,
        )
        self.btn_proximo.grid(row=0, column=2, padx=(6, 0), sticky="e")

        self._renderizar()

    def passo_atual(self) -> dict[str, object]:
        return PASSOS_TOUR[self.indice]

    def _renderizar(self) -> None:
        total = len(PASSOS_TOUR)
        passo = self.passo_atual()
        self.lbl_passo.configure(text=f"{self.indice + 1} / {total}")
        try:
            self.barra.set((self.indice + 1) / total)
        except Exception:
            pass
        self.lbl_icone.configure(text=str(passo["icone"]))
        self.lbl_titulo.configure(text=str(passo["titulo"]))
        self.lbl_texto.configure(text=str(passo["texto"]))
        dicas = "\n".join(f"- {d}" for d in passo.get("dicas", []))
        self.lbl_dicas.configure(text=dicas)
        self.btn_voltar.configure(state="normal" if self.indice > 0 else "disabled")
        self.btn_proximo.configure(text="CONCLUIR TOUR >>" if self.indice >= total - 1 else "PRÓXIMO >")

    def proximo(self) -> None:
        if self.indice < len(PASSOS_TOUR) - 1:
            self.indice += 1
            self._renderizar()
            return
        self.concluir(False)

    def voltar(self) -> None:
        if self.indice > 0:
            self.indice -= 1
            self._renderizar()

    def pular(self) -> None:
        self.concluir(True)

    def concluir(self, pulado: bool = False) -> None:
        if self._finalizado:
            return
        self._finalizado = True
        callback = self.on_finish
        if callable(callback):
            try:
                callback(bool(pulado))
            except Exception:
                pass
        try:
            self.destroy()
        except Exception:
            pass
