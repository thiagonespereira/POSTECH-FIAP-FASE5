# Referência STRIDE e Base de Conhecimento de Ameaças

Documento de referência da metodologia **STRIDE** e da base de conhecimento usada pelo MVP para gerar o Relatório de Modelagem de Ameaças a partir dos componentes detectados em diagramas de arquitetura.

> Este documento é a fonte legível (para documentação e banca). A versão consumível por código está em [`stride_kb.json`](stride_kb.json) e o mapeamento de classes em [`class_to_archetype.json`](class_to_archetype.json).

---

## 1. O que é STRIDE

STRIDE é uma metodologia de modelagem de ameaças criada na Microsoft (Praerit Garg e Loren Kohnfelder, 1999). Cada letra é uma categoria de ameaça que corresponde à **violação de uma propriedade de segurança**:

| Categoria | Ameaça | Propriedade violada | Mitigação típica |
|-----------|--------|---------------------|------------------|
| **S** | Spoofing (falsificação de identidade) | Autenticação | MFA, OAuth2/OIDC, mTLS, credenciais temporárias |
| **T** | Tampering (adulteração) | Integridade | Assinaturas digitais, HMAC, validação de input, hashes |
| **R** | Repudiation (repúdio) | Não-repúdio | Logs de auditoria imutáveis, timestamps, assinaturas |
| **I** | Information Disclosure (divulgação) | Confidencialidade | Criptografia (em repouso/trânsito), least privilege |
| **D** | Denial of Service (negação de serviço) | Disponibilidade | Rate limiting, auto-scaling, quotas, CDN/WAF |
| **E** | Elevation of Privilege (elevação de privilégio) | Autorização | RBAC/ABAC, least privilege, sandboxing |

Fontes: Microsoft Learn (Threat Modeling), OWASP Threat Modeling Cheat Sheet, MITRE CWE.

---

## 2. Aplicabilidade por elemento de DFD

O STRIDE é aplicado sobre um *Data Flow Diagram* (DFD). Nem toda categoria se aplica a todo elemento. Esta é a base do nosso motor: cada componente detectado é classificado em um **tipo de elemento DFD** e só recebem as categorias STRIDE pertinentes.

| Elemento DFD | Exemplos | STRIDE aplicável |
|--------------|----------|------------------|
| **External Entity** | usuário, serviço de terceiros | S, R |
| **Process** | compute, função serverless, API, ML, monitoramento | S, T, R, I, D, E (todas) |
| **Data Store** | object/block storage, banco, cache, segredos | T, I, D (e S/R/E quando aplicável) |
| **Data Flow** | rede/VPC, load balancer, fila, CDN, DNS | T, I, D |
| **Trust Boundary** | conta, região, subnet, resource group | (analisar travessia: I, E) |

---

## 3. Mapeamento STRIDE → OWASP Top 10 (2021)

Usado para enriquecer cada ameaça com uma referência reconhecida:

| STRIDE | OWASP Top 10 2021 |
|--------|-------------------|
| Spoofing | A07 Identification and Authentication Failures |
| Tampering | A03 Injection / A08 Software and Data Integrity Failures |
| Repudiation | A09 Security Logging and Monitoring Failures |
| Information Disclosure | A01 Broken Access Control / A02 Cryptographic Failures |
| Denial of Service | A05 Security Misconfiguration (+ disponibilidade) |
| Elevation of Privilege | A01 Broken Access Control |

Para componentes de IA/LLM (`ml_ai`) usamos também o **OWASP Top 10 for LLM Applications** (ex.: LLM01 Prompt Injection, LLM02 Sensitive Information Disclosure, LLM06 Excessive Agency, LLM10 Unbounded Consumption).

---

## 4. Arquétipos de componentes

As ~111 classes detectáveis (AWS/Azure/GCP + genéricas) são agrupadas em **28 arquétipos**. Isso torna a modelagem gerenciável: a análise STRIDE é definida por arquétipo, não por classe individual. O mapeamento completo está em `class_to_archetype.json`.

| Arquétipo | Elemento DFD | STRIDE | Exemplos de classes |
|-----------|--------------|--------|---------------------|
| user_actor | external_entity | S, R | `user` |
| external_service | external_entity | S, R, I | `sass_services`, `azure_services`, `sei/sip` |
| identity | process | S, R, E | `aws_identity_and_access_management`, `microsoft_entra`, `gcp_identity_and_access_management` |
| compute | process | S,T,R,I,D,E | `aws_amazon_ec2`, `azure_kubernetes_services`, `gcp_compute_engine` |
| serverless | process | S,T,R,I,D,E | `aws_lambda`, `azure_function_apps`, `gcp_cloud_run` |
| api_gateway | process | S,T,R,I,D,E | `aws_amazon_api_gateway`, `azure_api_management_services`, `api` |
| web_app | process | S,T,R,I,D,E | `developer_portal` |
| waf | process | S, T, D | `aws_waf` |
| object_storage | data_store | T, I, D | `aws_amazon_simple_storage_service`, `azure_storage_accounts`, `gcp_cloud_storage` |
| file_storage | data_store | T, I, D | `aws_elactic_file_system(nfs)_multi-az` |
| block_storage | data_store | T, I, D | `aws_amazon_elastic_block_store` |
| backup | data_store | T, I, D | `aws_backup` |
| relational_db | data_store | S,T,I,D,E | `aws_amazon_rds`, `azure_sql`, `gcp_cloud_sql` |
| nosql_db | data_store | T,I,D,E | `aws_amazon_dynamodb`, `azure_cosmos_db` |
| data_analytics | data_store/process | T,I,D,E | `aws_amazon_redshift`, `gcp_bigquery`, `azure_synapse_analytics`, `azure_databricks`, `solr` |
| cache | data_store | T, I, D | `aws_amazon_elasticache` |
| messaging | data_flow | T, I, D | `aws_amazon_simple_queue_service`, `azure_event_hubs`, `gcp_pubsub` |
| email | data_flow | S, T, I, D | `aws_simple_email_service` |
| load_balancer | data_flow | T, I, D | `aws_elastic_load_balancing`, `azure_load_balancers`, `gcp_cloud_load_balancing` |
| cdn | data_flow | T, I, D | `aws_amazon_cloudfront` |
| dns | data_flow | T, I, D | `aws_amazon_route_53` |
| network | data_flow | T, I, D | `aws_amazon_virtual_private_cloud`, `azure_virtual_networks`, `azure_firewalls`, `azure_network_security_groups` |
| boundary | trust_boundary | I, E | `aws_cloud`, `aws_region` |
| secrets_kms | data_store | T, I, E | `aws_key_management_service`, `azure_key_vaults` |
| monitoring | process | R, T, I | `aws_amazon_cloudwatch`, `azure_monitor`, `aws_cloud_trail` |
| devops_iac | process | S, T, R, E | `aws_cloudformation`, `azure_devops` |
| governance | trust_boundary | R, E | `azure_resource_groups` |
| ml_ai | process | S,T,R,I,D,E | `gcp_vertex_ai`, `azure_machine_learning`, `azure_openai` |

---

## 5. Estrutura de cada entrada da base (`stride_kb.json`)

Para cada arquétipo e cada categoria STRIDE aplicável, há uma lista de ameaças no formato:

```json
{
  "id": "objstore-I-1",
  "threat": "Bucket/container publico expoe dados sensiveis",
  "vulnerability": "Block Public Access desativado; ACL/policy permissiva",
  "refs": {
    "cwe": ["CWE-732", "CWE-200"],
    "owasp": "A01:2021",
    "doc": "https://docs.aws.amazon.com/AmazonS3/latest/userguide/access-control-block-public-access.html"
  },
  "countermeasures": [
    "Bloquear acesso publico na conta e no bucket",
    "Least privilege em bucket/IAM policies; VPC/Private Endpoints",
    "Criptografia em repouso (SSE-KMS) e TLS obrigatorio"
  ]
}
```

Campos:
- **threat**: descrição da ameaça (alinhada à categoria STRIDE).
- **vulnerability**: a fraqueza/misconfiguration típica que habilita a ameaça.
- **refs**: referências para fundamentar o relatório — `cwe` (MITRE), `owasp` (Top 10) e `doc` (documentação oficial do provedor / OWASP cheat sheet).
- **countermeasures**: contramedidas recomendadas.

---

## 6. Como o relatório é gerado (visão geral)

1. O detector (YOLO) identifica componentes no diagrama → classes.
2. `class_to_archetype.json` traduz cada classe em arquétipo + elemento DFD.
3. O motor STRIDE consulta `stride_kb.json` e monta, de forma determinística, a lista de ameaças/vulnerabilidades/contramedidas por componente.
4. O LLM local (Ollama) recebe essa estrutura e gera a **narrativa** do relatório (resumo executivo, priorização, texto por componente), sem inventar ameaças fora da base (abordagem híbrida).

---

## 7. Referências

- Microsoft — Threat Modeling / STRIDE: https://learn.microsoft.com/en-us/training/modules/tm-use-a-framework-to-identify-threats-and-find-ways-to-reduce-or-eliminate-risk/
- Microsoft — Uncover Security Design Flaws Using STRIDE (MSDN, 2006)
- OWASP — Threat Modeling Cheat Sheet: https://cheatsheetseries.owasp.org/cheatsheets/Threat_Modeling_Cheat_Sheet.html
- OWASP — Top 10 (2021): https://owasp.org/Top10/
- OWASP — Top 10 for LLM Applications: https://genai.owasp.org/llm-top-10/
- MITRE — CWE: https://cwe.mitre.org/
- AWS — Well-Architected Framework, Security Pillar: https://docs.aws.amazon.com/wellarchitected/latest/security-pillar/welcome.html
- Microsoft Azure — Security documentation: https://learn.microsoft.com/azure/security/
- Google Cloud — Security best practices: https://cloud.google.com/security/best-practices
