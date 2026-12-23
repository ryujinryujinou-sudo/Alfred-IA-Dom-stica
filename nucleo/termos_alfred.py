"""Documentos legais e avisos de privacidade local do ALFRED."""
from __future__ import annotations

VERSAO_TERMOS = "2026-12-22"
TERMOS_TITULO = "Termos de Uso"
PRIVACIDADE_TITULO = "Política de Privacidade"
AVISO_LOCAL = "A coleta de dados é local e não fica guardada em um servidor universal."

TERMOS_TEXTO = f"""ALFRED // TERMOS DE USO
Versão {VERSAO_TERMOS}

1. OBJETO
O ALFRED é um assistente pessoal local-first executado no seu próprio computador. Ao criar uma conta ou entrar no ALFRED, você declara que leu e aceita estes Termos de Uso e a Política de Privacidade.

2. COLETA E ARMAZENAMENTO LOCAL
A coleta de dados é local e não fica guardada em um servidor universal. Contas, senhas (armazenadas apenas como hash), sessões, preferências, histórico, anotações, missões e memórias permanecem no armazenamento local do seu dispositivo, dentro da pasta de dados do ALFRED.

3. RECURSOS DE VOZ, TELA E OCR
Os recursos de voz, wakeword, transcrição, síntese, análise de tela e OCR (Tesseract/pytesseract) são processados localmente. A captura de tela ocorre apenas quando você solicita uma análise ou pergunta relacionada à tela; não há monitoramento contínuo em segundo plano. Imagens e textos capturados para contexto não são enviados para servidores universais do ALFRED.

4. PESQUISA WEB E SERVIÇOS DE TERCEIROS
Quando você pede uma pesquisa na internet ou usa uma integração externa, as consultas necessárias podem ser enviadas diretamente ao provedor escolhido. Esses serviços seguem as próprias políticas de privacidade. O ALFRED não mantém um servidor universal com seus dados pessoais.

5. SERVIDOR LOCAL E ACESSO REMOTO
O servidor/HUD do ALFRED roda na sua máquina e é destinado ao acesso local ou à sua rede privada. O acesso remoto exige o token do servidor. Mantenha seus tokens, senhas e dispositivos protegidos; você é responsável pelas credenciais da sua conta.

6. USO ADEQUADO
Você se compromete a usar o ALFRED para fins legítimos, respeitando a legislação aplicável e os direitos de terceiros. Não utilize automações, terminal, Code Studio ou diagnóstico para causar danos ou acessar sistemas sem autorização.

7. CONTAS E DADOS
Você pode alterar seu perfil, trocar de conta, sair ou excluir sua própria conta na aba de perfil. A exclusão remove os dados locais associados à conta. A conta administrativa local é protegida e não pode ser excluída pela interface.

8. ACEITE
Ao marcar a caixa de aceite na tela de login ou de cadastro, você concorda com estes Termos de Uso e com a Política de Privacidade na versão vigente ({VERSAO_TERMOS}).
"""

PRIVACIDADE_TEXTO = f"""ALFRED // POLÍTICA DE PRIVACIDADE
Versão {VERSAO_TERMOS}

1. COMPROMISSO LOCAL-FIRST
O ALFRED foi projetado para funcionar no seu computador. A coleta de dados é local e não fica guardada em um servidor universal. Não existe uma nuvem central do ALFRED responsável por reunir seu histórico, arquivos, anotações, voz ou capturas de tela.

2. DADOS ARMAZENADOS NO DISPOSITIVO
Ficam no seu computador, em dados/runtime e nos arquivos locais do ALFRED:
- conta, nome de exibição, bio, avatar, hash da senha e token pessoal do servidor;
- sessões salvas, contas locais e preferências da interface;
- histórico e contexto de conversa, memórias, anotações, prazos, missões e logs;
- registros de personalidade e uso das ferramentas.

3. VOZ E WAKEWORD
A escuta da wakeword e o canal de voz são processados localmente. O áudio não é armazenado em servidor universal. Quando o Voice Link é aberto, o microfone é usado somente durante a sessão de voz.

4. ANÁLISE DE TELA E OCR
A ferramenta de análise de tela só captura a tela quando você pede, por exemplo com "Olhe isso" ou "verifique esse texto na minha tela". A leitura de texto usa OCR local (Tesseract e pytesseract). As capturas temporárias ficam no armazenamento local do runtime e não são enviadas para um servidor universal.

5. MODELOS LOCAIS E PESQUISA
A síntese e a compreensão de texto usam modelos locais (Ollama). Quando você solicita pesquisa na internet, as consultas são feitas a provedores públicos escolhidos para a busca e ficam sujeitas às políticas desses terceiros.

6. SERVIDOR LOCAL / HUD
O HUD e a API do ALFRED são servidos pelo seu próprio computador. O acesso remoto, quando habilitado, exige token do servidor e deve ser usado apenas em redes confiáveis. Tokens individuais aparecem somente no Manager do Servidor, não no perfil público.

7. SEUS DIREITOS E CONTROLE
Você pode visualizar, editar e excluir seus dados nas telas de perfil, memória, database e contas. Excluir a conta remove os arquivos locais do usuário. Você também pode apagar manualmente a pasta local de dados do ALFRED se desejar remover todo o histórico do dispositivo.

8. TRANSPARÊNCIA
Esta política pode ser atualizada quando novas ferramentas forem adicionadas. A versão vigente é {VERSAO_TERMOS}. A coleta de dados é local e não fica guardada em um servidor universal.
"""

DOCUMENTOS = {
    "uso": {"titulo": TERMOS_TITULO, "texto": TERMOS_TEXTO},
    "privacidade": {"titulo": PRIVACIDADE_TITULO, "texto": PRIVACIDADE_TEXTO},
}


def documento(tipo: str) -> dict[str, str]:
    chave = str(tipo or "").strip().lower()
    if chave in {"termos", "termos de uso", "uso"}:
        chave = "uso"
    return dict(DOCUMENTOS.get(chave) or DOCUMENTOS["uso"])
