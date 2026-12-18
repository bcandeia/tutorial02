# coding=utf-8
"""
Planejamento de rotas de entrega — abordagem ArcGIS API for Python

Chama por código a mesma ferramenta do tutorial no-code (ArcGIS Online,
"Planejar Rotas"), com os mesmos dados e parâmetros nas três situações.

Consome créditos do ArcGIS Online (geocodificação e Planejar Rotas). Por padrão
o script só ESTIMA os créditos; para rodar de verdade, use --executar.

STATUS: executado com a conta do ArcGIS Online e as três situações. Resultados e
custo em créditos no README desta pasta; tabelas em saidas/.

Como usar (com o Python do ArcGIS Pro, que já traz a biblioteca arcgis; o caminho
do propy.bat muda conforme a instalação):
    propy.bat rotas_arcgis_api.py --pro --cenario 1               (estima, não executa)
    propy.bat rotas_arcgis_api.py --pro --cenario 1 --executar    (executa a situação 1)
    propy.bat rotas_arcgis_api.py --pro --executar                (as três situações)

Sem o Pro: pip install -r requirements.txt e python rotas_arcgis_api.py ...

    Opções:
      --pro              usa o login ativo no ArcGIS Pro (rode com o Python do Pro)
      --perfil NOME      usa um perfil salvo da API (login único, SSO)
      --regeocodificar   ignora as coordenadas já salvas e geocodifica de novo
      --hora HH:MM       troca o horário de partida da situação (teste de diagnóstico)
      --data AAAA-MM-DD  troca a data de partida (padrão 2025-05-26; teste de diagnóstico)
      --modo NOME        nome do modo de viagem (padrão "Driving Time"; teste de diagnóstico)
      --entregadores N   usa só estes entregadores, ex.: Marcone (teste de diagnóstico)
                         Com --hora ou --entregadores, os arquivos saem com sufixo
                         e não sobrescrevem os da situação.

    Sem --pro e sem --perfil, o script pede usuário e senha do ArcGIS Online.

Autora: @bcandeia
"""

from __future__ import annotations

import argparse
import json
import sys
import warnings
from pathlib import Path

import pandas as pd
from arcgis.features import FeatureCollection, FeatureSet
from arcgis.features.use_proximity import plan_routes
from arcgis.geocoding import batch_geocode
from arcgis.gis import GIS

# A biblioteca arcgis repete este aviso a cada requisição ao serviço de análise e encobre a saída.
warnings.filterwarnings("ignore", message="Unverified HTTPS request")

# ── Configuração (mesmos parâmetros do tutorial no-code e da abordagem 3) ─────

PASTA = Path(__file__).resolve().parent
DADOS = PASTA.parent / "dados"
SAIDAS = PASTA / "saidas"    # arquivos gerados (fora do git)

CD = (-8.269299354294933, -35.00251512698185)   # (latitude, longitude), marcado à mão no tutorial
MAX_PARADAS_POR_ROTA = 200
MODO_VIAGEM = "Driving Time"                    # "Tempo do percurso"
DATA_PARTIDA = (2025, 5, 26)
CENARIOS = {
    1: {"inicio": (9, 0),  "servico_min": 15, "tempo_max_min": 720},
    2: {"inicio": (15, 0), "servico_min": 15, "tempo_max_min": 360},
    3: {"inicio": (15, 0), "servico_min": 25, "tempo_max_min": 360},
}


# ── 1. Dados e geocodificação (World Geocoder da Esri) ────────────────────────

def ler_csv(arquivo: str) -> list[dict]:
    df = pd.read_csv(DADOS / arquivo, dtype=str, encoding="utf-8-sig", skipinitialspace=True)
    return df.apply(lambda coluna: coluna.str.strip()).to_dict("records")


def endereco_texto(p: dict) -> str:
    return f"{p['Logradouro']}, {p['Numero']} - {p['Bairro']}, {p['Cidade']}/{p['Estado']}"


def geocodificar(pontos: list[dict], regeocodificar: bool) -> list[dict]:
    """Acrescenta lat, lon e precisao a cada ponto. Guarda o resultado em cache
    para não gastar créditos de novo nas próximas execuções."""
    SAIDAS.mkdir(exist_ok=True)
    arquivo = SAIDAS / "coordenadas_geocodificadas.csv"
    textos = [endereco_texto(p) for p in pontos]

    if arquivo.exists() and not regeocodificar:
        cache = pd.read_csv(arquivo, dtype={"endereco": str, "precisao": str})
        if cache["endereco"].tolist() == textos:
            print(f"  Usando coordenadas salvas em {arquivo.name} (--regeocodificar para refazer)")
            for p, (_, linha) in zip(pontos, cache.iterrows()):
                p.update(lat=linha["lat"], lon=linha["lon"], precisao=linha["precisao"])
            return pontos

    print("  Geocodificando com o World Geocoder (consome créditos)...")
    # Mesmo mapeamento de campos do tutorial: Logradouro -> endereço, Numero -> endereço 2
    enderecos = [{"OBJECTID": i, "Address": p["Logradouro"], "Address2": p["Numero"],
                  "Neighborhood": p["Bairro"], "City": p["Cidade"], "Region": p["Estado"],
                  "CountryCode": "BRA"} for i, p in enumerate(pontos, start=1)]
    resposta = batch_geocode(enderecos, as_featureset=True)

    for posicao, f in enumerate(resposta.features):
        atributos = f.attributes
        p = pontos[int(atributos.get("ResultID", posicao + 1)) - 1]
        geom = f.geometry or {}
        if atributos.get("Status") != "U" and isinstance(geom.get("x"), (int, float)):
            p.update(lat=geom["y"], lon=geom["x"], precisao=atributos.get("Addr_type"))
        else:
            p.update(lat=None, lon=None, precisao="nao_encontrado")

    nao_achados = [textos[i] for i, p in enumerate(pontos) if p.get("lat") is None]
    if nao_achados:
        sys.exit("Endereços não geocodificados:\n  " + "\n  ".join(nao_achados))

    pd.DataFrame({"endereco": textos, "lat": [p["lat"] for p in pontos],
                  "lon": [p["lon"] for p in pontos],
                  "precisao": [p["precisao"] for p in pontos]}).to_csv(arquivo, index=False)
    return pontos


# ── 2. Camadas de entrada do Planejar Rotas ───────────────────────────────────

def camada(pontos: list[dict], campos: list[str]) -> FeatureCollection:
    """Pontos (com lat e lon) viram uma FeatureCollection em memória: nada é
    publicado na sua conta."""
    fset = FeatureSet.from_dict({
        "geometryType": "esriGeometryPoint",
        "spatialReference": {"wkid": 4326},
        "fields": [{"name": "ObjectID", "type": "esriFieldTypeOID", "alias": "ObjectID"}]
                  + [{"name": c, "type": "esriFieldTypeString", "alias": c, "length": 255} for c in campos],
        "features": [
            {"geometry": {"x": p["lon"], "y": p["lat"], "spatialReference": {"wkid": 4326}},
             "attributes": {"ObjectID": i, **{c: p[c] for c in campos}}}
            for i, p in enumerate(pontos, start=1)
        ],
    })
    return FeatureCollection.from_featureset(fset)


# ── 3. Rodar as situações ─────────────────────────────────────────────────────

def tabela(colecao) -> pd.DataFrame:
    return pd.DataFrame([f.attributes for f in colecao.query().features])


def resumo(rotas: pd.DataFrame) -> pd.DataFrame:
    """Mesmas colunas do resumo da abordagem 3, só com as rotas usadas."""
    usadas = rotas[rotas["StopCount"] > 0]
    linhas = pd.DataFrame({
        "rota": usadas["OBJECTID"],
        "entregador": usadas["RouteName"],
        "paradas": usadas["StopCount"],
        "viagem_min": usadas["TotalTravelTime"].round(1),
        "servico_min": usadas["TotalStopServiceTime"],
        "total_min": usadas["TotalTime"].round(1),
        "inicio": pd.to_datetime(usadas["StartTime"], unit="ms").dt.strftime("%H:%M"),
        "fim": pd.to_datetime(usadas["EndTime"], unit="ms").dt.strftime("%H:%M"),
        "distancia_km": usadas["Total_Kilometers"].round(2),
    })
    total = pd.DataFrame([{
        "rota": "total", "entregador": "", "paradas": linhas["paradas"].sum(),
        "viagem_min": round(linhas["viagem_min"].sum(), 1), "servico_min": linhas["servico_min"].sum(),
        "total_min": round(linhas["total_min"].sum(), 1), "distancia_km": round(linhas["distancia_km"].sum(), 2)}])
    return pd.concat([linhas, total], ignore_index=True)


def geojson(colecao) -> str:
    """Rotas com geometria (as sem paradas não têm) em GeoJSON, coordenadas em lon/lat."""
    feicoes = []
    for f in colecao.query().features:
        if f.geometry and "paths" in f.geometry:
            feicoes.append({
                "type": "Feature",
                "geometry": {"type": "MultiLineString",
                             "coordinates": [[v[:2] for v in caminho] for caminho in f.geometry["paths"]]},
                "properties": f.attributes,
            })
    return json.dumps({"type": "FeatureCollection", "features": feicoes}, ensure_ascii=False, default=str)


def rodar_cenario(numero, gis, paradas, inicio, fim, executar, hora=None, sufixo="", data=None,
                  modo=MODO_VIAGEM):
    """hora=(h, m) troca o horário de partida da situação; `fim` já vem filtrado pelos
    entregadores escolhidos. Com hora ou entregadores alterados, os arquivos ganham
    um sufixo e não sobrescrevem os da situação original (são testes de diagnóstico)."""
    cenario = CENARIOS[numero]
    h, m = hora or cenario["inicio"]
    data = data or DATA_PARTIDA
    print(f"\n── Situação {numero}: início {data[2]:02d}/{data[1]:02d}/{data[0]} {h:02d}:{m:02d}, "
          f"{cenario['servico_min']} min/parada, "
          f"máx. {cenario['tempo_max_min']} min/veículo, entregadores: "
          f"{', '.join(r['Name'] for r in fim)}")

    resultado = plan_routes(
        stops_layer=paradas,
        route_count=len(fim),
        max_stops_per_route=MAX_PARADAS_POR_ROTA,
        # O serviço lê o horário como relógio local do ponto de partida; em UTC, o valor enviado
        # é exatamente o que se quer (09:00 vira 09:00 em Pernambuco, sem deslocamento de fuso).
        route_start_time=pd.Timestamp(*data, h, m, tz="UTC").to_pydatetime(),
        start_layer=inicio,
        return_to_start=False,
        end_layer=camada(fim, ["Name", "ID"]),
        end_layer_route_id_field="Name",
        travel_mode=modo,
        stop_service_time=cenario["servico_min"],
        max_route_time=cenario["tempo_max_min"],
        context={"outSR": {"wkid": 4326}},
        gis=gis,
        estimate=not executar,
    )

    if not executar:
        print(f"  Créditos estimados: {getattr(resultado, 'cost', resultado)} "
              f"(máximo: {getattr(resultado, 'maximum_cost', 'n/d')})")
        return

    SAIDAS.mkdir(exist_ok=True)
    print(f"  Camadas devolvidas: {list(resultado)}")
    rotas = tabela(resultado["routes_layer"])
    paradas_atribuidas = tabela(resultado["assigned_stops_layer"])
    # o serviço só devolve esta camada quando alguma parada fica sem rota
    nao_atribuidas = (tabela(resultado["unassigned_stops_layer"])
                      if "unassigned_stops_layer" in resultado else pd.DataFrame())

    rotas.to_csv(SAIDAS / f"situacao{numero}{sufixo}_rotas.csv", index=False, encoding="utf-8-sig")
    paradas_atribuidas.to_csv(SAIDAS / f"situacao{numero}{sufixo}_paradas.csv", index=False,
                              encoding="utf-8-sig")
    nao_atribuidas.to_csv(SAIDAS / f"situacao{numero}{sufixo}_nao_atribuidas.csv", index=False,
                          encoding="utf-8-sig")
    resumo_rotas = resumo(rotas)
    resumo_rotas.to_csv(SAIDAS / f"resumo_situacao{numero}{sufixo}.csv", index=False,
                        encoding="utf-8-sig")
    try:
        (SAIDAS / f"situacao{numero}{sufixo}_rotas.geojson").write_text(
            geojson(resultado["routes_layer"]), encoding="utf-8")
    except Exception as erro:
        print(f"  Aviso: GeoJSON não gerado ({erro}). As tabelas CSV foram salvas.")

    print(resumo_rotas.to_string(index=False))
    print(f"  Rotas usadas: {int((rotas['StopCount'] > 0).sum())} de {len(rotas)}; "
          f"{len(nao_atribuidas)} parada(s) não atribuída(s). Arquivos em {SAIDAS}")


def conectar(perfil: str | None, usar_pro: bool) -> GIS:
    if usar_pro:
        return GIS("pro")    # conta ativa no ArcGIS Pro; precisa do arcpy (Python do Pro)
    if perfil:
        return GIS(profile=perfil)
    usuario = input("Usuário do ArcGIS Online: ").strip()
    return GIS("https://www.arcgis.com", usuario)    # a senha é pedida em seguida, sem ficar no código


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description="Rotas de entrega com a ArcGIS API for Python.")
    ap.add_argument("--cenario", type=int, choices=sorted(CENARIOS),
                    help="situação do artigo (1, 2 ou 3); sem a opção, roda as três")
    ap.add_argument("--executar", action="store_true",
                    help="executa de verdade (consome créditos); sem a opção, só estima")
    ap.add_argument("--regeocodificar", action="store_true",
                    help="ignora as coordenadas salvas e geocodifica de novo")
    ap.add_argument("--pro", action="store_true",
                    help="usa o login ativo no ArcGIS Pro, no lugar de usuário e senha")
    ap.add_argument("--perfil", help="perfil salvo da API Python, no lugar de usuário e senha")
    ap.add_argument("--hora", metavar="HH:MM",
                    help="troca o horário de partida da situação (teste de diagnóstico)")
    ap.add_argument("--data", metavar="AAAA-MM-DD",
                    help="troca a data de partida (teste de diagnóstico; padrão 2025-05-26)")
    ap.add_argument("--modo", metavar="NOME",
                    help=f"nome do modo de viagem (padrão '{MODO_VIAGEM}'; na conta em português "
                         "o modo se chama 'Tempo do Percurso'; teste de diagnóstico)")
    ap.add_argument("--entregadores", metavar="NOME[,NOME]",
                    help="usa só estes entregadores, ex.: Marcone (teste de diagnóstico)")
    args = ap.parse_args(argv)

    print("1/3 Conectando ao ArcGIS Online...")
    gis = conectar(args.perfil, args.pro)
    print(f"  Conectada como: {gis.users.me.username if gis.users.me else 'anônimo'}")

    print("2/3 Carregando e geocodificando os endereços...")
    destinos = ler_csv("destinos.csv")
    residencias = ler_csv("residencias.csv")
    pontos = geocodificar(destinos + residencias, args.regeocodificar)
    destinos, residencias = pontos[:len(destinos)], pontos[len(destinos):]
    print("  Precisão:", pd.Series([p["precisao"] for p in pontos]).value_counts().to_dict())

    for p in destinos:
        p["Name"] = f"Destino {p['ID']}"
        p["Endereco"] = endereco_texto(p)
    for p in residencias:
        p["Name"] = p["Nome"]

    paradas = camada(destinos, ["Name", "ID", "Endereco"])
    inicio = camada([{"lat": CD[0], "lon": CD[1], "Name": "CD do Mercado Livre"}], ["Name"])

    hora, sufixo, fim, data = None, "", residencias, None
    if args.data:
        try:
            data = tuple(int(x) for x in args.data.split("-"))
            pd.Timestamp(*data)
        except (TypeError, ValueError):
            sys.exit("--data deve estar no formato AAAA-MM-DD, ex.: 2026-12-21")
        sufixo += f"_d{args.data}"
    modo = MODO_VIAGEM
    if args.modo:
        modo = args.modo
        sufixo += "_modo-" + args.modo.replace(" ", "")
    if args.hora:
        h, m = map(int, args.hora.split(":"))
        hora = (h, m)
        sufixo += f"_h{h:02d}{m:02d}"
    if args.entregadores:
        nomes = [n.strip() for n in args.entregadores.split(",")]
        fim = [r for r in residencias if r["Name"] in nomes]
        if len(fim) != len(nomes):
            sys.exit(f"Entregador(es) não encontrado(s). Disponíveis: "
                     f"{', '.join(r['Name'] for r in residencias)}")
        sufixo += "_so-" + "-".join(nomes)

    print("3/3 Planejar Rotas" + ("" if args.executar else " (somente estimativa de créditos)"))
    for numero in ([args.cenario] if args.cenario else sorted(CENARIOS)):
        rodar_cenario(numero, gis, paradas, inicio, fim, args.executar, hora, sufixo, data, modo)


if __name__ == "__main__":
    main()
