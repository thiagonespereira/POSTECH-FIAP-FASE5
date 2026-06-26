# Relatorio de Threat Modeling (STRIDE)

_Gerado em: 2026-06-26T19:33:55_

## Resumo executivo

- Componentes (arquetipos) analisados: **3**
- Ameacas identificadas: **10**
- Por prioridade (triagem): Alta **3** | Media **6** | Baixa **1**
- Distribuicao STRIDE: S (Spoofing): 2, T (Tampering): 2, I (Information Disclosure): 2, D (Denial of Service): 2, E (Elevation of Privilege): 1, R (Repudiation): 1
- OWASP Top 10 referenciadas: A01:2021, A02:2021, A03:2021, A05:2021, A07:2021, A08:2021, A09:2021

## Banco de Dados Relacional (RDS / Azure SQL / Cloud SQL)
- Arquetipo: `relational_db` | Elemento DFD: `data_store` | Instancias: 1 | Confianca deteccao: 1.00
- Bancos relacionais gerenciados.

### [S] Spoofing - Acesso ao banco com credenciais estaticas/compartilhadas  _(prioridade: Media)_
- **Vulnerabilidade tipica:** Usuario unico com senha fixa; sem autenticacao IAM
- **Referencias:** CWE: CWE-287, CWE-798 | OWASP: A07:2021
- **Documentacao:** https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/UsingWithRDS.IAMDBAuth.html
- **Contramedidas:**
  - Autenticacao via IAM/Entra; credenciais por servico em Secrets Manager com rotacao

### [T] Tampering - SQL Injection altera/adultera dados  _(prioridade: Media)_
- **Vulnerabilidade tipica:** Queries concatenadas sem parametrizacao
- **Referencias:** CWE: CWE-89 | OWASP: A03:2021
- **Documentacao:** https://cheatsheetseries.owasp.org/cheatsheets/SQL_Injection_Prevention_Cheat_Sheet.html
- **Contramedidas:**
  - Prepared statements/ORM, least privilege do usuario de app, validacao de input

### [I] Information Disclosure - Banco acessivel publicamente expoe dados  _(prioridade: Alta)_
- **Vulnerabilidade tipica:** Instancia com IP publico; sem criptografia
- **Referencias:** CWE: CWE-200, CWE-311 | OWASP: A02:2021
- **Documentacao:** https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/Overview.RDSSecurityGroups.html
- **Contramedidas:**
  - Sem acesso publico; subnets privadas/SG restritos; TLS; criptografia em repouso (KMS)

### [D] Denial of Service - Exaustao de conexoes/recursos derruba o banco  _(prioridade: Media)_
- **Vulnerabilidade tipica:** Sem pool/limites; ponto unico de falha
- **Referencias:** CWE: CWE-400 | OWASP: A05:2021
- **Documentacao:** https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/Concepts.MultiAZ.html
- **Contramedidas:**
  - Connection pooling/proxy, Multi-AZ, read replicas, limites de conexao

### [E] Elevation of Privilege - Usuario de aplicacao com privilegios de admin  _(prioridade: Alta)_
- **Vulnerabilidade tipica:** GRANT excessivo (DROP/ALTER) ao usuario de app
- **Referencias:** CWE: CWE-269 | OWASP: A01:2021
- **Documentacao:** https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/UsingWithRDS.MasterAccounts.html
- **Contramedidas:**
  - Least privilege a nivel de banco; separar contas de admin e de aplicacao

## Load Balancer (ELB/ALB/NLB / Azure LB / Cloud LB)
- Arquetipo: `load_balancer` | Elemento DFD: `data_flow` | Instancias: 1 | Confianca deteccao: 1.00
- Balanceadores de carga e ponto de terminacao TLS.

### [T] Tampering - Adulteracao/sequestro de sessao por headers nao confiaveis  _(prioridade: Media)_
- **Vulnerabilidade tipica:** Confianca em X-Forwarded-* sem sanitizacao
- **Referencias:** CWE: CWE-345 | OWASP: A08:2021
- **Documentacao:** https://docs.aws.amazon.com/elasticloadbalancing/latest/application/x-forwarded-headers.html
- **Contramedidas:**
  - Sanitizar/normalizar headers de proxy, validar origem

### [I] Information Disclosure - Trafego em texto claro / TLS fraco interceptavel  _(prioridade: Alta)_
- **Vulnerabilidade tipica:** Listener HTTP, ciphers/protocolos obsoletos
- **Referencias:** CWE: CWE-319, CWE-326 | OWASP: A02:2021
- **Documentacao:** https://docs.aws.amazon.com/elasticloadbalancing/latest/application/create-https-listener.html
- **Contramedidas:**
  - HTTPS only, security policy TLS 1.2+/1.3, redirect HTTP->HTTPS

### [D] Denial of Service - DDoS na camada de transporte/aplicacao  _(prioridade: Media)_
- **Vulnerabilidade tipica:** Sem protecao DDoS/WAF associada
- **Referencias:** CWE: CWE-770 | OWASP: A05:2021
- **Documentacao:** https://docs.aws.amazon.com/waf/latest/developerguide/ddos-overview.html
- **Contramedidas:**
  - Shield/DDoS Protection, WAF, cross-zone e health checks

## Ator / Usuario externo
- Arquetipo: `user_actor` | Elemento DFD: `external_entity` | Instancias: 1 | Confianca deteccao: 1.00
- Pessoa ou cliente externo que interage com o sistema atraves de fronteiras de confianca.

### [S] Spoofing - Impersonacao do usuario por roubo de credenciais ou sequestro de sessao  _(prioridade: Media)_
- **Vulnerabilidade tipica:** Autenticacao fraca, ausencia de MFA, tokens de sessao previsiveis ou sem expiracao
- **Referencias:** CWE: CWE-287, CWE-384 | OWASP: A07:2021
- **Documentacao:** https://cheatsheetseries.owasp.org/cheatsheets/Authentication_Cheat_Sheet.html
- **Contramedidas:**
  - Exigir MFA e politicas de senha forte
  - Usar OAuth 2.0 / OIDC com tokens de curta duracao e rotacao
  - Cookies de sessao com flags Secure, HttpOnly e SameSite; expiracao e invalidacao no logout

### [R] Repudiation - Usuario nega ter realizado uma acao (transacao, alteracao)  _(prioridade: Baixa)_
- **Vulnerabilidade tipica:** Ausencia de trilha de auditoria associada a identidade autenticada
- **Referencias:** CWE: CWE-778 | OWASP: A09:2021
- **Documentacao:** https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html
- **Contramedidas:**
  - Registrar acoes sensiveis com identidade, timestamp e correlacao de request
  - Logs imutaveis/append-only e assinaturas digitais quando aplicavel

---
**Fontes da base de conhecimento:** Microsoft - STRIDE / Threat Modeling (learn.microsoft.com); OWASP Threat Modeling Cheat Sheet; OWASP Top 10 2021; OWASP Top 10 for LLM Applications; MITRE CWE; AWS Well-Architected Framework - Security Pillar; Azure / Google Cloud security documentation