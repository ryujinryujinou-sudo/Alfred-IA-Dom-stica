import os
import threading
import tkinter as tk
from tkinter import ttk

from server_controller import (
    get_status,
    obter_api_token,
    restart_server,
    start_server,
    stop_server,
    tail_log,
)
from tema_netrunner import (
    CP_AQUA,
    CP_BLACK,
    CP_CARD,
    CP_CARD_HOVER,
    CP_CRIMSON,
    CP_GREEN,
    CP_MUTED,
    CP_PANEL,
    CP_TEXT,
    CP_TEXTO_DESTAQUE,
    CP_YELLOW,
    CP_YELLOW_HOVER,
    FONTE_DISPLAY,
    FONTE_MONO,
    TEMA_BORDA,
    TEMA_VISUAL,
    aplicar_icone_janela,
)

_ESTILO_TEMA = dict((TEMA_VISUAL or {}).get("estilo") or {})
BG_DARK = CP_BLACK
PANEL_BG = CP_PANEL
CARD_BG = CP_CARD
CARD_HOVER = CP_CARD_HOVER
BORDER_DIM = TEMA_BORDA
YELLOW = CP_YELLOW
YELLOW_HOVER = CP_YELLOW_HOVER
CYAN = CP_AQUA
GREEN = CP_GREEN
RED = CP_CRIMSON
AMBER = CP_YELLOW
TEXT_MAIN = CP_TEXT
TEXT_MUTED = CP_MUTED
STATUS_BG = _ESTILO_TEMA.get("status_bg") or CARD_HOVER
ERROR_BG = _ESTILO_TEMA.get("error_bg") or CARD_HOVER
ERROR_FG = _ESTILO_TEMA.get("error") or RED
FONT_MONO = FONTE_MONO
FONT_DISPLAY = FONTE_DISPLAY


class AlfredDesktopManager(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("ALFRED // DESKTOP SERVER MANAGER")
        self.geometry("860x580")
        self.minsize(720, 480)
        self.configure(bg=BG_DARK)
        aplicar_icone_janela(self)

        self._busy = False
        self._last_status = "OFFLINE"
        self._access_token = ""

        self._build_ui()
        self._schedule_poll(initial=True)

    def _build_ui(self) -> None:
        # Top Cyber Header
        header = tk.Frame(self, bg=PANEL_BG, highlightbackground=YELLOW, highlightthickness=1)
        header.pack(fill="x", padx=12, pady=(12, 8))

        left_hdr = tk.Frame(header, bg=PANEL_BG)
        left_hdr.pack(side="left", padx=14, pady=10)

        tk.Label(
            left_hdr,
            text="// ALFRED :: DESKTOP SERVER MANAGER",
            bg=PANEL_BG,
            fg=YELLOW,
            font=(FONT_DISPLAY, 15),
        ).pack(anchor="w")

        tk.Label(
            left_hdr,
            text="PROGRAMA NATIVO DE CONTROLE :: LIGAR / DESLIGAR / MONITORAR",
            bg=PANEL_BG,
            fg=CYAN,
            font=(FONT_MONO, 9),
        ).pack(anchor="w", pady=(2, 0))

        self.status_badge = tk.Label(
            header,
            text="VERIFICANDO",
            bg=CARD_HOVER,
            fg=AMBER,
            font=(FONT_MONO, 10, "bold"),
            padx=12,
            pady=6,
            highlightbackground=AMBER,
            highlightthickness=1,
        )
        self.status_badge.pack(side="right", padx=14)

        # Action Deck
        deck = tk.Frame(self, bg=PANEL_BG, highlightbackground=CYAN, highlightthickness=1)
        deck.pack(fill="x", padx=12, pady=4)

        btn_inner = tk.Frame(deck, bg=PANEL_BG)
        btn_inner.pack(fill="x", padx=10, pady=10)

        self.btn_toggle = tk.Button(
            btn_inner,
            text="[LIGAR SERVIDOR]",
            bg=YELLOW,
            fg=CP_TEXTO_DESTAQUE,
            activebackground=YELLOW_HOVER,
            activeforeground=CP_TEXTO_DESTAQUE,
            relief="flat",
            font=(FONT_DISPLAY, 10),
            padx=14,
            pady=6,
            cursor="hand2",
            command=self._on_toggle_power,
        )
        self.btn_toggle.pack(side="left", padx=(0, 8))

        self.btn_start = tk.Button(
            btn_inner,
            text="[ATIVAR]",
            bg=CARD_BG,
            fg=GREEN,
            activebackground=CARD_HOVER,
            activeforeground=GREEN,
            relief="flat",
            font=(FONT_DISPLAY, 10),
            padx=12,
            pady=6,
            cursor="hand2",
            command=lambda: self._run_action("start"),
        )
        self.btn_start.pack(side="left", padx=(0, 8))

        self.btn_stop = tk.Button(
            btn_inner,
            text="[DESLIGAR]",
            bg=CARD_BG,
            fg=RED,
            activebackground=CARD_HOVER,
            activeforeground=YELLOW,
            relief="flat",
            font=(FONT_DISPLAY, 10),
            padx=12,
            pady=6,
            cursor="hand2",
            command=lambda: self._run_action("stop"),
        )
        self.btn_stop.pack(side="left", padx=(0, 8))

        self.btn_restart = tk.Button(
            btn_inner,
            text="[REINICIAR]",
            bg=CARD_BG,
            fg=CYAN,
            activebackground=CARD_HOVER,
            activeforeground=CYAN,
            relief="flat",
            font=(FONT_DISPLAY, 10),
            padx=12,
            pady=6,
            cursor="hand2",
            command=lambda: self._run_action("restart"),
        )
        self.btn_restart.pack(side="left", padx=(0, 8))

        self.btn_refresh = tk.Button(
            btn_inner,
            text="[ATUALIZAR]",
            bg=CARD_BG,
            fg=TEXT_MAIN,
            activebackground=CARD_HOVER,
            activeforeground=YELLOW,
            relief="flat",
            font=(FONT_DISPLAY, 10),
            padx=10,
            pady=6,
            cursor="hand2",
            command=self._poll_once,
        )
        self.btn_refresh.pack(side="right")

        self.lbl_feedback = tk.Label(
            deck,
            text="Pronto.",
            bg=PANEL_BG,
            fg=YELLOW,
            font=(FONT_MONO, 9),
            anchor="w",
        )
        self.lbl_feedback.pack(fill="x", padx=12, pady=(0, 8))

        # Acesso LAN / Tailscale
        access = tk.Frame(self, bg=PANEL_BG, highlightbackground=CYAN, highlightthickness=1)
        access.pack(fill="x", padx=12, pady=(0, 4))

        access_left = tk.Frame(access, bg=PANEL_BG)
        access_left.pack(side="left", fill="x", expand=True, padx=10, pady=6)
        self.lbl_url = tk.Label(
            access_left,
            text="URL CELULAR: --",
            bg=PANEL_BG,
            fg=YELLOW,
            font=(FONT_MONO, 9, "bold"),
            anchor="w",
        )
        self.lbl_url.pack(fill="x")
        self.lbl_token = tk.Label(
            access_left,
            text="TOKEN: --",
            bg=PANEL_BG,
            fg=TEXT_MAIN,
            font=(FONT_MONO, 9),
            anchor="w",
        )
        self.lbl_token.pack(fill="x", pady=(2, 0))

        self.btn_copy_token = tk.Button(
            access,
            text="[COPIAR TOKEN]",
            bg=CARD_BG,
            fg=CYAN,
            activebackground=CARD_HOVER,
            activeforeground=YELLOW,
            relief="flat",
            font=(FONT_DISPLAY, 9),
            padx=10,
            pady=5,
            cursor="hand2",
            command=self._copiar_token,
        )
        self.btn_copy_token.pack(side="right", padx=10, pady=6)

        # Telemetry Grid (2 rows x 3 cols)
        grid = tk.Frame(self, bg=BG_DARK)
        grid.pack(fill="x", padx=12, pady=6)
        for c in range(3):
            grid.columnconfigure(c, weight=1, uniform="col")

        self.cards = {}
        specs = [
            ("cond", "CONDIÇÃO ATUAL"),
            ("pid", "PID / PROCESSO"),
            ("script", "SCRIPT ALVO"),
            ("bind", "ENDEREÇO / PORTA"),
            ("tailscale", "IP TAILSCALE"),
            ("ram", "MEMÓRIA RAM"),
        ]
        for idx, (key, title) in enumerate(specs):
            r, c = divmod(idx, 3)
            card = tk.Frame(grid, bg=CARD_BG, highlightbackground=BORDER_DIM, highlightthickness=1)
            card.grid(row=r, column=c, sticky="nsew", padx=4, pady=4)
            tk.Frame(card, bg=CYAN, height=2).pack(fill="x")
            tk.Label(
                card,
                text=title,
                bg=CARD_BG,
                fg=TEXT_MUTED,
                font=(FONT_MONO, 8, "bold"),
                anchor="w",
            ).pack(fill="x", padx=10, pady=(6, 0))
            val_lbl = tk.Label(
                card,
                text="-",
                bg=CARD_BG,
                fg=TEXT_MAIN,
                font=(FONT_MONO, 10, "bold"),
                anchor="w",
            )
            val_lbl.pack(fill="x", padx=10, pady=(2, 8))
            self.cards[key] = val_lbl

        # Log Console Box
        log_frame = tk.Frame(self, bg=PANEL_BG, highlightbackground=BORDER_DIM, highlightthickness=1)
        log_frame.pack(fill="both", expand=True, padx=12, pady=(4, 12))

        log_top = tk.Frame(log_frame, bg=PANEL_BG)
        log_top.pack(fill="x", padx=10, pady=(8, 4))

        tk.Label(
            log_top,
            text="// SYS.LOG :: alfred_server.log",
            bg=PANEL_BG,
            fg=CYAN,
            font=(FONT_MONO, 9, "bold"),
        ).pack(side="left")

        self.lbl_sync = tk.Label(
            log_top,
            text="SYNC: --:--:--",
            bg=PANEL_BG,
            fg=TEXT_MUTED,
            font=(FONT_MONO, 9),
        )
        self.lbl_sync.pack(side="right")

        text_wrap = tk.Frame(log_frame, bg=BG_DARK)
        text_wrap.pack(fill="both", expand=True, padx=10, pady=(0, 10))

        scrollbar = ttk.Scrollbar(text_wrap, orient="vertical")
        self.txt_log = tk.Text(
            text_wrap,
            bg=BG_DARK,
            fg=TEXT_MAIN,
            insertbackground=YELLOW,
            font=(FONT_MONO, 9),
            relief="flat",
            wrap="word",
            yscrollcommand=scrollbar.set,
            state="disabled",
        )
        scrollbar.config(command=self.txt_log.yview)
        scrollbar.pack(side="right", fill="y")
        self.txt_log.pack(side="left", fill="both", expand=True, padx=8, pady=8)

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        state = "disabled" if busy else "normal"
        for btn in (self.btn_toggle, self.btn_start, self.btn_stop, self.btn_restart, self.btn_refresh, self.btn_copy_token):
            btn.config(state=state)

    def _render_status(self, st: dict) -> None:
        cond = st.get("status", "OFFLINE")
        self._last_status = cond
        remoto = bool(st.get("remote_accessible"))

        if cond == "ONLINE":
            self.status_badge.config(
                text="ONLINE" if remoto else "ONLINE (LOCAL)",
                bg=STATUS_BG,
                fg=GREEN,
                highlightbackground=GREEN,
            )
            self.btn_toggle.config(text="[DESLIGAR SERVIDOR]")
        elif cond == "OFFLINE":
            self.status_badge.config(
                text="OFFLINE",
                bg=ERROR_BG,
                fg=ERROR_FG,
                highlightbackground=RED,
            )
            self.btn_toggle.config(text="[LIGAR SERVIDOR]")
        else:
            self.status_badge.config(
                text=f"{cond}",
                bg=CARD_HOVER,
                fg=AMBER,
                highlightbackground=AMBER,
            )
            self.btn_toggle.config(text="[LIGAR SERVIDOR]")

        porta_txt = "PORTA ABERTA" if st.get("port_listening") else "PORTA FECHADA"
        escopo_txt = "REDE" if remoto else "LOCAL"
        self.cards["cond"].config(text=f"{cond} ({porta_txt} / {escopo_txt})")

        proc = st.get("process") or {}
        pid = st.get("pid")
        self.cards["pid"].config(text=f"{pid} // {proc.get('name', 'pythonw')}" if pid else "Inativo")
        self.cards["script"].config(text=st.get("server_script") or "server_alfred.py")
        self.cards["bind"].config(text=f"{st.get('host', '0.0.0.0')}:{st.get('port', 8000)}")
        self.cards["tailscale"].config(text=st.get("tailscale_ip") or "Não detectado")
        self.cards["ram"].config(text=f"{proc.get('memory_mb', 0.0)} MB" if proc else "0.0 MB")
        self.lbl_sync.config(text=f"SYNC: {st.get('timestamp', '--:--:--')}")

        urls = st.get("urls") or {}
        url_lan = urls.get("lan") or ""
        url_ts = urls.get("tailscale") or ""
        if url_lan:
            texto_url = f"URL CELULAR: {url_lan}"
            if url_ts:
                texto_url += f"  |  TAILSCALE: {url_ts}"
        else:
            texto_url = f"URL CELULAR: indisponível (bind {st.get('host', '?')})"
        self.lbl_url.config(text=texto_url)

        token = obter_api_token(criar=False)
        self._access_token = token
        if token:
            self.lbl_token.config(text=f"TOKEN: {token}")
        else:
            self.lbl_token.config(text="TOKEN: será gerado ao ligar o servidor")

    def _copiar_token(self) -> None:
        token = self._access_token or obter_api_token(criar=False)
        if not token:
            self.lbl_feedback.config(text="Ligue o servidor para gerar o token de acesso.")
            return
        try:
            self.clipboard_clear()
            self.clipboard_append(token)
            self.update_idletasks()
            self.lbl_feedback.config(text="Token copiado. No celular, abra a URL e toque em CFG para colar.")
        except Exception as exc:
            self.lbl_feedback.config(text=f"Falha ao copiar token: {exc}")

    def _render_log(self, log_text: str) -> None:
        self.txt_log.config(state="normal")
        self.txt_log.delete("1.0", "end")
        self.txt_log.insert("1.0", log_text)
        self.txt_log.see("end")
        self.txt_log.config(state="disabled")

    def _poll_once(self) -> None:
        if self._busy:
            return

        def worker() -> None:
            try:
                st = get_status()
                lg = tail_log(60)
                self.after(0, lambda: (self._render_status(st), self._render_log(lg)))
            except Exception as exc:
                self.after(0, lambda: self.lbl_feedback.config(text=f"Erro ao ler status: {exc}"))

        threading.Thread(target=worker, daemon=True).start()

    def _schedule_poll(self, initial: bool = False) -> None:
        if initial:
            self._poll_once()
        self.after(2000, lambda: self._schedule_poll(initial=False))

    def _run_action(self, action: str) -> None:
        if self._busy:
            return
        self._set_busy(True)
        self.lbl_feedback.config(text=f"Executando {action.upper()}...")

        def worker() -> None:
            try:
                if action == "start":
                    res = start_server()
                elif action == "stop":
                    res = stop_server()
                elif action == "restart":
                    res = restart_server()
                else:
                    res = {"message": "Ação desconhecida.", "status": get_status()}

                st = res.get("status") or get_status()
                lg = tail_log(60)
                msg = res.get("message", "Concluído.")
                self.after(
                    0,
                    lambda: (
                        self.lbl_feedback.config(text=msg),
                        self._render_status(st),
                        self._render_log(lg),
                    ),
                )
            except Exception as exc:
                self.after(0, lambda: self.lbl_feedback.config(text=f"Falha: {exc}"))
            finally:
                self.after(0, lambda: self._set_busy(False))

        threading.Thread(target=worker, daemon=True).start()

    def _on_toggle_power(self) -> None:
        if self._last_status == "ONLINE":
            self._run_action("stop")
        else:
            self._run_action("start")


def main() -> None:
    app = AlfredDesktopManager()
    app.mainloop()


if __name__ == "__main__":
    main()
