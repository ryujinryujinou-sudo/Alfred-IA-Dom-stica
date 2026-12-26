# Atribuições de habilidades adaptadas

O ALFRED não copia plugins nem executa código de terceiros. As habilidades em
`nucleo/habilidades_alfred.py` são textos de orientação traduzidos, condensados e
adaptados ao formato JSON do Code Studio, ao runtime local-first e à estética
NETRUNNER. As fontes originais e suas licenças estão abaixo.

| Habilidade no ALFRED | Origem | Autor | Licença | Alterações |
|---|---|---|---|---|
| `ponytail` | [Ponytail](https://github.com/DietrichGebert/ponytail) (`skills/ponytail`) | DietrichGebert | MIT | Tradução para pt-BR, condensação e adaptação ao Code Studio |
| `revisao_senior` | [Ponytail](https://github.com/DietrichGebert/ponytail) (`skills/ponytail-review` e `ponytail-audit`) | DietrichGebert | MIT | Tradução, fusão das duas revisões e adaptação ao modo somente leitura |
| `unslop` | [Unslop](https://github.com/heydamir/unslop) (`skills/unslop`) | Damir Sokolovsky (`@heydamir`) | CC BY 4.0 | Tradução, condensação e adaptação à identidade NETRUNNER |

## Ponytail (MIT)

Copyright (c) 2026 DietrichGebert

Permission is hereby granted, free of charge, to any person obtaining a copy of
this software and associated documentation files (the "Software"), to deal in
the Software without restriction, including without limitation the rights to
use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies
of the Software, and to permit persons to whom the Software is furnished to do
so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

## Unslop (CC BY 4.0)

"Unslop" foi criado por Damir Sokolovsky (`@heydamir`) e publicado em
<https://github.com/heydamir/unslop> sob a licença
[Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/).

A versão do ALFRED é uma adaptação não oficial: o texto foi traduzido para
português do Brasil, resumido e ajustado ao Code Studio. O autor original não
endossa esta adaptação.

## Fontes avaliadas e não integradas

- [google/elephant-goldfish-model](https://github.com/google/elephant-goldfish-model):
  metodologia boa, mas o fluxo completo depende de subagentes com contexto
  fresco e múltiplas fases; o custo/benefício não compensa no modelo local de
  7B e contexto de 4096 tokens.
- [anthropics/claude-plugins-official](https://github.com/anthropics/claude-plugins-official/tree/main/plugins/claude-code-setup):
  específico do Claude Code, somente recomendação de automações; não agrega ao
  runtime do ALFRED.
- [Panniantong/Agent-Reach](https://github.com/Panniantong/agent-reach):
  amplo, mas exige cookies/login, navegador dedicado, `yt-dlp` e scraping de
  redes sociais; conflita com a política local-first/SSRF e aumenta a superfície
  de segurança sem necessidade comprovada.
