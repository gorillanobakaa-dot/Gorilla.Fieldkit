# Como o arnês aprende com um erro

## Trilha simples

Pense numa loja com um caderno ao lado da caixa. Quando algo dá errado, alguém anota. Depois a causa é corrigida,
cola-se um aviso na parede ("nunca mais") e acrescenta-se um passo à lista de abertura.

O Fieldkit mantém esse caderno para você, em segundo plano. Acontecem quatro coisas:

1. O erro é anotado.
2. É corrigido na origem, com um teste que falharia se o erro voltasse.
3. Entram uma regra e um passo da lista, que o próximo ajudante lê antes de agir.
4. A próxima versão leva a correção a cada instalação.

Não é um modelo que se treina sozinho: é um arnês que guarda o que aprendeu, para você não precisar lembrar nem
explicar duas vezes.

Ainda não feito: um erro ainda é notado por uma pessoa ou por um alarme. Linhas abertas: G19.544 e G19.548, passo 8.

## Trilha do desenvolvedor

`fieldkit lessons mistake` → correção no código com teste (`fieldkit mutate`) → regra em
`fieldkit/method/dont.yaml` → passo em `cookbook.yaml` → linha do plano → próxima versão pública.
Contagem: `fk learned --days N`. Em 2026-12-29, em 365 dias: 593 regras, 436 passos, 63 portões, 318 assinaturas.
