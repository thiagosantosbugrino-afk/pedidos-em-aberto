import io
import html
import re
import json
import math
import hashlib
import os

import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

from io import BytesIO
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from equivalencias import EQUIVALENCIAS

from st_aggrid import AgGrid, GridOptionsBuilder

from otimizador import (
    Peca,
    otimizar_lista,
    resumo_otimizacao
)

from analisador_chapas import analisar_medidas_alternativas

# ===================================
# LEITURA DE PLANILHAS COM CACHE
# ===================================
# Evita reler os mesmos arquivos Excel a cada interação dos filtros.
# O horário de modificação invalida o cache quando o arquivo é atualizado.
@st.cache_data(show_spinner=False)
def _ler_excel_cacheado(caminho, nome_aba, modificacao):
    return pd.read_excel(caminho, sheet_name=nome_aba)


def ler_excel_cacheado(caminho, sheet_name=0):
    try:
        modificacao = os.path.getmtime(caminho)
    except OSError:
        modificacao = None
    return _ler_excel_cacheado(caminho, sheet_name, modificacao)


# ===================================
# FUNÇÕES
# ===================================

def normalizar_pc_filtro(valor):
    """Padroniza o código da PC entre dados.xlsx e programação_carga.xlsx."""
    if pd.isna(valor):
        return ""
    texto = str(valor).strip()
    if texto.casefold() in {"nan", "<na>", "none", "null"}:
        return ""
    return re.sub(r"\.0$", "", texto).strip()


def codigo_material(texto):
    """
    Retorna o código padronizado do material
    utilizando a tabela de equivalências.
    """

    if pd.isna(texto):
        return None

    texto = str(texto).upper().strip()

    # Remove espaços duplicados
    texto = re.sub(
        r"\s+",
        " ",
        texto
    )

    # Padroniza MM
    # 4MM  -> 4 MM
    # 04MM -> 04 MM
    # 4 MM -> 4 MM
    texto = re.sub(
        r"(\d+)\s*MM\b",
        r"\1 MM",
        texto
    )

    # Busca a equivalência
    return EQUIVALENCIAS.get(
        texto,
        texto
    )

def descricao_material(texto):
    """
    Converte a descrição do consolidador
    em um nome mais amigável e padronizado.
    """

    if pd.isna(texto):
        return ""

    texto = str(texto).upper().strip()

    # Remove CHAPARIA
    texto = texto.replace(
        "CHAPARIA",
        ""
    )

    # Remove medidas da chapa
    texto = re.sub(
        r"\d{4}\s*[Xx]\s*\d{4}",
        "",
        texto
    )

    # Remove espaços extras
    texto = re.sub(
        r"\s+",
        " ",
        texto
    ).strip()

    # Padroniza MM
    # 4MM  -> 4 MM
    # 04MM -> 04 MM
    # 4 MM -> 4 MM
    texto = re.sub(
        r"(\d+)\s*MM\b",
        r"\1 MM",
        texto
    )

    # 04 MM -> 4 MM
    # 08 MM -> 8 MM
    texto = re.sub(
        r"\b0(\d)\s+MM\b",
        r"\1 MM",
        texto
    )

    return texto.upper()

def formatar_numero_br(valor):
    """
    Formata números no padrão brasileiro.
    Exemplo:
    1234.50 -> 1.234,50
    """

    if pd.isna(valor):
        return ""

    return (
        f"{float(valor):,.2f}"
        .replace(",", "X")
        .replace(".", ",")
        .replace("X", ".")
    )


# ===================================
# CONFIGURAÇÃO DAS CHAPAS POR MATERIAL
# ===================================

ARQUIVO_CHAPAS = "chapas_materiais.json"

LARGURA_CHAPA_PADRAO = 3210
ALTURA_CHAPA_PADRAO = 2400


def carregar_configuracao_chapas():

    configuracao_padrao = {
        "_PADRAO": {
            "largura": LARGURA_CHAPA_PADRAO,
            "altura": ALTURA_CHAPA_PADRAO
        }
    }

    try:

        if not os.path.exists(
            ARQUIVO_CHAPAS
        ):

            with open(
                ARQUIVO_CHAPAS,
                "w",
                encoding="utf-8"
            ) as arquivo:

                json.dump(
                    configuracao_padrao,
                    arquivo,
                    ensure_ascii=False,
                    indent=4
                )

            return configuracao_padrao

        with open(
            ARQUIVO_CHAPAS,
            "r",
            encoding="utf-8"
        ) as arquivo:

            dados = json.load(
                arquivo
            )

        if not isinstance(
            dados,
            dict
        ):

            return configuracao_padrao

        if "_PADRAO" not in dados:

            dados["_PADRAO"] = (
                configuracao_padrao["_PADRAO"]
            )

        return dados

    except Exception:

        return configuracao_padrao


def salvar_configuracao_chapas(
    configuracao
):

    with open(
        ARQUIVO_CHAPAS,
        "w",
        encoding="utf-8"
    ) as arquivo:

        json.dump(
            configuracao,
            arquivo,
            ensure_ascii=False,
            indent=4
        )


def obter_chapa_material(
    codigo,
    configuracao
):

    codigo = str(
        codigo
    )

    dados = configuracao.get(
        codigo
    )

    if not isinstance(
        dados,
        dict
    ):

        dados = configuracao.get(
            "_PADRAO",
            {
                "largura": LARGURA_CHAPA_PADRAO,
                "altura": ALTURA_CHAPA_PADRAO
            }
        )

    try:

        largura = float(
            dados.get(
                "largura",
                LARGURA_CHAPA_PADRAO
            )
        )

        altura = float(
            dados.get(
                "altura",
                ALTURA_CHAPA_PADRAO
            )
        )

    except (
        ValueError,
        TypeError
    ):

        largura = (
            LARGURA_CHAPA_PADRAO
        )

        altura = (
            ALTURA_CHAPA_PADRAO
        )

    return (
        largura,
        altura
    )


def desenhar_chapa_otimizacao(
    chapa,
    material,
    numero_chapa,
    total_chapas
):
    """Desenha uma chapa já otimizada e reaproveita o gráfico em cache."""

    cache = st.session_state.setdefault(
        "_cache_figuras_chapas",
        {}
    )

    largura_chapa = float(chapa.largura)
    altura_chapa = float(chapa.altura)
    desperdicio = (
        float(chapa.desperdicio) / 1_000_000
    )
    aproveitamento = float(chapa.aproveitamento)

    # Assinatura estável da chapa.
    assinatura = [
        str(
            st.session_state.get(
                "_chave_otimizacao_atual",
                ""
            )
        ),
        str(material),
        str(numero_chapa),
        f"{largura_chapa:.3f}",
        f"{altura_chapa:.3f}",
    ]

    for posicionamento in chapa.pecas:
        peca = posicionamento.peca
        assinatura.extend(
            [
                f"{float(posicionamento.x):.3f}",
                f"{float(posicionamento.y):.3f}",
                f"{float(posicionamento.largura):.3f}",
                f"{float(posicionamento.altura):.3f}",
                str(
                    bool(
                        getattr(
                            posicionamento,
                            "girada",
                            False
                        )
                    )
                ),
                str(
                    getattr(
                        peca,
                        "pedido",
                        ""
                    )
                ),
                str(
                    getattr(
                        peca,
                        "cliente",
                        ""
                    )
                ),
                str(
                    getattr(
                        peca,
                        "pc",
                        ""
                    )
                ),
                str(
                    getattr(
                        peca,
                        "rota",
                        ""
                    )
                ),
            ]
        )

    chave_figura = hashlib.sha256(
        "|".join(assinatura).encode("utf-8")
    ).hexdigest()

    if chave_figura in cache:

        dados = cache[chave_figura]

        c1, c2, c3, c4 = st.columns(4)

        c1.metric(
            "📐 Chapa",
            dados["dimensoes"]
        )
        c2.metric(
            "🧩 Peças",
            dados["qtd_pecas"]
        )
        c3.metric(
            "📈 Aproveitamento",
            dados["aproveitamento"]
        )
        c4.metric(
            "⚠️ Desperdício",
            dados["desperdicio"]
        )

        st.plotly_chart(
            dados["fig"],
            use_container_width=True,
            key="fig_chapa_" + chave_figura,
            config={
                "displaylogo": False,
                "scrollZoom": True,
                "responsive": True
            }
        )

        with st.expander(
            "📋 Detalhes das peças desta chapa"
        ):
            st.dataframe(
                pd.DataFrame(
                    dados["detalhes"]
                ),
                use_container_width=True,
                hide_index=True,
                height=350
            )

        return

    c1, c2, c3, c4 = st.columns(4)

    c1.metric(
        "📐 Chapa",
        f"{largura_chapa:.0f} × "
        f"{altura_chapa:.0f} mm"
    )
    c2.metric(
        "🧩 Peças",
        len(chapa.pecas)
    )
    c3.metric(
        "📈 Aproveitamento",
        f"{aproveitamento:.2f}%"
    )
    c4.metric(
        "⚠️ Desperdício",
        f"{desperdicio:.2f} m²"
    )

    fig = go.Figure()

    fig.add_shape(
        type="rect",
        x0=0,
        y0=0,
        x1=largura_chapa,
        y1=altura_chapa,
        line=dict(width=2)
    )

    detalhes_pecas = []

    for indice, posicionamento in enumerate(
        chapa.pecas,
        start=1
    ):
        x = float(posicionamento.x)
        y = float(posicionamento.y)
        w = float(posicionamento.largura)
        h = float(posicionamento.altura)

        peca = posicionamento.peca

        pedido = str(
            getattr(peca, "pedido", "")
        ).strip()
        cliente = str(
            getattr(peca, "cliente", "")
        ).strip()
        pc = str(
            getattr(peca, "pc", "")
        ).strip()
        rota = str(
            getattr(peca, "rota", "")
        ).strip()

        girada = bool(
            getattr(
                posicionamento,
                "girada",
                False
            )
        )

        detalhes = [
            f"Peça {indice}"
        ]

        if pedido:
            detalhes.append(
                f"Pedido: {pedido}"
            )
        if cliente:
            detalhes.append(
                f"Cliente: {cliente}"
            )
        if pc:
            detalhes.append(
                f"PC: {pc}"
            )
        if rota:
            detalhes.append(
                f"Rota: {rota}"
            )

        detalhes.append(
            f"{w:.0f} × {h:.0f} mm"
        )

        if girada:
            detalhes.append(
                "↻ Girada"
            )

        fig.add_shape(
            type="rect",
            x0=x,
            y0=y,
            x1=x + w,
            y1=y + h,
            line=dict(width=1),
            fillcolor=(
                "rgba(100, 149, 237, 0.35)"
            )
        )

        fig.add_annotation(
            x=x + w / 2,
            y=y + h / 2,
            text="<br>".join(
                detalhes
            ),
            showarrow=False,
            font=dict(size=9),
            align="center"
        )

        detalhes_pecas.append(
            {
                "Peça": indice,
                "Pedido": pedido,
                "Cliente": cliente,
                "PC": pc,
                "Rota": rota,
                "X (mm)": round(x, 1),
                "Y (mm)": round(y, 1),
                "Largura (mm)": round(w, 1),
                "Altura (mm)": round(h, 1),
                "Girou": (
                    "SIM"
                    if girada
                    else "NÃO"
                )
            }
        )

    fig.update_xaxes(
        title="Largura (mm)",
        range=[
            0,
            largura_chapa
        ]
    )

    fig.update_yaxes(
        title="Altura (mm)",
        range=[
            0,
            altura_chapa
        ],
        scaleanchor="x",
        scaleratio=1
    )

    fig.update_layout(
        title=(
            f"{material} — Chapa "
            f"{numero_chapa}/{total_chapas}"
        ),
        height=700,
        margin=dict(
            l=20,
            r=20,
            t=60,
            b=20
        ),
        showlegend=False
    )

    cache[chave_figura] = {
        "fig": fig,
        "detalhes": detalhes_pecas,
        "dimensoes": (
            f"{largura_chapa:.0f} × "
            f"{altura_chapa:.0f} mm"
        ),
        "qtd_pecas": len(
            chapa.pecas
        ),
        "aproveitamento": (
            f"{aproveitamento:.2f}%"
        ),
        "desperdicio": (
            f"{desperdicio:.2f} m²"
        )
    }

    st.plotly_chart(
        fig,
        use_container_width=True,
        key="fig_chapa_" + chave_figura,
        config={
            "displaylogo": False,
            "scrollZoom": True,
            "responsive": True
        }
    )

    with st.expander(
        "📋 Detalhes das peças desta chapa"
    ):
        st.dataframe(
            pd.DataFrame(
                detalhes_pecas
            ),
            use_container_width=True,
            hide_index=True,
            height=350
        )



# ===================================
# CONFIGURAÇÃO
# ===================================

st.set_page_config(
    page_title="Pedidos Em Aberto - Visualização",
    page_icon="📊",
    layout="wide"
)

st.title("📊 Pedidos Em Aberto - Visualização")
# ===================================
# CSS
# ===================================
st.markdown(
    """
    <style>

    table {
        width: 100% !important;
        border-collapse: collapse !important;
        text-align: center !important;
        font-size: 14px !important;
    }

    thead tr th {
        text-align: center !important;
        font-weight: bold !important;
        background-color: #f0f2f6 !important;
        padding: 8px !important;
    }

    tbody tr td {
        text-align: center !important;
        padding: 6px !important;
    }

    tbody tr:last-child {
        font-weight: bold !important;
        background-color: #f8f9fa !important;
    }

    </style>
    """,
    unsafe_allow_html=True
)


# ===================================
# LEITURA DA PLANILHA
# ===================================

try:

    df = ler_excel_cacheado("dados.xlsx", sheet_name=0)
    # Identificador estável da linha de origem. Permite reconhecer o mesmo
    # registro quando ele entra pelo filtro global e também por uma inclusão
    # manual, mesmo que alguma coluna (como PC) seja normalizada depois.
    df["_id_registro_origem"] = range(len(df))

    # A base completa mantém exatamente o mesmo identificador de origem.
    df_base = df.copy()

except Exception as erro:

    st.error(
        f"❌ Erro ao abrir dados.xlsx: {erro}"
    )

    st.stop()


# ===================================
# LIMPEZA DAS COLUNAS
# ===================================

for base in [df, df_base]:

    base.columns = (
        base.columns
        .astype(str)
        .str.strip()
    )

    # Pedido
    if "Pedido" in base.columns:

        base["Pedido"] = (
            pd.to_numeric(
                base["Pedido"],
                errors="coerce"
            )
            .astype("Int64")
            .astype(str)
        )

        base["Pedido"] = (
            base["Pedido"]
            .replace("<NA>", "")
        )

    # PC
    if "PC" in base.columns:

        base["PC"] = (
            base["PC"]
            .astype(str)
            .str.replace(
                ".0",
                "",
                regex=False
            )
        )

        base["PC"] = (
            base["PC"]
            .replace("nan", "")
        )

    # Data
    if "Previsão" in base.columns:

        base["Previsão"] = (
            pd.to_datetime(
                base["Previsão"],
                errors="coerce",
                dayfirst=True
            )
        )

    # M²
    if "M2 Vendido" in base.columns:

        base["M2 Vendido"] = (
            pd.to_numeric(
                base["M2 Vendido"],
                errors="coerce"
            )
            .fillna(0)
        )


# ===================================
# CONSOLIDADOR
# ===================================

try:

    df_consolidador = ler_excel_cacheado("consolidador.xlsx")

    df_consolidador.columns = (
        df_consolidador.columns
        .astype(str)
        .str.strip()
    )

    consolidador_carregado = True

except Exception:

    df_consolidador = pd.DataFrame()

    consolidador_carregado = False


# ===================================
# ÚLTIMA ATUALIZAÇÃO
# ===================================

try:

    with open(
        "ultima_atualizacao.json",
        "r"
    ) as arquivo:

        dados_update = json.load(
            arquivo
        )

    data_update = datetime.strptime(
        dados_update["ultima_atualizacao"],
        "%Y-%m-%d %H:%M:%S"
    )

    data_update = (
        data_update
- timedelta(hours=3)
    )

    data_formatada = (
        data_update
        .strftime("%d/%m/%Y %H:%M:%S")
    )

    st.info(
        f"🕒 Última atualização: "
        f"{data_formatada}"
    )

except Exception:

    pass


# ===================================
# FILTROS SALVOS
# ===================================

try:

    with open(
        "filtros.json",
        "r"
    ) as arquivo:

        dados_filtros = json.load(
            arquivo
        )

    if isinstance(
        dados_filtros,
        list
    ):

        filtros = (
            dados_filtros[0]
            if dados_filtros
            else {}
        )

    else:

        filtros = dados_filtros

except Exception:

    filtros = {}


# ===================================
# SIDEBAR
# ===================================

st.sidebar.title("Filtros")


# ===================================
# FILTRO DE DATA
# ===================================

start_date = None
end_date = None

if "Previsão" in df.columns:

    # Remove datas inválidas
    datas_validas = pd.to_datetime(
        df["Previsão"],
        errors="coerce"
    ).dropna()

    if not datas_validas.empty:

        min_data = datas_validas.min().date()
        max_data = datas_validas.max().date()

        try:
            start_default = pd.to_datetime(
                filtros.get("start_date", min_data)
            ).date()
        except Exception:
            start_default = min_data

        try:
            end_default = pd.to_datetime(
                filtros.get("end_date", max_data)
            ).date()
        except Exception:
            end_default = max_data

        # Garante que as datas estejam dentro do intervalo permitido
        if start_default < min_data or start_default > max_data:
            start_default = min_data

        if end_default < min_data or end_default > max_data:
            end_default = max_data

        start_date = st.sidebar.date_input(
            "Data inicial",
            value=start_default,
            min_value=min_data,
            max_value=max_data,
            format="DD/MM/YYYY"
        )

        end_date = st.sidebar.date_input(
            "Data final",
            value=end_default,
            min_value=min_data,
            max_value=max_data,
            format="DD/MM/YYYY"
        )

        if start_date > end_date:
            st.sidebar.error(
                "A data inicial não pode ser maior que a data final."
            )
            st.stop()

        df = df[
            (df["Previsão"].dt.date >= start_date)
            &
            (df["Previsão"].dt.date <= end_date)
        ]

    else:

        st.warning("Nenhuma data válida encontrada na coluna Previsão.")
        st.stop()

# ===================================
# FILTRO DE ROTA
# ===================================

if "Rota" in df.columns:

    rotas = sorted(
        df["Rota"]
        .dropna()
        .astype(str)
        .unique()
    )

    rotas_default = [

        rota

        for rota in filtros.get(
            "rotas",
            []
        )

        if rota in rotas

    ]

    rotas_sel = st.sidebar.multiselect(
        "Rotas",
        options=rotas,
        default=rotas_default
    )

    if rotas_sel:

        df = df[
            df["Rota"]
            .astype(str)
            .isin(rotas_sel)
        ]


# ===================================
# FILTRO DE PRODUTO
# ===================================

if "Produto" in df.columns:

    produtos = sorted(
        df["Produto"]
        .dropna()
        .astype(str)
        .unique()
    )

    produtos_default = [

        produto

        for produto in filtros.get(
            "produtos",
            []
        )

        if produto in produtos

    ]

    produtos_sel = st.sidebar.multiselect(
        "Produtos",
        options=produtos,
        default=produtos_default
    )

    if produtos_sel:

        df = df[
            df["Produto"]
            .astype(str)
            .isin(produtos_sel)
        ]
        # ===================================
# TIPO DE PRODUÇÃO - FILTRO GLOBAL
# ===================================
# O cadastro fica no arquivo tipo_producao.json, na raiz do repositório.
# A coluna de Tipo de produção é localizada pelo cabeçalho; se necessário,
# utiliza a coluna R (índice 17) como alternativa.

ARQUIVO_TIPO_PRODUCAO = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "tipo_producao.json"
)

lista_tipos_producao = []
coluna_tipo_dados = None
limite_previsao_pedido = 8

def normalizar_tipo_producao(valor):
    if pd.isna(valor):
        return ""
    texto = str(valor).strip().casefold()
    texto = texto.replace("ã", "a").replace("ç", "c")
    return re.sub(r"\s+", " ", texto)

@st.cache_data(show_spinner=False)
def carregar_json_tipo_producao(caminho, modificacao):
    with open(caminho, "r", encoding="utf-8") as arquivo_tipos:
        return json.load(arquivo_tipos)


try:
    try:
        modificacao_json = os.path.getmtime(ARQUIVO_TIPO_PRODUCAO)
    except OSError:
        modificacao_json = None
    dados_tipos_producao = carregar_json_tipo_producao(
        ARQUIVO_TIPO_PRODUCAO, modificacao_json
    )

    limite_previsao_pedido = float(
        dados_tipos_producao.get("limite_previsao_pedido", 8)
    )
    registros_tipos = dados_tipos_producao.get("tipos_producao", [])
    if not isinstance(registros_tipos, list):
        raise ValueError('O campo "tipos_producao" precisa ser uma lista.')

    nomes_tipo_possiveis = {"tipo producao", "tipo de producao"}
    coluna_tipo_dados = next(
        (
            coluna for coluna in df_base.columns
            if re.sub(
                r"[^a-z0-9]+", " ",
                str(coluna).strip().casefold().replace("ã", "a").replace("ç", "c")
            ).strip() in nomes_tipo_possiveis
        ),
        None
    )
    if coluna_tipo_dados is None and len(df_base.columns) >= 18:
        coluna_tipo_dados = df_base.columns[17]

    if coluna_tipo_dados is not None:
        tipos_existentes_dados = {
            normalizar_tipo_producao(v)
            for v in df_base[coluna_tipo_dados].dropna()
            if normalizar_tipo_producao(v)
        }
        tipos_por_chave = {}
        for registro in registros_tipos:
            if not isinstance(registro, dict):
                continue
            tipo_texto = str(registro.get("tipo", "")).strip()
            chave = normalizar_tipo_producao(tipo_texto)
            try:
                previsao = float(str(registro.get("previsao_pedido", 0)).replace(",", "."))
            except (TypeError, ValueError):
                continue
            if chave and previsao >= limite_previsao_pedido and chave in tipos_existentes_dados:
                tipos_por_chave.setdefault(chave, tipo_texto)
        lista_tipos_producao = sorted(tipos_por_chave.values(), key=str.casefold)
    else:
        st.sidebar.warning("Não foi possível localizar Tipo de produção na coluna R da planilha Dados.")
except FileNotFoundError:
    st.sidebar.warning("Arquivo tipo_producao.json não encontrado na raiz do repositório.")
except Exception as erro_tipo:
    st.sidebar.warning(f"Não foi possível carregar tipo_producao.json: {erro_tipo}")

# O filtro global aparece logo abaixo de Produtos. Por padrão, seleciona os
# tipos correspondentes; o usuário pode marcar/desmarcar e usar este filtro sozinho.
tipos_global_salvos = filtros.get("tipos_producao_global")
if tipos_global_salvos is None:
    tipos_global_default = lista_tipos_producao.copy()
else:
    tipos_global_default = [t for t in tipos_global_salvos if t in lista_tipos_producao]

tipos_producao_global = st.sidebar.multiselect(
    "Tipo de produção",
    options=lista_tipos_producao,
    default=tipos_global_default,
    key="tipos_producao_global",
    help=(
        "Filtro global: atualiza todas as tabelas e visões. "
        
    )
)

# ===================================
# PROGRAMAÇÃO DE CARGA - FILTRO POR DIA
# ===================================

programacao_carregada = False
pcs_programacao_dia = None
dias_programacao_selecionados = []

try:

    programacao = ler_excel_cacheado("programacao_carga.xlsx")

    programacao.columns = (
        programacao.columns
        .astype(str)
        .str.strip()
    )

    # A planilha de Programação de Carga utiliza a coluna C ("Número")
    # para identificar a PC e a coluna F ("Previsão Entrega") para a data.
    # Mantém também compatibilidade caso os nomes das colunas mudem.
    coluna_pc_programacao = None
    coluna_data_programacao = None

    if "PC" in programacao.columns:
        coluna_pc_programacao = "PC"
    elif "Número" in programacao.columns:
        coluna_pc_programacao = "Número"
    elif len(programacao.columns) >= 3:
        coluna_pc_programacao = programacao.columns[2]

    if "Previsão Entrega" in programacao.columns:
        coluna_data_programacao = "Previsão Entrega"
    elif len(programacao.columns) >= 6:
        coluna_data_programacao = programacao.columns[5]

    if coluna_pc_programacao is not None and coluna_data_programacao is not None:

        programacao = programacao.rename(
            columns={
                coluna_pc_programacao: "PC",
                coluna_data_programacao: "Previsão Entrega"
            }
        )

        # ===================================
        # PADRONIZA PC
        # ===================================

        # Padroniza o identificador da PC de forma consistente nas duas
        # planilhas (evita diferenças como 123, 123.0, espaços ou valores nulos).
        programacao["PC"] = programacao["PC"].apply(normalizar_pc_filtro)

        # ===================================
        # PADRONIZA DATA
        # ===================================

        programacao["Previsão Entrega"] = (
            pd.to_datetime(
                programacao["Previsão Entrega"],
                errors="coerce",
                dayfirst=True
            )
        )

        # Mantém registros sem PC.
        # Eles são importantes quando "TODOS"
        # estiver selecionado.

        programacao = programacao[
            programacao["Previsão Entrega"].notna()
        ].copy()

        programacao_carregada = True

        # ===================================
        # PERÍODO DA PROGRAMAÇÃO
        # ===================================

        hoje = datetime.now().date()

        inicio_semana = (
            hoje
            -
            timedelta(
                days=hoje.weekday()
            )
        )

        fim_semana = (
            inicio_semana
            +
            timedelta(
                days=4
            )
        )

        st.sidebar.markdown(
            "### 📅 Período da Programação"
        )

        inicio_programacao = (
            st.sidebar.date_input(
                "De",
                value=inicio_semana,
                key="periodo_programacao_inicio",
                format="DD/MM/YYYY"
            )
        )

        fim_programacao = (
            st.sidebar.date_input(
                "Até",
                value=fim_semana,
                key="periodo_programacao_fim",
                format="DD/MM/YYYY"
            )
        )

        if inicio_programacao > fim_programacao:

            st.sidebar.error(
                "A data inicial não pode ser "
                "maior que a data final."
            )

            st.stop()

        # ===================================
        # FILTRO POR DIA DA SEMANA
        # ===================================

        dias_programacao = [
            "SEGUNDA",
            "TERÇA",
            "QUARTA",
            "QUINTA",
            "SEXTA"
        ]

        dias_programacao_selecionados = (
            st.sidebar.multiselect(
                "📅 Programação de carga por dia",
                options=dias_programacao,
                default=[],
                key="dias_programacao_carga"
            )
        )

        # ===================================
        # "NENHUM DIA" = TODOS
        # ===================================

        if not dias_programacao_selecionados:

            pcs_programacao_dia = set()

            st.sidebar.caption(
                "📦 Todos os pedidos da base estão "
                "sendo exibidos."
            )

        else:

            # ===================================
            # FILTRA O PERÍODO
            # ===================================

            programacao_periodo = (
                programacao[
                    (
                        programacao[
                            "Previsão Entrega"
                        ].dt.date
                        >=
                        inicio_programacao
                    )
                    &
                    (
                        programacao[
                            "Previsão Entrega"
                        ].dt.date
                        <=
                        fim_programacao
                    )
                ]
                .copy()
            )

            # ===================================
            # MAPA DOS DIAS
            # ===================================

            mapa_dias = {
                "SEGUNDA": 0,
                "TERÇA": 1,
                "QUARTA": 2,
                "QUINTA": 3,
                "SEXTA": 4
            }

            numeros_dias = [
                mapa_dias[dia]
                for dia
                in dias_programacao_selecionados
            ]

            # ===================================
            # FILTRA TODOS OS DIAS SELECIONADOS
            # ===================================

            programacao_dia = (
                programacao_periodo[
                    programacao_periodo[
                        "Previsão Entrega"
                    ].dt.weekday.isin(
                        numeros_dias
                    )
                ]
                .copy()
            )

            # ===================================
            # PEGA SOMENTE PCs VÁLIDOS
            # ===================================

            pcs_programacao_dia = set(
                programacao_dia[
                    programacao_dia["PC"].ne("")
                ]["PC"]
                .astype(str)
                .str.strip()
                .tolist()
            )

            # IMPORTANTE:
            # A programação por dia apenas identifica as PCs sugeridas.
            # Ela NÃO filtra a base df. A seleção final é feita no filtro
            # "Programação de carga", permitindo adicionar/remover PCs
            # manualmente e usar esse filtro de forma independente.

            # ===================================
            # MOSTRA DIAS SELECIONADOS
            # ===================================

            st.sidebar.caption(
                "📌 Dias selecionados: "
                +
                ", ".join(
                    dias_programacao_selecionados
                )
            )

            st.sidebar.caption(
                f"📦 {len(pcs_programacao_dia)} "
                f"PC(s) na programação para os dias/período."
            )

        # ===================================
        # PERÍODO
        # ===================================

        st.sidebar.caption(
            f"📅 Período: "
            f"{inicio_programacao.strftime('%d/%m/%Y')} "
            f"a "
            f"{fim_programacao.strftime('%d/%m/%Y')}"
        )

except FileNotFoundError:

    st.sidebar.info(
        "📄 Carregue a Programação de Carga "
        "na página Edição para habilitar "
        "o filtro por dia."
    )

except Exception as e:

    st.sidebar.warning(
        f"⚠️ Não foi possível ler a "
        f"Programação de Carga: {e}"
    )
        
# ===================================
# FILTRO DE PC
# ===================================

if "PC" in df.columns:

    # As opções consideram os filtros principais (data, rota e produto),
    # mas não são reduzidas pela programação por dia. Assim, o usuário
    # pode acrescentar manualmente qualquer PC disponível.
    df["PC"] = df["PC"].apply(normalizar_pc_filtro)
    pcs = sorted(pc for pc in df["PC"].unique() if pc)

    chave_widget_pc = "pcs_programacao_carga"
    chave_assinatura_dias = "_assinatura_programacao_carga"

    # A assinatura considera dias e período. Se qualquer um deles mudar,
    # a seleção é sincronizada novamente com a programação correspondente.
    if programacao_carregada:
        assinatura_atual = (
            tuple(dias_programacao_selecionados or []),
            str(inicio_programacao),
            str(fim_programacao),
        )
    else:
        assinatura_atual = (tuple(), None, None)

    assinatura_anterior = st.session_state.get(chave_assinatura_dias)

    # Primeira inicialização: usa a programação dos dias selecionados.
    # Sem dias selecionados, respeita o filtro salvo em filtros.json.
    if chave_widget_pc not in st.session_state:
        if dias_programacao_selecionados:
            selecao_inicial = sorted(
                pc for pc in (pcs_programacao_dia or set()) if pc in pcs
            )
        else:
            selecao_inicial = [
                normalizar_pc_filtro(pc)
                for pc in filtros.get("pcs", [])
            ]
            selecao_inicial = [pc for pc in selecao_inicial if pc in pcs]
        st.session_state[chave_widget_pc] = selecao_inicial

    # Ao alterar dias ou período, atualiza automaticamente as PCs sugeridas.
    # Depois da sincronização, o usuário continua livre para editar a lista.
    elif assinatura_anterior != assinatura_atual and dias_programacao_selecionados:
        st.session_state[chave_widget_pc] = sorted(
            pc for pc in (pcs_programacao_dia or set()) if pc in pcs
        )

    st.session_state[chave_assinatura_dias] = assinatura_atual

    # Descarta apenas códigos que deixaram de existir nas opções atuais.
    st.session_state[chave_widget_pc] = [
        normalizar_pc_filtro(pc)
        for pc in st.session_state[chave_widget_pc]
        if normalizar_pc_filtro(pc) in pcs
    ]

    pcs_sel = st.sidebar.multiselect(
        "Programação de carga",
        options=pcs,
        key=chave_widget_pc,
        help=(
            "As PCs dos dias/período selecionados são marcadas automaticamente. "
            "Você pode adicionar ou remover PCs manualmente; esta é a seleção final."
        ),
    )

    # Com dias ativos, seleção vazia significa nenhuma PC (não todas).
    # Sem dias ativos, mantém o comportamento independente do filtro de PC:
    # uma seleção vazia não restringe a base.
    if pcs_sel:
        df = df[df["PC"].isin(pcs_sel)].copy()
    elif dias_programacao_selecionados:
        df = df.iloc[0:0].copy()


# ===================================
# APLICA FILTRO GLOBAL DE TIPO DE PRODUÇÃO
# ===================================
if tipos_producao_global and coluna_tipo_dados is not None:
    chaves_global = {normalizar_tipo_producao(t) for t in tipos_producao_global}
    tipos_coluna_normalizados = (
        df[coluna_tipo_dados]
        .astype("string")
        .fillna("")
        .str.strip()
        .str.casefold()
        .str.replace("ã", "a", regex=False)
        .str.replace("ç", "c", regex=False)
        .str.replace(r"\s+", " ", regex=True)
    )
    df = df[tipos_coluna_normalizados.isin(chaves_global)].copy()

# ===================================
# FILTRO GLOBAL DE DIMENSÕES DAS PEÇAS
# ===================================
# A visibilidade do controle é independente da seleção: ocultar o controle
# não apaga nem desativa um intervalo que já tenha sido escolhido.
def _localizar_coluna_dimensao(dataframe, nome):
    aliases = {nome.casefold(), f"{nome.casefold()} (mm)"}
    for coluna in dataframe.columns:
        texto = str(coluna).strip().casefold()
        if texto in aliases:
            return coluna
    return None

_col_largura_dim = _localizar_coluna_dimensao(df_base, "largura")
_col_altura_dim = _localizar_coluna_dimensao(df_base, "altura")
_dimensoes_validas = pd.Series(dtype="float64")
_dim_min = 0
_dim_max = 0
_intervalo_dimensoes_completo = (0, 0)
dimensoes_pecas = None
if _col_largura_dim is not None and _col_altura_dim is not None:
    _larguras_dim_base = pd.to_numeric(
        df_base[_col_largura_dim].astype("string").str.replace(",", ".", regex=False), errors="coerce"
    )
    _alturas_dim_base = pd.to_numeric(
        df_base[_col_altura_dim].astype("string").str.replace(",", ".", regex=False), errors="coerce"
    )
    _dimensoes_validas = pd.concat([_larguras_dim_base, _alturas_dim_base], ignore_index=True).dropna()
    _dimensoes_validas = _dimensoes_validas[_dimensoes_validas > 0]
    if not _dimensoes_validas.empty:
        _dim_min = int(math.floor(float(_dimensoes_validas.min())))
        _dim_max = int(math.ceil(float(_dimensoes_validas.max())))
        _intervalo_dimensoes_completo = (_dim_min, max(_dim_min, _dim_max))
        mostrar_dimensoes_pecas = st.sidebar.checkbox(
            "Mostrar Dimensões das peças", value=False, key="mostrar_dimensoes_pecas"
        )
        if mostrar_dimensoes_pecas:
            st.sidebar.subheader("📐 Dimensões das peças")
            dimensoes_pecas = st.sidebar.slider(
                "Dimensões das peças (mm)", min_value=_dim_min,
                max_value=max(_dim_min, _dim_max), value=_intervalo_dimensoes_completo,
                step=1, format="%d", key="dimensoes_pecas"
            )
        else:
            # Ao desmarcar, remove a seleção anterior e desativa o filtro.
            st.session_state.pop("dimensoes_pecas", None)
            dimensoes_pecas = _intervalo_dimensoes_completo

        # Considera qualquer um dos lados da peça, independentemente da orientação.
        if dimensoes_pecas != _intervalo_dimensoes_completo:
            _largura_df = pd.to_numeric(
                df[_col_largura_dim].astype("string").str.replace(",", ".", regex=False), errors="coerce"
            )
            _altura_df = pd.to_numeric(
                df[_col_altura_dim].astype("string").str.replace(",", ".", regex=False), errors="coerce"
            )
            _min_dim_sel, _max_dim_sel = dimensoes_pecas
            _mask_dimensoes = (
                _largura_df.between(_min_dim_sel, _max_dim_sel, inclusive="both")
                | _altura_df.between(_min_dim_sel, _max_dim_sel, inclusive="both")
            )
            df = df[_mask_dimensoes].copy()

# ===================================
# BASE FILTRADA
# ===================================

df_filtrado = df.copy()

df_final = df_filtrado.copy()


# ===================================
# PEDIDOS MANUAIS
# ===================================

st.sidebar.markdown("---")

st.sidebar.subheader(
    "📌 Pedidos manuais"
)

lista_pedidos = (

    sorted(
        df_base["Pedido"]
        .dropna()
        .astype(str)
        .unique()
    )

    if "Pedido" in df_base.columns

    else []

)

pedidos_manuais = (
    st.sidebar.multiselect(
        "Selecionar pedidos manuais",
        options=lista_pedidos,
        default=[

            pedido

            for pedido in filtros.get(
                "pedidos_manuais",
                []
            )

            if pedido in lista_pedidos

        ]
    )
)


# ===================================
# ROTAS MANUAIS
# ===================================

st.sidebar.markdown("---")

st.sidebar.subheader(
    "🚚 Rotas manuais"
)

lista_rotas = (

    sorted(
        df_base["Rota"]
        .dropna()
        .astype(str)
        .unique()
    )

    if "Rota" in df_base.columns

    else []

)

rotas_manuais = (
    st.sidebar.multiselect(
        "Selecionar rotas manuais",
        options=lista_rotas,
        default=[

            rota

            for rota in filtros.get(
                "rotas_manuais",
                []
            )

            if rota in lista_rotas

        ]
    )
)

# ===================================
# PERÍODO EXCLUSIVO DAS ROTAS MANUAIS
# ===================================
# Por padrão, acompanha o período do filtro principal. Quando o usuário
# altera o período principal, o período manual volta a acompanhar esse novo
# intervalo. Depois disso, pode ser ajustado sem alterar o filtro principal.
if "Previsão" in df_base.columns:
    _datas_validas_rotas = pd.to_datetime(
        df_base["Previsão"], errors="coerce"
    ).dropna()

    if not _datas_validas_rotas.empty:
        _min_data_rotas = _datas_validas_rotas.min().date()
        _max_data_rotas = _datas_validas_rotas.max().date()

        _inicio_padrao_rotas = start_date if start_date is not None else _min_data_rotas
        _fim_padrao_rotas = end_date if end_date is not None else _max_data_rotas

        _inicio_padrao_rotas = min(max(_inicio_padrao_rotas, _min_data_rotas), _max_data_rotas)
        _fim_padrao_rotas = min(max(_fim_padrao_rotas, _min_data_rotas), _max_data_rotas)

        _assinatura_periodo_principal = (
            str(start_date), str(end_date)
        )
        _assinatura_anterior_rotas = st.session_state.get(
            "_assinatura_periodo_principal_rotas_manuais"
        )

        if (
            "periodo_rotas_manuais_inicio" not in st.session_state
            or _assinatura_anterior_rotas != _assinatura_periodo_principal
        ):
            st.session_state["periodo_rotas_manuais_inicio"] = _inicio_padrao_rotas
            st.session_state["periodo_rotas_manuais_fim"] = _fim_padrao_rotas

        st.session_state["_assinatura_periodo_principal_rotas_manuais"] = (
            _assinatura_periodo_principal
        )

        st.sidebar.markdown("**📅 Período de produção – Rotas manuais**")
        periodo_rotas_inicio = st.sidebar.date_input(
            "Data inicial das rotas",
            min_value=_min_data_rotas,
            max_value=_max_data_rotas,
            key="periodo_rotas_manuais_inicio",
            format="DD/MM/YYYY",
        )
        periodo_rotas_fim = st.sidebar.date_input(
            "Data final das rotas",
            min_value=_min_data_rotas,
            max_value=_max_data_rotas,
            key="periodo_rotas_manuais_fim",
            format="DD/MM/YYYY",
        )

        if periodo_rotas_inicio > periodo_rotas_fim:
            st.sidebar.error(
                "A data inicial das rotas manuais não pode ser maior que a data final."
            )
            st.stop()
    else:
        periodo_rotas_inicio = start_date
        periodo_rotas_fim = end_date
else:
    periodo_rotas_inicio = start_date
    periodo_rotas_fim = end_date


# ===================================
# TIPO DE PRODUÇÃO - INCLUSÃO MANUAL
# ===================================
st.sidebar.subheader("🏭 Tipo de produção manual")
tipos_producao_manuais = st.sidebar.multiselect(
    "Adicionar tipos manualmente",
    options=lista_tipos_producao,
    default=[
        tipo for tipo in filtros.get("tipos_producao_manuais", [])
        if tipo in lista_tipos_producao
    ],
    key="tipos_producao_manuais",
    help=(
        "Acrescenta o tipo de produção manualmente à visualização registros dos tipos selecionados. "
        
    )
)

# ===================================
# DIMENSÕES DAS PEÇAS MANUAIS
# ===================================
# A visibilidade não apaga a seleção salva. A inclusão manual continua sendo
# uma união adicional à base principal, sem substituir os demais filtros.
dimensoes_pecas_manuais = None
if _col_largura_dim is not None and _col_altura_dim is not None and not _dimensoes_validas.empty:
    mostrar_dimensoes_pecas_manuais = st.sidebar.checkbox(
        "Mostrar Dimensões das peças manuais", value=False,
        key="mostrar_dimensoes_pecas_manuais"
    )
    if mostrar_dimensoes_pecas_manuais:
        st.sidebar.subheader("📐 Dimensões das peças manuais")
        dimensoes_pecas_manuais = st.sidebar.slider(
            "Dimensões das peças manuais (mm)", min_value=_dim_min,
            max_value=max(_dim_min, _dim_max), value=_intervalo_dimensoes_completo,
            step=1, format="%d", key="dimensoes_pecas_manuais"
        )
    else:
        # Ao desmarcar, limpa o intervalo anterior e desativa a inclusão manual.
        st.session_state.pop("dimensoes_pecas_manuais", None)
        dimensoes_pecas_manuais = _intervalo_dimensoes_completo

# ===================================
# APLICAÇÃO DOS FILTROS MANUAIS
# ===================================

# IMPORTANTE:
# As inclusões manuais consultam a base original (df_base), e não a base já
# reduzida pelos filtros globais de rota, produto, PC ou tipo de produção.
# Assim, elas funcionam como uma UNIÃO à visualização principal.
# Os períodos continuam sendo respeitados: pedidos e tipos usam o período
# principal; rotas manuais usam o período exclusivo configurado acima.

# Base de inclusões manuais no período principal, sem filtros globais.
df_base_manuais_periodo = df_base.copy()

if (
    start_date is not None
    and end_date is not None
    and "Previsão" in df_base_manuais_periodo.columns
):
    _datas_manuais = pd.to_datetime(
        df_base_manuais_periodo["Previsão"], errors="coerce"
    ).dt.date
    df_base_manuais_periodo = df_base_manuais_periodo[
        _datas_manuais.notna()
        & (_datas_manuais >= start_date)
        & (_datas_manuais <= end_date)
    ].copy()

# 1) PEDIDOS MANUAIS: busca na base original, sem limitar por rota,
# produto, PC ou tipo de produção selecionados nos filtros globais.
if pedidos_manuais and "Pedido" in df_base_manuais_periodo.columns:
    df_extra_pedidos = df_base_manuais_periodo[
        df_base_manuais_periodo["Pedido"].astype(str).isin(
            [str(p) for p in pedidos_manuais]
        )
    ].copy()
    df_final = pd.concat(
        [df_final, df_extra_pedidos], ignore_index=True, sort=False
    )

# 2) ROTAS MANUAIS: busca na base original, sem limitar pela seleção
# global de rotas, produtos, PCs ou tipos. Usa somente o período próprio.
if rotas_manuais and "Rota" in df_base.columns:
    df_base_rotas_manuais = df_base.copy()

    if (
        periodo_rotas_inicio is not None
        and periodo_rotas_fim is not None
        and "Previsão" in df_base_rotas_manuais.columns
    ):
        _datas_rotas_manuais = pd.to_datetime(
            df_base_rotas_manuais["Previsão"], errors="coerce"
        ).dt.date
        df_base_rotas_manuais = df_base_rotas_manuais[
            _datas_rotas_manuais.notna()
            & (_datas_rotas_manuais >= periodo_rotas_inicio)
            & (_datas_rotas_manuais <= periodo_rotas_fim)
        ].copy()

    df_extra_rotas = df_base_rotas_manuais[
        df_base_rotas_manuais["Rota"].astype(str).isin(
            [str(r) for r in rotas_manuais]
        )
    ].copy()
    df_final = pd.concat(
        [df_final, df_extra_rotas], ignore_index=True, sort=False
    )

# 3) TIPOS DE PRODUÇÃO MANUAIS: busca na base original no período
# principal, sem limitar pelo tipo global nem pelas demais seleções globais.
if tipos_producao_manuais and coluna_tipo_dados is not None:
    tipos_manuais_chaves = {
        normalizar_tipo_producao(t) for t in tipos_producao_manuais
    }
    _tipos_base_normalizados = df_base_manuais_periodo[
        coluna_tipo_dados
    ].apply(normalizar_tipo_producao)
    df_extra_tipos = df_base_manuais_periodo[
        _tipos_base_normalizados.isin(tipos_manuais_chaves)
    ].copy()
    df_final = pd.concat(
        [df_final, df_extra_tipos], ignore_index=True, sort=False
    )

# 4) DIMENSÕES MANUAIS: inclusão adicional na base principal do período,
# sem substituir nem alterar os filtros manuais já existentes. A peça entra
# quando Largura OU Altura estiver no intervalo escolhido. O intervalo
# completo é considerado inativo para não acrescentar toda a base.
if (
    dimensoes_pecas_manuais is not None
    and dimensoes_pecas_manuais != (_dim_min, max(_dim_min, _dim_max))
    and _col_largura_dim in df_base_manuais_periodo.columns
    and _col_altura_dim in df_base_manuais_periodo.columns
):
    _largura_manual_dim = pd.to_numeric(
        df_base_manuais_periodo[_col_largura_dim].astype("string").str.replace(",", ".", regex=False),
        errors="coerce"
    )
    _altura_manual_dim = pd.to_numeric(
        df_base_manuais_periodo[_col_altura_dim].astype("string").str.replace(",", ".", regex=False),
        errors="coerce"
    )
    _min_manual_dim, _max_manual_dim = dimensoes_pecas_manuais
    _mask_dimensoes_manuais = (
        _largura_manual_dim.between(_min_manual_dim, _max_manual_dim, inclusive="both")
        | _altura_manual_dim.between(_min_manual_dim, _max_manual_dim, inclusive="both")
    )
    df_extra_dimensoes = df_base_manuais_periodo[_mask_dimensoes_manuais].copy()
    df_final = pd.concat(
        [df_final, df_extra_dimensoes], ignore_index=True, sort=False
    )

# ===================================
# EXCLUSÕES MANUAIS (PRIORIDADE SOBRE TODOS OS FILTROS)
# ===================================
# As exclusões são aplicadas depois de todas as inclusões globais e manuais.
# Portanto, um pedido ou uma rota excluídos não retornam à visualização
# mesmo que estejam selecionados em outro filtro.

st.sidebar.markdown("---")
st.sidebar.subheader("🚫 Exclusões manuais")
st.sidebar.caption(
    "Retire pedidos ou rotas do resultado final. A exclusão prevalece "
    "sobre qualquer filtro ou inclusão manual."
)

lista_pedidos_excluir = (
    sorted(
        df_base["Pedido"]
        .dropna()
        .astype(str)
        .loc[lambda serie: serie.str.strip().ne("")]
        .unique()
    )
    if "Pedido" in df_base.columns
    else []
)
pedidos_excluidos = st.sidebar.multiselect(
    "Pedidos a retirar",
    options=lista_pedidos_excluir,
    default=[
        str(pedido) for pedido in st.session_state.get("pedidos_excluidos", [])
        if str(pedido) in lista_pedidos_excluir
    ],
    key="pedidos_excluidos",
    help="Remove esses pedidos mesmo que tenham sido selecionados em filtros globais ou manuais.",
)

lista_rotas_excluir = (
    sorted(
        df_base["Rota"]
        .dropna()
        .astype(str)
        .loc[lambda serie: serie.str.strip().ne("")]
        .unique()
    )
    if "Rota" in df_base.columns
    else []
)
rotas_excluidas = st.sidebar.multiselect(
    "Rotas a retirar",
    options=lista_rotas_excluir,
    default=[
        str(rota) for rota in st.session_state.get("rotas_excluidas", [])
        if str(rota) in lista_rotas_excluir
    ],
    key="rotas_excluidas",
    help="Remove todos os registros dessas rotas, inclusive os adicionados por outros filtros.",
)

# Aplica as exclusões sobre a união completa das seleções.
if rotas_excluidas and "Rota" in df_final.columns:
    df_final = df_final[
        ~df_final["Rota"].astype(str).isin([str(r) for r in rotas_excluidas])
    ].copy()

if pedidos_excluidos and "Pedido" in df_final.columns:
    df_final = df_final[
        ~df_final["Pedido"].astype(str).isin([str(p) for p in pedidos_excluidos])
    ].copy()

# Remove somente inclusões repetidas da MESMA linha da planilha de origem.
# O identificador permanece igual mesmo quando a linha passa por filtros
# diferentes ou quando alguma coluna é normalizada no dataframe principal.
# Linhas distintas do mesmo Pedido são preservadas.
if "_id_registro_origem" in df_final.columns:
    df_final = df_final.drop_duplicates(
        subset=["_id_registro_origem"],
        keep="first"
    ).copy()
    df_final = df_final.drop(columns=["_id_registro_origem"])

df_final = df_final.reset_index(drop=True)

# =====================================
# CONFIGURAÇÃO DE CHAPAS POR MATERIAL
# =====================================

configuracao_chapas = carregar_configuracao_chapas()

st.markdown("---")

st.subheader(
    "📐 Configuração de Chapas por Material"
)

st.caption(
    "Selecione um material para consultar ou alterar "
    "a medida da chapa utilizada na otimização."
)


# =====================================
# IDENTIFICA OS MATERIAIS DA PLANILHA
# =====================================

if (
    not df_final.empty
    and "Produto" in df_final.columns
):

    materiais_disponiveis = (
        df_final["Produto"]
        .dropna()
        .astype(str)
        .apply(codigo_material)
        .dropna()
        .astype(str)
        .unique()
        .tolist()
    )

    materiais_disponiveis = sorted(
        materiais_disponiveis
    )

else:

    materiais_disponiveis = []


# =====================================
# SELEÇÃO DO MATERIAL
# =====================================

if materiais_disponiveis:

    material_selecionado = st.selectbox(
        "🪵 Selecione o material",
        options=materiais_disponiveis,
        key="material_chapa_selecionado"
    )


    # =================================
    # BUSCA A MEDIDA ATUAL
    # =================================

    largura_atual, altura_atual = (
        obter_chapa_material(
            material_selecionado,
            configuracao_chapas
        )
    )


    # =================================
    # MOSTRA A DESCRIÇÃO DO MATERIAL
    # =================================

    descricao_atual = ""

    try:

        produtos_material = (
            df_final[
                df_final["Produto"]
                .astype(str)
                .apply(codigo_material)
                == material_selecionado
            ]["Produto"]
            .dropna()
            .astype(str)
            .unique()
        )

        if len(produtos_material) > 0:

            descricao_atual = (
                produtos_material[0]
            )

    except Exception:

        descricao_atual = ""


    if descricao_atual:

        st.info(
            f"Material selecionado: "
            f"**{material_selecionado}** — "
            f"{descricao_atual}"
        )

    else:

        st.info(
            f"Material selecionado: "
            f"**{material_selecionado}**"
        )
        # =================================
    # =================================
    # MEDIDAS DA CHAPA
    # =================================

    col1, col2 = st.columns(2)

    with col1:

        nova_largura = st.number_input(
            "📏 Largura da chapa (mm)",
            min_value=100,
            max_value=10000,
            value=int(largura_atual),
            step=1,
            format="%d",
            key=(
                f"largura_chapa_"
                f"{material_selecionado}"
            )
        )

    with col2:

        nova_altura = st.number_input(
            "📐 Altura da chapa (mm)",
            min_value=100,
            max_value=10000,
            value=int(altura_atual),
            step=1,
            format="%d",
            key=(
                f"altura_chapa_"
                f"{material_selecionado}"
            )
        )

    # =================================
    # MOSTRA A MEDIDA ATUAL
    # =================================

    st.write(
        f"**Medida configurada:** "
        f"{nova_largura} × "
        f"{nova_altura} mm"
    )

    # =================================
    # SALVAR
    # =================================

    if st.button(
        "💾 Salvar medida deste material",
        type="primary",
        key="salvar_medida_material"
    ):

        configuracao_chapas[
            material_selecionado
        ] = {
            "largura": int(
                nova_largura
            ),
            "altura": int(
                nova_altura
            )
        }

        salvar_configuracao_chapas(
            configuracao_chapas
        )

        st.success(
            f"✅ Medida salva para o material "
            f"**{material_selecionado}**: "
            f"{nova_largura} × "
            f"{nova_altura} mm"
        )

else:

    st.info(
        "Nenhum material foi encontrado "
        "nas planilhas carregadas."
    )


# =====================================
# VISÃO MATÉRIA-PRIMA
# =====================================

st.markdown("---")

mostrar_mp = st.checkbox(
    "🪵 Mostrar Matéria-Prima",
    value=False,
    key="mostrar_materia_prima"
)


if mostrar_mp:

    if not consolidador_carregado:

        st.warning(
            "⚠️ Nenhum arquivo "
            "consolidador.xlsx foi encontrado."
        )

    elif len(
        df_consolidador.columns
    ) < 19:

        st.error(
            "❌ O consolidador não possui "
            "as colunas necessárias."
        )

    elif df_final.empty:

        st.info(
            "Nenhum pedido foi encontrado "
            "nos filtros selecionados."
        )

    else:

        st.subheader(
            "📦 Estoque de Matéria-Prima"
        )

        # =====================================
        # ESTOQUE
        # =====================================

        estoque = (
            df_consolidador
            .iloc[:, [1, 2, 18]]
            .copy()
        )

        estoque.columns = [
            "Codigo",
            "Descricao",
            "Estoque"
        ]

        estoque["Codigo"] = (
            estoque["Codigo"]
            .apply(
                codigo_material
            )
        )

        estoque["Descricao"] = (
            estoque["Descricao"]
            .apply(
                descricao_material
            )
        )

        estoque["Estoque"] = (
            pd.to_numeric(
                estoque["Estoque"],
                errors="coerce"
            )
            .fillna(0)
        )

        estoque = (
            estoque[
                estoque["Codigo"]
                .notna()
            ]
        )

        estoque = (
            estoque
            .groupby(
                [
                    "Codigo",
                    "Descricao"
                ],
                as_index=False
            )["Estoque"]
            .sum()
        )
                # =====================================
        # CONSUMO DOS FILTROS
        # =====================================

        if (
            "Produto" not in df_final.columns
            or "M2 Vendido" not in df_final.columns
        ):

            st.error(
                "❌ As colunas Produto "
                "ou M2 Vendido não foram "
                "encontradas."
            )
            st.stop()

        else:

            consumo = (
                df_final[["Produto", "M2 Vendido"]]
                .copy()
            )

            consumo["Codigo"] = (
                consumo["Produto"]
                .apply(
                    codigo_material
                )
            )

            consumo["Consumo"] = (
                pd.to_numeric(
                    consumo["M2 Vendido"],
                    errors="coerce"
                )
                .fillna(0)
            )

            consumo = (
                consumo[
                    consumo["Codigo"]
                    .notna()
                ]
            )

            # ✅ Consolida materiais iguais (ex: INC10)
            consumo = (
                consumo
                .groupby(
                    "Codigo",
                    as_index=False
                )["Consumo"]
                .sum()
            )


               # =====================================
        # CONSUMO POR DATA
        # =====================================

        colunas_detalhe = [
            "Previsão",
            "Produto",
            "Pedido",
            "Cliente",
            "PC",
            "Rota",
            "M2 Vendido"
        ]

        colunas_existentes = [
            coluna
            for coluna in colunas_detalhe
            if coluna in df_final.columns
        ]

        consumo_data = (
            df_final[
                colunas_existentes
            ]
            .copy()
        )

        consumo_data["Codigo"] = (
            consumo_data[
                "Produto"
            ]
            .apply(
                codigo_material
            )
        )

        consumo_data["Consumo Dia"] = (
            pd.to_numeric(
                consumo_data[
                    "M2 Vendido"
                ],
                errors="coerce"
            )
            .fillna(0)
        )

        if "Previsão" in consumo_data.columns:

            consumo_data = (
                consumo_data
                .sort_values(
                    [
                        "Codigo",
                        "Previsão"
                    ]
                )
            )


        # =================================
        # PEÇAS PARA OTIMIZAÇÃO
        # =================================

        colunas_pecas = [
            "Produto",
            "Pedido",
            "Cliente",
            "PC",
            "Rota",
            "Largura",
            "Altura"
        ]

        colunas_pecas = [
            coluna
            for coluna in colunas_pecas
            if coluna in df_final.columns
        ]

        colunas_pecas_obrigatorias = [
            "Produto",
            "Largura",
            "Altura"
        ]

        colunas_pecas_faltantes = [
            coluna
            for coluna in colunas_pecas_obrigatorias
            if coluna not in colunas_pecas
        ]

        if colunas_pecas_faltantes:
            st.error(
                "❌ Não foi possível executar a otimização. "
                "Faltam as colunas: "
                + ", ".join(colunas_pecas_faltantes)
            )
            st.stop()

        pecas = (
            df_final[
                colunas_pecas
            ]
            .copy()
        )

        pecas["Codigo"] = (
            pecas["Produto"]
            .apply(
                codigo_material
            )
        )

        pecas["Largura"] = (
            pd.to_numeric(
                pecas["Largura"],
                errors="coerce"
            )
        )

        pecas["Altura"] = (
            pd.to_numeric(
                pecas["Altura"],
                errors="coerce"
            )
        )

        pecas = (
            pecas
            .dropna(
                subset=[
                    "Largura",
                    "Altura"
                ]
            )
        )


        # =================================
        # PREPARAÇÃO PARA O CORTE
        # =================================

        # Acrescenta 4 mm para lapidação

        pecas["Largura Corte"] = (
            pecas["Largura"] + 4
        )

        pecas["Altura Corte"] = (
            pecas["Altura"] + 4
        )

        # Área da peça em m²

        pecas["Área"] = (
            pecas["Largura Corte"]
            *
            pecas["Altura Corte"]
        ) / 1000000


        # =================================
        # TAMANHO UTILIZADO NO ENCAIXE
        # =================================

        # O cálculo da distância mínima
        # é feito somente no otimizador.py.

        pecas["Largura Encaixe"] = (
            pecas["Largura Corte"]
        )

        pecas["Altura Encaixe"] = (
            pecas["Altura Corte"]
        )


        # =====================================
        # MONTA LISTA PARA OTIMIZAÇÃO
        # =====================================

        lista_otimizacao = []

        for _, linha in pecas.iterrows():

            largura = float(
                linha["Largura Encaixe"]
            )

            altura = float(
                linha["Altura Encaixe"]
            )

            if altura > largura:

                largura, altura = (
                    altura,
                    largura
                )

            lista_otimizacao.append(
                Peca(
                    codigo=str(
                        linha["Codigo"]
                    ),
                    largura=largura,
                    altura=altura,
                    pedido=str(
                        linha.get(
                            "Pedido",
                            ""
                        )
                    ),
                    cliente=str(
                        linha.get(
                            "Cliente",
                            ""
                        )
                    ),
                    pc=str(
                        linha.get(
                            "PC",
                            ""
                        )
                    ),
                    rota=str(
                        linha.get(
                            "Rota",
                            ""
                        )
                    )
                )
            )


        # =================================
        # EXECUTA / RECUPERA A OTIMIZAÇÃO
        # =================================
        #
        # A navegação entre chapas provoca reruns do Streamlit.
        # Sem cache, cada clique poderia executar novamente toda
        # a otimização. Aqui guardamos o resultado por sessão.
        assinatura_pecas = []

        for peca in lista_otimizacao:
            assinatura_pecas.append(
                (
                    str(getattr(peca, "codigo", "")),
                    float(getattr(peca, "largura", 0)),
                    float(getattr(peca, "altura", 0)),
                    str(getattr(peca, "pedido", "")),
                    str(getattr(peca, "cliente", "")),
                    str(getattr(peca, "pc", "")),
                    str(getattr(peca, "rota", ""))
                )
            )

        assinatura_configuracao = json.dumps(
            configuracao_chapas,
            sort_keys=True,
            ensure_ascii=False
        )

        chave_otimizacao = hashlib.sha256(
            (
                repr(assinatura_pecas)
                + "|"
                + assinatura_configuracao
            ).encode("utf-8")
        ).hexdigest()

        cache_otimizacao = st.session_state.get(
            "_resultado_otimizacao_cache"
        )

        if (
            isinstance(cache_otimizacao, dict)
            and cache_otimizacao.get("chave")
            == chave_otimizacao
        ):
            resultado_otimizacao = (
                cache_otimizacao["resultado"]
            )

        else:
            resultado_otimizacao = otimizar_lista(
                lista_otimizacao,
                configuracao_chapas
            )

            st.session_state[
                "_resultado_otimizacao_cache"
            ] = {
                "chave": chave_otimizacao,
                "resultado": resultado_otimizacao
            }

        # Usado também pelo cache dos desenhos.
        st.session_state[
            "_chave_otimizacao_atual"
        ] = chave_otimizacao

        resumo_otimizado = pd.DataFrame(
            resumo_otimizacao(
                resultado_otimizacao
            )
        )


        # =================================
        # GARANTE AS COLUNAS DO RESUMO
        # =================================

        colunas = [
            "Codigo",
            "Qtd Chapas",
            "Área Total",
            "Área Utilizada",
            "Desperdício Total",
            "Aproveitamento (%)"
        ]

        for coluna in colunas:

            if coluna not in resumo_otimizado.columns:

                resumo_otimizado[coluna] = 0


        resumo_otimizado["Qtd Chapas"] = (
            resumo_otimizado["Qtd Chapas"]
            .fillna(0)
            .astype(int)
        )

        resumo_otimizado["Área Total"] = (
            resumo_otimizado["Área Total"]
            .fillna(0)
            .round(2)
        )

        resumo_otimizado["Área Utilizada"] = (
            resumo_otimizado["Área Utilizada"]
            .fillna(0)
            .round(2)
        )

        resumo_otimizado["Desperdício Total"] = (
            resumo_otimizado["Desperdício Total"]
            .fillna(0)
            .round(2)
        )

        resumo_otimizado["Aproveitamento (%)"] = (
            resumo_otimizado["Aproveitamento (%)"]
            .fillna(0)
            .round(2)
        )


        # =================================
        # EXIBE RESUMO OTIMIZADO
        # =================================

        with st.expander(
            "📋 Resumo da Otimização"
        ):

            colunas_visiveis = [
                "Codigo",
                "Qtd Chapas",
                "Área Total",
                "Área Utilizada",
                "Desperdício Total",
                "Aproveitamento (%)"
            ]

            st.dataframe(
                resumo_otimizado[
                    colunas_visiveis
                ],
                use_container_width=True,
                hide_index=True
            )


        # ================================================
        # ANALISADOR INDEPENDENTE E OPCIONAL DE MEDIDAS
        # ================================================
        with st.expander("🔎 Sugerir melhor medida de chapa"):
            st.caption(
                "Análise rápida e separada da otimização principal. "
                "Exibe medida, quantidade de chapas e desperdício."
            )

            chave_analise_atual = chave_otimizacao
            cache_analise = st.session_state.get(
                "_resultado_analise_medidas_chapas"
            )

            if st.button(
                "Analisar medidas disponíveis",
                key="btn_analisar_medidas_chapas"
            ):
                with st.spinner("Comparando as medidas cadastradas..."):
                    resultado_analise = analisar_medidas_alternativas(
                        lista_otimizacao,
                        configuracao_chapas,
                        EQUIVALENCIAS,
                        obter_chapa_material
                    )
                    st.session_state[
                        "_resultado_analise_medidas_chapas"
                    ] = {
                        "chave": chave_analise_atual,
                        "resultado": resultado_analise,
                    }
                cache_analise = st.session_state.get(
                    "_resultado_analise_medidas_chapas"
                )

            if (
                isinstance(cache_analise, dict)
                and cache_analise.get("chave") == chave_analise_atual
            ):
                resultado_analise = cache_analise.get("resultado", [])
                if resultado_analise:
                    df_analise = pd.DataFrame(resultado_analise)
                    st.dataframe(
                        df_analise[
                            [
                                "Material",
                                "Medida da chapa (mm)",
                                "Quantidade de chapas",
                                "Desperdício (m²)",
                                "Desperdício (%)",
                            ]
                        ],
                        use_container_width=True,
                        hide_index=True
                    )
                    st.caption(
                        "Somente medidas que acomodaram 100% das peças são exibidas. "
                        "A análise não altera a chapa configurada."
                    )
                else:
                    st.info("Não foram encontradas medidas com encaixe completo.")

        # AGRUPA PEÇAS POR MATERIAL
        # =================================

        materiais_otimizacao = {}

        for codigo in sorted(
            pecas["Codigo"].unique()
        ):

            tabela = (
                pecas[
                    pecas["Codigo"] == codigo
                ]
                .copy()
            )

            tabela = (
                tabela
                .sort_values(
                    [
                        "Largura Encaixe",
                        "Altura Encaixe"
                    ],
                    ascending=False
                )
            )

            materiais_otimizacao[codigo] = (
                tabela
            )


        # =================================
        # RESUMO
        # =================================

        # O merge começa pelo consumo.
        # Portanto, aparecem somente os
        # materiais usados pelos filtros.

        resumo = pd.merge(
            consumo,
            estoque,
            on="Codigo",
            how="left"
        )

        resumo["Descricao"] = (
            resumo["Descricao"]
            .fillna(
                resumo["Codigo"]
            )
        )

        resumo["Estoque"] = (
            resumo["Estoque"]
            .fillna(0)
        )

        resumo["Consumo"] = (
            resumo["Consumo"]
            .fillna(0)
        )

        resumo["Saldo"] = (
            resumo["Estoque"]
            -
            resumo["Consumo"]
        )


        # Mostra somente materiais
        # utilizados pelos filtros.

        resumo = resumo[
            resumo["Consumo"] > 0
        ].copy()


        # Remove possíveis cabeçalhos.

        resumo = resumo[
            ~resumo["Codigo"]
            .astype(str)
            .str.contains(
                "CODIG|CÓDIG",
                case=False,
                na=False
            )
        ]

        resumo = resumo[
            ~resumo["Descricao"]
            .astype(str)
            .str.contains(
                "DESCRI",
                case=False,
                na=False
            )
        ]


        # =================================
        # COBERTURA
        # =================================

        produz_ate = []
        primeira_falta = []

        for _, linha in resumo.iterrows():

            codigo_atual = (
                linha["Codigo"]
            )

            saldo_atual = (
                linha["Estoque"]
            )

            tabela_material = (
                consumo_data[
                    consumo_data["Codigo"]
                    == codigo_atual
                ]
                .copy()
            )

            if (
                "Previsão"
                in tabela_material.columns
            ):

                tabela_material = (
                    tabela_material
                    .sort_values(
                        "Previsão"
                    )
                )

            ultima_data_ok = pd.NaT
            primeira_data_sem = pd.NaT


            for _, item in (
                tabela_material.iterrows()
            ):

                consumo_dia = (
                    item["Consumo Dia"]
                )

                if (
                    saldo_atual
                    >=
                    consumo_dia
                ):

                    saldo_atual -= (
                        consumo_dia
                    )

                    if (
                        "Previsão"
                        in item.index
                    ):

                        ultima_data_ok = (
                            item["Previsão"]
                        )

                else:

                    if (
                        "Previsão"
                        in item.index
                    ):

                        primeira_data_sem = (
                            item["Previsão"]
                        )

                    break


            produz_ate.append(
                ultima_data_ok
            )

            primeira_falta.append(
                primeira_data_sem
            )


        resumo["Produz até"] = (
            produz_ate
        )

        resumo["Primeira Falta"] = (
            primeira_falta
        )


        # =====================================
        # JUNTA RESULTADO DA OTIMIZAÇÃO
        # =====================================

        if not resumo_otimizado.empty:

            resumo = resumo.merge(
                resumo_otimizado[
                    [
                        "Codigo",
                        "Qtd Chapas",
                        "Área Total",
                        "Área Utilizada",
                        "Desperdício Total",
                        "Aproveitamento (%)"
                    ]
                ],
                on="Codigo",
                how="left"
            )

            resumo["Qtd Chapas"] = (
                resumo["Qtd Chapas"]
                .fillna(0)
                .astype(int)
            )

            resumo["Área Total"] = (
                resumo["Área Total"]
                .fillna(0)
                .round(2)
            )

            resumo["Área Utilizada"] = (
                resumo["Área Utilizada"]
                .fillna(0)
                .round(2)
            )

            resumo["Desperdício Total"] = (
                resumo["Desperdício Total"]
                .fillna(0)
                .round(2)
            )

            resumo["Aproveitamento (%)"] = (
                resumo["Aproveitamento (%)"]
                .fillna(0)
                .round(2)
            )

        else:

            resumo["Qtd Chapas"] = 0
            resumo["Área Total"] = 0
            resumo["Área Utilizada"] = 0
            resumo["Desperdício Total"] = 0
            resumo["Aproveitamento (%)"] = 0


        # =================================
        # MEDIDA DA CHAPA POR MATERIAL
        # =================================

        larguras_chapa = []
        alturas_chapa = []
        areas_chapa = []


        for _, linha in resumo.iterrows():

            codigo_atual = str(
                linha["Codigo"]
            )

            largura_atual, altura_atual = (
                obter_chapa_material(
                    codigo_atual,
                    configuracao_chapas
                )
            )

            area_atual = (
                largura_atual
                *
                altura_atual
            ) / 1_000_000

            larguras_chapa.append(
                largura_atual
            )

            alturas_chapa.append(
                altura_atual
            )

            areas_chapa.append(
                area_atual
            )


        resumo["Largura Chapa"] = (
            larguras_chapa
        )

        resumo["Altura Chapa"] = (
            alturas_chapa
        )

        resumo["Área Chapa"] = (
            areas_chapa
        )
                # =================================
        # CHAPAS OTIMIZADAS
        # =================================

        # Quantidade de chapas realmente
        # utilizadas pelo resultado da otimização.

        resumo["Chapas Otimizadas"] = (
            resumo["Qtd Chapas"]
        )


        # =================================
        # CHAPAS EM ESTOQUE
        # =================================

        # Converte o estoque existente em
        # quantidade equivalente de chapas.

        resumo["Chapas Estoque"] = (
            resumo["Estoque"]
            /
            resumo["Área Chapa"]
        )


        # =================================
        # QTD CHAPAS A COMPRAR
        # =================================

        # Desconta do resultado da otimização
        # a quantidade equivalente existente
        # no estoque.
        #
        # Como a compra é feita em chapas inteiras,
        # arredonda sempre para cima.

        resumo["Qtd Chapas a Comprar"] = (
            resumo["Chapas Otimizadas"]
            -
            resumo["Chapas Estoque"]
        ).clip(
            lower=0
        ).apply(
            lambda valor: int(
                math.ceil(valor)
            )
        )


        # =================================
        # COMPRA NECESSÁRIA
        # =================================

        # Mantida para cálculo interno.
        # Esta coluna será ocultada na tabela.

        resumo["Compra Necessária"] = (
            resumo["Qtd Chapas a Comprar"]
            *
            resumo["Área Chapa"]
        ).round(2)


        # =================================
        # COMPRA COM PERDA
        # =================================

        # Área total necessária considerando
        # o resultado da otimização e o estoque.

        resumo["Compra c/ Perda"] = (
            (
                resumo["Área Total"]
                -
                resumo["Estoque"]
            )
            .clip(
                lower=0
            )
            .round(2)
        )


        # =================================
        # PERCENTUAL DE PERDA
        # =================================

        # Percentual de desperdício gerado
        # pela otimização.

        resumo["% Perda"] = (
            (
                resumo["Desperdício Total"]
                /
                resumo["Área Total"]
            )
            .replace(
                [math.inf, -math.inf],
                0
            )
            .fillna(0)
            .mul(100)
            .round(2)
        )


        # =================================
        # STATUS
        # =================================

        resumo["Status"] = resumo.apply(
            lambda linha:
                "🟢 OK"
                if linha["Qtd Chapas a Comprar"] == 0
                else "🔴 Comprar",
            axis=1
        )


        # =================================
        # ARREDONDAMENTO
        # =================================

        for coluna in [
            "Estoque",
            "Consumo",
            "Saldo",
            "Chapas Estoque",
            "Compra Necessária",
            "Compra c/ Perda"
        ]:

            resumo[coluna] = (
                resumo[coluna]
                .round(2)
            )


        # =================================
        # FORMATAÇÃO DAS DATAS
        # =================================

        for coluna in [
            "Produz até",
            "Primeira Falta"
        ]:

            resumo[coluna] = (
                pd.to_datetime(
                    resumo[coluna],
                    errors="coerce"
                )
                .dt.strftime(
                    "%d/%m/%Y"
                )
                .fillna("")
            )
        


        
        # =====================================
        # INDICADORES DA MP
        # =====================================

        col1, col2, col3, col4, col5 = (
            st.columns(5)
        )

        col1.metric(
            "📦 Materiais",
            len(resumo)
        )

        col2.metric(
            "🔴 Comprar",
            int(
                (
                    resumo["Status"]
                    ==
                    "🔴 Comprar"
                ).sum()
            )
        )

        total_compra = int(
            resumo["Qtd Chapas a Comprar"].sum()
        )

        col3.metric(
            "🧱 Total Chapas",
            total_compra
        )

        col4.metric(
            "⚠️ Falta Material",
            int(
                (
                    resumo["Primeira Falta"]
                    !=
                    ""
                ).sum()
            )
        )

        col5.metric(
            "🟢 OK",
            int(
                (
                    resumo["Status"]
                    ==
                    "🟢 OK"
                ).sum()
            )
        )
                    

        # =====================================
        # COLUNAS DA TABELA
        # =====================================

        colunas_tabela = [
            "Codigo",
            "Descricao",
            "Estoque",
            "Consumo",
            "Saldo",
            "Produz até",
            "Primeira Falta",
            "Qtd Chapas Otimizadas",
            "Compra c/ Perda",
            "Qtd Chapas a Comprar",
            "Compra Necessária",
            "% Perda",
            "Status"
        ]

        # =====================================
        # QTD CHAPAS OTIMIZADAS
        # =====================================

        resumo["Qtd Chapas Otimizadas"] = (
            resumo["Chapas Otimizadas"]
        )


        # =====================================
        # COLUNAS OCULTAS
        # =====================================

        colunas_ocultas = [
            "Codigo",
            "Compra Necessária"
        ]


        # =====================================
        # COLUNAS QUE SERÃO EXIBIDAS
        # =====================================

        colunas_exibir = [
            coluna
            for coluna in colunas_tabela
            if coluna not in colunas_ocultas
        ]

        # =====================================
        # PREPARA TABELA
        # =====================================

        tabela = resumo.copy()

        tabela = (
            tabela
            .dropna(
                how="all"
            )
        )

        tabela = tabela[
            (tabela["Estoque"] != 0)
            |
            (tabela["Consumo"] != 0)
            |
            (tabela["Saldo"] != 0)
        ]


        # Mantém somente as colunas
        # escolhidas para visualização.

        tabela = tabela[
            colunas_exibir
        ].copy()

        # Código oculto usado para ligar a linha
        # selecionada ao resultado_otimizacao.
        tabela["_CodigoVisualizacao"] = (
            resumo.loc[
                tabela.index,
                "Codigo"
            ].astype(str).values
        )


        # =====================================
        # CONFIGURAÇÃO DO AGGRID
        # =====================================

        gb = (
            GridOptionsBuilder
            .from_dataframe(
                tabela
            )
        )

        gb.configure_default_column(
            editable=False,
            sortable=True,
            filter=True,
            resizable=True,
            cellStyle={
                "textAlign": "center"
            },
            headerClass=(
                "ag-center-header"
            )
        )


        for coluna in tabela.columns:

            gb.configure_column(
                coluna,
                cellStyle={
                    "textAlign": "center"
                },
                headerClass=(
                    "ag-center-header"
                )
            )

        # Código técnico fica invisível.
        gb.configure_column(
            "_CodigoVisualizacao",
            hide=True
        )


        gridOptions = gb.build()


        # =====================================
        # EXIBE A TABELA DE MATÉRIA-PRIMA
        # =====================================

        st.caption(
            "☑️ Marque a caixa da linha do material "
            "para visualizar as peças dentro da chapa."
        )

        retorno_grid = AgGrid(
            tabela,
            gridOptions=gridOptions,
            fit_columns_on_grid_load=True,
            height=650,
            theme="streamlit",
            allow_unsafe_jscode=True,
            update_on=["selectionChanged"]
        )

        # =====================================
        # VISUALIZAÇÃO DA OTIMIZAÇÃO
        # =====================================

        st.markdown("---")
        st.subheader(
            "🧩 Visualização da Otimização"
        )

        st.caption(
           "Marque abaixo para abrir o desenho."
        )

        visualizar_desenho = st.checkbox(
            "👁️ Visualizar desenho da otimização",
            value=st.session_state.get(
                "_visualizar_desenho",
                False
            ),
            key="_visualizar_desenho"
        )

        if visualizar_desenho:

            materiais_visualizacao = sorted(
                [
                    str(codigo)
                    for codigo, chapas
                    in resultado_otimizacao.items()
                    if chapas
                ]
            )

            if materiais_visualizacao:

                codigo_visualizacao = st.selectbox(
                    "🪵 Selecione o material",
                    materiais_visualizacao,
                    key="material_visualizacao_separado"
                )

                chapas_desenho = (
                    resultado_otimizacao.get(
                        codigo_visualizacao,
                        []
                    )
                )

                if chapas_desenho:

                    total_chapas = len(
                        chapas_desenho
                    )

                    chave_indice = (
                        "_indice_chapa_"
                        + codigo_visualizacao
                    )

                    indice_atual = int(
                        st.session_state.get(
                            chave_indice,
                            0
                        )
                    )

                    indice_atual = max(
                        0,
                        min(
                            indice_atual,
                            total_chapas - 1
                        )
                    )

                    nav1, nav2, nav3 = st.columns(
                        [1, 2, 1]
                    )

                    with nav1:
                        if st.button(
                            "◀ Anterior",
                            disabled=(
                                indice_atual <= 0
                            ),
                            use_container_width=True,
                            key=(
                                "visual_anterior_"
                                + codigo_visualizacao
                            )
                        ):
                            st.session_state[
                                chave_indice
                            ] = indice_atual - 1
                            st.rerun()

                    with nav2:
                        st.markdown(
                            f"""
                            <div style="
                                text-align:center;
                                font-size:20px;
                                font-weight:600;
                                padding-top:5px;
                            ">
                                Chapa {indice_atual + 1}
                                de {total_chapas}
                            </div>
                            """,
                            unsafe_allow_html=True
                        )

                    with nav3:
                        if st.button(
                            "Próxima ▶",
                            disabled=(
                                indice_atual
                                >= total_chapas - 1
                            ),
                            use_container_width=True,
                            key=(
                                "visual_proxima_"
                                + codigo_visualizacao
                            )
                        ):
                            st.session_state[
                                chave_indice
                            ] = indice_atual + 1
                            st.rerun()

                    # Salto direto para uma chapa.
                    numero_direto = st.number_input(
                        "🔢 Ir diretamente para a chapa",
                        min_value=1,
                        max_value=total_chapas,
                        value=indice_atual + 1,
                        step=1,
                        key=(
                            "visual_ir_chapa_"
                            + codigo_visualizacao
                        )
                    )

                    if (
                        int(numero_direto) - 1
                        != indice_atual
                    ):
                        st.session_state[
                            chave_indice
                        ] = int(numero_direto) - 1
                        st.rerun()

                    chapa_desenho = (
                        chapas_desenho[indice_atual]
                    )

                    desenhar_chapa_otimizacao(
                        chapa_desenho,
                        codigo_visualizacao,
                        indice_atual + 1,
                        total_chapas
                    )

                else:
                    st.info(
                        "Não existem chapas otimizadas "
                        "para o material selecionado."
                    )

            else:
                st.info(
                    "Nenhum material possui chapas "
                    "otimizadas para os filtros atuais."
                )

        # =====================================
        # DETALHAR MATERIAL

        # =====================================

        st.markdown("---")
        st.subheader(
            "🔍 Detalhar Material"
        )

        if not resumo.empty:

            materiais = (
                resumo["Codigo"].astype(str)
                + " - "
                + resumo["Descricao"].astype(str)
            ).tolist()

            material_detalhado = st.selectbox(
                "Selecione o material",
                sorted(materiais),
                key="select_material_detalhamento_mp"
            )

            codigo_selecionado = (
                material_detalhado
                .split(" - ", 1)[0]
            )

            detalhe = (
                consumo_data[
                    consumo_data["Codigo"].astype(str)
                    == str(codigo_selecionado)
                ]
                .copy()
            )

            if "Previsão" in detalhe.columns:
                detalhe = (
                    detalhe
                    .sort_values("Previsão")
                    .copy()
                )

                detalhe["Previsão"] = (
                    pd.to_datetime(
                        detalhe["Previsão"],
                        errors="coerce"
                    )
                    .dt.strftime("%d/%m/%Y")
                    .fillna("")
                )

            if "Consumo Dia" in detalhe.columns:
                detalhe["Consumo Dia"] = (
                    pd.to_numeric(
                        detalhe["Consumo Dia"],
                        errors="coerce"
                    )
                    .fillna(0)
                    .round(2)
                )

            colunas_detalhe_exibir = [
                coluna
                for coluna in [
                    "Previsão",
                    "Pedido",
                    "Cliente",
                    "PC",
                    "Rota",
                    "Consumo Dia"
                ]
                if coluna in detalhe.columns
            ]

            if not detalhe.empty and colunas_detalhe_exibir:
                st.dataframe(
                    detalhe[colunas_detalhe_exibir],
                    use_container_width=True,
                    hide_index=True,
                    height=350
                )
            else:
                st.info(
                    "Nenhum registro encontrado "
                    "para o material selecionado."
                )

        else:

            st.info(
                "Nenhum material foi "
                "encontrado nos filtros "
                "selecionados."
            )

        # =================================
        # EXPORTAÇÃO DA MP
        # =================================

        excel_mp = (
            io.BytesIO()
        )

        with pd.ExcelWriter(
            excel_mp,
            engine="openpyxl"
        ) as writer:

            resumo.to_excel(
                writer,
                sheet_name=(
                    "Matéria-Prima"
                ),
                index=False
            )

        st.download_button(
            label=(
                "📥 Baixar "
                "Matéria-Prima"
            ),
            key="download_materia_prima",
            data=(
                excel_mp.getvalue()
            ),
            file_name=(
                "Materia_Prima.xlsx"
            ),
            mime=(
                "application/"
                "vnd.openxmlformats-"
                "officedocument."
                "spreadsheetml.sheet"
            )
        )


# ===================================
# INDICADORES GERAIS
# ===================================

st.markdown("---")

st.subheader("Indicadores")


total_pedidos = (

    df_final["Pedido"]

    .replace(

        "",

        pd.NA

    )

    .nunique()

    if "Pedido"

    in df_final.columns

    else 0

)


total_pecas = len(
    df_final
)


total_m2 = (

    pd.to_numeric(

        df_final[

            "M2 Vendido"

        ],

        errors="coerce"

    )

    .fillna(0)

    .sum()

    if "M2 Vendido"

    in df_final.columns

    else 0

)


total_peso = (

    pd.to_numeric(

        df_final[

            "Peso"

        ],

        errors="coerce"

    )

    .fillna(0)

    .sum()

    if "Peso"

    in df_final.columns

    else 0

)


total_rotas = (

    df_final["Rota"]

    .nunique()

    if "Rota"

    in df_final.columns

    else 0

)


# ===================================
# ATRASADOS
# ===================================

pecas_atrasadas = 0

m2_atrasados = 0


if (

    "Previsão"

    in df_final.columns

):

    limite = (

        datetime.now()

        + timedelta(days=2)

    ).date()

    df_atrasados = (

        df_final[

            df_final[

                "Previsão"

            ].dt.date

            < limite

        ]

    )

    pecas_atrasadas = len(

        df_atrasados

    )

    if (

        "M2 Vendido"

        in df_atrasados.columns

    ):

        m2_atrasados = (

            pd.to_numeric(

                df_atrasados[

                    "M2 Vendido"

                ],

                errors="coerce"

            )

            .fillna(0)

            .sum()

        )


c1, c2, c3, c4, c5, c6, c7 = (
    st.columns(7)
)


c1.metric(
    "Pedidos",
    total_pedidos
)

c2.metric(
    "Peças",
    total_pecas
)

c3.metric(
    "Total M²",
    formatar_numero_br(
        total_m2
    )
)

c4.metric(
    "Peso Total",
    formatar_numero_br(
        total_peso
    )
)

c5.metric(
    "Rotas",
    total_rotas
)

c6.metric(
    "⚠️ Peças Atrasadas",
    pecas_atrasadas
)

c7.metric(
    "⚠️ M² Atrasado",
    formatar_numero_br(
        m2_atrasados
    )
)


# ===================================
# TABELA POR ROTA
# ===================================

st.markdown("---")

mostrar_rota = st.checkbox(

    "📊 Mostrar Tabela por Rota",

    value=True,
    key="mostrar_tabela_rota"

)


if mostrar_rota:

    st.subheader(
        "📊 Tabela por Rota"
    )

    if (

        not df_final.empty

        and

        "Rota"

        in df_final.columns

        and

        "Previsão"

        in df_final.columns

        and

        "M2 Vendido"

        in df_final.columns

    ):

        df_rota = (

            df_final.copy()

        )

        df_rota[

            "Previsão"

        ] = (

            df_rota[

                "Previsão"

            ]

            .dt.strftime(

                "%d/%m/%Y"

            )

        )

        ordem_datas = (

            sorted(

                pd.to_datetime(

                    df_rota[

                        "Previsão"

                    ],

                    format=(

                        "%d/%m/%Y"

                    ),

                    errors="coerce"

                )

                .dropna()

                .unique()

            )

        )

        ordem_datas = [

            pd.to_datetime(

                data

            ).strftime(

                "%d/%m/%Y"

            )

            for data

            in ordem_datas

        ]

        tabela_rota = (

            pd.pivot_table(

                df_rota,

                values=(

                    "M2 Vendido"

                ),

                index="Rota",

                columns=(

                    "Previsão"

                ),

                aggfunc="sum",

                fill_value=0,

                margins=True,

                margins_name=(

                    "TOTAL GERAL"

                )

            )

        )

        colunas = [

            coluna

            for coluna

            in ordem_datas

            if coluna

            in tabela_rota.columns

        ]

        if (

            "TOTAL GERAL"

            in tabela_rota.columns

        ):

            colunas.append(

                "TOTAL GERAL"

            )

        tabela_rota = (

            tabela_rota[

                colunas

            ]

        )

        tabela_rota = (

            tabela_rota

            .round(2)

        )

        tabela_rota = (

            tabela_rota.loc[

                (

                    tabela_rota

                    != 0

                )

                .any(

                    axis=1

                )

            ]

        )

        tabela_rota = (

            tabela_rota.loc[

                :,

                (

                    tabela_rota

                    != 0

                )

                .any(

                    axis=0

                )

            ]

        )

        tabela_rota = (

            tabela_rota

            .replace(

                0,

                ""

            )

        )

        html_rota = (

            tabela_rota

            .to_html(

                classes=(

                    "tabela-centralizada"

                ),

                border=0

            )

        )

        st.markdown(

            html_rota,

            unsafe_allow_html=True

        )

    else:

        st.info(

            "Não há dados suficientes "

            "para montar a tabela."

        )


# ===================================
# TABELA POR PRODUTO
# ===================================

st.markdown("---")

mostrar_produto = st.checkbox(

    "🪟 Mostrar Tabela por Produto",

    value=True,
    key="mostrar_tabela_produto"

)


if mostrar_produto:

    st.subheader(
        "🪟 Tabela por Produto"
    )

    if (

        not df_final.empty

        and

        "Produto"

        in df_final.columns

        and

        "Previsão"

        in df_final.columns

        and

        "M2 Vendido"

        in df_final.columns

    ):

        df_produto = (

            df_final.copy()

        )

        df_produto[

            "Previsão"

        ] = (

            df_produto[

                "Previsão"

            ]

            .dt.strftime(

                "%d/%m/%Y"

            )

        )

        ordem_datas = (

            sorted(

                pd.to_datetime(

                    df_produto[

                        "Previsão"

                    ],

                    format=(

                        "%d/%m/%Y"

                    ),

                    errors="coerce"

                )

                .dropna()

                .unique()

            )

        )

        ordem_datas = [

            pd.to_datetime(

                data

            ).strftime(

                "%d/%m/%Y"

            )

            for data

            in ordem_datas

        ]

        tabela_produto = (

            pd.pivot_table(

                df_produto,

                values=(

                    "M2 Vendido"

                ),

                index="Produto",

                columns=(

                    "Previsão"

                ),

                aggfunc="sum",

                fill_value=0,

                margins=True,

                margins_name=(

                    "TOTAL GERAL"

                )

            )

        )

        colunas = [

            coluna

            for coluna

            in ordem_datas

            if coluna

            in tabela_produto.columns

        ]

        if (

            "TOTAL GERAL"

            in tabela_produto.columns

        ):

            colunas.append(

                "TOTAL GERAL"

            )

        tabela_produto = (

            tabela_produto[

                colunas

            ]

        )

        tabela_produto = (

            tabela_produto

            .round(2)

        )

        tabela_produto = (

            tabela_produto.loc[

                (

                    tabela_produto

                    != 0

                )

                .any(

                    axis=1

                )

            ]

        )

        tabela_produto = (

            tabela_produto.loc[

                :,

                (

                    tabela_produto

                    != 0

                )

                .any(

                    axis=0

                )

            ]

        )

        tabela_produto = (

            tabela_produto

            .replace(

                0,

                ""

            )

        )

        html_produto = (

            tabela_produto

            .to_html(

                classes=(

                    "tabela-centralizada"

                ),

                border=0

            )

        )

        st.markdown(

            html_produto,

            unsafe_allow_html=True

        )

    else:

        st.info(

            "Não há dados suficientes "

            "para montar a tabela."

        )


# ===================================
# TABELA ROTA X PRODUTO
# ===================================

st.markdown("---")

mostrar_rota_produto = (
    st.checkbox(
        "📊 Mostrar Rota X Produto",
        value=False,
        key="mostrar_rota_x_produto"
    )
)


if mostrar_rota_produto:

    st.subheader(
        "📊 Rota X Produto"
    )

    if (

        not df_final.empty

        and

        "Rota"

        in df_final.columns

        and

        "Produto"

        in df_final.columns

        and

        "M2 Vendido"

        in df_final.columns

    ):

        tabela_rota_produto = (

            pd.pivot_table(

                df_final,

                values=(

                    "M2 Vendido"

                ),

                index="Rota",

                columns="Produto",

                aggfunc="sum",

                fill_value=0,

                margins=True,

                margins_name=(

                    "TOTAL GERAL"

                )

            )

        )

        tabela_rota_produto = (

            tabela_rota_produto

            .round(2)

        )

        tabela_rota_produto = (

            tabela_rota_produto

            .loc[

                (

                    tabela_rota_produto

                    != 0

                )

                .any(

                    axis=1

                )

            ]

        )

        tabela_rota_produto = (

            tabela_rota_produto

            .loc[

                :,

                (

                    tabela_rota_produto

                    != 0

                )

                .any(

                    axis=0

                )

            ]

        )

        # Mantém uma cópia numérica para exportar a tabela no Excel.
        # A versão exibida abaixo continua com zeros ocultos e números formatados.
        tabela_rota_produto_exportacao = tabela_rota_produto.copy()

        tabela_rota_produto = (

            tabela_rota_produto

            .replace(

                0,

                ""

            )

        )

        for coluna in (
            tabela_rota_produto.columns
        ):

            tabela_rota_produto[

                coluna

            ] = (

                tabela_rota_produto[

                    coluna

                ]

                .apply(

                    lambda valor:

                    formatar_numero_br(

                        valor

                    )

                    if isinstance(

                        valor,

                        (

                            int,

                            float

                        )

                    )

                    else valor

                )

            )

        html_rota_produto = (

            tabela_rota_produto

            .to_html(

                classes=(

                    "tabela-centralizada"

                ),

                border=0

            )

        )

        st.markdown(

            html_rota_produto,

            unsafe_allow_html=True

        )

        # Exporta a tabela dinâmica no formato visual/estrutural exibido no app.
        # O Excel mantém as rotas nas linhas, os produtos nas colunas e os totais.
        def _excel_rota_x_produto(dataframe):
            saida = BytesIO()
            with pd.ExcelWriter(saida, engine="openpyxl") as writer:
                dataframe.to_excel(writer, sheet_name="Rota X Produto", index=True)
                planilha = writer.sheets["Rota X Produto"]
                from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
                from openpyxl.utils import get_column_letter

                preenchimento_cabecalho = PatternFill("solid", fgColor="D9E2F3")
                preenchimento_total = PatternFill("solid", fgColor="EDEDED")
                borda_fina = Side(style="thin", color="D9D9D9")
                for celula in planilha[1]:
                    celula.font = Font(bold=True, color="1F1F1F")
                    celula.fill = preenchimento_cabecalho
                    celula.alignment = Alignment(horizontal="center", vertical="center")
                    celula.border = Border(left=borda_fina, right=borda_fina, top=borda_fina, bottom=borda_fina)

                for linha in planilha.iter_rows(min_row=2):
                    for celula in linha:
                        celula.border = Border(left=borda_fina, right=borda_fina, top=borda_fina, bottom=borda_fina)
                        if celula.column > 1 and isinstance(celula.value, (int, float)):
                            celula.number_format = '#,##0.00'
                        if str(linha[0].value).strip().upper() == "TOTAL GERAL":
                            celula.font = Font(bold=True)
                            celula.fill = preenchimento_total

                for coluna_idx in range(1, planilha.max_column + 1):
                    valores = [len(str(planilha.cell(row, coluna_idx).value or "")) for row in range(1, planilha.max_row + 1)]
                    planilha.column_dimensions[get_column_letter(coluna_idx)].width = min(max(max(valores, default=10) + 2, 12), 24)
                planilha.freeze_panes = "B2"
            return saida.getvalue()


    else:

        st.info(

            "Não há dados suficientes "

            "para montar a tabela."

        )


# ===================================
# TABELA PC X PRODUTO
# ===================================

st.markdown("---")

mostrar_pc_produto = (
    st.checkbox(
        "📋 Mostrar PC X Produto",
        value=False,
        key="mostrar_pc_produto"
    )
)


if mostrar_pc_produto:

    st.subheader(
        "📋 PC X Produto"
    )

    if (

        not df_final.empty

        and

        "PC"

        in df_final.columns

        and

        "Produto"

        in df_final.columns

        and

        "M2 Vendido"

        in df_final.columns

    ):

        colunas_pc_produto = [
            "PC",
            "Produto",
            "M2 Vendido"
        ]

        tabela_pc_produto = (
            df_final[colunas_pc_produto]
            .copy()
        )

        # Normaliza o PC para garantir o cruzamento correto com a
        # coluna C (Número) da Programação de Carga.
        def normalizar_pc(valor):
            if pd.isna(valor):
                return ""

            texto = str(valor).strip()

            if texto.endswith(".0"):
                texto = texto[:-2]

            numero = pd.to_numeric(texto, errors="coerce")

            if pd.notna(numero):
                return str(int(numero))

            return texto

        tabela_pc_produto["PC"] = tabela_pc_produto["PC"].map(normalizar_pc)

        tabela_pc_produto["Produto"] = (
            tabela_pc_produto["Produto"]
            .astype("string")
            .fillna("")
            .str.strip()
        )

        tabela_pc_produto = tabela_pc_produto[
            (tabela_pc_produto["PC"] != "")
            &
            (tabela_pc_produto["Produto"] != "")
        ]

        # Inclui o dia/data de entrega quando a programação de carga estiver disponível.
        if (
            "programacao" in locals()
            and isinstance(programacao, pd.DataFrame)
            and "PC" in programacao.columns
            and "Previsão Entrega" in programacao.columns
        ):

            mapa_entrega = (
                programacao[["PC", "Previsão Entrega"]]
                .copy()
            )

            # Normaliza a PC dos dois lados do cruzamento.
            # Assim, 11920, 11920.0 e "11920" são tratados como a mesma PC.
            mapa_entrega["PC"] = mapa_entrega["PC"].map(normalizar_pc)

            mapa_entrega["Previsão Entrega"] = pd.to_datetime(
                mapa_entrega["Previsão Entrega"],
                errors="coerce"
            )

            mapa_entrega = (
                mapa_entrega
                .dropna(subset=["PC"])
                .drop_duplicates(subset=["PC"])
            )

            tabela_pc_produto = tabela_pc_produto.merge(
                mapa_entrega,
                on="PC",
                how="left"
            )

            tabela_pc_produto["Dia da Entrega"] = (
                tabela_pc_produto["Previsão Entrega"]
                .dt.strftime("%d/%m/%Y")
                .fillna("")
            )

            tabela_pc_produto = tabela_pc_produto.drop(
                columns=["Previsão Entrega"]
            )

        else:

            tabela_pc_produto["Dia da Entrega"] = ""

        # Soma o M² por PC, Produto e dia de entrega.
        tabela_pc_produto["M2 Vendido"] = pd.to_numeric(
            tabela_pc_produto["M2 Vendido"],
            errors="coerce"
        ).fillna(0)

        tabela_pc_produto = (
            tabela_pc_produto
            .groupby(
                ["PC", "Produto", "Dia da Entrega"],
                as_index=False
            )["M2 Vendido"]
            .sum()
        )

        tabela_pc_produto = (
            tabela_pc_produto
            .rename(columns={"M2 Vendido": "m²"})
            .sort_values(
                ["PC", "Produto", "Dia da Entrega"],
                ascending=[True, True, True]
            )
            .reset_index(drop=True)
        )

        # Calcula o total geral separadamente.
        # O total será uma linha própria, abaixo da última PC,
        # sem alterar o valor da última PC.
        total_m2_pc_produto = tabela_pc_produto["m²"].sum()

        # Renderiza a tabela em HTML para garantir que o cabeçalho
        # fique realmente centralizado e em negrito em todas as versões
        # do Streamlit, mantendo a coluna PC também em negrito.
        tabela_pc_produto_exibicao = tabela_pc_produto.copy()
        tabela_pc_produto_exibicao["m²"] = tabela_pc_produto_exibicao["m²"].map(
            lambda valor: f"{valor:.2f}"
        )

        # Adiciona o total como uma linha real do DataFrame,
        # com PC, Produto e Dia da Entrega vazios. Assim ele nunca
        # será confundido com a última PC.
        linha_total = pd.DataFrame([{
            "PC": "",
            "Produto": "TOTAL GERAL",
            "Dia da Entrega": "",
            "m²": f"{total_m2_pc_produto:.2f}"
        }])

        tabela_pc_produto_exibicao = pd.concat(
            [tabela_pc_produto_exibicao, linha_total],
            ignore_index=True
        )

        tabela_html = tabela_pc_produto_exibicao.to_html(
            index=False,
            classes="pc-produto-table",
            border=0,
            escape=True
        )

        st.markdown(
            f"""
            <div style="max-height:500px; overflow-y:auto; width:100%;">
                <style>
                    .pc-produto-table {{
                        width: 100%;
                        border-collapse: collapse;
                        table-layout: fixed;
                        font-size: 14px;
                    }}
                    .pc-produto-table th {{
                        text-align: center !important;
                        font-weight: 700 !important;
                        padding: 8px 10px;
                        border: 1px solid #e5e7eb;
                        background-color: #f8f9fa;
                    }}
                    .pc-produto-table td {{
                        text-align: center !important;
                        padding: 8px 10px;
                        border: 1px solid #e5e7eb;
                    }}
                    .pc-produto-table td:first-child {{
                        font-weight: 700 !important;
                    }}
                    .pc-produto-table th:first-child,
                    .pc-produto-table td:first-child {{
                        width: 25%;
                    }}
                    .pc-produto-table th:nth-child(2),
                    .pc-produto-table td:nth-child(2) {{
                        width: 25%;
                    }}
                    .pc-produto-table th:nth-child(3),
                    .pc-produto-table td:nth-child(3) {{
                        width: 25%;
                    }}
                    .pc-produto-table th:nth-child(4),
                    .pc-produto-table td:nth-child(4) {{
                        width: 25%;
                    }}
                    .pc-produto-table tbody tr:last-child td {{
                        text-align: center !important;
                        font-weight: 700 !important;
                        padding: 8px 10px;
                        border: 1px solid #e5e7eb;
                        background-color: #f8f9fa;
                    }}
                </style>
                {tabela_html}
            </div>
            """,
            unsafe_allow_html=True
        )

    else:

        st.info(
            "Não há dados suficientes para montar a tabela."
        )


# ===================================
# TABELA TIPO DE PRODUÇÃO X PRODUTO
# ===================================

mostrar_tipo_produto = st.checkbox(
    "🏭 Mostrar Tipo de produção x Produto",
    value=False,
    key="mostrar_tipo_producao_produto"
)

if mostrar_tipo_produto:
    st.markdown("---")
    st.subheader("🏭 Tipo de produção x Produto")

    # Usa a coluna de tipo de produção identificada no carregamento dos dados.
    coluna_tipo_tabela = coluna_tipo_dados if (
        coluna_tipo_dados is not None and coluna_tipo_dados in df_final.columns
    ) else None

    if coluna_tipo_tabela is None:
        nomes_tipo_normalizados = {
            "tipo producao", "tipo de producao"
        }
        for coluna_candidata in df_final.columns:
            nome_normalizado = re.sub(
                r"[^a-z0-9]+", " ",
                str(coluna_candidata).strip().casefold()
                .replace("ã", "a").replace("ç", "c")
            ).strip()
            if nome_normalizado in nomes_tipo_normalizados:
                coluna_tipo_tabela = coluna_candidata
                break

    colunas_necessarias_tipo_produto = ["Produto", "M2 Vendido"]
    if coluna_tipo_tabela is not None and all(
        coluna in df_final.columns for coluna in colunas_necessarias_tipo_produto
    ):
        tabela_tipo_produto = df_final[
            [coluna_tipo_tabela, "Produto", "M2 Vendido"]
        ].copy()
        tabela_tipo_produto.columns = [
            "Tipo de produção", "Produto", "M2 Vendido"
        ]
        tabela_tipo_produto["Tipo de produção"] = (
            tabela_tipo_produto["Tipo de produção"]
            .astype("string").fillna("").str.strip()
        )
        tabela_tipo_produto["Produto"] = (
            tabela_tipo_produto["Produto"]
            .astype("string").fillna("").str.strip()
        )
        tabela_tipo_produto["M2 Vendido"] = pd.to_numeric(
            tabela_tipo_produto["M2 Vendido"], errors="coerce"
        ).fillna(0)
        tabela_tipo_produto = tabela_tipo_produto[
            (tabela_tipo_produto["Tipo de produção"] != "")
            & (tabela_tipo_produto["Produto"] != "")
        ]

        if not tabela_tipo_produto.empty:
            tabela_tipo_produto = (
                tabela_tipo_produto.groupby(
                    ["Tipo de produção", "Produto"], as_index=False
                )["M2 Vendido"].sum()
            )
            total_tipo_produto = tabela_tipo_produto["M2 Vendido"].sum()
            tabela_tipo_produto = tabela_tipo_produto.rename(
                columns={"M2 Vendido": "m²"}
            ).sort_values(
                ["Tipo de produção", "Produto"],
                ascending=[True, True]
            ).reset_index(drop=True)
            tabela_tipo_produto["m²"] = tabela_tipo_produto["m²"].map(
                lambda valor: f"{valor:.2f}"
            )
            tabela_tipo_produto = pd.concat([
                tabela_tipo_produto,
                pd.DataFrame([{
                    "Tipo de produção": "TOTAL GERAL",
                    "Produto": "",
                    "m²": f"{total_tipo_produto:.2f}"
                }])
            ], ignore_index=True)
            html_tipo_produto = tabela_tipo_produto.to_html(
                index=False,
                classes="tipo-produto-table",
                border=0,
                escape=True
            )
            st.markdown(
                f"""
                <div style="max-height:500px; overflow-y:auto; width:100%;">
                    <style>
                        .tipo-produto-table {{
                            width: 100%; border-collapse: collapse;
                            table-layout: auto; font-size: 14px;
                        }}
                        .tipo-produto-table th {{
                            text-align: center !important; font-weight: 700 !important;
                            padding: 8px 10px; border: 1px solid #e5e7eb;
                            background-color: #f8f9fa;
                        }}
                        .tipo-produto-table td {{
                            text-align: center !important; padding: 8px 10px;
                            border: 1px solid #e5e7eb;
                        }}
                        .tipo-produto-table tbody tr:last-child td {{
                            font-weight: 700 !important;
                            background-color: #f8f9fa;
                        }}
                    </style>
                    {html_tipo_produto}
                </div>
                """,
                unsafe_allow_html=True
            )
        else:
            st.info("Não há dados de Tipo de produção e Produto para montar a tabela.")
    else:
        st.info("Não foi possível localizar as colunas Tipo de produção, Produto e M2 Vendido.")


# ===================================
# GRÁFICO POR ROTA
# ===================================

st.markdown("---")

st.subheader(
    "📈 Produção por Rota"
)


if (

    not df_final.empty

    and

    "Rota"

    in df_final.columns

    and

    "M2 Vendido"

    in df_final.columns

):

    grafico_rota = (

        df_final

        .groupby(

            "Rota",

            as_index=False

        )[

            "M2 Vendido"

        ]

        .sum()

        .sort_values(

            "M2 Vendido"

        )

    )

    fig_rota = px.bar(

        grafico_rota,

        x="M2 Vendido",

        y="Rota",

        orientation="h",

        text="M2 Vendido"

    )

    fig_rota.update_traces(

        texttemplate=(

            "%{text:.2f}"

        ),

        textposition=(

            "outside"

        )

    )

    st.plotly_chart(

        fig_rota,

        use_container_width=True

    )

else:

    st.info(

        "Não há dados para o gráfico."

    )


# ===================================
# GRÁFICO POR PRODUTO
# ===================================

st.markdown("---")

st.subheader(
    "🪟 Produção por Produto"
)


if (

    not df_final.empty

    and

    "Produto"

    in df_final.columns

    and

    "M2 Vendido"

    in df_final.columns

):

    grafico_produto = (

        df_final

        .groupby(

            "Produto",

            as_index=False

        )[

            "M2 Vendido"

        ]

        .sum()

        .sort_values(

            "M2 Vendido"

        )

    )

    fig_produto = px.bar(

        grafico_produto,

        x="M2 Vendido",

        y="Produto",

        orientation="h",

        text="M2 Vendido"

    )

    fig_produto.update_traces(

        texttemplate=(

            "%{text:.2f}"

        ),

        textposition=(

            "outside"

        )

    )

    st.plotly_chart(

        fig_produto,

        use_container_width=True

    )

else:

    st.info(

        "Não há dados para o gráfico."

    )


# ===================================
# DETALHAMENTO
# ===================================

st.markdown("---")

mostrar_detalhamento = (
    st.checkbox(
        "🔎 Mostrar Detalhamento",
        value=False,
        key="mostrar_detalhamento"
    )
)


if mostrar_detalhamento:

    st.subheader(
        "🔎 Detalhamento"
    )

    df_detalhe = (
        df_final.copy()
    )

    if (

        not df_detalhe.empty

        and

        "Previsão"

        in df_detalhe.columns

        and

        df_detalhe[

            "Previsão"

        ]

        .notna()

        .any()

    ):

        min_det = (

            df_detalhe[

                "Previsão"

            ]

            .min()

            .date()

        )

        max_det = (

            df_detalhe[

                "Previsão"

            ]

            .max()

            .date()

        )

        coluna_1, coluna_2 = (
            st.columns(2)
        )

        with coluna_1:

            detalhe_inicio = (
                st.date_input(
                    "Detalhamento - "
                    "Data Inicial",
                    value=min_det,
                    key="det_inicio",
                    format="DD/MM/YYYY"
                )
            )

        with coluna_2:

            detalhe_fim = (
                st.date_input(
                    "Detalhamento - "
                    "Data Final",
                    value=max_det,
                    key="det_fim",
                    format="DD/MM/YYYY"
                )
            )

        df_detalhe = (

            df_detalhe[

                (

                    df_detalhe[

                        "Previsão"

                    ].dt.date

                    >= detalhe_inicio

                )

                &

                (

                    df_detalhe[

                        "Previsão"

                    ].dt.date

                    <= detalhe_fim

                )

            ]

            .copy()

        )

        df_detalhe[

            "Previsão"

        ] = (

            df_detalhe[

                "Previsão"

            ]

            .dt.strftime(

                "%d/%m/%Y"

            )

        )

        st.dataframe(

            df_detalhe,

            use_container_width=True,

            hide_index=True,

            height=500

        )

    else:

        st.info(

            "Nenhum dado disponível "

            "para detalhamento."

        )


# ===================================
# BASE COMPLETA
# ===================================

st.markdown("---")

mostrar_base = (
    st.checkbox(
        "📋 Mostrar Base Completa",
        value=False,
        key="mostrar_base_completa"
    )
)


if mostrar_base:

    st.subheader(
        "📋 Base Completa"
    )

    st.dataframe(

        df_final,

        use_container_width=True,

        hide_index=True,

        height=500

    )


# ===================================
# DOWNLOAD
# ===================================

st.markdown("---")

st.subheader(
    "📥 Exportar dados filtrados"
)


def to_excel(
    dataframe
):

    output = BytesIO()

    with pd.ExcelWriter(

        output,

        engine="openpyxl"

    ) as writer:

        dataframe.to_excel(

            writer,

            index=False,

            sheet_name=(

                "Base Filtrada"

            )

        )

    return (
        output.getvalue()
    )


excel_file = (
    to_excel(
        df_final
    )
)


st.download_button(

    label=(

        "📥 Baixar planilha "

        "filtrada (Excel)"

    ),

    key="download_planilha_filtrada",

    data=excel_file,

    file_name=(

        "dados_filtrados.xlsx"

    ),

    mime=(

        "application/"

        "vnd.openxmlformats-"

        "officedocument."

        "spreadsheetml.sheet"

    )

)

# ===================================
# RESUMO DOS FILTROS APLICADOS NA EXPORTAÇÃO
# ===================================
# Mantém a tela e o botão de download originais. Exibe um resumo dos filtros
# considerados na base exportada, incluindo explicitamente PCs e rotas.

def _texto_resumo_exportacao(valor):
    if isinstance(valor, (list, tuple, set)):
        return ", ".join(str(item) for item in valor) if valor else "Todos"
    if valor is None or (isinstance(valor, str) and not valor.strip()):
        return "Todos"
    return str(valor)


linhas_resumo_exportacao = []

# Registrar os filtros gerais de data e, depois, o período específico da programação.
def _formatar_data_resumo(valor):
    if valor is None:
        return "Não informado"
    try:
        return pd.to_datetime(valor).strftime("%d/%m/%Y")
    except Exception:
        return str(valor)

if "start_date" in globals():
    linhas_resumo_exportacao.append({
        "Filtro": "Data inicial (filtro geral)",
        "Valor selecionado": _formatar_data_resumo(start_date),
    })
if "end_date" in globals():
    linhas_resumo_exportacao.append({
        "Filtro": "Data final (filtro geral)",
        "Valor selecionado": _formatar_data_resumo(end_date),
    })
if "inicio_programacao" in globals():
    linhas_resumo_exportacao.append({
        "Filtro": "Data inicial da programação",
        "Valor selecionado": _formatar_data_resumo(inicio_programacao),
    })
if "fim_programacao" in globals():
    linhas_resumo_exportacao.append({
        "Filtro": "Data final da programação",
        "Valor selecionado": _formatar_data_resumo(fim_programacao),
    })

# Mostrar os dias da semana escolhidos e as PCs correspondentes.
dias_resumo = globals().get("dias_programacao_selecionados", []) or []
if dias_resumo:
    linhas_resumo_exportacao.append({
        "Filtro": "Dias da programação selecionados",
        "Valor selecionado": ", ".join(str(dia).upper() for dia in dias_resumo),
    })
    pcs_dias_resumo = sorted(str(pc).strip() for pc in globals().get("pcs_programacao_dia", set()) if str(pc).strip())
    linhas_resumo_exportacao.append({
        "Filtro": "PCs correspondentes aos dias selecionados",
        "Valor selecionado": ", ".join(pcs_dias_resumo) if pcs_dias_resumo else "Nenhuma PC encontrada",
    })

    # A Retira não possui PC. Se houver registro sem PC na programação dos dias
    # selecionados, indicá-la separadamente no resumo.
    programacao_dia_resumo = globals().get("programacao_dia")
    retira_selecionada = False
    if isinstance(programacao_dia_resumo, pd.DataFrame) and "PC" in programacao_dia_resumo.columns:
        pcs_vazias = programacao_dia_resumo["PC"].fillna("").astype(str).str.strip().eq("")
        colunas_texto = [col for col in programacao_dia_resumo.columns if programacao_dia_resumo[col].dtype == "object" or pd.api.types.is_string_dtype(programacao_dia_resumo[col])]
        menciona_retira = pd.Series(False, index=programacao_dia_resumo.index)
        for coluna in colunas_texto:
            menciona_retira |= programacao_dia_resumo[coluna].fillna("").astype(str).str.contains("RETIRA", case=False, na=False)
        retira_selecionada = bool((pcs_vazias & menciona_retira).any())
    if retira_selecionada:
        linhas_resumo_exportacao.append({
            "Filtro": "Registro sem PC incluído",
            "Valor selecionado": "RETIRA",
        })

# Combina rotas ligadas às PCs selecionadas (mapeadas na base de pedidos),
# rotas selecionadas no filtro principal e rotas manuais, sem duplicações.
rotas_resumo = []
programacao_dia_resumo = globals().get("programacao_dia")
df_rotas_fonte = globals().get("df_base")
if not isinstance(df_rotas_fonte, pd.DataFrame):
    df_rotas_fonte = globals().get("df")

# A planilha de programação pode não conter a coluna Rota; nesse caso usamos
# as PCs selecionadas para localizar as rotas correspondentes na base principal.
pcs_programacao_normalizadas = set()
if isinstance(programacao_dia_resumo, pd.DataFrame) and not programacao_dia_resumo.empty:
    col_pc_prog = next((c for c in programacao_dia_resumo.columns
                        if str(c).strip().casefold() in {"pc", "número", "numero", "programação", "programacao"}), None)
    if col_pc_prog:
        pcs_programacao_normalizadas = {
            str(v).strip() for v in programacao_dia_resumo[col_pc_prog].dropna()
            if str(v).strip() and str(v).strip().casefold() not in {"nan", "none"}
        }
    col_rota_prog = next((c for c in programacao_dia_resumo.columns
                          if str(c).strip().casefold() in {"rota", "rotas"}), None)
    if col_rota_prog:
        rotas_resumo.extend(programacao_dia_resumo[col_rota_prog].dropna().astype(str).str.strip().tolist())

if pcs_programacao_normalizadas and isinstance(df_rotas_fonte, pd.DataFrame) and not df_rotas_fonte.empty:
    col_pc_base = next((c for c in df_rotas_fonte.columns
                        if str(c).strip().casefold() in {"pc", "número pc", "numero pc", "programação de carga", "programacao de carga"}), None)
    col_rota_base = next((c for c in df_rotas_fonte.columns
                          if str(c).strip().casefold() in {"rota", "rotas"}), None)
    if col_pc_base and col_rota_base:
        mask_pc = df_rotas_fonte[col_pc_base].fillna("").astype(str).str.strip().isin(pcs_programacao_normalizadas)
        rotas_resumo.extend(df_rotas_fonte.loc[mask_pc, col_rota_base].dropna().astype(str).str.strip().tolist())

for nome_filtro_rota in ("rotas_sel", "rotas_manuais"):
    valor_rotas = globals().get(nome_filtro_rota, []) or []
    if isinstance(valor_rotas, (list, tuple, set)):
        rotas_resumo.extend(str(r).strip() for r in valor_rotas if str(r).strip())

# Se a RETIRA estiver presente na base e não possuir PC, incluí-la quando
# os dias de programação estiverem filtrados.
if dias_resumo and isinstance(df_rotas_fonte, pd.DataFrame) and "Rota" in df_rotas_fonte.columns:
    col_pc_base = next((c for c in df_rotas_fonte.columns if str(c).strip().casefold() == "pc"), None)
    if col_pc_base:
        sem_pc = df_rotas_fonte[col_pc_base].fillna("").astype(str).str.strip().eq("")
        rotas_sem_pc = df_rotas_fonte.loc[sem_pc, "Rota"].dropna().astype(str).str.strip().tolist()
        rotas_resumo.extend(r for r in rotas_sem_pc if "RETIRA" in r.upper())

rotas_resumo = list(dict.fromkeys(r for r in rotas_resumo if r and r.casefold() not in {"nan", "none"}))
linhas_resumo_exportacao.append({
    "Filtro": "Rotas das programações e rotas manuais",
    "Valor selecionado": ", ".join(rotas_resumo) if rotas_resumo else "Todas / nenhuma rota específica",
})
if "produtos_sel" in globals():
    linhas_resumo_exportacao.append({
        "Filtro": "Produtos",
        "Valor selecionado": _texto_resumo_exportacao(produtos_sel),
    })
if "tipos_producao_global" in globals():
    linhas_resumo_exportacao.append({
        "Filtro": "Tipos de produção",
        "Valor selecionado": _texto_resumo_exportacao(tipos_producao_global),
    })

# Exibe também os pedidos acrescentados manualmente à base exportada.
pedidos_manuais_resumo = globals().get("pedidos_manuais", []) or []
if pedidos_manuais_resumo:
    linhas_resumo_exportacao.append({
        "Filtro": "Pedidos incluídos manualmente",
        "Valor selecionado": _texto_resumo_exportacao(pedidos_manuais_resumo),
    })

# Registra as exclusões manuais no resumo do relatório.
_pedidos_excluidos_resumo = globals().get("pedidos_excluidos", []) or []
if _pedidos_excluidos_resumo:
    linhas_resumo_exportacao.append({
        "Filtro": "Pedidos excluídos manualmente",
        "Valor selecionado": _texto_resumo_exportacao(_pedidos_excluidos_resumo),
    })
_rotas_excluidas_resumo = globals().get("rotas_excluidas", []) or []
if _rotas_excluidas_resumo:
    linhas_resumo_exportacao.append({
        "Filtro": "Rotas excluídas manualmente",
        "Valor selecionado": _texto_resumo_exportacao(_rotas_excluidas_resumo),
    })

# Inclui outros filtros relevantes da sessão, evitando dados técnicos e duplicações.
palavras_filtro_resumo = (
    "filtro", "produto", "tipo", "status", "previs", "data", "cliente",
    "pedido", "busca", "selecion", "periodo", "período", "rota", "pc", "dia"
)
chaves_ja_exibidas = {
    "rotas_sel", "pcs_sel", "produtos_sel", "tipos_producao_global",
    "pedidos_excluidos", "rotas_excluidas",
    "periodo_programacao_inicio", "periodo_programacao_fim", "dias_programacao_carga",
    "material_chapa_selecionado", "material_chapa", "mostrar_base_filtrada"
}
for chave, valor in st.session_state.items():
    chave_texto = str(chave)
    chave_lower = chave_texto.lower()
    if (
        chave_lower in chaves_ja_exibidas
        or chave_lower == "_assinatura_periodo_principal_rotas_manuais"
        or chave_lower in {"dimensoes_pecas", "dimensoes_pecas_manuais"}
        or "material_chapa" in chave_lower
    ):
        continue
    if not any(palavra in chave_lower for palavra in palavras_filtro_resumo):
        continue
    if chave_lower.startswith(("mostrar_", "download_")) or isinstance(valor, bool):
        continue
    if isinstance(valor, (list, tuple, set)) and not valor:
        continue
    # As datas e os dias já aparecem no início, em formato amigável.
    if chave_lower in {"periodo_programacao_inicio", "periodo_programacao_fim", "dias_programacao_carga", "data inicial", "data final", "start_date", "end_date"}:
        continue

    # Exibe o período das rotas manuais no padrão brasileiro, assim como
    # as demais datas do resumo da exportação.
    if chave_lower in {"periodo_rotas_manuais_inicio", "periodo_rotas_manuais_fim"}:
        valor_resumo = _formatar_data_resumo(valor)
    else:
        valor_resumo = _texto_resumo_exportacao(valor)

    linhas_resumo_exportacao.append({
        "Filtro": chave_texto.replace("_", " ").strip().title(),
        "Valor selecionado": valor_resumo,
    })

resumo_filtros_exportacao = pd.DataFrame(
    linhas_resumo_exportacao,
    columns=["Filtro", "Valor selecionado"]
)

# Mantém o início do período das rotas manuais antes do fim no resumo.
_pos_inicio_rotas = resumo_filtros_exportacao.index[
    resumo_filtros_exportacao["Filtro"].eq("Periodo Rotas Manuais Inicio")
].tolist()
_pos_fim_rotas = resumo_filtros_exportacao.index[
    resumo_filtros_exportacao["Filtro"].eq("Periodo Rotas Manuais Fim")
].tolist()
if _pos_inicio_rotas and _pos_fim_rotas and _pos_inicio_rotas[0] > _pos_fim_rotas[0]:
    _ordem_resumo = list(resumo_filtros_exportacao.index)
    _ordem_resumo.remove(_pos_inicio_rotas[0])
    _ordem_resumo.insert(_ordem_resumo.index(_pos_fim_rotas[0]), _pos_inicio_rotas[0])
    resumo_filtros_exportacao = resumo_filtros_exportacao.loc[_ordem_resumo].reset_index(drop=True)

st.markdown("---")
st.subheader("🧾 Resumo dos filtros aplicados na exportação")
st.caption("O resumo abaixo identifica os filtros usados na base exportada, incluindo PCs e rotas.")
if resumo_filtros_exportacao.empty:
    st.info("Nenhum filtro específico selecionado. A exportação considera os dados exibidos na tela.")
else:
    # Renderiza o resumo como HTML no próprio aplicativo para permitir quebra
    # automática de linhas em listas longas de PCs e rotas (st.dataframe não
    # quebra o texto de forma consistente em todas as versões do Streamlit).
    _resumo_html_app = resumo_filtros_exportacao.copy()
    _resumo_html_app = _resumo_html_app.fillna("")
    _linhas_html_app = []
    for _, _linha_resumo_app in _resumo_html_app.iterrows():
        _filtro_html_app = html.escape(str(_linha_resumo_app["Filtro"]))
        _valor_html_app = html.escape(str(_linha_resumo_app["Valor selecionado"]))
        _linhas_html_app.append(
            f"<tr><td class='resumo-filtro-label'>{_filtro_html_app}</td>"
            f"<td class='resumo-filtro-valor'>{_valor_html_app}</td></tr>"
        )
    _tabela_resumo_html_app = (
        "<style>"
        ".resumo-filtros-wrap{width:100%;overflow-x:hidden;margin-bottom:1rem;}"
        ".resumo-filtros-table{width:100%;border-collapse:collapse;table-layout:fixed;"
        "font-size:14px;color:#253449;}"
        ".resumo-filtros-table th,.resumo-filtros-table td{border:1px solid #d7e0ea;"
        "padding:9px 11px;text-align:center!important;vertical-align:middle;white-space:normal!important;"
        "overflow-wrap:anywhere!important;word-break:break-word!important;word-wrap:break-word;}"
        ".resumo-filtros-table th{background:#eef4fa;color:#12345a;font-weight:700;}"
        ".resumo-filtros-table td{font-weight:400!important;}"
        ".resumo-filtros-table th:first-child,.resumo-filtro-label{width:34%;}"
        ".resumo-filtro-valor{width:66%;text-align:center!important;}"
        ".resumo-filtros-table tbody tr:nth-child(even){background:#fafbfd;}"
        "</style><div class='resumo-filtros-wrap'><table class='resumo-filtros-table'>"
        "<thead><tr><th>Filtro</th><th>Valor selecionado</th></tr></thead><tbody>"
        + "".join(_linhas_html_app) + "</tbody></table></div>"
    )
    st.markdown(_tabela_resumo_html_app, unsafe_allow_html=True)


# ===================================
# DOWNLOAD DE TODAS AS TABELAS
# ===================================
# Gera um único arquivo Excel com abas separadas para as tabelas calculadas
# no aplicativo, preservando os filtros que já foram aplicados em df_final.
def _assinatura_tabela_exportacao(dataframe):
    """Cria uma assinatura estável para evitar exportar a mesma tabela duas vezes."""
    try:
        conteudo = pd.util.hash_pandas_object(dataframe, index=True).values.tobytes()
        metadados = repr((tuple(map(str, dataframe.columns)), tuple(map(str, dataframe.dtypes)), dataframe.shape)).encode("utf-8")
        return hashlib.sha256(metadados + conteudo).hexdigest()
    except Exception:
        return hashlib.sha256(dataframe.to_csv(index=True).encode("utf-8")).hexdigest()


def _montar_excel_todas_tabelas():
    saida = BytesIO()
    tabelas_disponiveis = {}
    assinaturas_tabelas = set()

    # Somente tabelas de análise exibidas no aplicativo; não exporta a base bruta filtrada.
    candidatos_tabelas = [
        ("Tabela por Produto", "tabela_produto"),
        ("Rota X Produto", "tabela_rota_produto_exportacao"),
        ("PC X Produto", "tabela_pc_produto_exibicao"),
        ("Tipo Producao X Produto", "tabela_tipo_produto"),
        ("Detalhamento", "df_detalhe"),
        ("Resumo dos Filtros", "resumo_filtros_exportacao"),
    ]

    for nome_aba, nome_variavel in candidatos_tabelas:
        dataframe = globals().get(nome_variavel)
        if isinstance(dataframe, pd.DataFrame) and not dataframe.empty:
            assinatura = _assinatura_tabela_exportacao(dataframe)
            if assinatura not in assinaturas_tabelas:
                tabelas_disponiveis[nome_aba] = dataframe.copy()
                assinaturas_tabelas.add(assinatura)

    # Inclui outras tabelas calculadas que existam nesta execução, sem duplicar
    # as tabelas principais listadas acima.
    nomes_ja_incluidos = {nome_variavel for _, nome_variavel in candidatos_tabelas}
    for nome_variavel, dataframe in list(globals().items()):
        if (
            nome_variavel.startswith("tabela_")
            and nome_variavel not in nomes_ja_incluidos
            and isinstance(dataframe, pd.DataFrame)
            and not dataframe.empty
        ):
            assinatura = _assinatura_tabela_exportacao(dataframe)
            if assinatura in assinaturas_tabelas:
                continue
            nome_aba = nome_variavel.replace("tabela_", "").replace("_", " ").title()
            tabelas_disponiveis[nome_aba[:31]] = dataframe.copy()
            assinaturas_tabelas.add(assinatura)

    with pd.ExcelWriter(saida, engine="openpyxl") as writer:
        if not tabelas_disponiveis:
            pd.DataFrame({"Aviso": ["Nenhuma tabela disponível para exportação."]}).to_excel(
                writer, sheet_name="Aviso", index=False
            )
        else:
            nomes_usados = set()
            for nome_aba, dataframe in tabelas_disponiveis.items():
                nome_seguro = nome_aba[:31]
                base_nome = nome_seguro
                contador = 2
                while nome_seguro in nomes_usados:
                    sufixo = f"_{contador}"
                    nome_seguro = base_nome[:31-len(sufixo)] + sufixo
                    contador += 1
                nomes_usados.add(nome_seguro)
                dataframe.to_excel(writer, sheet_name=nome_seguro, index=True if nome_aba == "Rota X Produto" else False)

            # Formatação simples para facilitar leitura das planilhas exportadas.
            from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
            from openpyxl.utils import get_column_letter
            preenchimento = PatternFill("solid", fgColor="D9E2F3")
            preenchimento_total = PatternFill("solid", fgColor="EDEDED")
            borda = Side(style="thin", color="D9D9D9")
            for planilha in writer.book.worksheets:
                planilha.freeze_panes = "A2"
                planilha.auto_filter.ref = planilha.dimensions
                for celula in planilha[1]:
                    celula.font = Font(bold=True)
                    celula.fill = preenchimento
                    celula.alignment = Alignment(horizontal="center", vertical="center")
                    celula.border = Border(left=borda, right=borda, top=borda, bottom=borda)
                for coluna_idx in range(1, planilha.max_column + 1):
                    valores = [len(str(planilha.cell(linha, coluna_idx).value or "")) for linha in range(1, planilha.max_row + 1)]
                    planilha.column_dimensions[get_column_letter(coluna_idx)].width = min(max(max(valores, default=10) + 2, 12), 32)
                for linha in planilha.iter_rows(min_row=2):
                    if any(str(c.value).strip().upper() == "TOTAL GERAL" for c in linha if c.value is not None):
                        for celula in linha:
                            celula.font = Font(bold=True)
                            celula.fill = preenchimento_total
                            celula.border = Border(left=borda, right=borda, top=borda, bottom=borda)
    return saida.getvalue()


excel_todas_tabelas = _montar_excel_todas_tabelas()
st.download_button(
    label="📥 Baixar TODAS as tabelas (Excel)",
    data=excel_todas_tabelas,
    file_name="todas_as_tabelas_filtradas.xlsx",
    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    key="download_todas_as_tabelas",
    help="Baixa as tabelas disponíveis em abas separadas, respeitando os filtros aplicados."
)


# ===================================
# RELATÓRIO PARA IMPRESSÃO - PEÇAS FILTRADAS
# ===================================
# Relatório independente, baseado na seleção final df_final.
def _coluna_relatorio_pecas(dataframe, candidatos):
    mapa = {str(c).strip().casefold(): c for c in dataframe.columns}
    for candidato in candidatos:
        if candidato.strip().casefold() in mapa:
            return mapa[candidato.strip().casefold()]
    return None

_colunas_relatorio_pecas = [
    ("Pedido", _coluna_relatorio_pecas(df_final, ["Pedido", "Nº Pedido", "Numero do Pedido", "Número do Pedido"])),
    ("Cliente", _coluna_relatorio_pecas(df_final, ["Cliente", "Nome do Cliente"])),
    ("Produto", _coluna_relatorio_pecas(df_final, ["Produto"])),
    ("Tipo de produção", coluna_tipo_dados if coluna_tipo_dados is not None and coluna_tipo_dados in df_final.columns else _coluna_relatorio_pecas(df_final, ["Tipo de produção", "Tipo de producao"])),
    ("Largura (mm)", _coluna_relatorio_pecas(df_final, ["Largura", "Largura (mm)"])),
    ("Altura (mm)", _coluna_relatorio_pecas(df_final, ["Altura", "Altura (mm)"])),
    ("Rota", _coluna_relatorio_pecas(df_final, ["Rota"])),
    ("Peso", _coluna_relatorio_pecas(df_final, ["Peso"])),
    ("m²", _coluna_relatorio_pecas(df_final, ["M2 Vendido", "M²", "m2", "Área", "Area"])),
    ("Previsão", _coluna_relatorio_pecas(df_final, ["Previsão", "Previsao"])),
]
_df_relatorio_pecas = pd.DataFrame(index=df_final.index)
_colunas_relatorio_ausentes = []
for _rotulo_relatorio, _coluna_origem_relatorio in _colunas_relatorio_pecas:
    if _coluna_origem_relatorio is not None and _coluna_origem_relatorio in df_final.columns:
        _df_relatorio_pecas[_rotulo_relatorio] = df_final[_coluna_origem_relatorio]
    else:
        _df_relatorio_pecas[_rotulo_relatorio] = ""
        _colunas_relatorio_ausentes.append(_rotulo_relatorio)

if "Previsão" in _df_relatorio_pecas.columns:
    _datas_relatorio = pd.to_datetime(_df_relatorio_pecas["Previsão"], errors="coerce")
    _df_relatorio_pecas["Previsão"] = _datas_relatorio.dt.strftime("%d/%m/%Y").fillna("")
for _col_num in ("Largura (mm)", "Altura (mm)", "Peso", "m²"):
    if _col_num in _df_relatorio_pecas.columns:
        _df_relatorio_pecas[_col_num] = pd.to_numeric(
            _df_relatorio_pecas[_col_num].astype("string").str.replace(",", ".", regex=False),
            errors="coerce"
        )

def _formatar_numero_relatorio(valor):
    if pd.isna(valor):
        return ""
    if float(valor).is_integer():
        return f"{int(valor):,}".replace(",", ".")
    return f"{valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".").rstrip("0").rstrip(",")

def _montar_relatorio_impressao_pecas():
    import html
    from datetime import datetime
    _peso_total_relatorio = pd.to_numeric(_df_relatorio_pecas["Peso"], errors="coerce").sum() if "Peso" in _df_relatorio_pecas else 0
    _metragem_total_relatorio = pd.to_numeric(_df_relatorio_pecas["m²"], errors="coerce").sum() if "m²" in _df_relatorio_pecas else 0
    _tabela_pecas_html = _df_relatorio_pecas.to_html(
        index=False, escape=True, border=0, classes="pecas-table", na_rep="",
        float_format=_formatar_numero_relatorio
    )
    _linha_totais = (
        '<tfoot><tr class="linha-totais"><th colspan="7">TOTAIS</th>'
        f'<th>{_formatar_numero_relatorio(_peso_total_relatorio)}</th>'
        f'<th>{_formatar_numero_relatorio(_metragem_total_relatorio)}</th>'
        '<th></th></tr></tfoot>'
    )
    _tabela_pecas_html = _tabela_pecas_html.replace("</table>", _linha_totais + "</table>")
    _gerado = datetime.now(ZoneInfo("America/Sao_Paulo")).strftime("%d/%m/%Y às %H:%M")
    return f'''<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Relatório de peças filtradas</title><style>
@page {{ size: landscape; margin: 10mm; }}
- {{ box-sizing:border-box; }}
body {{ font-family: Arial, Helvetica, sans-serif; color:#1f2937; margin:24px; font-size:15px; }}
h1 {{ color:#12345a; margin-bottom:6px; font-size:26px; }}
.meta {{ color:#64748b; margin-bottom:18px; font-size:14px; }}
.actions {{ margin:0 0 18px; }}
button {{ background:#12345a; color:#fff; border:0; border-radius:5px; padding:11px 17px; font-size:15px; font-weight:bold; cursor:pointer; }}
.table-wrap {{ width:100%; max-width:100%; overflow-x:auto; overflow-y:visible; }}
table {{ border-collapse:collapse; width:max-content; min-width:100%; max-width:none; table-layout:auto; font-size:15px; margin:0; }}
th {{ background:#eaf0f7; color:#12345a; font-weight:bold; }}
th,td {{ border:1px solid #cbd5e1; padding:9px 10px; text-align:center; vertical-align:middle; white-space:normal; overflow-wrap:anywhere; }}
tbody tr:nth-child(even) {{ background:#f8fafc; }}
.linha-totais th {{ background:#dce7f3; font-weight:bold; }}
.total {{ margin-top:14px; font-weight:bold; font-size:15px; }}
@media print {{
  body {{ margin:0; font-size:11px; }}
  h1 {{ font-size:21px; }}
  .meta {{ margin-bottom:8px; font-size:10px; }}
  .actions {{ display:none; }}
  .table-wrap {{ overflow:visible; width:100%; }}
  table {{ width:100%; min-width:0; max-width:100%; font-size:10.5px; table-layout:auto; }}
  th,td {{ padding:5px 6px; white-space:normal; overflow-wrap:anywhere; word-break:normal; }}
  thead {{ display:table-header-group; }}
  tfoot {{ display:table-footer-group; }}
  tr {{ break-inside:avoid; page-break-inside:avoid; }}
  .total {{ font-size:11px; }}
}}
</style></head><body>
<div class="actions"><button onclick="window.print()">Imprimir / Salvar como PDF</button></div>
<h1>Relatório de peças filtradas</h1><div class="meta">Gerado em {html.escape(_gerado)} | Total de peças: {len(_df_relatorio_pecas)}</div>
<div class="table-wrap">{_tabela_pecas_html}</div>
<div class="total">Total de peças: {len(_df_relatorio_pecas)} | Peso total: {_formatar_numero_relatorio(_peso_total_relatorio)} | Metragem total: {_formatar_numero_relatorio(_metragem_total_relatorio)} m²</div>
</body></html>'''

st.markdown("---")
st.subheader("🖨️ Relatório para impressão das peças filtradas")
st.caption(f"O relatório considera a seleção final atual: {len(_df_relatorio_pecas)} peças.")
if _colunas_relatorio_ausentes:
    st.warning(
        "Estas colunas não foram encontradas na base e aparecerão em branco no relatório: "
        + ", ".join(_colunas_relatorio_ausentes)
    )
st.download_button(
    label="🖨️ Gerar relatório de peças para impressão",
    data=_montar_relatorio_impressao_pecas().encode("utf-8"),
    file_name="relatorio_pecas_filtradas.html",
    mime="text/html",
    key="download_relatorio_pecas_impressao",
    help="Abra o arquivo baixado e use Imprimir / Salvar como PDF para imprimir ou gerar PDF."
)


# ===================================
# DOWNLOAD DO RELATÓRIO EM HTML
# ===================================
# Relatório independente, com aparência de sistema, mantendo as tabelas e filtros
# que já estão disponíveis nesta execução do aplicativo.

def _escapar_html_relatorio(texto):
    import html
    return html.escape(str(texto))


def _montar_relatorio_html():
    import html
    from datetime import datetime

    tabelas_relatorio = []
    assinaturas_relatorio = set()
    titulos_relatorio = set()
    candidatos_relatorio = [
        ("Tabela por Produto", "tabela_produto"),
        ("Rota X Produto", "tabela_rota_produto_exportacao"),
        ("PC X Produto", "tabela_pc_produto_exibicao"),
        ("Tipo de produção x Produto", "tabela_tipo_produto"),
        ("Detalhamento", "df_detalhe"),
    ]
    # Não reconsiderar no laço genérico as variáveis já listadas como tabelas principais.
    nomes_candidatos = {nome_variavel for _, nome_variavel in candidatos_relatorio}
    nomes_incluidos = set()

    def _assinatura_html_sem_indice(df):
        # Ignora o índice para reconhecer cópias da mesma tabela com índices diferentes.
        try:
            normalizado = df.reset_index(drop=True)
            return hashlib.sha256(normalizado.to_csv(index=False).encode("utf-8")).hexdigest()
        except Exception:
            return _assinatura_tabela_exportacao(df)

    for titulo, nome_variavel in candidatos_relatorio:
        if "material" in str(nome_variavel).casefold() or "material" in str(titulo).casefold():
            continue
        dataframe = globals().get(nome_variavel)
        if isinstance(dataframe, pd.DataFrame) and not dataframe.empty:
            assinatura = _assinatura_html_sem_indice(dataframe)
            titulo_normalizado = str(titulo).strip().casefold()
            if assinatura not in assinaturas_relatorio and titulo_normalizado not in titulos_relatorio:
                tabelas_relatorio.append((titulo, dataframe.copy()))
                nomes_incluidos.add(nome_variavel)
                assinaturas_relatorio.add(assinatura)
                titulos_relatorio.add(titulo_normalizado)

    # Exporta somente as tabelas canônicas listadas acima. O laço genérico que
    # percorria todas as variáveis globais iniciadas por "tabela_" incluía
    # cópias intermediárias criadas pelos filtros e acabava duplicando seções
    # no HTML. As tabelas principais já representam as visualizações finais.

    resumo_html = (
        resumo_filtros_exportacao.to_html(index=False, escape=True, border=0, classes="data-table summary-table")
        if isinstance(globals().get("resumo_filtros_exportacao"), pd.DataFrame)
        and not resumo_filtros_exportacao.empty
        else '<p class="muted">Nenhum filtro específico foi identificado.</p>'
    )

    secoes_tabelas = []
    for titulo, dataframe in tabelas_relatorio:
        usar_indice = titulo in ("Rota X Produto", "Tabela por Produto")
        classes_tabela = "data-table wide-table" if dataframe.shape[1] >= 10 else "data-table"
        formato_valor = lambda valor: f"{valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")

        # A tabela por produto pode conter muitas datas. Nesse caso, divide as
        # datas em blocos consecutivos apenas quando ultrapassarem o espaço
        # horizontal disponível, repetindo a coluna de identificação em cada bloco.
        tamanho_bloco = 25     
        if titulo == "Tabela por Produto" and dataframe.shape[1] > tamanho_bloco:
            blocos_html = []
            total_colunas = dataframe.shape[1]
            for inicio in range(0, total_colunas, tamanho_bloco):
                fim = min(inicio + tamanho_bloco, total_colunas)
                bloco = dataframe.iloc[:, inicio:fim]
                tabela_bloco = bloco.to_html(
                    index=True,
                    escape=True,
                    border=0,
                    classes=classes_tabela,
                    na_rep="",
                    float_format=formato_valor
                )
                if inicio:
                    rotulo = f'Datas — continuação ({inicio + 1} a {fim} de {total_colunas})'
                    blocos_html.append(f'<h3 class="table-continuation">{rotulo}</h3>')
                else:
                    rotulo = f'Datas 1 a {fim} de {total_colunas}'
                    blocos_html.append(f'<p class="table-block-label">{rotulo}</p>')
                blocos_html.append(f'<div class="table-wrap">{tabela_bloco}</div>')
            conteudo_secao = ''.join(blocos_html)
        else:
            tabela_html = dataframe.to_html(
                index=usar_indice,
                escape=True,
                border=0,
                classes=classes_tabela,
                na_rep="",
                float_format=formato_valor
            )
            conteudo_secao = f'<div class="table-wrap">{tabela_html}</div>'

        secoes_tabelas.append(
            f'<section class="table-section"><h2>{html.escape(titulo)}</h2>'
            f'{conteudo_secao}</section>'
        )

    data_geracao = datetime.now(ZoneInfo("America/Sao_Paulo")).strftime("%d/%m/%Y às %H:%M")
    conteudo_tabelas = "\n".join(secoes_tabelas) or '<p class="muted">Nenhuma tabela disponível para exibição.</p>'
    return f'''<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Pedidos em Aberto | Relatório Gerencial</title>
<style>
:root {{ --navy:#12345a; --blue:#1e5b91; --light:#eef4fa; --border:#d7e0ea; --text:#253449; }}
- {{ box-sizing:border-box; }}
body {{ margin:0; background:#f3f6fa; color:var(--text); font-family:Arial,Helvetica,sans-serif; }}
header {{ background:linear-gradient(120deg,var(--navy),var(--blue)); color:white; padding:30px 5%; }}
header h1 {{ margin:0 0 8px; font-size:30px; }} header p {{ margin:0; opacity:.9; font-size:16px; }}
main {{ max-width:1700px; margin:24px auto; padding:0 22px 40px; }}
.card,.table-section {{ background:white; border:1px solid var(--border); border-radius:12px; padding:24px; margin-bottom:22px; box-shadow:0 3px 12px rgba(18,52,90,.06); }}
h2 {{ color:var(--navy); margin:0 0 16px; font-size:22px; }}
.table-continuation {{ color:var(--blue); margin:16px 0 8px; font-size:16px; }}
.table-block-label {{ color:#64748b; margin:0 0 6px; font-size:13px; }}
.table-wrap {{ overflow-x:auto; overflow-y:visible; width:100%; max-width:100%; -webkit-overflow-scrolling:touch; border:1px solid var(--border); border-radius:6px; }}
/* Cada coluna fica justa ao maior conteúdo daquela coluna, sem esticar para preencher o contêiner. */
table.data-table {{ border-collapse:collapse; width:max-content; min-width:0; max-width:none; font-size:15px; table-layout:auto; }}
table.data-table th {{ background:var(--light); color:var(--navy); font-weight:700; text-align:center; white-space:nowrap; }}
table.data-table th,table.data-table td {{ border:1px solid var(--border); padding:8px 10px; text-align:center !important; vertical-align:middle; white-space:nowrap; width:auto; min-width:0; }}
table.data-table td:first-child {{ white-space:nowrap; max-width:none; overflow-wrap:normal; }}
/* Tabelas com muitas datas também preservam a largura natural de cada coluna. */
table.data-table.wide-table {{ width:max-content; min-width:0; max-width:none; table-layout:auto; font-size:12px; }}
table.data-table.wide-table th,table.data-table.wide-table td {{ min-width:0; padding:7px 6px; text-align:center !important; white-space:nowrap; }}
table.data-table.wide-table td:first-child {{ max-width:none; white-space:nowrap; overflow-wrap:normal; }}
/* O resumo dos filtros quebra textos longos sem ampliar excessivamente a página. */
table.summary-table {{ width:100%; min-width:0; max-width:100%; table-layout:fixed; white-space:normal; font-size:16px; }}
table.summary-table th,table.summary-table td {{ white-space:normal !important; overflow-wrap:anywhere !important; word-break:normal; }}
table.summary-table th:first-child,table.summary-table td:first-child {{ width:38%; }}
table.summary-table th:nth-child(2),table.summary-table td:nth-child(2) {{ width:62%; text-align:left; }}
table.data-table tbody tr:nth-child(even) {{ background:#fafbfd; }}
.muted {{ color:#64748b; font-size:14px; }} .actions {{ display:flex; justify-content:flex-end; margin-bottom:16px; }}
button {{ border:0; border-radius:8px; background:var(--navy); color:white; padding:12px 18px; font-size:15px; cursor:pointer; font-weight:bold; }}
footer {{ text-align:center; color:#64748b; font-size:13px; padding:18px; }}
@media print {{
  @page {{ size:landscape; margin:10mm; }}
  body {{ background:white; font-size:13px; }}
  header {{ padding:14px 18px; print-color-adjust:exact; -webkit-print-color-adjust:exact; }}
  header h1 {{ font-size:22px; }} header p {{ font-size:13px; }}
  main {{ max-width:none; margin:0; padding:8px 0; }}
  
  /* Cada seção de tabela começa em uma nova folha */
  .table-section {{ 
    page-break-before: always; 
    break-before: page; 
  }}

  .card,.table-section {{ box-shadow:none; border-radius:0; padding:12px; margin-bottom:12px; break-inside:auto; }}
  h2 {{ font-size:18px; margin-bottom:10px; }}
  .table-continuation {{ font-size:13px; margin:10px 0 5px; break-after:avoid; page-break-after:avoid; }}
  .table-block-label {{ font-size:11px; margin-bottom:4px; }}
  .actions {{ display:none; }}
  .table-wrap {{ overflow:visible; width:100%; border:0; }}
  
  /* Fontes maiores para aproveitar a folha inteira */
  table.data-table {{ width:100%; min-width:0; max-width:100%; font-size:13px; table-layout:auto; }}
  table.data-table th,table.data-table td {{ padding:7px 8px; text-align:center !important; white-space:nowrap; }}
  
  table.data-table.wide-table {{ width:100%; min-width:0; max-width:100%; table-layout:auto; font-size:10.5px; }}
  table.data-table.wide-table th,table.data-table.wide-table td {{ min-width:0; padding:5px 5px; text-align:center !important; white-space:nowrap; }}
  
  table.summary-table {{ font-size:13px; }}
  table.data-table thead {{ display:table-header-group; }}
  table.data-table tr {{ break-inside:avoid; page-break-inside:avoid; }}
  footer {{ font-size:11px; padding:8px; }}
}}
</style>
</head>
<body>
<header><h1>Pedidos em Aberto</h1><p>Relatório gerencial de tabelas e filtros aplicados</p></header>
<main>
<div class="actions"><button onclick="window.print()">Imprimir / Salvar como PDF</button></div>
<section class="card"><h2>Resumo dos filtros aplicados na exportação</h2><p class="muted">Gerado em {html.escape(data_geracao)}. Os valores abaixo representam o resumo registrado pelo aplicativo.</p>{resumo_html}</section>
{conteudo_tabelas}
</main>
<footer>Pedidos em Aberto — Relatório gerado pelo aplicativo.</footer>
</body></html>'''


relatorio_html = _montar_relatorio_html()
st.download_button(
    label="🖥️ Baixar relatório em HTML",
    data=relatorio_html.encode("utf-8"),
    file_name="relatorio_pedidos_em_aberto.html",
    mime="text/html",
    key="download_relatorio_html",
    help="Baixa um relatório com aparência de sistema, incluindo o resumo dos filtros e as tabelas disponíveis."

)

