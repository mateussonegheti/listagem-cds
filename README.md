# Catalogador de CD/DVD com IA

Ferramenta de linha de comando que **inventaria os arquivos de um CD/DVD** e gera uma planilha de catalogação. Para os arquivos de imagem, opcionalmente envia cada foto a um modelo de visão computacional, que produz uma **descrição arquivística** — com tipo de registro, palavras-chave e nível de confiança — pronta para recuperação no acervo.

Desenvolvido no contexto da **avaliação e descrição de documentos fotográficos digitais** em um setor de Arquivo institucional.

---

## Sobre

Trata-se de um script em Python que elabora listagens descritivas do conteúdo de CDs/DVDs a partir da leitura direta da mídia no drive. No contexto da Arquivologia, essas listagens cumprem dupla função: auxiliam o **processo de identificação documental** e subsidiam o cumprimento dos **requisitos formais de identificação dos documentos destinados à eliminação**.

Setores institucionais costumam entregar ao Arquivo grandes quantidades de mídias ópticas com centenas de arquivos sem qualquer descrição, o que torna a catalogação manual inviável em escala. Para enfrentar isso, o script automatiza duas etapas:

1. **Inventário técnico** — varre recursivamente a mídia e registra nome, pasta, tipo, extensão e tamanho de cada arquivo.
2. **Descrição assistida por IA** — para imagens, combina o conteúdo visual com os metadados (nome do CD, pasta, nome do arquivo) e gera uma descrição arquivística objetiva, com classificação do tipo de registro e indicação honesta do nível de confiança.

O resultado é um CSV (com BOM UTF-8, abre direto no Excel sem quebrar acentos) que serve de base tanto para a descrição e recuperação do acervo quanto para a instrução de listagens de eliminação.

---

## Funcionalidades

- Varredura recursiva de pastas/volumes, com ordenação determinística.
- Classificação automática por tipo: `imagem`, `documento`, `video`, `audio`, `outro`.
- Descrição arquivística de imagens via IA, usando **function calling** para garantir saída estruturada (sem depender de parsing de texto livre).
- **Prompt com regras anti-alucinação**: o modelo é instruído a não inventar nomes, datas, locais ou eventos não confirmados, e a sinalizar inferências.
- Campo de **confiança** (`alta` / `media` / `baixa`) que indica o quanto visual e metadados se sustentam — útil para priorizar revisão humana.
- Suporte a múltiplos provedores de IA com detecção automática por variável de ambiente: **Lovable**, **OpenAI** e **Gemini**.
- Redimensionamento das imagens antes do envio (economia de banda e de tokens).
- Controle de ritmo entre chamadas (`--pausa-ia`) para evitar erros de rate limit (429).
- Modo somente-inventário (`--sem-ia`), sem nenhuma chamada de API.
- Saída em CSV compatível com Excel.

---

## Requisitos

- Python 3.8+
- Dependências: `requests`, `Pillow`
- Uma chave de API de um dos provedores suportados (apenas se for usar a análise por IA)

---

## Instalação

```bash
git clone https://github.com/mateussonegheti/catalogar-cd.git
cd catalogar-cd
pip install -r requirements.txt
```

---

## Configuração da chave de API

A chave **nunca fica no código** — é lida de uma variável de ambiente. Defina **uma** das seguintes, conforme o provedor:

| Provedor | Variável            | Modelo usado                  |
|----------|---------------------|-------------------------------|
| Lovable  | `LOVABLE_API_KEY`   | `google/gemini-3-flash-preview` |
| OpenAI   | `OPENAI_API_KEY`    | `gpt-4o-mini`                 |
| Gemini   | `GEMINI_API_KEY`    | `gemini-2.0-flash`            |

**Windows (PowerShell):**
```powershell
$env:OPENAI_API_KEY = "sua-chave-aqui"
```

**Linux/macOS:**
```bash
export OPENAI_API_KEY="sua-chave-aqui"
```

Se nenhuma chave for encontrada, o script continua automaticamente em modo somente-inventário.

---

## Uso

Catalogação básica de uma unidade:
```bash
python catalogar_cd.py D:\ --output catalogo.csv
```

Informando o nome escrito no CD físico (melhora muito a descrição):
```bash
python catalogar_cd.py D:\ --output catalogo.csv --cd-nome "COPUB - Evento Institucional 2008"
```

Somente inventário, sem IA:
```bash
python catalogar_cd.py D:\ --sem-ia
```

Testando em poucas imagens antes de rodar tudo:
```bash
python catalogar_cd.py D:\ --limite-ia 5 --pausa-ia 10
```

### Opções

| Flag           | Descrição                                                            |
|----------------|----------------------------------------------------------------------|
| `--output`     | Nome do CSV de saída (padrão: `catalogo.csv`)                        |
| `--cd-nome`    | Identificação escrita no CD físico (solicitada interativamente se omitida) |
| `--sem-ia`     | Pula a análise de imagens                                            |
| `--limite-ia N`| Analisa apenas as primeiras N imagens                               |
| `--pausa-ia N` | Pausa, em segundos, entre chamadas (padrão: 20). Aumente em caso de erro 429. |

---

## Estrutura do CSV de saída

| Coluna             | Conteúdo                                              |
|--------------------|------------------------------------------------------|
| `cd_nome`          | Identificação do CD                                  |
| `nome_arquivo`     | Nome do arquivo                                      |
| `pasta`            | Pasta relativa dentro da mídia                       |
| `caminho_completo` | Caminho relativo completo                            |
| `tipo`             | imagem / documento / video / audio / outro           |
| `extensao`         | Extensão do arquivo                                  |
| `tamanho_kb`       | Tamanho em KB                                        |
| `tipo_registro_ia` | Classificação documental (solenidade, reunião, etc.) |
| `confianca_ia`     | Nível de confiança da descrição                     |
| `descricao_ia`     | Descrição arquivística gerada                        |
| `categorias_ia`    | Palavras-chave para busca e agrupamento             |

---

## Limitações conhecidas

- Arquivos **HEIC/HEIF** são reconhecidos como imagem, mas o Pillow padrão não os abre — instale `pillow-heif` para suportá-los.
- Em caso de erro de rate limit (429) numa imagem específica, o erro é registrado na linha e o script segue; não há nova tentativa automática.
- Não há retomada de execução interrompida: ao reiniciar, todas as imagens são reprocessadas.

---

## Possíveis melhorias futuras

- Retentativa automática com backoff para erros 429.
- Retomada de execução (pular arquivos já catalogados a partir de um CSV existente).
- Estimativa de quantidade de imagens e custo antes de iniciar.
- Coluna de status separada da descrição (para isolar erros).

---

## Licença

Distribuído sob a licença MIT. Veja [`LICENSE`](LICENSE).

---

## Autor

**Mateus Sonegheti do Nascimento** — Arquivista e Cientista da Informação
[github.com/mateussonegheti](https://github.com/mateussonegheti)
