# Prompt — Camada de dados (papéis 1 e 2)

> **Como usar:** salve este arquivo em `docs/ai_usage/prompt_data_layer.md` (ele também serve de registro de uso de IA) e o `CLAUDE.md` na raiz do repositório. Depois, no Claude Code, escreva:
>
> *"Leia o CLAUDE.md e o docs/ai_usage/prompt_data_layer.md. Execute a Fase 0 e pare ao final dela."*
>
> A cada fase concluída e conferida, responda "ok, siga para a Fase N".

---

## Missão

Você vai construir toda a camada de dados do projeto Industrial Maintenance Assistant: os papéis 1 (manual + RAG) e 2 (dados estruturados + ferramentas de dados) do `docs/Project_Definition.md`. Isso inclui:

- a estrutura inicial do repositório;
- a leitura e o chunking do manual, o índice híbrido e a busca;
- os CSV extraídos do manual;
- o log sintético e o banco SQLite;
- as 7 funções de contrato;
- os dados que a avaliação vai usar.

O agente (P3) e a avaliação/Streamlit (P4) são de outras pessoas e **não fazem parte deste trabalho**.

Antes de começar, leia `README.md` e `docs/Project_Definition.md`, sobretudo as seções 4 (dados), 6 (contratos e regras das ferramentas), 9 (estrutura e regras de Git) e 10 (divisão). Os contratos da seção 6.1 são fixos.

## Regras deste trabalho

As regras gerais estão no `CLAUDE.md`. Estas complementam:

1. **Uma fase por vez.** Ao final de cada fase:
   - rode as verificações;
   - faça o relatório no formato do `CLAUDE.md`;
   - registre o uso de IA;
   - **pare**.
2. **Prioridades de prazo:**

   | Até | Fases | O que garante |
   |---|---|---|
   | Hoje, EDT2 (26/11) | 0 a 5 | A pessoa 3 liga o agente às ferramentas reais `search_manual` e `lookup_fault_table` |
   | EDT3 (1/12) | 6 a 8 | — |

   Ao final da Fase 1, sugira commit e PR imediatos para destravar a pessoa 3.
3. **Ao terminar cada função real, o teste de contrato da Fase 1 continua passando.** Esse teste verifica as chaves exatas e se a saída é serializável em JSON. É assim que garantimos que ninguém do grupo quebra.
4. **Na dúvida sobre o conteúdo do manual, renderize a página em PNG e olhe.** Use PyMuPDF e salve em um diretório temporário, nunca no repositório. Não adivinhe.

## Estado atual do repositório (26/11)

```
.gitignore              (ignora CLAUDE.md, .DS_Store, .venv, build artefacts)
.python-version         3.12
pyproject.toml          projeto uv "industrial-maintenance-assistant", build backend uv_build, sem dependências
README.md               canvas do projeto
data/raw/TM-9-6115-642-10.pdf
data/processed/         (vazio)
docs/AI_Usage.md        (vazio; precisa ir para a raiz como AI_USAGE.md)
docs/Project_Definition.md
docs/diagrams/agent_graph.png, system_architecture.png
src/industrial_maintenance_assistant/__init__.py   (só um main() "Hello")
```

## Fatos verificados sobre o manual

Estes fatos foram verificados com `pdftotext -layout`. Confirme com o PyMuPDF, porque a extração pode diferir um pouco.

- **Tamanho:** 137 páginas PDF. Os WPs 0001 a 0022 ocupam as páginas 19 a 122.
- **Páginas a descartar:**
  - páginas em branco;
  - divisórias de capítulo (39–40, 67–68, 83–84, 113–114);
  - front matter (1–18: capa, warning summary, sumário, "how to use");
  - back matter (123–137: índice, formulários DA 2028, autenticação e, na 137, a propaganda do site espelho "Liberated Manuals").
- **Páginas de cada WP:**

  | WP | Páginas | WP | Páginas | WP | Páginas |
  |---|---|---|---|---|---|
  | 0001 | 19–22 | 0009 | **71–81** | 0016 | 107–108 |
  | 0002 | 23–30 | 0010 | 85–87 | 0017 | 109–110 |
  | 0003 | 31–38 | 0011 | 89–97 | 0018 | 111 |
  | 0004 | 41–46 | 0012 | 99 | 0019 | 115 |
  | 0005 | 47–60 | 0013 | 101–102 | 0020 | 117–118 |
  | 0006 | 61–64 | 0014 | 103–104 | 0021 | 119 |
  | 0007 | 65–66 | 0015 | 105–106 | 0022 | 121 |
  | 0008 | 69–70 | | | | |

- **Títulos (segunda linha de cada WP, depois de "OPERATOR MAINTENANCE"):**
  - 0001 General information
  - 0002 Equipment description and data
  - 0003 Theory of operation
  - 0004 Description and use of operator controls and indicators
  - 0005 Operation under usual conditions
  - 0006 Operation under unusual conditions
  - 0007 Emergency information
  - 0008 Troubleshooting index
  - 0009 Troubleshooting procedures
  - 0010 PMCS introduction
  - 0011 PMCS, including lubrication instructions
  - 0012 Generator set: inspection and service
  - 0013 Batteries: inspection, servicing
  - 0014 Air cleaner assembly: inspection, servicing
  - 0015 Cooling system: inspection, servicing
  - 0016 Fuel tank: servicing
  - 0017 Fuel filter/water separator: inspection, servicing
  - 0018 Lubrication system: inspection, servicing
  - 0019 References
  - 0020 Components of end item (COEI) and basic issue items (BII) lists
  - 0021 Additional authorization list (AAL)
  - 0022 Expendable and durable items list
- **Ruído a remover:**
  - **Cabeçalho:** `TM 9-6115-642-10` + número do WP (ex.: `0009`) na primeira linha.
  - **Rodapé:** rótulo `0009-7`, às vezes `0012-1 / (2 blank)`.
  - **Bordas decorativas:** linhas de `❋` no WP 0007.
  - **Faixas repetidas:** `OPERATOR MAINTENANCE` e títulos `... – CONTINUED`.
  - **Hifenização no fim de linha:** `main-\ntenance`. Atenção: códigos como `MIL-L-2104` têm hífen legítimo.
  - **Erros tipográficos do próprio manual:** "circuit broker" (breaker), "air clearer element" (cleaner), "Stater" (Starter).
- **WP 0008:** índice dos 19 sintomas agrupados por sistema:

  | Sistema | Sintomas |
  |---|---|
  | ENGINE | 1–7 |
  | EXHAUST SYSTEM | 8–9 |
  | LUBRICATING SYSTEM | 10 |
  | COOLING SYSTEM | 11 |
  | ELECTRICAL SYSTEM | 12–19 |

- **WP 0009** tem gramática regular:

  ```
  SYMPTOM
  11.   COOLANT TEMPERATURE indicator indicates engine overheating.
        TEST OR INSPECTION
        Step 1. Check for generator set overload by checking the ammeter ...
              CORRECTIVE ACTION
              If unable to adjust, notify next higher maintenance level.
        TEST OR INSPECTION
        Step 2. Check coolant level.
              CORRECTIVE ACTION
              If low, add coolant, refer to WP 0015, Servicing. If full, go to Step 3.
  ```

  - Os textos podem quebrar em várias linhas e atravessar páginas.
  - Os sintomas 8, 16 e 17 têm uma única checagem sem "Step n." (use `step = 1`).
  - Contagem preliminar: cerca de 51 blocos TEST OR INSPECTION. Confirme.
  - O sintoma 11 (superaquecimento) está na página 77. Seus 5 passos são:
    1. sobrecarga;
    2. nível de líquido de arrefecimento;
    3. nível de óleo;
    4. obstrução na admissão de ar;
    5. correia do ventilador frouxa.
- **Itens do manual para o estoque:**

  | Origem | Itens |
  |---|---|
  | WP 0022 | ANTIFREEZE MIL-A-46153 (NSN 6850-00-181-7929, GL), CLOTH, CLEANING (7920-01-338-3329, EA), LUBRICATING OIL OE/HDO 10 (9150-00-189-6727, QT), LUBRICATING OIL OE/HDO 15/40 (9150-01-152-4117, QT), WATER, DISTILLED (6810-00-107-1510, GL) |
  | WP 0014 | Air cleaner element (o operador troca) |
  | WP 0009 | Peças de nível superior citadas: fan belt, batteries / battery connections, BATTERY CHARGER FUSE |

## Convenções globais

As convenções completas estão em `docs/Project_Definition.md` §6.3. As principais:

- **`page`** é o número 1-based da página do PDF, o que `render_page` recebe. **`wp`** é sempre uma string de 4 dígitos (`"0009"`).
- **Uma causa** é identificada por `(symptom_id, step)` do `faults.csv`; `cause` é o seu nome curto. O mesmo texto aparece no log de incidentes.
- **"Hoje" para o histórico** é `config.AS_OF_DATE` (padrão `2026-11-30`).
- **Saídas das funções de contrato** são JSON-safe e têm exatamente as chaves do contrato.
- **Nomes iguais entre arquivos:**
  - `inventory.item` ↔ `incidents.parts_used` e `faults.parts`, separados por `; `;
  - `faults.cause` ↔ `incidents.cause`;
  - `faults.action_taken` ↔ `incidents.action`.
- **`incidents.db`** é versionado e só lido pelas ferramentas, com conexão `mode=ro`.

## Estrutura final esperada

```
AI_USAGE.md                                  (movido de docs/, conteúdo é da pessoa 4)
.env.example
pyproject.toml, uv.lock
src/industrial_maintenance_assistant/
  __init__.py
  config.py
  knowledge/
    __init__.py
    pdf_reader.py        leitura e limpeza das páginas
    chunking.py          chunks por WP + chunks de troubleshooting a partir do faults.csv
    index.py             construção e carga do Chroma e do BM25
    search.py            search_manual, render_page (contrato)
  data_tools/
    __init__.py
    store.py             carregadores com cache (CSV, conexão read-only)
    database.py          incidents.csv -> incidents.db
    tools.py             as 6 funções de contrato de dados
scripts/
  draft_fault_table.py, build_index.py, check_retrieval.py,
  generate_incidents.py, export_history_facts.py
data/processed/  faults.csv, assets.csv, inventory.csv, incidents.csv, incidents.db, chunks.jsonl
data/eval/       retrieval_gold.jsonl, history_facts.json
data/index/      (gerado, git-ignored)
tests/
  conftest.py
  knowledge/   test_pdf_reader.py, test_chunking.py, test_search.py
  data_tools/  test_contracts.py, test_data_files.py, test_catalog_tools.py,
               test_incident_log.py, test_history_tools.py
docs/ai_usage/data_layer.md, docs/ai_usage/prompt_data_layer.md, docs/data_layer.md
```

Os arquivos de teste precisam ter nomes únicos, porque o pytest não tem `__init__.py` nas pastas de teste. Não crie nada em `src/industrial_maintenance_assistant/agent/`, `app/` ou `eval/`.

## Ordem e dependências

```
0 setup ─► 1 contratos + stubs ─► 2 leitura do PDF ─► 3 faults/assets/inventory
        ─► 4 ferramentas de catálogo ─► 5 índice + search_manual        (EDT2)
        ─► 6 log sintético + DB ─► 7 ferramentas de histórico ─► 8 dados de avaliação + entrega   (EDT3)
```

---

## Fase 0 — Setup do repositório

**Objetivo:** ambiente reproduzível com `uv`, configuração central e esqueleto de pastas.

1. **`pyproject.toml`:**
   - troque a `description` por uma frase real do projeto;
   - remova a seção `[project.scripts]` e o `main()` do `__init__.py`, que fica só com uma docstring de módulo;
   - mantenha `uv_build`.
2. **Dependências**, em um único `uv add`:
   - **Runtime:** `langchain-core langchain-ollama langgraph langgraph-checkpoint-sqlite chromadb rank-bm25 pymupdf pandas pydantic python-dotenv langsmith streamlit`. Isso inclui as libs que P3 e P4 vão usar; assim ninguém mais mexe no `uv.lock`.
   - **Dev:** `uv add --dev pytest ruff`.
   - **Avaliação:** tente `uv add --group eval ragas`. Se a resolução falhar, tente com o pin do TP2, `langchain-community==0.4.1`. Se ainda falhar, pare e me relate; a pessoa 4 decide.
   - Rode `uv sync` e um teste de importação de todos os pacotes.
3. **Configuração no `pyproject.toml`:**
   - **ruff:** `line-length = 100`, `target-version = "py312"`, `select = ["E", "F", "I", "UP", "B"]`;
   - **pytest:** `testpaths = ["tests"]` e o marcador `ollama: requires a running Ollama server`.
4. **`.gitignore`:** acrescente `.env`, `data/index/`, `data/runtime/`, `data/processed/*_draft.csv`, `.pytest_cache/`, `.ruff_cache/`. Mantenha o que já existe, inclusive `CLAUDE.md`.
5. **`.env.example`:**

   ```
   OLLAMA_BASE_URL=http://localhost:11434
   LLM_MODEL=qwen2.5:7b
   EMBED_MODEL=nomic-embed-text
   AS_OF_DATE=2026-11-30
   LANGSMITH_TRACING=false
   LANGSMITH_API_KEY=
   LANGSMITH_PROJECT=industrial-maintenance-assistant
   ```

6. **`config.py`:** apenas constantes, com `load_dotenv()` na importação e leitura de `os.getenv` com padrão.
   - **Caminhos:** `PROJECT_ROOT`, `DATA_DIR`, `MANUAL_PDF`, `PROCESSED_DIR`, `FAULTS_CSV`, `ASSETS_CSV`, `INVENTORY_CSV`, `INCIDENTS_CSV`, `INCIDENTS_DB`, `CHUNKS_JSONL`, `INDEX_DIR`, `EVAL_DATA_DIR`, `RUNTIME_DIR`.
   - **Caminhos da pessoa 3**, já prontos para evitar conflito depois: `CHECKPOINT_DB = RUNTIME_DIR / "checkpoints.db"`, `WORK_ORDERS_DIR`.
   - **Modelos:** `OLLAMA_BASE_URL`, `LLM_MODEL`, `EMBED_MODEL`.
   - **Data de referência:** `AS_OF_DATE` como `datetime.date`.
   - **Busca:**
     - `SEARCH_TOP_K = 5`;
     - `SEARCH_CANDIDATES = 20` (candidatos por retriever);
     - `RRF_K = 60`;
     - `CHROMA_COLLECTION = "tm_9_6115_642_10"`.
   - **Limiares:**
     - `SYMPTOM_MATCH_THRESHOLD`: valor provisório, a calibrar na Fase 4;
     - `REPEAT_FAILURE_DAYS = 90`.
7. **Esqueleto:**
   - `knowledge/__init__.py` e `data_tools/__init__.py`, com docstrings;
   - `scripts/`, `data/eval/`, `tests/knowledge/`, `tests/data_tools/`;
   - `tests/conftest.py`, que pula os testes `ollama` quando `OLLAMA_BASE_URL` não responde;
   - `docs/ai_usage/data_layer.md`, com um cabeçalho.
8. **`AI_USAGE.md`:** proponha `git mv docs/AI_Usage.md AI_USAGE.md`. O enunciado exige o arquivo na raiz. **Pergunte antes**, porque o arquivo é da pessoa 4.
9. **Ollama:** rode `ollama list`. Precisamos de `nomic-embed-text` e `qwen2.5:7b`. Se faltar algum, me dê os comandos `ollama pull`.

**Pronto quando:**

- `uv sync` funciona;
- `uv run python -c "from industrial_maintenance_assistant import config; print(config.PROJECT_ROOT, config.AS_OF_DATE)"` imprime o esperado;
- ruff está limpo;
- `uv run pytest` roda (0 testes é ok).

---

## Fase 1 — Contratos e stubs

**Objetivo:** a pessoa 3 consegue importar hoje as funções com as assinaturas finais e montar o agente contra elas. As implementações reais vêm nas fases seguintes, mas **assinaturas, tipos de retorno e docstrings já são definitivos**.

1. **`knowledge/search.py`:**
   - `TypedDict` `ManualChunk` com as chaves do contrato.
   - `search_manual(query, k=5)` como stub. Ele devolve 2 chunks fixos copiados do manual real: o sintoma 11 do WP 0009 (página 77) e o "adding coolant" do WP 0015 (confira a página).
   - `render_page(page)` já real: são 5 linhas com PyMuPDF, PNG em ~110 dpi, `ValueError` fora de 1..137.
2. **`data_tools/tools.py`:**
   - `TypedDict`s `Asset`, `FaultStep`, `Incident`, `AssetStats` e `PartAvailability`, com as chaves exatas do contrato (§6.1 do Project Definition).
   - **`FaultStep`** tem as chaves `symptom_id, symptom, step, test_or_inspection, corrective_action, cause, wp, page`.
   - **`Incident`** tem as colunas do log: `incident_id, date, asset_id, type, symptom_id, step, symptom_text, cause, action, parts_used, downtime_h, technician, wo_id, resolved`.
   - **`AssetStats.last_intervention`** é um dict com `date, type, symptom, cause, action, wo_id, resolved`.
   - **Stubs** das 6 funções com dados fixos plausíveis. O `lookup_fault_table(11)` devolve os 5 passos reais do sintoma 11, lidos na página 77, com `cause` curto.
   - Marque cada stub com um único comentário `# TODO(phase N): replace stub`.
3. **Docstrings definitivas no estilo do `CLAUDE.md`.** As de `search_manual`, `lookup_fault_table`, `query_incidents`, `asset_stats` e `check_parts` são lidas pelo LLM quando a pessoa 3 transforma as funções em tools (`@tool` / `bind_tools`). A primeira linha diz quando usar a ferramenta.
4. **`tests/data_tools/test_contracts.py`:** para cada uma das 7 funções, verifica:
   - chaves exatas;
   - tipos básicos;
   - `json.dumps` sem erro.

   Esses testes ficam para sempre. Os de `search_manual` ganham o marcador `ollama` quando a busca ficar real (Fase 5).

**Pronto quando:**

- `uv run python -c "from industrial_maintenance_assistant.data_tools.tools import lookup_fault_table; print(lookup_fault_table(11))"` imprime os 5 passos;
- o pytest passa.

**No relatório, inclua um trecho pronto para eu mandar à pessoa 3:** como importar as funções e transformá-las em tools do LangChain (`tool(search_manual)`, `bind_tools`, `ToolNode`). Proponha o commit e a PR da branch `data-layer`.

---

## Fase 2 — Leitura e limpeza do PDF

**Arquivo:** `knowledge/pdf_reader.py`

1. **`@dataclass(frozen=True) PageText`** com `page: int`, `wp: str | None`, `label: str | None` e `text: str`.
2. **`read_manual(pdf_path: Path = config.MANUAL_PDF) -> list[PageText]`:**
   - abre com `import pymupdf`;
   - extrai cada página;
   - detecta o `wp` pelo cabeçalho e o `label` pelo rodapé;
   - limpa o texto;
   - devolve **só as páginas que pertencem a um WP**.

   Compare `get_text("text")` com `get_text("text", sort=True)` e escolha o que preserva melhor a ordem de leitura. Justifique no relatório.
3. **`clean_page_text(raw: str) -> str`:** remove o ruído listado em "Fatos verificados", junta hifenização de fim de linha (só quando a linha seguinte começa com minúscula) e normaliza espaços. As correções tipográficas ficam em um dicionário pequeno de frases exatas (`OCR_FIXES`), documentado.
4. **`wp_titles(pages) -> dict[str, str]`:** título de cada WP a partir da sua primeira página.
5. **`tests/knowledge/test_pdf_reader.py`:**
   - 22 WPs distintos;
   - WP 0009 nas páginas 71–81;
   - nenhuma linha com `TM 9-6115-642-10` ou `❋`;
   - nenhum `– CONTINUED`;
   - nenhum `"main- tenance"`;
   - os títulos batem com a lista acima.

**No relatório, mostre:**

- a tabela dos 22 WPs com páginas e títulos;
- o antes/depois de uma página (a 77, por exemplo).

---

## Fase 3 — Tabela de panes e catálogos

1. **`scripts/draft_fault_table.py`:** usa `read_manual()` nas páginas do WP 0009 e uma pequena máquina de estados (SYMPTOM → TEST OR INSPECTION → Step n. → CORRECTIVE ACTION).
   - **Saída:** `data/processed/faults_draft.csv`, ignorado pelo Git.
   - **Colunas preenchidas pelo script:** `symptom_id, system, symptom, step, test_or_inspection, corrective_action, level, wp, page`.
     - `system` vem do WP 0008.
     - `level = "next_higher"` quando a ação diz "notify next higher maintenance level"; senão, `"operator"`.
     - `page` é a página onde o passo começa.
   - **Textos:** juntados em uma linha, sem quebras.
   - **Escopo do script:** é um rascunho. Não tente deixar o parser perfeito; os casos estranhos se corrigem à mão no passo seguinte.
2. **Verificação visual (você):** renderize as páginas 71–81 e compare linha por linha com o rascunho.
   - Corrija à mão o que estiver errado e salve a versão final como `data/processed/faults.csv`. Essa é a fonte de verdade; o script nunca a sobrescreve.
   - Acrescente as colunas escritas à mão:

     | Coluna | O que é | Exemplos |
     |---|---|---|
     | `cause` | Nome curto, até 6 palavras, do que o passo detecta quando falha | "Low coolant level", "Loose fan belt", "Air intake obstruction", "Generator set overload" |
     | `action_taken` | Em linguagem de registro, no passado, até 10 palavras | "Coolant topped up", "Fan belt issue reported to next higher level" |
     | `parts` | Itens do `inventory.csv` normalmente consumidos, separados por `; ` | Vazio se nenhum |

   - **Ordem final das colunas:** `symptom_id, system, symptom, step, test_or_inspection, corrective_action, cause, action_taken, parts, level, wp, page`.
3. **`data/processed/assets.csv`:** colunas `asset_id, model, location, in_service_date, operating_hours`.
   - 6 linhas, modelo `MEP-803A`, locais fictícios genéricos.
   - Os valores seguem os perfis da §4:

     | Máquina | Perfil |
     |---|---|
     | GEN-05 | A mais antiga e com mais horas |
     | GEN-04 | Poucas horas para a idade |
     | GEN-06 | Em serviço desde 2026-09-01, poucas horas |

4. **`data/processed/inventory.csv`:** colunas `item, nsn, unit, quantity, lead_time_days, source`.
   - **Itens do manual:** os da tabela em "Fatos verificados", com NSN exato do manual.
   - **Peças de nível superior:** fan belt, battery, battery charger fuse, com `source = "assumed (higher maintenance level)"` e NSN vazio.
   - **Nomes:** curtos e legíveis, por exemplo "Antifreeze (MIL-A-46153)".
   - **Quantidades e prazos:** fictícios, exceto **antifreeze com `quantity = 0`**, o padrão plantado.
5. **`tests/data_tools/test_data_files.py`:**
   - **faults:**
     - 19 sintomas;
     - passos consecutivos a partir de 1;
     - colunas obrigatórias não vazias;
     - `wp == "0009"` e páginas entre 71 e 81;
     - `level` válido;
     - todo item de `parts` existe no inventário.
   - **assets:** os ids `GEN-01` a `GEN-06`.
   - **inventory:** itens únicos e antifreeze com 0.

**No relatório:**

- o número de linhas por sintoma;
- as correções que você fez à mão no rascunho;
- uma tabela `symptom_id, step, cause, action_taken, parts` para eu revisar.

Eu vou conferir as causas e uma amostra de 10 linhas contra o PDF.

---

## Fase 4 — Ferramentas de catálogo (reais)

1. **`data_tools/store.py`:**
   - `load_faults()`, `load_assets()` e `load_inventory()`, que devolvem `pd.DataFrame` e usam `lru_cache`;
   - `connect_incidents()`, conexão SQLite read-only (`file:...?mode=ro`, `uri=True`), com `FileNotFoundError` explicativo se o banco não existir.
2. **`get_asset(asset_id)`:**
   - normaliza variações (`gen3`, `GEN 3`, `gen-03` → `GEN-03`);
   - devolve o dict do contrato ou `None`.
3. **`match_symptom(text)`:**
   - **Base de comparação:** embeddings de uma descrição por sintoma (título + textos dos testes), feitos uma vez e guardados com `lru_cache`.
   - **Prefixos do `nomic-embed-text`:** `search_document: ` para as descrições e `search_query: ` para o texto.
   - **Comparação:** similaridade de cosseno.
   - **Retorno:** `(symptom_id, sim)`, ou `(None, sim)` abaixo de `SYMPTOM_MATCH_THRESHOLD`.
   - **Calibração:** teste com 12 frases de técnico que você mesmo escreve (2 fora do manual, por exemplo "the paint is peeling"). Mostre a distribuição das similaridades e **proponha o limiar; eu confirmo**.
4. **`lookup_fault_table(symptom_id=None, symptom=None)`:**
   - **Entrada obrigatória:** `symptom_id` ou `symptom`. Se faltar os dois, `ValueError`; se vierem os dois, `symptom_id` tem prioridade.
   - **Texto:** passa pelo `match_symptom`; sem correspondência, devolve `[]`.
   - **Id fora de 1–19:** `ValueError` com a faixa válida.
   - **Saída:** as chaves do contrato, em ordem de `step`.
5. **`check_parts(parts)`:**
   - **Correspondência**, em ordem: exata sem diferenciar maiúsculas → substring → `difflib.get_close_matches` (cutoff 0.6).
   - **Item desconhecido:** `{item: <como veio>, in_stock: False, quantity: None, lead_time_days: None}`. `None` significa "desconhecido"; `0` significa "sem estoque".
   - **`in_stock`** é `quantity > 0`.
6. **`tests/data_tools/test_catalog_tools.py`:**
   - normalização de ids;
   - id inexistente → `None`;
   - `lookup_fault_table(11)` devolve 5 passos com `cause`;
   - `ValueError` para 0 e 20;
   - `check_parts` com item conhecido, desconhecido e sem estoque;
   - `match_symptom` com marcador `ollama`, em 3 frases.

**Pronto quando:** `lookup_fault_table` e `check_parts` devolvem dados reais e os testes de contrato continuam passando.

---

## Fase 5 — Base de conhecimento: chunks, índice e busca

1. **`knowledge/chunking.py`:**
   - **Estrutura:** `@dataclass Chunk` com `chunk_id, text, wp, wp_title, page, chunk_type` e `build_chunks(pages, faults) -> list[Chunk]`.
   - **WP 0009:** não use o texto extraído. Gere **um chunk por sintoma** a partir do `faults.csv`, com `chunk_type = "troubleshooting"`, `chunk_id = "wp0009-s11"` e `page` igual à página do passo 1. O texto lista o título e cada passo (teste, ação corretiva, causa).
   - **Demais WPs:**
     - corte por subtítulo (linhas curtas em maiúsculas, como `INITIAL SETUP:` e `STARTING PROCEDURES`);
     - agrupe parágrafos até **250–600 palavras**;
     - **nunca atravesse dois WPs**;
     - `page` é a página onde o chunk começa;
     - `chunk_id` segue o formato `"wp0015-002"`.
   - **Cabeçalho de contexto:** a primeira linha de todo chunk é `WP 0015 — Cooling system: inspection, servicing`. Isso ajuda tanto o BM25 quanto o vetor, e o LLM lê a origem.
   - **`chunk_type` por WP:**

     | WPs | Tipo |
     |---|---|
     | 0001–0003, 0008 | `description` |
     | 0004–0007, 0010–0018 | `procedure` |
     | 0009 | `troubleshooting` |
     | 0019–0022 | `table` |

     Chunks que começam por uma legenda `Figure N.` viram `figure`. Se essa detecção ficar pouco confiável, fique só com o mapa por WP e diga isso no relatório.
   - **Persistência:** `data/processed/chunks.jsonl`, versionado e determinístico.
2. **`knowledge/index.py`:**
   - **`build_index(chunks)`:**
     - `chromadb.PersistentClient(config.INDEX_DIR)`;
     - recria a coleção `CHROMA_COLLECTION` com distância de cosseno (confira a API da versão instalada);
     - calcula os embeddings com `OllamaEmbeddings.embed_documents` sobre `"search_document: " + text`, em lotes;
     - adiciona ids, documentos e metadados.
   - **`load_chunks()`, `get_collection()` e `get_bm25()`** usam `lru_cache`. O BM25 é um `rank_bm25.BM25Okapi`.
   - **Tokenizador:** minúsculas e regex que preserva códigos hifenizados.
   - **`rank_bm25(query, n)` e `rank_vector(query, n)`:** devolvem `[(chunk_id, rank)]`. O script de aceitação também os usa.
3. **`search_manual` real:**
   - **Validação:** `query` não vazia e `1 ≤ k ≤ 10`; senão, `ValueError`.
   - **Candidatos:** `SEARCH_CANDIDATES` de cada lado.
   - **Fusão:** RRF, com `score = Σ 1 / (RRF_K + rank)` arredondado a 4 casas. É a mesma ideia do `EnsembleRetriever` do TP2, sem depender do `langchain-classic`.
   - **Retorno:** os top k no formato do contrato.
   - **Sem índice:** `FileNotFoundError("Run: uv run python scripts/build_index.py")`.
4. **`scripts/build_index.py`:**
   - lê o PDF e o `faults.csv`;
   - gera os chunks e grava o `chunks.jsonl`;
   - constrói o Chroma;
   - imprime chunks por WP e por tipo e as estatísticas de tamanho em palavras.
5. **`data/eval/retrieval_gold.jsonl`:** 12 perguntas no estilo de um técnico, em inglês e parafraseadas, sem copiar frases do manual.
   - **Distribuição:**

     | Assunto | Perguntas |
     |---|---|
     | Troubleshooting | 3 |
     | Serviço (WP 0012–0018) | 4 |
     | Operação e emergência (WP 0004–0007) | 2 |
     | PMCS | 1 |
     | Descrição | 1 |
     | Listas de itens | 1 |

   - **Campos:** `id` (`R01`…), `question`, `expected_wp`, `expected_pages` (lista), `reference_answer` (1 a 3 frases fiéis à página) e `verified: false`.
   - **Fonte:** leia as páginas de verdade para escrever cada pergunta.
6. **`scripts/check_retrieval.py`** (teste de aceitação). Imprime:
   - os WPs encontrados (esperado: 22);
   - o total de chunks e a contagem por tipo;
   - 5 chunks aleatórios (com seed) para leitura humana;
   - para **BM25 sozinho, vetor sozinho e híbrido**: hit@3 por WP, hit@3 por página e MRR, sobre o gold;
   - quantas perguntas do gold estão `verified`.

   **Meta:** híbrido com hit@3 ≥ 80 %.
7. **Testes:**
   - **`test_chunking.py`:**
     - todo WP tem chunk;
     - 19 chunks de troubleshooting;
     - ids únicos;
     - tamanhos dentro da faixa, salvo o último de cada seção.
   - **`test_search.py`** (marcador `ollama`):
     - "engine overheating, coolant is full" traz `wp0009-s11` no top 3;
     - contrato;
     - `ValueError` para `k` inválido.

**Se a meta não for atingida:** proponha no máximo dois ajustes (tamanho do chunk, cabeçalho, número de candidatos), meça de novo e me mostre. Se ainda falhar, pare. O plano B do Project Definition é transcrever para Markdown os WPs 0008, 0009 e 0012–0018.

**Marco EDT2:** depois desta fase, proponha commit e PR da branch `data-layer`.

---

## Fase 6 — Log sintético e banco SQLite

1. **`data_tools/database.py`:**
   - `build_database(csv_path, db_path) -> int`: cria a tabela `incidents` com tipos explícitos e índices em `(asset_id, date)` e `(asset_id, symptom_id)`. Grava em um arquivo temporário e substitui no final.
   - `connect_incidents` passa a usar este banco.
2. **`scripts/generate_incidents.py`**, com as flags `--seed` (padrão 42), `--rewrite` e `--db-only`:
   - **Período:** de 2024-12-01 a `AS_OF_DATE`.
   - **Preventivos:** PMCS trimestral por máquina desde a entrada em serviço (≈ 48).
     - `type = "preventive"`;
     - `symptom_id` e `step` vazios;
     - `cause = "Scheduled PMCS"`;
     - `action = "Quarterly PMCS performed (WP 0011)"`;
     - peças de serviço plausíveis (óleo, elemento do filtro de ar);
     - de 1 a 2 h.
   - **Corretivos base:** cerca de 150 no total, contando os plantados.

     | Máquina | Corretivos | Detalhe |
     |---|---|---|
     | GEN-01 | ~20 | |
     | GEN-02 | ~20 | |
     | GEN-03 | ~20 | |
     | GEN-04 | ~6 | |
     | GEN-05 | ~35 | A cada 21 ± 5 dias, com peso maior nos sintomas 5, 6, 7 e 9 |
     | GEN-06 | 1 | Desde 2026-09-01 |

   - **Distribuição dos sintomas:** 8 sintomas somam cerca de 70 % (1, 2, 5, 6, 10, 11, 12, 14); o resto divide 30 %. No inverno (dez–fev), os pesos de 1, 2 e 12 triplicam.
   - **Passo:** os primeiros passos são mais prováveis (pesos decrescentes).
   - **Copiados do `faults.csv`:** `cause`, `action` (= `action_taken`) e `parts_used` (= `parts`).
   - **Padrões plantados por regra**, com datas relativas a `AS_OF_DATE`:

     | Máquina | Regra |
     |---|---|
     | **GEN-03** | Superaquecimento (sintoma 11, passo 2 "Low coolant level", ação "Coolant topped up", peça antifreeze) em −170, −110 e −40 dias. Em −75 dias, um incidente do sintoma 12, passo 2 (correia), com ação "Fan belt worn, replacement requested" e `resolved = False`. Nenhum outro superaquecimento do GEN-03 nos últimos 180 dias |
     | **GEN-01** | Sintoma 10 (passo 1) seguido, 14 ± 2 dias depois, do sintoma 4. Duas vezes: por volta de −400 e −120 dias |
     | **GEN-06** | Um corretivo simples e os preventivos desde a entrada em serviço |

   - **Demais campos:**

     | Campo | Regra |
     |---|---|
     | `incident_id` | `INC-0001`… em ordem de data |
     | `wo_id` | `WO-0001`… em ordem de data, para todos os registros |
     | `technician` | `T1` a `T4` |
     | `downtime_h` | Nível operador: 0,5–3. Nível superior: 4–24. Preventivo: 1–2 |
     | `resolved` | `True`, exceto o da correia do GEN-03 |

   - **`symptom_text`:**
     - **Padrão:** template (`"Operator reports: <symptom>"`; nos preventivos, `"Quarterly PMCS"`).
     - **Com `--rewrite`:** o LLM local (`config.LLM_MODEL`, temperatura 0,7, `seed` fixa) reescreve só os corretivos em **uma frase curta de técnico** (até 25 palavras, inglês). Ela pode citar leituras de painel e contexto, mas **nunca a causa**.
     - **Validação da reescrita:** rejeite saídas com mais de 30 palavras ou que contenham palavras da causa. Tente mais uma vez; se falhar de novo, use o template.
     - O LLM não toca em nenhuma outra coluna.
   - **Saída:**
     - `incidents.csv`, com as colunas na ordem da §4;
     - depois, `build_database` → `incidents.db`.
   - **`--db-only`:** reconstrói o banco a partir do CSV existente, sem gerar nada.
   - **`validate_log(df)`:** o script falha (exit ≠ 0) se qualquer checagem falhar e imprime um resumo.
     - contagens por tipo e por máquina;
     - intervalo de datas;
     - cada padrão plantado presente;
     - MTBF do GEN-05 < metade da mediana da frota;
     - parcela de inverno dos sintomas 1, 2 e 12 maior que no resto do ano;
     - todo `(symptom_id, step)` existe no `faults.csv`;
     - toda peça existe no inventário;
     - sem valores vazios nas colunas obrigatórias;
     - **20 linhas aleatórias** para leitura humana.
3. **`tests/data_tools/test_incident_log.py`:** sobre o CSV versionado, um teste por padrão plantado e um de integridade referencial. O teste implementa a própria checagem, sem importar o script.

**Pronto quando:**

- o script roda sem `--rewrite` e depois com ele;
- a validação passa;
- rodar `--db-only` duas vezes gera o mesmo banco (compare hash ou contagens).

**Para mim:** os comandos para eu ler as 20 linhas e as reescritas do LLM.

---

## Fase 7 — Ferramentas de histórico (reais)

1. **`query_incidents(asset_id, symptom_id=None, since=None, limit=20)`:**
   - **`ValueError`:** para máquina desconhecida, `since` fora do formato `YYYY-MM-DD` e `limit` fora de 1–100.
   - **Consulta:** SQL parametrizado, sem montar SQL com f-string a partir da entrada, ordenado por `date DESC, incident_id DESC`.
   - **Retorno:** todas as colunas, com `resolved` como `bool`.
2. **`asset_stats(asset_id, window_days=365)`:** usa pandas. A janela vai de `AS_OF_DATE − window_days` até `AS_OF_DATE`.

   | Campo | Definição |
   |---|---|
   | `failures_last_window` | Número de corretivos na janela |
   | `failures_by_symptom` | `{symptom: count}`, apenas corretivos na janela, em ordem decrescente |
   | `mtbf_days` | Média dos intervalos, em dias, entre corretivos consecutivos na janela; `None` se houver menos de 2; uma casa decimal |
   | `mttr_hours` | Média de `downtime_h` dos corretivos na janela; `None` se não houver; uma casa decimal |
   | `last_intervention` | Registro mais recente até `AS_OF_DATE`, de qualquer tipo: `{date, type, symptom, cause, action, wo_id, resolved}`; `None` se não houver |
   | `repeat_failure` | `True` se algum sintoma tem dois corretivos a no máximo `REPEAT_FAILURE_DAYS` de distância dentro da janela |

   `window_days` fora de 1–1095 gera `ValueError`.
3. **`tests/data_tools/test_history_tools.py`:**
   - filtros e ordenação de `query_incidents`;
   - máquina desconhecida;
   - GEN-03 com janela de 180 dias: 3 superaquecimentos e `repeat_failure = True`;
   - MTBF do GEN-05 < MTBF do GEN-02;
   - GEN-06 com `mtbf_days = None`;
   - `last_intervention` do GEN-03.

---

## Fase 8 — Dados de avaliação e entrega

1. **`scripts/export_history_facts.py` → `data/eval/history_facts.json`:** calculado com pandas **diretamente do `incidents.csv`**, sem chamar as ferramentas que ele vai testar.
   - **Conteúdo:** `as_of_date`, uma lista `facts` e uma lista `planted_patterns`.
   - **`facts`:** cerca de 10 itens no formato `{id: "H01"…, question, answer, asset_id, symptom_id, computation, verified: false}`. Exemplos:
     - superaquecimentos do GEN-03 nos últimos 180 dias;
     - baixa pressão de óleo do GEN-02 em 2026;
     - MTBF de 365 dias do GEN-05;
     - última intervenção do GEN-04;
     - máquina com mais falhas no último ano;
     - incidentes abertos.
   - **`planted_patterns`:** `{asset_id, pattern, incident_ids, expected_agent_behaviour}`.
2. **Gold de recuperação:** depois que eu marcar as perguntas como `verified`, rode de novo `check_retrieval.py` e registre os números finais.
3. **Checagens finais:** pytest completo (com Ollama ligado), ruff, `check_retrieval.py` e `generate_incidents.py --db-only` reproduzível.
4. **`docs/data_layer.md`** (no máximo uma página, em inglês):
   - o que há em `data/`;
   - como reconstruir tudo (comandos);
   - link para os contratos;
   - como a pessoa 3 usa as funções como tools: trecho de código com `tool(...)`, `bind_tools` e `ToolNode`;
   - limitações conhecidas.
5. **Uso de IA:** complete `docs/ai_usage/data_layer.md`.
6. **PR:** proponha a descrição da PR, com o que foi entregue, como testar, as mudanças de contrato (só `cause` em `lookup_fault_table` e `step` nos incidentes) e os números das checagens.

---

## O que não fazer

- Não implementar nada do agente (nós, prompts, grafo, `api.py`), do Streamlit ou da avaliação.
- Não criar ferramentas para o LLM além das 5 do contrato, nem transformar a escrita de ordem de serviço em ferramenta.
- Não usar LlamaIndex, LangChain retrievers prontos, FastAPI, bancos externos ou qualquer biblioteca fora da lista da Fase 0 sem me perguntar.
- Não gerar com LLM nada além de `symptom_text` no log sintético.
- Não editar `data/raw/`, `README.md` nem `docs/Project_Definition.md`.
- Não fazer commit nem push sem eu pedir.
