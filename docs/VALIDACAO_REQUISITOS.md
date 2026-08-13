# Validação do PDF - Desafio Técnico: Agente Bancário Inteligente

Auditoria realizada contra as sete páginas do PDF original fornecido pelo desafio.

| Requisito | Situação | Evidência principal |
| --- | --- | --- |
| Quatro agentes especializados | Atendido | `src/agents/` contém triagem, crédito, entrevista e câmbio |
| Autenticação por CPF e nascimento | Atendido | `TriageAgent` + `CustomerRepository` |
| Até três falhas consecutivas | Atendido | Estado `auth_attempts` e teste de encerramento na terceira falha |
| Operações somente após autenticação | Atendido | Router e `AuthenticatedCustomerContext` |
| Consulta de limite | Atendido | `CreditService.get_current_credit_limit` |
| Pedido formal de aumento | Atendido | `CreditRequestRepository.create` |
| Cinco colunas exatas no CSV | Atendido | Migração automática e teste de schema |
| Pedido inicia pendente e termina aprovado/rejeitado | Atendido | Serviço determinístico e testes de persistência |
| Decisão baseada em `score_limite.csv` | Atendido | `ScoreLimitRepository` |
| Entrevista oferecida após rejeição | Atendido | Estado `OFFER_INTERVIEW` |
| Cinco perguntas financeiras | Atendido | `InterviewService.FIELDS` |
| Fórmula ponderada e score 0-1000 | Atendido | `calculate_credit_score` e testes de clamp |
| Persistência do novo score | Atendido | `CustomerRepository.update_score` |
| Retorno à reanálise de crédito | Atendido | Estado `RETRY_CREDIT` reutiliza o valor anterior |
| Cotação atual por API externa | Atendido | AwesomeAPI, campo `bid` e timestamp da fonte |
| Encerramento amigável do fluxo de câmbio | Atendido | Retorno implícito à triagem após a resposta |
| Encerramento a qualquer momento | Atendido | `end_conversation` antes da execução do agente |
| Tom objetivo e sem repetições desnecessárias | Atendido | Resposta contextual estruturada da Groq |
| Escopos e handoffs invisíveis | Atendido | Router central e serviços separados |
| Erros controlados | Atendido | Exceções de domínio, mensagens amigáveis e logs técnicos |
| UI Streamlit | Atendido | `app.py` usa chat, sessão e indicador de IA ativa |
| README com seções obrigatórias | Atendido | README inclui visão geral, arquitetura, funcionalidades, desafios, escolhas e tutorial |
| Repositório público no GitHub | Pendente externo | Exige autorização e conta GitHub do responsável pela entrega |

## Comandos de validação

```powershell
python -m pytest -m "not groq_integration"
python -m pytest -m groq_integration
python -m streamlit run app.py
```

Os testes automatizados não usam os CSVs reais do diretório `data/`. A integração Groq e a consulta ao vivo da AwesomeAPI são verificações separadas porque dependem de serviços externos.
