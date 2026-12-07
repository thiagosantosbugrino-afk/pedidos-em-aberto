"""Análise rápida e opcional de medidas alternativas de chapas."""
import re
from otimizador import _otimizar_tentativa


def _dimensoes_do_codigo(codigo_chapa):
    texto = str(codigo_chapa).upper().strip()
    grupos_x = re.findall(r"(\d{4})\s*X\s*(\d{4})", texto)
    if grupos_x:
        w, h = map(int, grupos_x[-1])
        return (w, h) if w > 0 and h > 0 else None
    digitos = "".join(re.findall(r"\d", texto))
    if len(digitos) < 8:
        return None
    w, h = int(digitos[-8:-4]), int(digitos[-4:])
    return (w, h) if w > 0 and h > 0 else None


def analisar_medidas_alternativas(lista_pecas, configuracao_chapas,
                                  equivalencias, obter_chapa_material):
    """Uma tentativa rápida por dimensão; não altera o otimizador principal."""
    por_material = {}
    for peca in lista_pecas:
        por_material.setdefault(str(peca.codigo), []).append(peca)

    saida = []
    for material in sorted(por_material):
        pecas = por_material[material]
        atual_w, atual_h = obter_chapa_material(material, configuracao_chapas)
        candidatos = {(int(round(atual_w)), int(round(atual_h)))}

        for codigo, equivalente in equivalencias.items():
            if str(equivalente).strip().upper() == material.upper():
                dimensoes = _dimensoes_do_codigo(codigo)
                if dimensoes:
                    candidatos.add(dimensoes)

        validos = []
        for largura, altura in sorted(candidatos):
            chapas = _otimizar_tentativa(
                pecas, float(largura), float(altura),
                ordem="area", estrategia="bssf", seed=0
            )
            colocadas = sum(len(c.pecas) for c in (chapas or []))
            if colocadas != len(pecas) or not chapas:
                continue

            area_total = sum(float(c.area_total) for c in chapas)
            area_utilizada = sum(float(c.area_utilizada) for c in chapas)
            desperdicio = max(0.0, area_total - area_utilizada)
            aproveitamento = area_utilizada / area_total * 100.0 if area_total else 0.0
            percentual = desperdicio / area_total * 100.0 if area_total else 0.0

            validos.append((
                (desperdicio, -aproveitamento, len(chapas)),
                {
                    "Material": material,
                    "Medida da chapa (mm)": f"{largura} × {altura}",
                    "Quantidade de chapas": len(chapas),
                    "Desperdício (m²)": round(desperdicio / 1_000_000, 3),
                    "Desperdício (%)": round(percentual, 2),
                }
            ))

        if validos:
            validos.sort(key=lambda item: item[0])
            saida.append(validos[0][1])
        else:
            saida.append({
                "Material": material,
                "Medida da chapa (mm)": "Sem medida viável",
                "Quantidade de chapas": "—",
                "Desperdício (m²)": "—",
                "Desperdício (%)": "—",
            })
    return saida


