<!-- lang: pt, translated from GLOSSARY-PLAIN.md -->

# Glossário em linguagem simples: termos de campo, explicações e termos de informática

Muitas palavras do Fieldkit vêm de operações de campo. Por exemplo, quem toma as decisões, o que acontece quando um posto não responde ou quando um computador é considerado "queimado". Quem criou o Fieldkit conhece bem essas palavras. Aqui você encontra uma explicação simples para cada uma e o termo de informática que uma pessoa que programa procuraria.

Para saber como cada ferramenta funciona, use `fieldkit explain TOOL`, por exemplo `fieldkit explain ship`.
A explicação está no arquivo `fieldkit/desk/rationale/<tool>.yaml`.

| Termo de campo | Palavras simples | IT term |
|---|---|---|
| Cadeia de comando | Quem decide cada coisa e quem assume se alguém faltar | Leader election, role hierarchy |
| Zero (quem coordena) | A sessão que acompanha todas as tarefas e distribui o trabalho | Coordinator, control plane |
| Um posto que não responde | Um computador ou uma sessão parou de responder. Talvez já não esteja funcionando | Failed node, missed heartbeat |
| Chamada e teste de comunicação | Pedir que todos os postos respondam para saber quais ainda funcionam | Health check, liveness probe |
| Troca de comando | Outro posto assume quando quem coordena já não está disponível | Failover |
| Ficar no posto por um tempo definido | Você só mantém a tarefa se continuar avisando que está disponível | Lease |
| Trocar um comandante que perdeu contato | Quando outra pessoa ou sessão assume, quem coordenava antes já não pode dar ordens | Fencing (fencing token, epoch) |
| Postos suficientes concordam | Uma decisão só vale se mais da metade dos postos confirmar | Quorum |
| Um computador queimado | Alguém pode ter tomado o controle do computador. Por isso, já não é seguro confiar nele | Compromised host, revoked trust |
| Cancelar um passe | Fazer com que uma chave roubada ou divulgada não possa mais ser usada | Key revocation, credential rotation |
| Ordens lacradas | As instruções são escritas antes e só são abertas quando algo específico acontece | Pre-signed runbook, break-glass procedure |
| Um país que caiu | Você perde de uma vez o acesso a um fornecedor inteiro ou a uma região inteira | Regional outage, provider loss |
| Plano PACE | Há quatro formas de se comunicar: a de sempre, uma de reserva, outra se as duas primeiras falharem e uma para emergências | Redundant channels, fallback paths |
| Quanto pode ser perdido | O limite de trabalho recente que você pode perder depois de uma falha | RPO (recovery point objective) |
| Quanto tempo pode ficar fora do ar | Quanto tempo você consegue ficar sem o serviço depois de uma falha | RTO (recovery time objective) |
| O censor | Conferir o que vai ser enviado para evitar que informações privadas sejam divulgadas | Data loss prevention, secret scanning |
| Um posto de controle para todos os comboios | Todas as mudanças passam pelo mesmo lugar e são conferidas da mesma forma a cada vez | Gated CI pipeline, protected branch |
| O depósito temporário | O que você apaga fica guardado por um tempo e pode ser recuperado | Soft delete, recycle bin |
| A bandeja do comandante | As decisões que só o dono pode tomar ficam esperando num lugar só. O resto do trabalho continua | Approval queue, human in the loop |
| Uma pessoa que não chama atenção | Não deixar dados que mostrem quem fez o trabalho | Anonymization, PII minimization |
| Cada canal é uma porta | Qualquer caminho para enviar ou receber dados pode ser usado num ataque. Se uma verificação falhar, esse caminho fica bloqueado | Attack surface, fail-closed design |
| Telefone de campo entre dois postos | Uma ligação privada entre dois computadores. Cada mensagem é assinada. Assim dá para conferir de onde ela veio | Authenticated point-to-point link (HMAC) |
| Relatório de situação | Um resumo curto de como começamos, o que foi feito, o que está acontecendo e o que falta | Status report |
| Duas tentativas sem sucesso | Se a segunda tentativa também falhar, pare e deixe a tarefa para depois | Retry limit, circuit breaker |

## Como adicionar um termo

Adicione uma linha quando a explicação de uma ferramenta ou outro documento usar um termo de campo que ainda não aparece aqui. Explique com palavras simples. Na última coluna, escreva o termo exato que uma pessoa que programa procuraria.
