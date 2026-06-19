#!/usr/bin/env python3
"""
catalogar_cd.py — Catalogador de CD/DVD com IA

Uso básico:
    python catalogar_cd.py D:\ --output catalogo.csv

Exemplo com nome do CD:
    python catalogar_cd.py D:\ --output catalogo.csv --cd-nome "COPUB - Evento Institucional 2008"

Flags:
    --output ARQUIVO    Nome do CSV de saída (padrão: catalogo.csv)
    --cd-nome TEXTO     Nome/identificação escrita no CD físico (sempre solicitado se omitido)
    --sem-ia            Pular análise de imagens pela IA
    --limite-ia N       Analisar apenas as primeiras N imagens com IA
    --pausa-ia N        Pausa, em segundos, entre chamadas da IA (padrão: 20)

Chave de API — defina uma das variáveis de ambiente:
    LOVABLE_API_KEY
    OPENAI_API_KEY
    GEMINI_API_KEY
"""

import argparse
import base64
import csv
import io
import json
import os
import sys
import time
import traceback
from pathlib import Path

try:
    import requests
except ImportError:
    sys.exit("Dependência faltando: instale com  pip install requests Pillow")

try:
    from PIL import Image
except ImportError:
    sys.exit("Dependência faltando: instale com  pip install requests Pillow")


# ---------------------------------------------------------------------------
# Configuração de API
# ---------------------------------------------------------------------------

_PROVIDERS = {
    "lovable": {
        "env_var": "LOVABLE_API_KEY",
        "base_url": "https://api.lovable.app/ai/v1",
        "model": "google/gemini-3-flash-preview",
    },
    "openai": {
        "env_var": "OPENAI_API_KEY",
        "base_url": "https://api.openai.com/v1",
        "model": "gpt-4o-mini",
    },
    "gemini": {
        "env_var": "GEMINI_API_KEY",
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
        "model": "gemini-2.0-flash",
    },
}


def _detect_provider():
    """Retorna (api_key, base_url, model, provider_name) com base nas variáveis de ambiente disponíveis."""
    for name, cfg in _PROVIDERS.items():
        key = os.environ.get(cfg["env_var"], "").strip()
        if key:
            return key, cfg["base_url"], cfg["model"], name
    return None, None, None, None


# ---------------------------------------------------------------------------
# Classificação de tipos de arquivo
# ---------------------------------------------------------------------------

_TIPOS = {
    "imagem": {".jpg", ".jpeg", ".png", ".bmp", ".gif", ".webp", ".tiff", ".tif", ".heic", ".heif"},
    "documento": {".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".txt", ".odt", ".ods", ".rtf"},
    "video": {".mp4", ".avi", ".mov", ".mkv", ".wmv", ".flv", ".mpeg", ".mpg", ".m4v", ".3gp"},
    "audio": {".mp3", ".wav", ".flac", ".aac", ".ogg", ".wma", ".m4a", ".opus"},
}


def classificar_tipo(extensao: str) -> str:
    ext = extensao.lower()
    for tipo, exts in _TIPOS.items():
        if ext in exts:
            return tipo
    return "outro"


# ---------------------------------------------------------------------------
# Análise de imagem com IA
# ---------------------------------------------------------------------------

_IMAGE_MAX_PX = 1024  # largura/altura máxima antes de enviar para a IA

_TOOL_SCHEMA = {
    "type": "function",
    "function": {
        "name": "salvar_analise_imagem",
        "description": "Salva a análise arquivística da imagem com descrição, categorias, tipo de registro e nível de confiança.",
        "parameters": {
            "type": "object",
            "properties": {
                "descricao": {
                    "type": "string",
                    "description": (
                        "Descrição arquivística objetiva do conteúdo da imagem em português, "
                        "combinando o visual com os metadados fornecidos. Máximo de 180 caracteres."
                    ),
                },
                "categorias": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Lista de 3 a 6 palavras-chave em português, úteis para busca e agrupamento no acervo.",
                },
                "tipo_registro": {
                    "type": "string",
                    "enum": [
                        "solenidade",
                        "retrato institucional",
                        "evento institucional",
                        "atividade administrativa",
                        "reuniao",
                        "registro de ambiente",
                        "documento fotografado",
                        "obra ou instalacao",
                        "outro",
                    ],
                    "description": "Classificação do tipo de registro fotográfico institucional.",
                },
                "confianca": {
                    "type": "string",
                    "enum": ["alta", "media", "baixa"],
                    "description": (
                        "Nível de confiança na descrição produzida. "
                        "'alta' quando o visual e os metadados são claros e convergentes; "
                        "'media' quando há inferências razoáveis mas não totalmente confirmadas; "
                        "'baixa' quando a imagem é ambígua, de baixa qualidade ou os metadados são insuficientes."
                    ),
                },
            },
            "required": ["descricao", "categorias", "tipo_registro", "confianca"],
        },
    },
}


def _redimensionar(caminho: Path) -> str:
    """Abre, redimensiona se necessário e retorna imagem como base64 JPEG."""
    with Image.open(caminho) as img:
        img = img.convert("RGB")
        if max(img.width, img.height) > _IMAGE_MAX_PX:
            img.thumbnail((_IMAGE_MAX_PX, _IMAGE_MAX_PX), Image.LANCZOS)
        buffer = io.BytesIO()
        img.save(buffer, format="JPEG", quality=85)
        return base64.b64encode(buffer.getvalue()).decode("utf-8")


def montar_prompt_imagem(caminho: Path, relativo: Path, cd_nome: str) -> str:
    """Monta o prompt contextual para descrição arquivística da imagem."""
    nome_cd_linha = cd_nome if cd_nome else "não informado"
    return (
        "Você é um assistente especializado em descrição arquivística de documentos fotográficos.\n\n"

        "Contexto institucional:\n"
        "- As imagens pertencem a CDs produzidos por setores do Tribunal de Justiça de Minas Gerais (TJMG).\n"
        "- Esses CDs estão sendo avaliados pelo setor de Arquivo do TJMG para fins de gestão documental e preservação.\n"
        "- As imagens podem representar: solenidades, posses, formaturas, eventos institucionais, retratos de autoridades "
        "e servidores, atividades administrativas, reuniões, ambientes do tribunal, documentos fotografados ou registros oficiais.\n\n"

        "Metadados disponíveis:\n"
        f"- Nome/identificação do CD: {nome_cd_linha}\n"
        f"- Nome do arquivo: {caminho.name}\n"
        f"- Pasta/caminho relativo no CD: {str(relativo)}\n\n"

        "Tarefa:\n"
        "Analise a imagem integrando o conteúdo visual com os metadados acima. "
        "Produza uma descrição arquivística que seja informativa e útil para recuperação futura do documento.\n\n"

        "Regras obrigatórias:\n"
        "1. NÃO invente nomes de pessoas, datas, locais ou eventos que não estejam visíveis na imagem ou "
        "explicitamente indicados nos metadados.\n"
        "2. Se o nome do CD, da pasta ou do arquivo sugerir pessoa, evento, setor ou data, use essa informação "
        "com cautela — indique que é inferência quando não for visualmente confirmada.\n"
        "3. Prefira termos institucionais precisos: 'solenidade de posse', 'mesa de autoridades', "
        "'retrato institucional', 'grupo de servidores', 'auditório do TJMG', 'atividade administrativa'. "
        "Evite descrições vagas como 'pessoas em uma sala' ou 'homem de terno'.\n"
        "4. A descrição deve ter no máximo 180 caracteres, ser objetiva e em português.\n"
        "5. As categorias devem ser termos curtos, em português, úteis para filtros e agrupamentos na planilha.\n"
        "6. O campo tipo_registro deve refletir a natureza documental predominante da imagem.\n"
        "7. O campo confianca deve refletir honestamente o quanto os metadados e o visual se sustentam mutuamente:\n"
        "   - 'alta': visual claro + metadados confirmam o contexto\n"
        "   - 'media': inferência razoável, mas não totalmente confirmada visualmente\n"
        "   - 'baixa': imagem ambígua, corrompida ou metadados insuficientes\n\n"

        "Chame a função salvar_analise_imagem preenchendo todos os campos."
    )


def analisar_imagem(caminho: Path, relativo: Path, cd_nome: str, api_key: str, base_url: str, model: str) -> tuple:
    """
    Envia imagem para a API e retorna (descricao, categorias_csv, tipo_registro, confianca).
    Retorna ("ERRO: ...", "", "", "") em caso de falha.
    """
    try:
        img_b64 = _redimensionar(caminho)
    except Exception as exc:
        return f"ERRO ao abrir imagem: {exc}", "", "", ""

    prompt = montar_prompt_imagem(caminho, relativo, cd_nome)

    payload = {
        "model": model,
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:image/jpeg;base64,{img_b64}"},
                    },
                ],
            }
        ],
        "tools": [_TOOL_SCHEMA],
        "tool_choice": {"type": "function", "function": {"name": "salvar_analise_imagem"}},
        "max_tokens": 512,
        "temperature": 0.2,
    }

    try:
        resp = requests.post(
            f"{base_url}/chat/completions",
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json=payload,
            timeout=45,
        )
        resp.raise_for_status()
    except requests.exceptions.RequestException as exc:
        return f"ERRO na requisição: {exc}", "", "", ""

    try:
        data = resp.json()
        tool_call = data["choices"][0]["message"]["tool_calls"][0]
        args = json.loads(tool_call["function"]["arguments"])
        descricao = args.get("descricao", "").strip()
        categorias = ", ".join(args.get("categorias", []))
        tipo_registro = args.get("tipo_registro", "").strip()
        confianca = args.get("confianca", "").strip()
        return descricao, categorias, tipo_registro, confianca
    except (KeyError, IndexError, json.JSONDecodeError) as exc:
        return f"ERRO ao parsear resposta: {exc}", "", "", ""


# ---------------------------------------------------------------------------
# Varredura do disco
# ---------------------------------------------------------------------------

def varrer_disco(raiz: Path):
    """Gera (Path, caminho_relativo) para cada arquivo encontrado recursivamente."""
    for arquivo in sorted(raiz.rglob("*")):
        if arquivo.is_file():
            yield arquivo, arquivo.relative_to(raiz)


# ---------------------------------------------------------------------------
# Execução principal
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="Cataloga arquivos de um CD/DVD e analisa imagens com IA.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("caminho", help="Caminho da unidade ou pasta do CD (ex: D:\\)")
    parser.add_argument("--output", default="catalogo.csv", help="Arquivo CSV de saída (padrão: catalogo.csv)")
    parser.add_argument("--cd-nome", default="", help="Nome/identificação escrita no CD físico")
    parser.add_argument("--sem-ia", action="store_true", help="Pular análise de imagens pela IA")
    parser.add_argument("--limite-ia", type=int, default=0, metavar="N", help="Analisar só as primeiras N imagens com IA")
    parser.add_argument("--pausa-ia", type=float, default=20.0, metavar="N", help="Pausa em segundos entre chamadas da IA (padrão: 20). Aumente se receber erros 429.")
    args = parser.parse_args()

    raiz = Path(args.caminho)
    if not raiz.exists():
        sys.exit(f"Caminho não encontrado: {raiz}")
    if not raiz.is_dir():
        sys.exit(f"O caminho deve ser uma pasta/volume: {raiz}")

    # Identificação do CD — obrigatória para qualidade da análise
    cd_nome = args.cd_nome.strip()
    if not cd_nome:
        print("\n" + "="*60)
        print("IDENTIFICAÇÃO DO CD")
        print("="*60)
        print("O nome do CD é usado pela IA para enriquecer a descrição")
        print("das imagens. Digite exatamente como está escrito no CD")
        print("físico (ex: 'Posse Des. João Silva - Março 2008').")
        print("Deixe vazio apenas se o CD não tiver identificação.")
        print("="*60)
        cd_nome = input("Nome/identificação do CD: ").strip()

    # Detectar API
    api_key, base_url, model, provider_name = _detect_provider()
    usar_ia = not args.sem_ia

    if usar_ia and not api_key:
        print(
            "\nAVISO: Nenhuma chave de API encontrada nas variáveis de ambiente.\n"
            "  Configure LOVABLE_API_KEY, OPENAI_API_KEY ou GEMINI_API_KEY para ativar análise de imagens.\n"
            "  Continuando sem IA (equivalente a --sem-ia).\n"
        )
        usar_ia = False

    print("\n" + "="*60)
    if usar_ia:
        print(f"API:    {provider_name} | modelo: {model}")
        print(f"Pausa:  {args.pausa_ia}s entre imagens")
    else:
        print("Modo:   sem IA (apenas listagem de arquivos)")
    print(f"CD:     {cd_nome if cd_nome else '(sem identificação)'}")
    print(f"Saída:  {args.output}")
    print("="*60)

    # Coletar arquivos
    print(f"\nVarrendo: {raiz}")
    arquivos = list(varrer_disco(raiz))
    total = len(arquivos)
    print(f"Total de arquivos encontrados: {total}\n")

    imagens_analisadas = 0
    limite = args.limite_ia if args.limite_ia > 0 else total

    colunas = [
        "cd_nome",
        "nome_arquivo",
        "pasta",
        "caminho_completo",
        "tipo",
        "extensao",
        "tamanho_kb",
        "tipo_registro_ia",
        "confianca_ia",
        "descricao_ia",
        "categorias_ia",
    ]

    # CSV com BOM UTF-8 (abre corretamente no Excel sem problemas de acento)
    with open(args.output, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=colunas)
        writer.writeheader()

        for idx, (arquivo, relativo) in enumerate(arquivos, start=1):
            ext = arquivo.suffix
            tipo = classificar_tipo(ext)

            try:
                tamanho_kb = round(arquivo.stat().st_size / 1024, 1)
            except OSError:
                tamanho_kb = ""

            descricao_ia = ""
            categorias_ia = ""
            tipo_registro_ia = ""
            confianca_ia = ""

            if usar_ia and tipo == "imagem" and imagens_analisadas < limite:
                imagens_analisadas += 1
                print(f"  [{idx}/{total}] Analisando {arquivo.name} com IA... (imagem {imagens_analisadas})")

                try:
                    descricao_ia, categorias_ia, tipo_registro_ia, confianca_ia = analisar_imagem(
                        caminho=arquivo,
                        relativo=relativo,
                        cd_nome=cd_nome,
                        api_key=api_key,
                        base_url=base_url,
                        model=model,
                    )
                except Exception:
                    descricao_ia = f"ERRO inesperado: {traceback.format_exc(limit=1)}"
                    categorias_ia = ""
                    tipo_registro_ia = ""
                    confianca_ia = ""

                if imagens_analisadas < limite:
                    time.sleep(args.pausa_ia)
            else:
                print(f"  [{idx}/{total}] {arquivo.name}")

            writer.writerow(
                {
                    "cd_nome": cd_nome,
                    "nome_arquivo": arquivo.name,
                    "pasta": str(relativo.parent) if str(relativo.parent) != "." else "",
                    "caminho_completo": str(relativo),
                    "tipo": tipo,
                    "extensao": ext.lower(),
                    "tamanho_kb": tamanho_kb,
                    "tipo_registro_ia": tipo_registro_ia,
                    "confianca_ia": confianca_ia,
                    "descricao_ia": descricao_ia,
                    "categorias_ia": categorias_ia,
                }
            )

    print(f"\nConcluído! CSV salvo em: {args.output}")
    if usar_ia:
        print(f"Imagens analisadas pela IA: {imagens_analisadas}")


if __name__ == "__main__":
    main()