# ALFRED // Política de Privacidade

Versão 2026-12-22

## 1. Compromisso local-first
O ALFRED foi projetado para funcionar no seu computador. A coleta de dados é local e não fica guardada em um servidor universal. Não existe uma nuvem central do ALFRED responsável por reunir seu histórico, arquivos, anotações, voz ou capturas de tela.

## 2. Dados armazenados no dispositivo
Ficam no seu computador, em `dados/runtime` e nos arquivos locais do ALFRED:
- conta, nome de exibição, bio, avatar, hash da senha e token pessoal do servidor;
- sessões salvas, contas locais e preferências da interface;
- histórico e contexto de conversa, memórias, anotações, prazos, missões e logs;
- registros de personalidade e uso das ferramentas.

## 3. Voz e wakeword
A escuta da wakeword e o canal de voz são processados localmente. O áudio não é armazenado em servidor universal. Quando o Voice Link é aberto, o microfone é usado somente durante a sessão de voz.

## 4. Análise de tela e OCR
A ferramenta de análise de tela só captura a tela quando você pede, por exemplo com "Olhe isso" ou "verifique esse texto na minha tela". A leitura de texto usa OCR local (Tesseract e pytesseract). As capturas temporárias ficam no armazenamento local do runtime e não são enviadas para um servidor universal.

## 5. Modelos locais e pesquisa
A síntese e a compreensão de texto usam modelos locais (Ollama). Quando você solicita pesquisa na internet, as consultas são feitas a provedores públicos escolhidos para a busca e ficam sujeitas às políticas desses terceiros.

## 6. Servidor local / HUD
O HUD e a API do ALFRED são servidos pelo seu próprio computador. O acesso remoto, quando habilitado, exige token do servidor e deve ser usado apenas em redes confiáveis. Tokens individuais aparecem somente no Manager do Servidor, não no perfil público.

## 7. Seus direitos e controle
Você pode visualizar, editar e excluir seus dados nas telas de perfil, memória, database e contas. Excluir a conta remove os arquivos locais do usuário. Você também pode apagar manualmente a pasta local de dados do ALFRED se desejar remover todo o histórico do dispositivo.

## 8. Transparência
Esta política pode ser atualizada quando novas ferramentas forem adicionadas. A versão vigente é 2026-12-22. A coleta de dados é local e não fica guardada em um servidor universal.
