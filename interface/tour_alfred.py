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
    CP_TEXTO_DESTAQUE, TEMA_RAIO_CARD,
)

PASSOS_TOUR: list[dict[str, object]] = [
    {
        "icone": "01 // TERMINAL NEURAL",
        "titulo": "Conversa, comandos e anexos de qualquer tipo",
        "texto": (
            "O Terminal Neural é o centro de comando do ALFRED. Peça respostas, "
            "explicações, resumos, automações ou ações no computador. O botão "
            "ANEXAR aceita vários arquivos de qualquer tipo ou uma pasta inteira, "
            "incluindo imagens, documentos, textos, áudios e vídeos."
        ),
        "dicas": [
            "Digite pedidos diretos, como \"resuma este texto\" ou \"abra o navegador\".",
            "Anexe uma pasta para o ALFRED listar e interpretar os arquivos relevantes.",
            "Use o botão VOZ para abrir o Voice Link com microfone, wakeword e fala.",
        ],
    },
    {
        "icone": "02 // VOICE LINK & WAKEWORD",
        "titulo": "Fale com o ALFRED sem tirar as mãos do teclado",
        "texto": (
            "A wakeword abre somente o Voice Link, uma janela compacta com status, "
            "nível de áudio e botão de encerrar. O ALFRED cumprimenta com voz e "
            "mantém o canal aberto até você fechar. O residente e o Voice Link não "
            "iniciam o servidor web automaticamente."
        ),
        "dicas": [
            "Diga \"Abrir terminal\" para abrir o Terminal Neural por voz.",
            "Diga \"Olhe isso\" ou \"verifique esse texto na minha tela\" para análise de tela.",
            "O servidor só liga pelo wakeword configurado, pelo Manager ou por comando manual.",
        ],
    },
    {
        "icone": "03 // CONFIGURAÇÕES",
        "titulo": "Perfil, contas, temas e preferências em um só lugar",
        "texto": (
            "A antiga aba Perfil & Contas virou CONFIGURAÇÕES, organizada em abas: "
            "PERFIL (nome de exibição, bio e avatar), CONTAS (trocar ou adicionar "
            "contas locais e encerrar sessão), TEMAS (identidade visual) e SISTEMA "
            "(notificações, rotina, calendário, quadros de vídeo e servidor)."
        ),
        "dicas": [
            "Em PERFIL também ficam o login, a troca de senha e a exclusão da conta.",
            "A conta administrativa local é protegida e não aparece em listagens públicas.",
            "Cada conta mantém seus próprios dados locais, memória e rotina.",
        ],
    },
    {
        "icone": "04 // TEMAS DO NETRUNNER OS",
        "titulo": "NETRUNNER como tema padrão e base para novos temas",
        "texto": (
            "O tema NETRUNNER continua sendo o padrão. Em CONFIGURAÇÕES > TEMAS "
            "você pode aplicar paletas alternativas; a troca é salva e passa a valer "
            "em toda a interface após reiniciar o ALFRED. Novos temas podem ser "
            "registrados pelo módulo de temas sem alterar as telas."
        ),
        "dicas": [
            "Escolha o tema, feche e abra o ALFRED para aplicar em todos os painéis.",
            "Desenvolvedores podem registrar temas com tema_netrunner.registrar_tema.",
        ],
    },
    {
        "icone": "05 // ANEXOS, VÍDEOS & LINKS",
        "titulo": "Leia arquivos, pastas, imagens, vídeos e páginas web",
        "texto": (
            "Além de anexos genéricos, o ALFRED interpreta vídeos extraindo quadros "
            "com OpenCV, PyAV ou ffmpeg e analisando com o modelo de visão local. "
            "Também lê links com validação de segurança (SSRF) e pode abrir um link "
            "seguro no navegador padrão do sistema."
        ),
        "dicas": [
            "Peça \"analise o vídeo /caminho/do/video.mp4\" ou anexe o vídeo pelo botão ANEXAR.",
            "Peça \"ler link https://exemplo.com\" ou \"abrir link https://exemplo.com\".",
            "Arquivos sensíveis como .env, chaves e credenciais são bloqueados.",
        ],
    },
    {
        "icone": "06 // ROTINA & CALENDÁRIO",
        "titulo": "A rotina ajuda o ALFRED a entender seu uso diário",
        "texto": (
            "O ALFRED aprende quais aplicativos e domínios de sites você costuma usar "
            "e resume sua rotina por período do dia. O calendário local permite criar "
            "eventos, consultar hoje/amanhã/semana, importar e exportar ICS e sincronizar "
            "fontes ICS configuradas com acesso seguro."
        ),
        "dicas": [
            "Pergunte \"analisar minha rotina\" ou \"o que tenho amanhã no calendário\".",
            "A rotina guarda apenas nomes de apps e domínios, nunca telas, senhas ou mensagens.",
            "Configure fontes ICS em CONFIGURAÇÕES > SISTEMA ou importe um arquivo .ics.",
        ],
    },
    {
        "icone": "07 // TELA, PESQUISA & ESTUDO",
        "titulo": "Veja o contexto atual e pesquise fontes na web",
        "texto": (
            "O ALFRED identifica a janela ativa, captura a tela sob demanda e lê o "
            "conteúdo com OCR local quando disponível. Também pesquisa fontes na "
            "internet, sintetiza resultados e mantém o estudo autônomo com temas "
            "escolhidos por interesse."
        ),
        "dicas": [
            "A captura só acontece quando você pede; não há monitoramento contínuo.",
            "Combine OCR com pesquisa: \"Olhe isso e explique o conceito desta página\".",
        ],
    },
    {
        "icone": "08 // CODE STUDIO & PROGRAMAÇÃO",
        "titulo": "Programação assistida com salvamento real",
        "texto": (
            "O Code Studio recebe prompts de programação, gera código em várias "
            "linguagens e pode criar pastas e arquivos direto no seu computador, "
            "com execução, testes e depuração assistidos, respeitando as políticas "
            "de segurança do projeto."
        ),
        "dicas": [
            "Descreva linguagem, objetivo, arquivos e exemplo de entrada/saída.",
            "Use o terminal integrado para testar o projeto gerado.",
        ],
    },
    {
        "icone": "09 // TERMINAL, DIAGNÓSTICO, PRAZOS & MEMÓRIA",
        "titulo": "Automação, multitarefa e conhecimento sob controle",
        "texto": (
            "O ALFRED executa comandos autorizados, registra logs e faz diagnóstico "
            "local de RAM, disco, CPU e processos. Prazos, missões e o Centro "
            "Multitarefa organizam o trabalho em segundo plano. Anotações, memórias, "
            "conversas e aprendizados ficam no banco local SQLite/FTS5."
        ),
        "dicas": [
            "Peça \"diagnóstico do PC\" para ver memória, discos e uso atual.",
            "Operações sensíveis exigem confirmação e ficam registradas nos logs.",
            "Cada usuário tem memória de conversa e contexto próprios.",
        ],
    },
    {
        "icone": "10 // SERVIDOR, MANAGER & CELULAR VIA TAILSCALE",
        "titulo": "Use o ALFRED no celular com segurança pela sua tailnet",
        "texto": (
            "O servidor local é gerenciado pelo Manager do Servidor no PC. Para usar "
            "no celular, instale o Tailscale no PC e no celular e entre na mesma "
            "tailnet; inicie o servidor no PC pelo Manager (ou comando manual) e "
            "abra no navegador do celular o endereço do PC na tailnet, usando o "
            "token exibido somente no Manager. Nunca exponha a porta na internet."
        ),
        "dicas": [
            "Wakeword e Voice Link no PC não iniciam o servidor automaticamente.",
            "O token do servidor aparece somente no Manager do Servidor, nunca no perfil.",
            "No celular, mantenha o Tailscale ativo; não publique a porta em rede aberta.",
        ],
    },
]


class TourAlfredUI(ctk.CTkFrame):
    """Camada de boas-vindas exibida após o primeiro login de um novo operador."""

    def __init__(self, master, app, on_finish=None):
        super().__init__(master, fg_color=CP_BLACK, corner_radius=TEMA_RAIO_CARD)
        self.app = app
        self.on_finish = on_finish
        self.indice = 0
        self._finalizado = False

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)

        caixa = ctk.CTkFrame(
            self,
            fg_color=CP_PANEL,
            corner_radius=TEMA_RAIO_CARD,
            border_width=1,
            border_color=CP_AQUA,
        )
        caixa.place(relx=0.5, rely=0.5, anchor="center", relwidth=0.72, relheight=0.82)
        caixa.grid_columnconfigure(0, weight=1)
        caixa.grid_rowconfigure(2, weight=1)

        topo = ctk.CTkFrame(caixa, fg_color=CP_CARD, corner_radius=TEMA_RAIO_CARD, border_width=1, border_color=CP_CRIMSON)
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
            corner_radius=TEMA_RAIO_CARD,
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

        corpo = ctk.CTkFrame(caixa, fg_color=CP_CARD, corner_radius=TEMA_RAIO_CARD, border_width=1, border_color=CP_BORDER)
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
            corner_radius=TEMA_RAIO_CARD,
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
            corner_radius=TEMA_RAIO_CARD,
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
            corner_radius=TEMA_RAIO_CARD,
            fg_color=CP_YELLOW,
            hover_color=CP_YELLOW_HOVER,
            text_color=CP_TEXTO_DESTAQUE,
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
