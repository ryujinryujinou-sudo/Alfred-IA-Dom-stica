"""Documentos legais e avisos de privacidade local do ALFRED."""
from __future__ import annotations

VERSAO_TERMOS = "2026-12-24"
TERMOS_TITULO = "Termos de Uso"
PRIVACIDADE_TITULO = "Política de Privacidade"
AVISO_LOCAL = "A coleta de dados é local e não fica guardada em um servidor universal."

TERMOS_TEXTO = f"""ALFRED // TERMOS DE USO
Versão {VERSAO_TERMOS}

1. OBJETO E ACEITE
Estes Termos de Uso regulam o uso do ALFRED, assistente pessoal local-first executado no computador do próprio operador. Ao criar uma conta, entrar no ALFRED ou utilizar suas ferramentas, você declara que leu e aceita estes Termos de Uso e a Política de Privacidade na versão vigente. {AVISO_LOCAL}

2. CARÁTER LOCAL-FIRST E SERVIÇOS DE TERCEIROS
O ALFRED funciona na sua máquina e pode usar modelos locais, arquivos locais e recursos do sistema operacional. Algumas funções dependem de serviços de terceiros acionados por você ou necessários à tarefa, como pesquisa na internet, leitura e abertura de links, fontes de calendário ICS, notificações, Telegram, Tailscale, repositórios de pacotes e download de modelos. Esses serviços seguem suas próprias políticas e termos. O ALFRED não mantém um servidor universal com seus dados pessoais.

3. CONTAS, CREDENCIAIS E SEGURANÇA
As contas são locais ao dispositivo ou à instalação do ALFRED. Senhas são armazenadas apenas como hash com salt, nunca em texto puro. Sessões, tokens pessoais e o token do servidor são credenciais de acesso e devem ser mantidos em sigilo. A conta administrativa local é protegida e não pode ser excluída pela interface. Você é responsável por proteger seu computador, sua conta, seus tokens e os dispositivos que acessam o servidor do ALFRED.

4. TERMINAL NEURAL, MEMÓRIA, PERSONALIDADE E ANEXOS
O Terminal Neural permite conversar, pedir análises e acionar ferramentas. O ALFRED pode manter contexto de conversa, memórias, anotações e aprendizados locais por conta e simular traços de personalidade e emoções para tornar a interação mais natural; essa emulação é computacional e não representa sentimentos ou consciência reais. O botão ANEXAR aceita arquivos variados, imagens, áudios, vídeos e pastas inteiras, sujeito a limites de tamanho, quantidade e profundidade. Você declara ter autorização para fornecer os arquivos analisados e entende que respostas geradas por modelos de linguagem podem conter erros, omissões ou interpretações imprecisas.

5. VOZ, WAKEWORD, TELA, OCR E VÍDEO
Os recursos de voz, wakeword, transcrição, síntese, análise de tela, OCR e análise de vídeo são processados localmente no fluxo padrão. A wakeword mantém escuta local do microfone apenas para detectar a palavra de ativação e abrir o Voice Link; o microfone é usado durante a sessão de voz. A captura de tela ocorre somente quando você solicita uma análise ou pergunta relacionada à tela, sem monitoramento contínuo em segundo plano. Na análise de vídeo, quadros são extraídos e processados localmente para descrever o conteúdo. Você não deve capturar, anexar ou analisar telas, imagens, vídeos ou conversas de terceiros sem autorização ou base legal adequada.

6. ROTINA, CALENDÁRIO E LEITURA DE LINKS
A análise de rotina registra apenas nomes de aplicativos e domínios de sites usados, por conta, para ajudar o ALFRED a compreender seus hábitos; ela não captura telas, senhas, mensagens ou conteúdo de páginas. O aprendizado de rotina e seu uso como contexto podem ser desativados nas Configurações, e a retenção é limitada e configurável. O calendário local permite criar, editar, excluir, importar e exportar eventos e sincronizar fontes ICS configuradas. A leitura e a abertura de links usam validações de segurança, mas o conteúdo externo continua sendo de responsabilidade de seus autores e você deve verificar sua veracidade e adequação antes de confiar nele.

7. CODE STUDIO, TERMINAL, DIAGNÓSTICO E AUTOMAÇÕES
O Code Studio pode gerar código e criar ou alterar arquivos e pastas no seu computador, com execução, testes e depuração assistidos. O terminal, o diagnóstico do sistema, os prazos, as missões e o Centro Multitarefa executam ações autorizadas por você. Operações sensíveis podem exigir confirmação e ser registradas em logs locais. Você deve revisar código, comandos e alterações antes de executá-los ou publicá-los, manter backups e usar essas funções apenas no seu próprio equipamento ou em sistemas para os quais tenha autorização expressa.

8. CONFIGURAÇÕES, TEMAS, INSTALADOR E MULTIPLATAFORMA
Em CONFIGURAÇÕES ficam PERFIL, CONTAS, TEMAS e SISTEMA, incluindo notificações, rotina, calendário, quadros de vídeo e servidor. O tema NETRUNNER é o padrão e a troca de tema altera apenas a identidade visual. O instalador universal e os integradores para Linux, Windows e macOS podem criar ambiente virtual, instalar dependências, baixar modelos, registrar serviços e atalhos e ajustar configurações do sistema; você é responsável por revisar essas alterações e por privilégios administrativos concedidos durante a instalação.

9. SERVIDOR LOCAL, HUD E USO NO CELULAR VIA TAILSCALE
O servidor/HUD do ALFRED roda na sua máquina. A wakeword e o Voice Link não iniciam o servidor automaticamente; ele é iniciado pelo Manager do Servidor, pela wakeword configurada para isso ou por comando manual. O acesso remoto exige o token do servidor, exibido somente no Manager, e deve ocorrer em rede privada e confiável, como a sua tailnet do Tailscale. Não exponha a porta do servidor diretamente na internet nem compartilhe o token. Você é responsável pela configuração da tailnet, pelos dispositivos conectados e pelo uso adequado do acesso remoto.

10. LIMITES DE ANEXOS E CONTEÚDO SENSÍVEL
O ALFRED bloqueia diretórios, nomes e extensões sensíveis conhecidos, como .env, chaves privadas, certificados e arquivos de credenciais, e aplica limites de leitura e processamento. Esses bloqueios são medidas de proteção, mas não garantem detecção de todo conteúdo sensível. Não anexe segredos, credenciais, dados pessoais de terceiros ou material confidencial sem necessidade e autorização. Em caso de dúvida, não envie o arquivo ou remova o conteúdo sensível antes.

11. USO ADEQUADO
Você se compromete a usar o ALFRED para fins legítimos, respeitando a legislação aplicável, os direitos de terceiros e os termos dos serviços externos que acionar. É proibido usar o ALFRED para causar danos, distribuir malware, invadir ou acessar sistemas sem autorização, violar privacidade, assediar pessoas, contornar controles de segurança, realizar vigilância ilícita ou praticar discriminação. O descumprimento pode resultar em restrição de uso e exclusão de dados locais conforme a legislação.

12. DADOS, EXCLUSÃO E ENCERRAMENTO
O tratamento de dados é descrito na Política de Privacidade, que integra estes Termos. Você pode alterar seu perfil, trocar de conta, sair ou excluir sua própria conta em CONFIGURAÇÕES > CONTAS. A exclusão remove o cadastro da conta e a pasta local do usuário; registros mantidos em arquivos compartilhados do dispositivo, como rotina, calendário, memória de conversa e logs, podem exigir limpeza nas ferramentas correspondentes ou remoção manual da pasta de dados do ALFRED. A conta administrativa local é protegida. Você pode encerrar o uso removendo o ALFRED e seus dados locais.

13. CONTEÚDO GERADO, GARANTIAS E RESPONSABILIDADE
O ALFRED é fornecido no estado em que se encontra, sem garantia de funcionamento contínuo, livre de erros ou adequação a um propósito específico. Respostas, pesquisas, análises de tela, vídeo, OCR, código e diagnósticos são auxiliares e podem ser imprecisos, incompletos ou desatualizados; não substituem revisão humana nem orientação profissional, jurídica, médica, financeira ou de segurança. Na máxima extensão permitida pela legislação aplicável, os mantenedores não respondem por danos indiretos, perda de dados, decisões tomadas com base nas saídas, falhas de serviços de terceiros ou alterações feitas por você no sistema. Nada nestes Termos afasta direitos irrenunciáveis ou obrigações legais aplicáveis.

14. ALTERAÇÕES E VIGÊNCIA
Estes Termos podem ser atualizados quando novas ferramentas, fontes de dados ou integrações forem adicionadas. A versão vigente é {VERSAO_TERMOS} e fica visível no aplicativo e na interface web. A continuidade do uso após a publicação de uma nova versão indica concordância com o texto atualizado, e o aceite poderá ser solicitado novamente em atualizações relevantes.

15. ACEITE
Ao marcar a caixa de aceite na tela de login ou de cadastro, você concorda com estes Termos de Uso e com a Política de Privacidade na versão vigente ({VERSAO_TERMOS}).
"""

PRIVACIDADE_TEXTO = f"""ALFRED // POLÍTICA DE PRIVACIDADE
Versão {VERSAO_TERMOS}

1. COMPROMISSO LOCAL-FIRST E CONTROLADOR
O ALFRED foi projetado para funcionar no seu computador. {AVISO_LOCAL} No fluxo padrão, os dados ficam no seu dispositivo e o próprio operador controla a máquina, a conta e as configurações; os mantenedores não mantêm uma nuvem central responsável por reunir seu histórico, arquivos, anotações, voz, capturas de tela, rotina ou calendário. Quando você acessa o ALFRED pelo celular usando o Tailscale, o navegador conecta diretamente ao servidor do seu computador; a tailnet transporta a conexão, mas o armazenamento permanece local.

2. DADOS ARMAZENADOS NO DISPOSITIVO
Ficam no seu computador, em dados/, dados/runtime e pastas locais do ALFRED, com isolamento por conta quando aplicável:
- Conta e autenticação: nome de usuário, nome de exibição, bio, avatar, hash de senha com salt, sessões, token pessoal do servidor, papel/permissões, aceite e versão dos termos.
- Conversa e memória: mensagens e respostas, contexto e resumos, aprendizados explícitos, preferências, registros de uso das ferramentas e estado de personalidade ou emulação de emoções. A memória de conversa aplica limites de armazenamento e sanitização de segredos óbvios, que não é infalível.
- Configurações: tema, notificações no PC, preferências de rotina e retenção, quantidade de quadros de vídeo e fontes ICS configuradas.
- Rotina: identificador da conta, data/hora, nomes de aplicativos e domínios de sites. Não são registrados caminhos de arquivos, conteúdo de mensagens, parâmetros de URL, senhas ou telas.
- Calendário: títulos, descrições, locais, datas, origem, identificador ICS e eventos importados ou criados localmente.
- Anexos, voz, tela e vídeo: conteúdo de arquivos e pastas anexados, imagens, texto de OCR, áudio processado e quadros extraídos de vídeos, usados apenas para atender à solicitação.
- Logs e notificações: registros operacionais, histórico de notificações e indicadores de entrega por Telegram ou notificação do sistema.
- Servidor e HUD: token do servidor, sessões autenticadas, endereços locais ou da tailnet e registros de acesso necessários ao funcionamento e à segurança.

3. VOZ, WAKEWORD E VOICE LINK
A escuta da wakeword e o processamento de voz ocorrem localmente. O modelo da wakeword e os componentes de transcrição e síntese ficam no dispositivo, quando instalados. O áudio do microfone é usado para detectar a palavra de ativação e durante a sessão do Voice Link; ele não é enviado a um servidor universal do ALFRED nem mantido como arquivo permanente de voz. O Voice Link exibe status, nível de áudio e botão de encerramento, e o microfone deixa de ser usado quando a sessão é fechada.

4. TELA, OCR, ANEXOS E VÍDEO
A captura de tela só acontece quando você pede, por exemplo com "Olhe isso" ou "verifique esse texto na minha tela". A leitura de texto usa OCR local com Tesseract/pytesseract quando disponível. A análise de vídeo extrai quadros localmente, usando OpenCV, PyAV ou ffmpeg conforme a instalação, e os quadros temporários são usados para a análise visual local e descartados ao final do processo. Anexos e pastas são lidos localmente com limites de tamanho, quantidade e profundidade; diretórios e arquivos sensíveis conhecidos, como .env, chaves, certificados e credenciais, são bloqueados. Não há monitoramento contínuo de tela nem envio automático desses materiais para nuvens do ALFRED.

5. ROTINA E APRENDIZADO DE HÁBITOS
Quando o aprendizado de rotina está ativo, o ALFRED registra apenas nomes de aplicativos e domínios de sites, associados à conta e ao horário de uso, para resumir sua rotina por período do dia. O padrão é reter 30 dias, com limite configurável de 1 a 365 dias e no máximo 5.000 eventos; os registros ficam em arquivo local com permissão restrita. Você pode desativar o aprendizado em CONFIGURAÇÕES > SISTEMA, impedir o uso da rotina como contexto nas respostas, limpar os dados de rotina pelas ferramentas do ALFRED ou remover manualmente o arquivo local.

6. CALENDÁRIO E FONTES ICS
Eventos criados, importados ou sincronizados ficam armazenados localmente no calendário do ALFRED, separados por conta. Você pode importar arquivos .ics, exportar seus eventos e configurar fontes locais ou URLs HTTPS. Ao sincronizar uma fonte remota, o ALFRED faz a requisição diretamente ao endereço configurado, com validação contra acessos indevidos a endereços internos (SSRF), e o servidor da fonte pode registrar dados técnicos da conexão, como endereço IP e cabeçalhos usuais. Remova fontes e eventos que não deseja manter.

7. MODELOS LOCAIS, PESQUISA WEB, LINKS E SERVIÇOS OPCIONAIS
No fluxo padrão, a compreensão de texto e a análise de imagens usam modelos locais via Ollama e outros componentes instalados no dispositivo. Quando você pede pesquisa na internet, as consultas são enviadas diretamente a provedores públicos de busca escolhidos para a consulta e ficam sujeitas às políticas desses terceiros. A leitura ou abertura de um link acessa diretamente o site de destino, que pode registrar o acesso. Ao configurar fontes ICS remotas, o pedido vai ao servidor indicado. Se você habilitar notificações por Telegram, o título e o conteúdo da notificação são enviados ao Telegram por meio da API do bot; notificações no PC usam o serviço nativo do sistema operacional. O Tailscale é usado para acesso remoto privado e trata metadados conforme suas próprias políticas. O ALFRED não vende nem compartilha seus dados com terceiros para publicidade.

8. SERVIDOR LOCAL, HUD E TAILSCALE
O HUD e a API do ALFRED são servidos pelo seu próprio computador. O acesso fora do loopback exige o token do servidor, que aparece somente no Manager do Servidor e não é exibido no perfil público. Para uso no celular, recomenda-se exclusivamente a tailnet privada do Tailscale, com o servidor iniciado pelo Manager ou por comando manual; não exponha a porta na internet aberta. Tokens, senhas e dispositivos ligados à sua conta ou à sua tailnet são de sua responsabilidade.

9. SEGURANÇA E RETENÇÃO
O ALFRED adota senhas com hash PBKDF2-SHA256 e salt, permissões restritas em arquivos de configuração e rotina, validação de links contra SSRF, bloqueio de anexos sensíveis e confirmação para operações de maior risco. Nenhum sistema é absolutamente seguro; mantenha o sistema operacional atualizado, proteja o acesso físico ao computador e revise permissões. Os dados permanecem no dispositivo até serem substituídos, podados pelos limites técnicos, apagados por você ou removidos com a conta ou a pasta de dados. Backups e cópias manuais feitas por você seguem regras próprias de retenção.

10. COMPARTILHAMENTO, VENDA E TRANSFERÊNCIA
O ALFRED não mantém servidor universal e os mantenedores não recebem seus dados pessoais pelo uso normal do aplicativo. Não há venda de dados. Compartilhamentos só ocorrem quando você aciona um serviço de terceiros indicado nesta política, quando utiliza uma integração configurada por você ou quando isso é necessário para atender a uma obrigação legal aplicável ao responsável pelo tratamento no seu ambiente.

11. SEUS DIREITOS E CONTROLE
Você pode visualizar, editar e excluir dados nas telas de CONFIGURAÇÕES, memória, database e contas; limpar a rotina; remover eventos e fontes de calendário; apagar anotações, conversas e memórias; e desconectar integrações como Telegram. Excluir a conta remove o cadastro e a pasta local do usuário. Registros mantidos em arquivos compartilhados do dispositivo, como rotina, calendário, memória de conversa e logs, podem exigir limpeza separada nas ferramentas correspondentes ou remoção manual da pasta de dados do ALFRED. Para eliminar todo o histórico local, encerre o ALFRED, faça backup se necessário e remova a pasta de dados do aplicativo. Você também pode deixar de usar o ALFRED e desinstalá-lo.

12. ALTERAÇÕES E TRANSPARÊNCIA
Esta política pode ser atualizada quando novas ferramentas, fontes de dados ou integrações forem adicionadas. A versão vigente é {VERSAO_TERMOS}. {AVISO_LOCAL} A versão e o texto completo ficam disponíveis no aplicativo e na interface web, e mudanças relevantes podem exigir novo aceite.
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
