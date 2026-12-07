"""Análise isolada de medidas alternativas de chapas.

Este módulo não altera o cadastro de chapas nem o fluxo da otimização normal.
"""

import re

from otimizador import otimizar_material


def _dimensoes_do_codigo(codigo_chapa):
    """Extrai os dois últimos grupos de quatro dígitos do código.

    Exemplos:
      ACD0632102200 -> 3210 x 2200
      CNI032200X1600 -> 2200 x 1600
      LMINC0832102000VMT -> 3210 x 2000

    Códigos sem duas dimensões explícitas são ignorados.
    """
    digitos = "".join(re.findall(r"\d", str(codigo_chapa)))
    if len(digitos) < 8:
        return None

    ultimos = digitos[-8:]
    largura = int(ultimos[:4])
    altura = int(ultimos[4:])

    if largura <= 0 or altura <= 0:
        return None

    return largura, altura


def _contar_pecas_colocadas(chapas):
    return sum(len(getattr(chapa, "pecas", [])) for chapa in (chapas or []))


def _avaliar_solucao(chapas, total_pecas):
    """Retorna métricas somente se todas as peças tiverem sido colocadas."""
    colocadas = _contar_pecas_colocadas(chapas)
    if colocadas != total_pecas or not chapas:
        return None

    area_total = sum(float(chapa.area_total) for chapa in chapas)
    area_utilizada = sum(float(chapa.area_utilizada) for chapa in chapas)
    desperdicio = sum(float(chapa.desperdicio) for chapa in chapas)
    aproveitamento = (area_utilizada / area_total * 100.0) if area_total else 0.0

    return {
        "Qtd. chapas": len(chapas),
        "Área total (m²)": area_total / 1_000_000,
        "Área utilizada (m²)": area_utilizada / 1_000_000,
        "Desperdício (m²)": desperdicio / 1_000_000,
        "Aproveitamento (%)": aproveitamento,
        "Peças colocadas": colocadas,
    }


def analisar_medidas_alternativas(
    lista_pecas,
    configuracao_chapas,
    equivalencias,
    obter_chapa_material,
):
    """Compara a medida atual com medidas do EQUIVALENCIAS por material.

    Cada candidato é executado pelo mesmo motor `otimizar_material` usado
    pela otimização principal. Soluções incompletas são descartadas.
    """
    pecas_por_material = {}
    for peca in lista_pecas:
        pecas_por_material.setdefault(str(peca.codigo), []).append(peca)

    linhas = []

    for material in sorted(pecas_por_material):
        pecas = pecas_por_material[material]
        total_pecas = len(pecas)

        largura_atual, altura_atual = obter_chapa_material(
            material, configuracao_chapas
        )

        candidatos = {
            (int(round(largura_atual)), int(round(altura_atual))): "CHAPA ATUAL"
        }

        for codigo_chapa, material_equivalente in equivalencias.items():
            if str(material_equivalente).strip().upper() != material.strip().upper():
                continue
            dimensoes = _dimensoes_do_codigo(codigo_chapa)
            if dimensoes is not None:
                candidatos.setdefault(dimensoes, str(codigo_chapa))

        resultados_validos = []

        for (largura, altura), codigo_origem in candidatos.items():
            # O otimizador recebe exatamente os mesmos objetos Peca usados
            # na otimização principal, preservando medidas e metadados.
            chapas = otimizar_material(
                material,
                pecas,
                float(largura),
                float(altura),
            )
            metricas = _avaliar_solucao(chapas, total_pecas)
            if metricas is None:
                continue

            resultados_validos.append({
                "Material": material,
                "Medida da chapa (mm)": f"{largura} × {altura}",
                "Código da medida": codigo_origem,
                **metricas,
                "_criterio": (
                    metricas["Desperdício (m²)"],
                    -metricas["Aproveitamento (%)"],
                    metricas["Qtd. chapas"],
                ),
            })

        if not resultados_validos:
            linhas.append({
                "Material": material,
                "Medida da chapa (mm)": "—",
                "Código da medida": "—",
                "Status": "Nenhuma medida encaixou todas as peças",
                "Peças colocadas": 0,
                "Total de peças": total_pecas,
            })
            continue

        resultados_validos.sort(key=lambda item: item["_criterio"])
        melhor = resultados_validos[0]

        # Apresenta a melhor alternativa para cada material. A comparação
        # considera apenas soluções completas, priorizando menor desperdício,
        # depois maior aproveitamento e, por fim, menos chapas.
        melhor.pop("_criterio", None)
        melhor["Status"] = (
            "Melhor medida encontrada" if melhor["Código da medida"] != "CHAPA ATUAL"
            else "Chapa atual é a melhor entre as medidas testadas"
        )
        melhor["Total de peças"] = total_pecas
        linhas.append(melhor)

    return linhas

