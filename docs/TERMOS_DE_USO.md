# ALFRED // TERMOS DE USO

**Versão 2026-12-24**

## 1. OBJETO E ACEITE

Estes Termos de Uso regulam o uso do ALFRED, assistente pessoal local-first executado no computador do próprio operador. Ao criar uma conta, entrar no ALFRED ou utilizar suas ferramentas, você declara que leu e aceita estes Termos de Uso e a Política de Privacidade na versão vigente. A coleta de dados é local e não fica guardada em um servidor universal.

## 2. CARÁTER LOCAL-FIRST E SERVIÇOS DE TERCEIROS

O ALFRED funciona na sua máquina e pode usar modelos locais, arquivos locais e recursos do sistema operacional. Algumas funções dependem de serviços de terceiros acionados por você ou necessários à tarefa, como pesquisa na internet, leitura e abertura de links, fontes de calendário ICS, notificações, Telegram, Tailscale, repositórios de pacotes e download de modelos. Esses serviços seguem suas próprias políticas e termos. O ALFRED não mantém um servidor universal com seus dados pessoais.

## 3. CONTAS, CREDENCIAIS E SEGURANÇA

As contas são locais ao dispositivo ou à instalação do ALFRED. Senhas são armazenadas apenas como hash com salt, nunca em texto puro. Sessões, tokens pessoais e o token do servidor são credenciais de acesso e devem ser mantidos em sigilo. A conta administrativa local é protegida e não pode ser excluída pela interface. Você é responsável por proteger seu computador, sua conta, seus tokens e os dispositivos que acessam o servidor do ALFRED.

## 4. TERMINAL NEURAL, MEMÓRIA, PERSONALIDADE E ANEXOS

O Terminal Neural permite conversar, pedir análises e acionar ferramentas. O ALFRED pode manter contexto de conversa, memórias, anotações e aprendizados locais por conta e simular traços de personalidade e emoções para tornar a interação mais natural; essa emulação é computacional e não representa sentimentos ou consciência reais. O botão ANEXAR aceita arquivos variados, imagens, áudios, vídeos e pastas inteiras, sujeito a limites de tamanho, quantidade e profundidade. Você declara ter autorização para fornecer os arquivos analisados e entende que respostas geradas por modelos de linguagem podem conter erros, omissões ou interpretações imprecisas.

## 5. VOZ, WAKEWORD, TELA, OCR E VÍDEO

Os recursos de voz, wakeword, transcrição, síntese, análise de tela, OCR e análise de vídeo são processados localmente no fluxo padrão. A wakeword mantém escuta local do microfone apenas para detectar a palavra de ativação e abrir o Voice Link; o microfone é usado durante a sessão de voz. A captura de tela ocorre somente quando você solicita uma análise ou pergunta relacionada à tela, sem monitoramento contínuo em segundo plano. Na análise de vídeo, quadros são extraídos e processados localmente para descrever o conteúdo. Você não deve capturar, anexar ou analisar telas, imagens, vídeos ou conversas de terceiros sem autorização ou base legal adequada.

## 6. ROTINA, CALENDÁRIO E LEITURA DE LINKS

A análise de rotina registra apenas nomes de aplicativos e domínios de sites usados, por conta, para ajudar o ALFRED a compreender seus hábitos; ela não captura telas, senhas, mensagens ou conteúdo de páginas. O aprendizado de rotina e seu uso como contexto podem ser desativados nas Configurações, e a retenção é limitada e configurável. O calendário local permite criar, editar, excluir, importar e exportar eventos e sincronizar fontes ICS configuradas. A leitura e a abertura de links usam validações de segurança, mas o conteúdo externo continua sendo de responsabilidade de seus autores e você deve verificar sua veracidade e adequação antes de confiar nele.

## 7. CODE STUDIO, TERMINAL, DIAGNÓSTICO E AUTOMAÇÕES

O Code Studio pode gerar código e criar ou alterar arquivos e pastas no seu computador, com execução, testes e depuração assistidos. O terminal, o diagnóstico do sistema, os prazos, as missões e o Centro Multitarefa executam ações autorizadas por você. Operações sensíveis podem exigir confirmação e ser registradas em logs locais. Você deve revisar código, comandos e alterações antes de executá-los ou publicá-los, manter backups e usar essas funções apenas no seu próprio equipamento ou em sistemas para os quais tenha autorização expressa.

## 8. CONFIGURAÇÕES, TEMAS, INSTALADOR E MULTIPLATAFORMA

Em CONFIGURAÇÕES ficam PERFIL, CONTAS, TEMAS e SISTEMA, incluindo notificações, rotina, calendário, quadros de vídeo e servidor. O tema NETRUNNER é o padrão e a troca de tema altera apenas a identidade visual. O instalador universal e os integradores para Linux, Windows e macOS podem criar ambiente virtual, instalar dependências, baixar modelos, registrar serviços e atalhos e ajustar configurações do sistema; você é responsável por revisar essas alterações e por privilégios administrativos concedidos durante a instalação.

## 9. SERVIDOR LOCAL, HUD E USO NO CELULAR VIA TAILSCALE

O servidor/HUD do ALFRED roda na sua máquina. A wakeword e o Voice Link não iniciam o servidor automaticamente; ele é iniciado pelo Manager do Servidor, pela wakeword configurada para isso ou por comando manual. O acesso remoto exige o token do servidor, exibido somente no Manager, e deve ocorrer em rede privada e confiável, como a sua tailnet do Tailscale. Não exponha a porta do servidor diretamente na internet nem compartilhe o token. Você é responsável pela configuração da tailnet, pelos dispositivos conectados e pelo uso adequado do acesso remoto.

## 10. LIMITES DE ANEXOS E CONTEÚDO SENSÍVEL

O ALFRED bloqueia diretórios, nomes e extensões sensíveis conhecidos, como .env, chaves privadas, certificados e arquivos de credenciais, e aplica limites de leitura e processamento. Esses bloqueios são medidas de proteção, mas não garantem detecção de todo conteúdo sensível. Não anexe segredos, credenciais, dados pessoais de terceiros ou material confidencial sem necessidade e autorização. Em caso de dúvida, não envie o arquivo ou remova o conteúdo sensível antes.

## 11. USO ADEQUADO

Você se compromete a usar o ALFRED para fins legítimos, respeitando a legislação aplicável, os direitos de terceiros e os termos dos serviços externos que acionar. É proibido usar o ALFRED para causar danos, distribuir malware, invadir ou acessar sistemas sem autorização, violar privacidade, assediar pessoas, contornar controles de segurança, realizar vigilância ilícita ou praticar discriminação. O descumprimento pode resultar em restrição de uso e exclusão de dados locais conforme a legislação.

## 12. DADOS, EXCLUSÃO E ENCERRAMENTO

O tratamento de dados é descrito na Política de Privacidade, que integra estes Termos. Você pode alterar seu perfil, trocar de conta, sair ou excluir sua própria conta em CONFIGURAÇÕES > CONTAS. A exclusão remove o cadastro da conta e a pasta local do usuário; registros mantidos em arquivos compartilhados do dispositivo, como rotina, calendário, memória de conversa e logs, podem exigir limpeza nas ferramentas correspondentes ou remoção manual da pasta de dados do ALFRED. A conta administrativa local é protegida. Você pode encerrar o uso removendo o ALFRED e seus dados locais.

## 13. CONTEÚDO GERADO, GARANTIAS E RESPONSABILIDADE

O ALFRED é fornecido no estado em que se encontra, sem garantia de funcionamento contínuo, livre de erros ou adequação a um propósito específico. Respostas, pesquisas, análises de tela, vídeo, OCR, código e diagnósticos são auxiliares e podem ser imprecisos, incompletos ou desatualizados; não substituem revisão humana nem orientação profissional, jurídica, médica, financeira ou de segurança. Na máxima extensão permitida pela legislação aplicável, os mantenedores não respondem por danos indiretos, perda de dados, decisões tomadas com base nas saídas, falhas de serviços de terceiros ou alterações feitas por você no sistema. Nada nestes Termos afasta direitos irrenunciáveis ou obrigações legais aplicáveis.

## 14. ALTERAÇÕES E VIGÊNCIA

Estes Termos podem ser atualizados quando novas ferramentas, fontes de dados ou integrações forem adicionadas. A versão vigente é 2026-12-24 e fica visível no aplicativo e na interface web. A continuidade do uso após a publicação de uma nova versão indica concordância com o texto atualizado, e o aceite poderá ser solicitado novamente em atualizações relevantes.

## 15. ACEITE

Ao marcar a caixa de aceite na tela de login ou de cadastro, você concorda com estes Termos de Uso e com a Política de Privacidade na versão vigente (2026-12-24).
