# Planejamento de rotas de entrega — três abordagens

Este projeto resolve o mesmo problema de negócio — planejar rotas de entrega para
um Centro de Distribuição — de três formas diferentes, para comparar abordagens
e mostrar como a mesma pergunta pode ser respondida com ferramentas distintas.

**Objetivo:** mapear e otimizar as rotas de cinco entregadores partindo de um
Centro de Distribuição até 23 destinos, encerrando o turno em suas residências.

Os dados, as regras e as três situações vêm do artigo
[#tutorial02: planejar rotas para entregadores de mercadorias](https://www.linkedin.com/pulse/tutorial02-planejar-rotas-para-entregadores-de-bruna-candeia-wvdsf/).

A história de como este projeto virou uma comparação, e do que ficou sem
explicação, está no artigo
[Livre ou proprietário, eis a questão](https://www.linkedin.com/pulse/livre-ou-propriet%C3%A1rio-eis-quest%C3%A3o-bruna-candeia-r2dme/).

> **Correspondência com o artigo:** o que aqui se chama de "situação" 1, 2 e 3 é
> chamado de "condição" no artigo. A "Abordagem 01" do artigo (ArcGIS por código)
> é a pasta `2-arcgis-api-python`, e a "Abordagem 02" (código livre) é a
> `3-open-source`.

## Estrutura do projeto

```
tutorial02/
├── dados/
│   ├── destinos.csv         # endereços dos 23 destinos de entrega
│   └── residencias.csv      # endereços das residências dos entregadores
├── 1-arcgis-online-interface/
│   └── README.md            # tutorial passo a passo via interface (no-code)
├── 2-arcgis-api-python/
│   ├── README.md
│   └── rotas_arcgis_api.py  # mesma ferramenta, chamada por código (ArcGIS API for Python)
└── 3-open-source/
    ├── README.md
    └── rotas_geopandas_osmnx.py  # versão open-source (geocodebr + OSMnx + OR-Tools)
```

## As três abordagens

### 1. Interface no-code (ArcGIS Online)
Tutorial passo a passo usando a interface do ArcGIS Online e a ferramenta
Planejar Rotas, sem escrever código. Ideal para quem precisa de uma solução
rápida sem depender de um time de desenvolvimento.

### 2. API Python do ArcGIS
A mesma ferramenta chamada por código com a `arcgis` Python API — permite
automatizar, versionar e reexecutar a análise sem depender de cliques manuais,
mantendo o ecossistema Esri. Consome créditos do ArcGIS Online.

### 3. Stack open-source
Reprodução da análise com bibliotecas open-source: geocodebr (CNEFE/IBGE) para os
endereços, OSMnx (OpenStreetMap) para a rede viária e OR-Tools para o roteamento.
Não depende de licença paga nem de chave de API — qualquer pessoa pode clonar este
repositório e rodar a análise localmente.

## Comparação dos resultados

Mesmos 23 destinos, 5 entregadores e três situações em todas as abordagens. A
abordagem 1 (interface) e a 2 (API) usam a mesma ferramenta: na situação 1 as duas
devolvem o mesmo aviso do ArcGIS, "só 2 das 5 rotas são necessárias".

| Situação | ArcGIS (API) | Open-source, ruas livres | Open-source, velocidades ×0,6 |
| --- | --- | --- | --- |
| **1** — 09:00, 15 min, 720 min | 2 rotas · 97 min de viagem · 50,4 km | 1 rota · 32 min · 28,6 km | 1 rota · 53 min · 28,6 km |
| **2** — 15:00, 15 min, 360 min | 2 rotas · 97 min · 50,4 km | 2 rotas · 37 min · 32,4 km | 2 rotas · 63 min · 33,7 km |
| **3** — 15:00, 25 min, 360 min | 3 rotas · 107 min · 56,0 km | 2 rotas · 38 min · 33,7 km | 2 rotas · 63 min · 33,7 km |

O que a comparação mostra:

- **A velocidade explica parte da diferença, não toda.** O ArcGIS andou a cerca de
  31 km/h e o código aberto, em ruas livres, a cerca de 54 km/h. Com as velocidades
  multiplicadas por 0,6 o tempo por quilômetro fica próximo (1,84 contra 1,93
  min/km na situação 1), mas o número de rotas não muda.
- **A diferença que sobra está na distância.** O ArcGIS percorre cerca de 1,7 vez
  os quilômetros do código aberto, que minimiza o tempo total. O ArcGIS usou uma
  rota a mais em todas as situações, inclusive na 1, em que um único entregador
  cumpriria tudo dentro do limite de 720 min.
- **Nas chamadas feitas, o tempo de viagem do ArcGIS não variou com o horário.** O
  resultado da situação 1 foi idêntico com partida às 03:00, 09:00, 15:00 e 18:00,
  em data passada e futura (97,2 min e 50,4 km). Isso diverge da documentação da
  Esri, que indica uso de trânsito pelo horário de partida. O serviço de rotas
  simples (Route) da própria Esri, na mesma região, varia entre 6% e 7% entre 03:00 e 18:00,
  então há trânsito disponível. A causa da diferença no Plan Routes não foi
  identificada (veja a [abordagem 2](2-arcgis-api-python/README.md)).
- **A divisão em 2 rotas foi pior que a rota única do próprio ArcGIS.** Forçando
  um só entregador, o ArcGIS atende as 23 paradas em 36,6 km e 85 min de viagem,
  contra 50,4 km e 97 min com 2 rotas. Dos 22 km de diferença para o código aberto,
  cerca de 8 já aparecem com uma rota só (rede viária, geocodificação, ordem das
  paradas) e cerca de 14 vêm da divisão. A documentação declara o objetivo de
  menor tempo total, mas o resultado observado não bate com isso. Detalhes na
  [abordagem 2](2-arcgis-api-python/README.md).
- **O fator 0,6 não é trânsito real.** É uma redução uniforme de velocidade,
  calibrada empiricamente por este problema (razão entre as velocidades das duas
  ferramentas, cerca de 0,58). Trânsito de verdade exige serviços de terceiros;
  detalhes em [3-open-source](3-open-source/README.md).

Detalhes e tabelas por entregador: [abordagem 2](2-arcgis-api-python/README.md) e
[abordagem 3](3-open-source/README.md).

## Por que três versões?

Ferramentas diferentes fazem sentido em contextos diferentes: interface no-code
para prototipagem rápida, API proprietária quando a empresa já usa Esri em escala,
e stack open-source quando portabilidade e custo zero são prioridade. Este projeto
documenta as três, para que qualquer leitor possa escolher a abordagem mais
adequada ao seu contexto — ou comparar os resultados entre elas.
