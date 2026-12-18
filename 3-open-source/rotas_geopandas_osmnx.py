# coding=utf-8
"""
Planejamento de rotas de entrega — abordagem open-source
geocodebr + OSMnx + GeoPandas + OR-Tools

Mesmo problema e mesmas regras da abordagem no-code (tutorial02/1-arcgis-online-interface):
5 entregadores partem do Centro de Distribuição, atendem 23 destinos e encerram
o turno em suas residências. As três situações do artigo estão em CENARIOS.

Como o problema é resolvido:
  1. Geocodificação: geocodebr (IPEA), baseado no CNEFE/IBGE. Sem chave, sem limite.
  2. Rede viária: OpenStreetMap, via OSMnx. O tempo de cada trecho vem da
     velocidade da via (maxspeed do OSM ou média por tipo de via).
  3. Matriz de tempos: caminho mais rápido entre todos os pontos (Dijkstra).
  4. Roteamento: OR-Tools resolve um problema de roteamento de veículos (VRP),
     decidindo AO MESMO TEMPO quem atende cada parada e em que ordem, com
     partida no CD e chegada na residência de cada entregador.

O que NÃO é idêntico ao ArcGIS (leia antes de comparar números):
  - Os tempos de viagem aqui vêm de velocidades do OSM, sem trânsito. O ArcGIS
    usa o próprio modelo de velocidades. Compare a estrutura das rotas (quem
    atende o quê, ordem das paradas, equilíbrio entre entregadores) e as
    proporções, não os minutos absolutos.
  - Geocodificação diferente significa paradas em posições um pouco diferentes.
  - Como no ArcGIS, nem todo entregador precisa trabalhar: o solver só usa
    os que forem necessários para respeitar o tempo máximo por veículo.

STATUS: executado localmente com os dados do repositório (geocodebr, rede do
OpenStreetMap e as três situações). Mapas em assets/, tabelas em saidas/.

Como usar:
    pip install -r requirements.txt
    python rotas_geopandas_osmnx.py --cenario 1     (ou 2, 3; sem a opção roda os três)

    Opções:
      --regeocodificar   ignora as coordenadas já salvas e geocodifica de novo
      --mostrar-mapa     abre o mapa numa janela, além de salvar o PNG
      --fator-velocidade F  multiplica as velocidades do OSM (ex.: 0.6). Aproxima o efeito
                         de trânsito e semáforos; não é trânsito real. Os arquivos saem
                         com o sufixo _fatorF, ao lado dos de fluxo livre.
                         0.6 vem da razão entre a velocidade do ArcGIS (~31 km/h) e a do
                         OSM em fluxo livre (~54 km/h) neste problema, e é compatível com
                         as velocidades de pico da TomTom em capitais brasileiras.

Autora: @bcandeia
"""

from __future__ import annotations

import argparse
import sys
import unicodedata
from pathlib import Path

import geopandas as gpd
import matplotlib.colors as mcolors
import matplotlib.pyplot as plt
import networkx as nx
import numpy as np
import osmnx as ox
import pandas as pd
from shapely.geometry import LineString, Point

# ── Configuração ──────────────────────────────────────────────────────────────

PASTA = Path(__file__).resolve().parent
DADOS = PASTA.parent / "dados"
SAIDAS = PASTA / "saidas"    # arquivos gerados (fora do git): GeoPackage, CSVs, cache
ASSETS = PASTA / "assets"    # imagem do mapa, usada no README

CENTRO_DISTRIBUICAO = {
    "Logradouro": "Rodovia BR-101 Sul",
    "Numero": "5225",
    "Bairro": "Distrito Industrial Diper",
    "Cidade": "Cabo de Santo Agostinho",
    "Estado": "Pernambuco",
}

# O CD fica dentro do Cone Multimodal e não está geolocalizado nas bases de
# endereço (no tutorial do ArcGIS ele também foi marcado à mão). Coordenada
# informada por Bruna, no formato (latitude, longitude); a mesma nos três scripts.
# Se o geocodebr falhar em outro ponto, o script avisa a chave a preencher aqui
# ("destino_01" ... "destino_23", "residencia_01" ... "residencia_05").
COORDENADAS_MANUAIS: dict[str, tuple[float, float]] = {
    "CD": (-8.269299354294933, -35.00251512698185),
}

UF = {"Pernambuco": "PE"}

# Regras do artigo "#tutorial02: planejar rotas para entregadores de mercadorias".
# Iguais nas três situações: modo "Tempo do Percurso", até 5 veículos, até 200
# paradas por veículo (na prática, sem limite), saída do CD e chegada na casa.
MAX_PARADAS_POR_ROTA = 200
CENARIOS = {
    1: {"inicio": "09:00", "servico_min": 15, "tempo_max_min": 720},
    2: {"inicio": "15:00", "servico_min": 15, "tempo_max_min": 360},
    3: {"inicio": "15:00", "servico_min": 25, "tempo_max_min": 360},
}

TEMPO_LIMITE_SOLVER_S = 15     # tempo de busca do OR-Tools
MARGEM_REDE_GRAUS = 0.03       # folga ao redor dos pontos ao baixar a rede (~3 km)
DISTANCIA_MAX_CD_KM = 40       # acima disso, a geocodificação é considerada suspeita
DISTANCIA_MAX_SNAP_M = 500     # acima disso, avisa que o ponto está longe de uma via


# ── 1. Pontos ─────────────────────────────────────────────────────────────────

def ler_csv(caminho: Path) -> pd.DataFrame:
    """Lê o CSV como texto e remove espaços das pontas (ex.: ' 11')."""
    df = pd.read_csv(caminho, dtype=str, encoding="utf-8-sig", skipinitialspace=True)
    return df.apply(lambda coluna: coluna.str.strip())


def montar_ponto(chave: str, tipo: str, id_: str, nome: str, linha) -> dict:
    uf = UF.get(linha["Estado"], linha["Estado"])
    return {
        "chave": chave,
        "tipo": tipo,
        "id": id_,
        "nome": nome,
        "logradouro": linha["Logradouro"],
        "numero": linha["Numero"],
        "bairro": linha["Bairro"],
        "municipio": linha["Cidade"],
        "uf": uf,
        "endereco": f"{linha['Logradouro']}, {linha['Numero']} - {linha['Bairro']}, "
                    f"{linha['Cidade']}/{uf}",
    }


def carregar_pontos() -> pd.DataFrame:
    """Ordem fixa: linha 0 = CD, depois os destinos, depois as residências.
    Essa mesma ordem é usada como índice na matriz de tempos."""
    destinos = ler_csv(DADOS / "destinos.csv")
    residencias = ler_csv(DADOS / "residencias.csv")

    pontos = [montar_ponto("CD", "cd", "CD", "Centro de Distribuição",
                           pd.Series(CENTRO_DISTRIBUICAO))]
    for _, r in destinos.iterrows():
        pontos.append(montar_ponto(f"destino_{r['ID']}", "destino", r["ID"],
                                   f"Destino {r['ID']}", r))
    for _, r in residencias.iterrows():
        pontos.append(montar_ponto(f"residencia_{r['ID']}", "residencia", r["ID"],
                                   r["Nome"], r))
    return pd.DataFrame(pontos)


# ── 2. Geocodificação ─────────────────────────────────────────────────────────

def normalizar(texto: str) -> str:
    """Maiúsculas e sem acento, como o CNEFE guarda os endereços."""
    sem_acento = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return " ".join(sem_acento.upper().split())


def geocodificar_geocodebr(pontos: pd.DataFrame) -> pd.DataFrame:
    """Geocodifica todos os pontos de uma vez com o geocodebr (CNEFE/IBGE).
    Na primeira execução, o pacote baixa o CNEFE para um cache local."""
    import polars as pl
    from geocodebr import definir_campos, geocode

    numeros = [int(v) if str(v).isdigit() else None for v in pontos["numero"]]
    entrada = pl.DataFrame({
        "logradouro": [normalizar(v) for v in pontos["logradouro"]],
        "numero": pl.Series(numeros, dtype=pl.Int64),
        "localidade": [normalizar(v) for v in pontos["bairro"]],
        "municipio": [normalizar(v) for v in pontos["municipio"]],
        "estado": list(pontos["uf"]),
    })
    campos = definir_campos(
        logradouro="logradouro",
        numero="numero",
        localidade="localidade",
        municipio="municipio",
        estado="estado",
    )
    resultado = geocode(
        enderecos=entrada,
        campos_endereco=campos,
        resultado_completo=False,
        verboso=True,
    ).to_pandas()

    if len(resultado) != len(pontos):
        sys.exit(f"O geocodebr devolveu {len(resultado)} linhas para "
                 f"{len(pontos)} endereços. Confira o resultado antes de seguir.")
    print(f"  Colunas devolvidas pelo geocodebr: {list(resultado.columns)}")

    precisao = np.full(len(resultado), "", dtype=object)
    for coluna in ("precisao", "tipo_resultado"):
        if coluna in resultado.columns:
            precisao = resultado[coluna].astype(str).to_numpy()
            break

    return pontos.assign(
        lat=resultado["lat"].to_numpy(dtype=float),
        lon=resultado["lon"].to_numpy(dtype=float),
        precisao=precisao,
    )


def obter_coordenadas(pontos: pd.DataFrame, regeocodificar: bool) -> pd.DataFrame:
    """Usa as coordenadas salvas (se os endereços não mudaram), aplica as
    coordenadas manuais e confere se não ficou nenhum ponto sem posição."""
    SAIDAS.mkdir(parents=True, exist_ok=True)
    arquivo_cache = SAIDAS / "coordenadas_geocodificadas.csv"

    geocodificados = None
    if arquivo_cache.exists() and not regeocodificar:
        cache = pd.read_csv(arquivo_cache, dtype={"chave": str, "endereco": str,
                                                  "precisao": str})
        if cache["endereco"].tolist() == pontos["endereco"].tolist():
            print(f"  Usando coordenadas salvas em {arquivo_cache.name} "
                  f"(use --regeocodificar para refazer)")
            geocodificados = pontos.assign(
                lat=cache["lat"].to_numpy(dtype=float),
                lon=cache["lon"].to_numpy(dtype=float),
                precisao=cache["precisao"].fillna("").to_numpy(dtype=object),
            )

    if geocodificados is None:
        print("  Geocodificando com o geocodebr (CNEFE/IBGE)...")
        geocodificados = geocodificar_geocodebr(pontos)
        geocodificados[["chave", "endereco", "lat", "lon", "precisao"]].to_csv(
            arquivo_cache, index=False)

    pontos = geocodificados.copy()
    for chave, (lat, lon) in COORDENADAS_MANUAIS.items():
        filtro = pontos["chave"] == chave
        if not filtro.any():
            print(f"  Aviso: chave '{chave}' de COORDENADAS_MANUAIS não existe.")
            continue
        pontos.loc[filtro, ["lat", "lon"]] = [lat, lon]
        pontos.loc[filtro, "precisao"] = "manual"

    faltando = pontos[pontos["lat"].isna() | pontos["lon"].isna()]
    if not faltando.empty:
        linhas = "\n".join(f"    {r.chave}: {r.endereco}" for r in faltando.itertuples())
        sys.exit("Estes pontos não foram geocodificados:\n" + linhas +
                 "\n  Preencha as coordenadas em COORDENADAS_MANUAIS (no topo do script) "
                 "usando a chave de cada ponto e rode de novo.")

    print("  Precisão dos resultados:")
    print(pontos["precisao"].value_counts().to_string())

    cd = pontos.iloc[0]
    km = np.array([ox.distance.great_circle(cd["lat"], cd["lon"], r.lat, r.lon)
                   for r in pontos.itertuples()]) / 1000
    longe = pontos.assign(km_do_cd=km)[km > DISTANCIA_MAX_CD_KM]
    if not longe.empty:
        linhas = "\n".join(f"    {r.chave}: {r.endereco} ({r.km_do_cd:.0f} km do CD)"
                           for r in longe.itertuples())
        sys.exit(f"Pontos a mais de {DISTANCIA_MAX_CD_KM} km do CD (provável erro de "
                 "geocodificação):\n" + linhas +
                 "\n  Corrija em COORDENADAS_MANUAIS e rode de novo.")
    return pontos


# ── 3. Rede viária e matriz de tempos ─────────────────────────────────────────

def baixar_rede(pontos: pd.DataFrame, fator_velocidade: float = 1.0) -> nx.MultiDiGraph:
    """Rede de ruas para carros numa caixa ao redor de todos os pontos.
    fator_velocidade multiplica a velocidade de todas as vias (1.0 = fluxo livre do OSM;
    0.6 = ruas 40% mais lentas, aproximando o efeito de trânsito e semáforos)."""
    ox.settings.cache_folder = str(SAIDAS / "cache_osmnx")
    m = MARGEM_REDE_GRAUS
    bbox = (pontos["lon"].min() - m, pontos["lat"].min() - m,
            pontos["lon"].max() + m, pontos["lat"].max() + m)
    G = ox.graph_from_bbox(bbox, network_type="drive")
    G = ox.truncate.largest_component(G, strongly=True)  # todo ponto alcança todo ponto
    G = ox.add_edge_speeds(G)
    for _, _, dados in G.edges(data=True):
        dados["speed_kph"] *= fator_velocidade
    G = ox.add_edge_travel_times(G)
    return G


def encaixar_na_rede(G: nx.MultiDiGraph, pontos: pd.DataFrame) -> list[int]:
    """Nó da rede mais próximo de cada ponto."""
    nos, distancias = ox.distance.nearest_nodes(
        G, X=pontos["lon"].to_numpy(), Y=pontos["lat"].to_numpy(), return_dist=True)
    longe = pontos.assign(snap_m=distancias)[distancias > DISTANCIA_MAX_SNAP_M]
    for r in longe.itertuples():
        print(f"  Aviso: {r.chave} está a {r.snap_m:.0f} m da via mais próxima "
              f"({r.endereco}). Confira a geocodificação.")
    return [int(n) for n in nos]


def matriz_de_tempos(G: nx.MultiDiGraph, nos: list[int]) -> list[list[int]]:
    """Segundos de viagem entre todos os pares de pontos (caminho mais rápido)."""
    a_partir_de = {no: nx.single_source_dijkstra_path_length(G, no, weight="travel_time")
                   for no in set(nos)}
    inalcancavel = 10**7
    return [
        [0 if i == j else int(round(a_partir_de[nos[i]].get(nos[j], inalcancavel)))
         for j in range(len(nos))]
        for i in range(len(nos))
    ]


# ── 4. Roteamento (VRP) ───────────────────────────────────────────────────────

def resolver_rotas(matriz, indice_cd, indices_destinos, indices_residencias, cenario):
    """Resolve o VRP: cada entregador sai do CD e termina na própria residência.
    Regras do cenário: tempo de serviço por parada e tempo máximo por veículo
    (viagem + serviço, do CD até a casa). Entregadores sem paradas ficam de fora,
    como no ArcGIS. Paradas que não cabem em nenhuma rota ficam não atribuídas.
    Devolve (sequências por entregador [CD, parada, ..., casa], não atribuídas)."""
    from ortools.constraint_solver import pywrapcp, routing_enums_pb2

    n_entregadores = len(indices_residencias)
    servico_s = cenario["servico_min"] * 60
    limite_s = cenario["tempo_max_min"] * 60
    destinos = set(indices_destinos)

    manager = pywrapcp.RoutingIndexManager(
        len(matriz), n_entregadores,
        [indice_cd] * n_entregadores,      # todos saem do CD
        list(indices_residencias),         # cada um termina em casa
    )
    routing = pywrapcp.RoutingModel(manager)

    def tempo(de, para):
        no_de = manager.IndexToNode(de)
        return matriz[no_de][manager.IndexToNode(para)] + (servico_s if no_de in destinos else 0)

    transito = routing.RegisterTransitCallback(tempo)
    routing.SetArcCostEvaluatorOfAllVehicles(transito)
    routing.AddDimension(transito, 0, limite_s, True, "Tempo")

    def conta_parada(de):
        return 1 if manager.IndexToNode(de) in destinos else 0

    routing.AddDimension(routing.RegisterUnaryTransitCallback(conta_parada),
                         0, MAX_PARADAS_POR_ROTA, True, "Paradas")

    for v in range(n_entregadores):
        # Entregador sem paradas não trabalha: não gera custo nem tempo.
        routing.SetVehicleUsedWhenEmpty(False, v)
    for no in indices_destinos:  # permite deixar uma parada sem atender, com multa alta
        routing.AddDisjunction([manager.NodeToIndex(no)], 10**7)

    busca = pywrapcp.DefaultRoutingSearchParameters()
    busca.first_solution_strategy = routing_enums_pb2.FirstSolutionStrategy.PARALLEL_CHEAPEST_INSERTION
    busca.local_search_metaheuristic = (
        routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH)
    busca.time_limit.FromSeconds(TEMPO_LIMITE_SOLVER_S)

    solucao = routing.SolveWithParameters(busca)
    if solucao is None:
        sys.exit("O OR-Tools não encontrou solução. Revise as regras do cenário.")

    sequencias, atendidos = [], set()
    for v in range(n_entregadores):
        indice = routing.Start(v)
        sequencia = []
        while not routing.IsEnd(indice):
            sequencia.append(manager.IndexToNode(indice))
            indice = solucao.Value(routing.NextVar(indice))
        sequencia.append(manager.IndexToNode(indice))
        atendidos.update(n for n in sequencia if n in destinos)
        sequencias.append(sequencia)
    return sequencias, [n for n in indices_destinos if n not in atendidos]


# ── 5. Rotas, métricas e saídas ───────────────────────────────────────────────

def trecho(G: nx.MultiDiGraph, origem: int, destino: int):
    """Caminho mais rápido entre dois nós: coordenadas, segundos e metros."""
    if origem == destino:
        return [(G.nodes[origem]["x"], G.nodes[origem]["y"])], 0.0, 0.0
    caminho = nx.shortest_path(G, origem, destino, weight="travel_time")
    coords, segundos, metros = [], 0.0, 0.0
    for u, v in zip(caminho[:-1], caminho[1:]):
        aresta = min(G[u][v].values(), key=lambda e: e["travel_time"])
        segundos += aresta["travel_time"]
        metros += aresta["length"]
        geometria = aresta.get("geometry")
        pedaco = (list(geometria.coords) if geometria is not None else
                  [(G.nodes[u]["x"], G.nodes[u]["y"]), (G.nodes[v]["x"], G.nodes[v]["y"])])
        coords.extend(pedaco if not coords else pedaco[1:])
    return coords, segundos, metros


def hora_fim(inicio: str, minutos: float) -> str:
    h, m = map(int, inicio.split(":"))
    total = h * 60 + m + round(minutos)
    return f"{total // 60 % 24:02d}:{total % 60:02d}"


def montar_resultados(G, pontos, nos, sequencias, cenario):
    rotas, paradas = [], []
    for numero, sequencia in enumerate(sequencias, start=1):
        if len(sequencia) <= 2:      # entregador sem paradas: não trabalha neste cenário
            continue
        coords, segundos, metros = [], 0.0, 0.0
        for a, b in zip(sequencia[:-1], sequencia[1:]):
            c, s, m = trecho(G, nos[a], nos[b])
            coords.extend(c if not coords else c[1:])
            segundos += s
            metros += m

        entregador = pontos.iloc[sequencia[-1]]["nome"]
        n_paradas = len(sequencia) - 2
        viagem_min = segundos / 60
        total_min = viagem_min + n_paradas * cenario["servico_min"]
        rotas.append({
            "rota": numero,
            "entregador": entregador,
            "paradas": n_paradas,
            "viagem_min": round(viagem_min, 1),
            "servico_min": n_paradas * cenario["servico_min"],
            "total_min": round(total_min, 1),
            "inicio": cenario["inicio"],
            "fim": hora_fim(cenario["inicio"], total_min),
            "distancia_km": round(metros / 1000, 2),
            "geometry": LineString(coords),
        })
        for ordem, indice in enumerate(sequencia):
            p = pontos.iloc[indice]
            paradas.append({
                "rota": numero,
                "entregador": entregador,
                "ordem": ordem,
                "tipo": p["tipo"],
                "id": p["id"],
                "nome": p["nome"],
                "endereco": p["endereco"],
                "precisao": p["precisao"],
                "geometry": Point(p["lon"], p["lat"]),
            })
    return (gpd.GeoDataFrame(rotas, geometry="geometry", crs="EPSG:4326"),
            gpd.GeoDataFrame(paradas, geometry="geometry", crs="EPSG:4326"))


def desenhar_mapa(G, pontos, rotas, paradas, caminho: Path, mostrar: bool, titulo: str) -> None:
    cores = list(mcolors.TABLEAU_COLORS.values())
    fig, ax = plt.subplots(figsize=(13, 13))
    ox.plot_graph(G, ax=ax, show=False, close=False, node_size=0,
                  edge_color="#dddddd", edge_linewidth=0.4, bgcolor="white")

    for r in rotas.itertuples():
        x, y = r.geometry.xy
        ax.plot(x, y, color=cores[(r.rota - 1) % len(cores)], linewidth=2.5, zorder=3,
                label=f"{r.entregador}: {r.paradas} paradas, "
                      f"{r.total_min:.0f} min ({r.inicio}-{r.fim}), {r.distancia_km:.1f} km")

    for p in paradas.itertuples():
        cor = cores[(p.rota - 1) % len(cores)]
        x, y = p.geometry.x, p.geometry.y
        if p.tipo == "destino":
            ax.scatter(x, y, c=cor, s=150, zorder=5, edgecolors="white", linewidths=0.8)
            ax.annotate(str(p.ordem), (x, y), ha="center", va="center", fontsize=7,
                        color="white", fontweight="bold", zorder=6)
        elif p.tipo == "residencia":
            ax.scatter(x, y, c=cor, s=130, zorder=5, marker="^",
                       edgecolors="black", linewidths=0.8)
    cd = pontos.iloc[0]
    ax.scatter(cd["lon"], cd["lat"], c="black", s=300, zorder=7, marker="*",
               label="Centro de Distribuição")

    folga = 0.01
    ax.set_xlim(pontos["lon"].min() - folga, pontos["lon"].max() + folga)
    ax.set_ylim(pontos["lat"].min() - folga, pontos["lat"].max() + folga)
    ax.legend(loc="upper left", fontsize=9, framealpha=0.9)
    ax.set_title(
        f"Rotas de entrega — Cabo de Santo Agostinho (PE) | {titulo}\n"
        f"OR-Tools + OSMnx | dados: OpenStreetMap | total: "
        f"{rotas['total_min'].sum():.0f} min, {rotas['distancia_km'].sum():.1f} km",
        fontsize=13, pad=15)

    caminho.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(caminho, dpi=150, bbox_inches="tight")
    print(f"  Mapa salvo em {caminho}")
    if mostrar:
        plt.show()
    plt.close(fig)


# ── Execução ──────────────────────────────────────────────────────────────────

def rodar_cenario(numero, G, pontos, nos, matriz, mostrar, fator_velocidade=1.0):
    cenario = CENARIOS[numero]
    sufixo = "" if fator_velocidade == 1.0 else f"_fator{fator_velocidade:g}"
    titulo = (f"Situação {numero}: início {cenario['inicio']}, {cenario['servico_min']} min/parada, "
              f"máx. {cenario['tempo_max_min']} min/veículo")
    if sufixo:
        titulo += f", velocidades ×{fator_velocidade:g}"
    print(f"\n── {titulo}")

    indices_destinos = pontos.index[pontos["tipo"] == "destino"].tolist()
    indices_residencias = pontos.index[pontos["tipo"] == "residencia"].tolist()
    sequencias, nao_atribuidas = resolver_rotas(matriz, 0, indices_destinos,
                                                indices_residencias, cenario)
    rotas, paradas = montar_resultados(G, pontos, nos, sequencias, cenario)

    resumo = rotas.drop(columns="geometry")
    total = pd.DataFrame([{
        "rota": "total", "entregador": "", "paradas": resumo["paradas"].sum(),
        "viagem_min": round(resumo["viagem_min"].sum(), 1),
        "servico_min": resumo["servico_min"].sum(),
        "total_min": round(resumo["total_min"].sum(), 1),
        "distancia_km": round(resumo["distancia_km"].sum(), 2)}])
    resumo = pd.concat([resumo, total], ignore_index=True)
    print(resumo.to_string(index=False))
    print(f"  Entregadores usados: {len(rotas)} de {len(sequencias)}")
    if nao_atribuidas:
        ids = ", ".join(str(pontos.iloc[i]["id"]) for i in nao_atribuidas)
        print(f"  ATENÇÃO: paradas não atribuídas (não cabem no tempo máximo): {ids}")
    estouro = rotas[rotas["total_min"] > cenario["tempo_max_min"]]
    if not estouro.empty:
        print("  ATENÇÃO: rota acima do tempo máximo (arredondamento do trajeto real).")

    SAIDAS.mkdir(parents=True, exist_ok=True)
    resumo.to_csv(SAIDAS / f"resumo_situacao{numero}{sufixo}.csv", index=False,
                  encoding="utf-8-sig")
    arquivo_gpkg = SAIDAS / f"rotas_situacao{numero}{sufixo}.gpkg"
    arquivo_gpkg.unlink(missing_ok=True)
    rotas.to_file(arquivo_gpkg, layer="rotas", driver="GPKG")
    paradas.to_file(arquivo_gpkg, layer="paradas", driver="GPKG")
    desenhar_mapa(G, pontos, rotas, paradas, ASSETS / f"rotas_situacao{numero}{sufixo}.png",
                  mostrar, titulo)


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description="Rotas de entrega com stack open-source.")
    ap.add_argument("--cenario", type=int, choices=sorted(CENARIOS),
                    help="situação do artigo (1, 2 ou 3); sem a opção, roda as três")
    ap.add_argument("--regeocodificar", action="store_true",
                    help="ignora as coordenadas salvas e geocodifica de novo")
    ap.add_argument("--mostrar-mapa", action="store_true",
                    help="abre o mapa numa janela, além de salvar o PNG")
    ap.add_argument("--fator-velocidade", type=float, default=1.0,
                    help="multiplica as velocidades do OSM (padrão 1.0 = fluxo livre; "
                         "0.6 = ruas 40%% mais lentas). Com valor diferente de 1, os "
                         "arquivos ganham o sufixo _fatorX e não sobrescrevem os originais")
    args = ap.parse_args(argv)
    if not 0 < args.fator_velocidade <= 1:
        sys.exit("--fator-velocidade deve estar entre 0 (exclusivo) e 1.")
    if not args.mostrar_mapa:
        plt.switch_backend("Agg")

    print("1/4 Carregando endereços...")
    pontos = carregar_pontos()
    print(f"  {(pontos['tipo'] == 'destino').sum()} destinos, "
          f"{(pontos['tipo'] == 'residencia').sum()} entregadores, 1 CD")

    print("2/4 Obtendo coordenadas...")
    pontos = obter_coordenadas(pontos, args.regeocodificar)

    print("3/4 Baixando a rede viária (OpenStreetMap)...")
    G = baixar_rede(pontos, args.fator_velocidade)
    print(f"  Rede: {len(G.nodes):,} nós, {len(G.edges):,} trechos "
          f"(velocidades ×{args.fator_velocidade:g})")
    nos = encaixar_na_rede(G, pontos)

    print("4/4 Calculando tempos e resolvendo o roteamento...")
    matriz = matriz_de_tempos(G, nos)
    for numero in ([args.cenario] if args.cenario else sorted(CENARIOS)):
        rodar_cenario(numero, G, pontos, nos, matriz, args.mostrar_mapa, args.fator_velocidade)
    print(f"\nArquivos em {SAIDAS} (tabelas e GeoPackages) e {ASSETS} (mapas).")


if __name__ == "__main__":
    main()
