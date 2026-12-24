# ALFRED // POLÍTICA DE PRIVACIDADE

**Versão 2026-12-24**

## 1. COMPROMISSO LOCAL-FIRST E CONTROLADOR

O ALFRED foi projetado para funcionar no seu computador. A coleta de dados é local e não fica guardada em um servidor universal. No fluxo padrão, os dados ficam no seu dispositivo e o próprio operador controla a máquina, a conta e as configurações; os mantenedores não mantêm uma nuvem central responsável por reunir seu histórico, arquivos, anotações, voz, capturas de tela, rotina ou calendário. Quando você acessa o ALFRED pelo celular usando o Tailscale, o navegador conecta diretamente ao servidor do seu computador; a tailnet transporta a conexão, mas o armazenamento permanece local.

## 2. DADOS ARMAZENADOS NO DISPOSITIVO

Ficam no seu computador, em dados/, dados/runtime e pastas locais do ALFRED, com isolamento por conta quando aplicável:

- Conta e autenticação: nome de usuário, nome de exibição, bio, avatar, hash de senha com salt, sessões, token pessoal do servidor, papel/permissões, aceite e versão dos termos.
- Conversa e memória: mensagens e respostas, contexto e resumos, aprendizados explícitos, preferências, registros de uso das ferramentas e estado de personalidade ou emulação de emoções. A memória de conversa aplica limites de armazenamento e sanitização de segredos óbvios, que não é infalível.
- Configurações: tema, notificações no PC, preferências de rotina e retenção, quantidade de quadros de vídeo e fontes ICS configuradas.
- Rotina: identificador da conta, data/hora, nomes de aplicativos e domínios de sites. Não são registrados caminhos de arquivos, conteúdo de mensagens, parâmetros de URL, senhas ou telas.
- Calendário: títulos, descrições, locais, datas, origem, identificador ICS e eventos importados ou criados localmente.
- Anexos, voz, tela e vídeo: conteúdo de arquivos e pastas anexados, imagens, texto de OCR, áudio processado e quadros extraídos de vídeos, usados apenas para atender à solicitação.
- Logs e notificações: registros operacionais, histórico de notificações e indicadores de entrega por Telegram ou notificação do sistema.
- Servidor e HUD: token do servidor, sessões autenticadas, endereços locais ou da tailnet e registros de acesso necessários ao funcionamento e à segurança.

## 3. VOZ, WAKEWORD E VOICE LINK

A escuta da wakeword e o processamento de voz ocorrem localmente. O modelo da wakeword e os componentes de transcrição e síntese ficam no dispositivo, quando instalados. O áudio do microfone é usado para detectar a palavra de ativação e durante a sessão do Voice Link; ele não é enviado a um servidor universal do ALFRED nem mantido como arquivo permanente de voz. O Voice Link exibe status, nível de áudio e botão de encerramento, e o microfone deixa de ser usado quando a sessão é fechada.

## 4. TELA, OCR, ANEXOS E VÍDEO

A captura de tela só acontece quando você pede, por exemplo com "Olhe isso" ou "verifique esse texto na minha tela". A leitura de texto usa OCR local com Tesseract/pytesseract quando disponível. A análise de vídeo extrai quadros localmente, usando OpenCV, PyAV ou ffmpeg conforme a instalação, e os quadros temporários são usados para a análise visual local e descartados ao final do processo. Anexos e pastas são lidos localmente com limites de tamanho, quantidade e profundidade; diretórios e arquivos sensíveis conhecidos, como .env, chaves, certificados e credenciais, são bloqueados. Não há monitoramento contínuo de tela nem envio automático desses materiais para nuvens do ALFRED.

## 5. ROTINA E APRENDIZADO DE HÁBITOS

Quando o aprendizado de rotina está ativo, o ALFRED registra apenas nomes de aplicativos e domínios de sites, associados à conta e ao horário de uso, para resumir sua rotina por período do dia. O padrão é reter 30 dias, com limite configurável de 1 a 365 dias e no máximo 5.000 eventos; os registros ficam em arquivo local com permissão restrita. Você pode desativar o aprendizado em CONFIGURAÇÕES > SISTEMA, impedir o uso da rotina como contexto nas respostas, limpar os dados de rotina pelas ferramentas do ALFRED ou remover manualmente o arquivo local.

## 6. CALENDÁRIO E FONTES ICS

Eventos criados, importados ou sincronizados ficam armazenados localmente no calendário do ALFRED, separados por conta. Você pode importar arquivos .ics, exportar seus eventos e configurar fontes locais ou URLs HTTPS. Ao sincronizar uma fonte remota, o ALFRED faz a requisição diretamente ao endereço configurado, com validação contra acessos indevidos a endereços internos (SSRF), e o servidor da fonte pode registrar dados técnicos da conexão, como endereço IP e cabeçalhos usuais. Remova fontes e eventos que não deseja manter.

## 7. MODELOS LOCAIS, PESQUISA WEB, LINKS E SERVIÇOS OPCIONAIS

No fluxo padrão, a compreensão de texto e a análise de imagens usam modelos locais via Ollama e outros componentes instalados no dispositivo. Quando você pede pesquisa na internet, as consultas são enviadas diretamente a provedores públicos de busca escolhidos para a consulta e ficam sujeitas às políticas desses terceiros. A leitura ou abertura de um link acessa diretamente o site de destino, que pode registrar o acesso. Ao configurar fontes ICS remotas, o pedido vai ao servidor indicado. Se você habilitar notificações por Telegram, o título e o conteúdo da notificação são enviados ao Telegram por meio da API do bot; notificações no PC usam o serviço nativo do sistema operacional. O Tailscale é usado para acesso remoto privado e trata metadados conforme suas próprias políticas. O ALFRED não vende nem compartilha seus dados com terceiros para publicidade.

## 8. SERVIDOR LOCAL, HUD E TAILSCALE

O HUD e a API do ALFRED são servidos pelo seu próprio computador. O acesso fora do loopback exige o token do servidor, que aparece somente no Manager do Servidor e não é exibido no perfil público. Para uso no celular, recomenda-se exclusivamente a tailnet privada do Tailscale, com o servidor iniciado pelo Manager ou por comando manual; não exponha a porta na internet aberta. Tokens, senhas e dispositivos ligados à sua conta ou à sua tailnet são de sua responsabilidade.

## 9. SEGURANÇA E RETENÇÃO

O ALFRED adota senhas com hash PBKDF2-SHA256 e salt, permissões restritas em arquivos de configuração e rotina, validação de links contra SSRF, bloqueio de anexos sensíveis e confirmação para operações de maior risco. Nenhum sistema é absolutamente seguro; mantenha o sistema operacional atualizado, proteja o acesso físico ao computador e revise permissões. Os dados permanecem no dispositivo até serem substituídos, podados pelos limites técnicos, apagados por você ou removidos com a conta ou a pasta de dados. Backups e cópias manuais feitas por você seguem regras próprias de retenção.

## 10. COMPARTILHAMENTO, VENDA E TRANSFERÊNCIA

O ALFRED não mantém servidor universal e os mantenedores não recebem seus dados pessoais pelo uso normal do aplicativo. Não há venda de dados. Compartilhamentos só ocorrem quando você aciona um serviço de terceiros indicado nesta política, quando utiliza uma integração configurada por você ou quando isso é necessário para atender a uma obrigação legal aplicável ao responsável pelo tratamento no seu ambiente.

## 11. SEUS DIREITOS E CONTROLE

Você pode visualizar, editar e excluir dados nas telas de CONFIGURAÇÕES, memória, database e contas; limpar a rotina; remover eventos e fontes de calendário; apagar anotações, conversas e memórias; e desconectar integrações como Telegram. Excluir a conta remove o cadastro e a pasta local do usuário. Registros mantidos em arquivos compartilhados do dispositivo, como rotina, calendário, memória de conversa e logs, podem exigir limpeza separada nas ferramentas correspondentes ou remoção manual da pasta de dados do ALFRED. Para eliminar todo o histórico local, encerre o ALFRED, faça backup se necessário e remova a pasta de dados do aplicativo. Você também pode deixar de usar o ALFRED e desinstalá-lo.

## 12. ALTERAÇÕES E TRANSPARÊNCIA

Esta política pode ser atualizada quando novas ferramentas, fontes de dados ou integrações forem adicionadas. A versão vigente é 2026-12-24. A coleta de dados é local e não fica guardada em um servidor universal. A versão e o texto completo ficam disponíveis no aplicativo e na interface web, e mudanças relevantes podem exigir novo aceite.
