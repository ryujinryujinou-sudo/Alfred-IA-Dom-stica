"""Seção de sistema, rotina, calendário, vídeo e servidor nas Configurações."""
from __future__ import annotations

import platform
import sys
from pathlib import Path

import customtkinter as ctk

from config_comum_alfred import SecaoConfigBase
from sessao_desktop_alfred import obter_config, salvar_config
from tema_netrunner import (
    CP_AQUA,
    CP_AQUA_HOVER,
    CP_BG_DARK,
    CP_BORDER,
    CP_CARD_HOVER,
    CP_CRIMSON,
    CP_GREEN,
    CP_MUTED,
    CP_PANEL,
    CP_TEXT,
    CP_YELLOW,
    fonte_display,
    fonte_mono,
)

try:
    from configuracoes_alfred import obter_configuracoes, salvar_configuracoes
except Exception:
    from nucleo.configuracoes_alfred import obter_configuracoes, salvar_configuracoes


class SecaoSistemaConfig(SecaoConfigBase):
    def __init__(self, master, app):
        super().__init__(master, app, cor_borda=CP_BORDER, cor_titulo=CP_YELLOW)
        self.var_notificar_pc = ctk.BooleanVar(value=True)
        self.var_rotina_monitoramento = ctk.BooleanVar(value=True)
        self.var_usar_rotina_prompt = ctk.BooleanVar(value=True)
        self.var_video_quadros = ctk.StringVar(value="4")
        self._montar()

    def _montar(self) -> None:
        self._montar_notificacoes()
        self._montar_rotina()
        self._montar_video()
        self._montar_servidor()

    def _montar_notificacoes(self) -> None:
        card = self._cartao(self, "// NOTIFICAÇÕES DO SISTEMA", cor_borda=CP_BORDER, cor_titulo=CP_YELLOW)
        card.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        self.chk_notificar_pc = ctk.CTkCheckBox(
            card,
            text="Notificar no PC ao concluir resposta",
            variable=self.var_notificar_pc,
            font=fonte_mono(10),
            text_color=CP_TEXT,
            fg_color=CP_AQUA,
            hover_color=CP_AQUA_HOVER,
            border_color=CP_BORDER,
            corner_radius=0,
            checkbox_width=20,
            checkbox_height=20,
            command=self._alternar_notificacao_pc,
        )
        self.chk_notificar_pc.grid(row=1, column=0, padx=12, pady=(0, 4), sticky="w")
        self._label_wrap(
            card,
            "Usa a notificação nativa do sistema operacional (Linux, Windows ou macOS) quando o Alfred termina uma resposta.",
            font=fonte_mono(8),
        ).grid(row=2, column=0, padx=12, pady=(0, 4), sticky="w")
        self.lbl_cfg_status = self._label_wrap(card, "", font=fonte_mono(9), text_color=CP_AQUA)
        self.lbl_cfg_status.grid(row=3, column=0, padx=12, pady=(0, 10), sticky="w")

    def _montar_rotina(self) -> None:
        card = self._cartao(self, "// ROTINA & CALENDÁRIO", cor_borda=CP_MUTED, cor_titulo=CP_AQUA)
        card.grid(row=1, column=0, sticky="ew", pady=(0, 8))
        self.chk_rotina = ctk.CTkCheckBox(
            card,
            text="Aprender minha rotina (apps e sites mais usados)",
            variable=self.var_rotina_monitoramento,
            font=fonte_mono(10),
            text_color=CP_TEXT,
            fg_color=CP_AQUA,
            hover_color=CP_AQUA_HOVER,
            border_color=CP_BORDER,
            corner_radius=0,
            checkbox_width=20,
            checkbox_height=20,
            command=self._alternar_rotina,
        )
        self.chk_rotina.grid(row=1, column=0, padx=12, pady=(0, 4), sticky="w")
        self._label_wrap(
            card,
            "Registra apenas nomes de aplicativos e domínios visitados, com retenção limitada. "
            "Não captura tela, senhas nem conteúdo de mensagens.",
            font=fonte_mono(8),
        ).grid(row=2, column=0, padx=12, pady=(0, 4), sticky="w")
        self.chk_rotina_prompt = ctk.CTkCheckBox(
            card,
            text="Usar rotina como contexto nas respostas",
            variable=self.var_usar_rotina_prompt,
            font=fonte_mono(10),
            text_color=CP_TEXT,
            fg_color=CP_AQUA,
            hover_color=CP_AQUA_HOVER,
            border_color=CP_BORDER,
            corner_radius=0,
            checkbox_width=18,
            checkbox_height=18,
            command=self._alternar_rotina_prompt,
        )
        self.chk_rotina_prompt.grid(row=3, column=0, padx=12, pady=(0, 6), sticky="w")
        self._rotulo(card, "FONTES DE CALENDÁRIO (.ICS LOCAL OU HTTPS)", 4)
        linha = ctk.CTkFrame(card, fg_color="transparent")
        linha.grid(row=5, column=0, padx=12, pady=(0, 4), sticky="ew")
        linha.grid_columnconfigure(0, weight=1)
        self.entry_fonte_ics = ctk.CTkEntry(
            linha,
            placeholder_text="Ex.: /home/usuario/agenda.ics ou https://exemplo/agenda.ics",
            height=32,
            corner_radius=0,
            fg_color=CP_BG_DARK,
            border_color=CP_BORDER,
            border_width=1,
            text_color=CP_TEXT,
            font=fonte_mono(10),
        )
        self.entry_fonte_ics.grid(row=0, column=0, padx=(0, 6), sticky="ew")
        ctk.CTkButton(
            linha,
            text="ADICIONAR",
            width=96,
            height=32,
            corner_radius=0,
            fg_color=CP_PANEL,
            hover_color=CP_CARD_HOVER,
            border_width=1,
            border_color=CP_AQUA,
            text_color=CP_AQUA,
            font=fonte_display(9),
            command=self._adicionar_fonte_ics,
        ).grid(row=0, column=1)
        self.lbl_fontes_ics = self._label_wrap(card, "Nenhuma fonte ICS configurada.", font=fonte_mono(8))
        self.lbl_fontes_ics.grid(row=6, column=0, padx=12, pady=(0, 4), sticky="w")
        self.lbl_rotina_status = self._label_wrap(card, "", font=fonte_mono(9), text_color=CP_AQUA)
        self.lbl_rotina_status.grid(row=7, column=0, padx=12, pady=(0, 10), sticky="w")

    def _montar_video(self) -> None:
        card = self._cartao(self, "// VÍDEO & ANEXOS", cor_borda=CP_AQUA, cor_titulo=CP_AQUA)
        card.grid(row=2, column=0, sticky="ew", pady=(0, 8))
        linha = ctk.CTkFrame(card, fg_color="transparent")
        linha.grid(row=1, column=0, padx=12, pady=(0, 4), sticky="ew")
        ctk.CTkLabel(
            linha,
            text="QUADROS ANALISADOS POR VÍDEO",
            font=fonte_mono(9),
            text_color=CP_MUTED,
        ).pack(side="left")
        self.menu_video_quadros = ctk.CTkOptionMenu(
            linha,
            values=["2", "3", "4", "5", "6"],
            variable=self.var_video_quadros,
            width=72,
            height=30,
            corner_radius=0,
            fg_color=CP_PANEL,
            button_color=CP_BORDER,
            button_hover_color=CP_CARD_HOVER,
            dropdown_fg_color=CP_PANEL,
            dropdown_hover_color=CP_CARD_HOVER,
            dropdown_text_color=CP_TEXT,
            text_color=CP_AQUA,
            font=fonte_mono(10),
            dropdown_font=fonte_mono(10),
            command=self._alterar_video_quadros,
        )
        self.menu_video_quadros.pack(side="right")
        self._label_wrap(
            card,
            "O Terminal Neural aceita anexos de qualquer tipo: imagens, vídeos, áudios, documentos, "
            "códigos, arquivos compactados e pastas inteiras. Vídeos são interpretados por quadros extraídos "
            "via OpenCV, PyAV ou ffmpeg.",
            font=fonte_mono(8),
        ).grid(row=2, column=0, padx=12, pady=(0, 10), sticky="w")

    def _montar_servidor(self) -> None:
        card = self._cartao(self, "// SERVIDOR, VOICE LINK & CELULAR", cor_borda=CP_CRIMSON, cor_titulo=CP_CRIMSON)
        card.grid(row=3, column=0, sticky="ew")
        self._label_wrap(
            card,
            "Voice Link: a wakeword detectada pelo residente abre apenas a janela de voz; ela não inicia o servidor. "
            "O servidor sobe pelo Manager, pela wakeword configurada para o servidor ou por comando manual.",
            font=fonte_mono(8),
        ).grid(row=1, column=0, padx=12, pady=(0, 4), sticky="w")
        self._label_wrap(
            card,
            "Acesso remoto e celular via Tailscale: instale o Tailscale no PC e no celular, entre na mesma rede "
            "privada (tailnet), inicie o servidor no PC e abra no navegador do celular o endereço mostrado no "
            "Manager. O token de acesso aparece somente no Manager do Servidor e nunca é exibido aqui.",
            font=fonte_mono(8),
        ).grid(row=2, column=0, padx=12, pady=(0, 4), sticky="w")
        try:
            raiz = Path(__file__).resolve().parents[1]
            versao = (raiz / "VERSION").read_text(encoding="utf-8").strip()
        except Exception:
            versao = "13.1.0"
        self._label_wrap(
            card,
            f"ALFRED v{versao} // Python {platform.python_version()} // {platform.system()} {platform.release()} ({sys.platform})",
            font=fonte_mono(8),
            text_color=CP_MUTED,
        ).grid(row=3, column=0, padx=12, pady=(0, 10), sticky="w")

    def atualizar(self) -> None:
        cfg = obter_configuracoes()
        try:
            notificar = bool(obter_config().get("notificar_pc_ao_terminar", cfg.get("notificar_pc_ao_terminar", True)))
        except Exception:
            notificar = bool(cfg.get("notificar_pc_ao_terminar", True))
        self.var_notificar_pc.set(notificar)
        self.app.notificar_pc_ao_terminar = notificar
        self.var_rotina_monitoramento.set(bool(cfg.get("rotina_monitoramento", True)))
        self.var_usar_rotina_prompt.set(bool(cfg.get("usar_rotina_no_prompt", True)))
        quadros = str(int(cfg.get("video_quadros", 4)))
        self.var_video_quadros.set(quadros)
        fontes = list(cfg.get("calendario_fontes_ics") or [])
        if fontes:
            resumo = "\n".join(f"- {fonte}" for fonte in fontes)
            self.lbl_fontes_ics.configure(text=f"Fontes configuradas ({len(fontes)}):\n{resumo}")
        else:
            self.lbl_fontes_ics.configure(text="Nenhuma fonte ICS configurada.")
        self.lbl_cfg_status.configure(text="")
        self.lbl_rotina_status.configure(text="")
        self.after(60, self._reflow_wraps)

    def _alternar_notificacao_pc(self) -> None:
        valor = bool(self.var_notificar_pc.get())
        try:
            salvar_config({"notificar_pc_ao_terminar": valor})
            salvar_configuracoes(notificar_pc_ao_terminar=valor)
            self.app.notificar_pc_ao_terminar = valor
            self.lbl_cfg_status.configure(
                text="Notificação no PC ativada." if valor else "Notificação no PC desativada.",
                text_color=CP_AQUA,
            )
        except Exception as exc:
            self.lbl_cfg_status.configure(text=f"Falha ao salvar configuração: {exc}", text_color=CP_CRIMSON)

    def _alternar_rotina(self) -> None:
        valor = bool(self.var_rotina_monitoramento.get())
        try:
            salvar_configuracoes(rotina_monitoramento=valor)
            self.lbl_rotina_status.configure(
                text="Monitoramento de rotina ativado." if valor else "Monitoramento de rotina desativado.",
                text_color=CP_AQUA,
            )
        except Exception as exc:
            self.lbl_rotina_status.configure(text=f"Falha ao salvar rotina: {exc}", text_color=CP_CRIMSON)

    def _alternar_rotina_prompt(self) -> None:
        valor = bool(self.var_usar_rotina_prompt.get())
        try:
            salvar_configuracoes(usar_rotina_no_prompt=valor)
            self.lbl_rotina_status.configure(
                text="Contexto de rotina ativado nas respostas." if valor else "Contexto de rotina desativado nas respostas.",
                text_color=CP_AQUA,
            )
        except Exception as exc:
            self.lbl_rotina_status.configure(text=f"Falha ao salvar rotina: {exc}", text_color=CP_CRIMSON)

    def _alterar_video_quadros(self, valor: str) -> None:
        try:
            salvar_configuracoes(video_quadros=int(valor))
            self.lbl_rotina_status.configure(text=f"Análise de vídeo ajustada para {valor} quadros.", text_color=CP_AQUA)
        except Exception as exc:
            self.lbl_rotina_status.configure(text=f"Falha ao salvar vídeo: {exc}", text_color=CP_CRIMSON)

    def _adicionar_fonte_ics(self) -> None:
        fonte = self.entry_fonte_ics.get().strip()
        if not fonte:
            self.lbl_rotina_status.configure(text="Informe um caminho .ics ou URL https.", text_color=CP_CRIMSON)
            return
        cfg = obter_configuracoes()
        fontes = list(cfg.get("calendario_fontes_ics") or [])
        if fonte in fontes:
            self.lbl_rotina_status.configure(text="Essa fonte ICS já está configurada.", text_color=CP_CRIMSON)
            return
        fontes.append(fonte)
        try:
            salvar_configuracoes(calendario_fontes_ics=fontes[:20])
        except Exception as exc:
            self.lbl_rotina_status.configure(text=f"Falha ao salvar fonte ICS: {exc}", text_color=CP_CRIMSON)
            return
        self.entry_fonte_ics.delete(0, "end")
        self.atualizar()
        self.lbl_rotina_status.configure(text="Fonte ICS adicionada. O Alfred já pode consultá-la.", text_color=CP_GREEN)
