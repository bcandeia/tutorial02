# Abordagem 3: open-source

Mesmo problema da [abordagem 1 (ArcGIS Online)](../1-arcgis-online-interface/README.md): 5 entregadores saem do Centro de Distribuição em Cabo de Santo Agostinho (PE), atendem 23 destinos e terminam o turno em casa.

Aqui tudo é gratuito e roda na sua máquina.

## Como funciona

| Etapa | Ferramenta | O que faz |
| --- | --- | --- |
| Geocodificação | geocodebr (CNEFE/IBGE) | Converte endereço em coordenada, com número, sem chave de API |
| Rede viária | OSMnx (OpenStreetMap) | Baixa as ruas e calcula o tempo de cada trecho pela velocidade da via |
| Matriz de tempos | NetworkX | Caminho mais rápido entre todos os pares de pontos |
| Roteamento | OR-Tools | Decide quem atende cada parada e em que ordem, ao mesmo tempo |

A última linha é o ponto que torna a comparação justa. O Planejar Rotas do ArcGIS resolve um problema de roteamento de veículos (VRP): atribuição e sequência saem juntas da mesma otimização. Por isso o OR-Tools, e não uma divisão prévia dos destinos em territórios (K-Means) seguida da ordenação das paradas, que pode gerar rotas piores que a solução conjunta.

## Regras do problema

As mesmas do [artigo do tutorial](https://www.linkedin.com/pulse/tutorial02-planejar-rotas-para-entregadores-de-bruna-candeia-wvdsf/), em `CENARIOS` no topo do script. Em todas: modo Tempo do Percurso, até 5 veículos, até 200 paradas por veículo, saída do CD e chegada na residência de cada entregador.

| Situação | Partida | Tempo por parada | Tempo máximo por veículo |
| --- | --- | --- | --- |
| 1 | 09:00 | 15 min | 720 min |
| 2 | 15:00 | 15 min | 360 min |
| 3 | 15:00 | 25 min | 360 min |

O tempo máximo conta viagem e serviço, do CD até a casa. Como no ArcGIS, nem todo entregador precisa trabalhar: o solver usa só os necessários, e o script informa quantos foram usados. Na situação 1, o ArcGIS usou 2 entregadores; aqui o solver usou 1, porque os 23 destinos somam 345 min de serviço mais cerca de 32 min de viagem, bem abaixo do limite de 720 min. Isso sugere que o ArcGIS não prioriza usar o menor número de rotas.

O CD fica dentro do Cone Multimodal e não está geolocalizado nas bases de endereço. Como no tutorial, a localização é inserida à mão (`COORDENADAS_MANUAIS`).

## Como rodar

A partir desta pasta (`3-open-source/`):

```bash
pip install -r requirements.txt
python rotas_geopandas_osmnx.py              # as três situações
python rotas_geopandas_osmnx.py --cenario 1  # só uma
```

Na primeira execução o geocodebr baixa o CNEFE e o OSMnx baixa a rede viária. Depois ficam em cache. Outras opções: `--regeocodificar`, `--mostrar-mapa` e `--fator-velocidade` (veja abaixo).

Para cada situação, em `saidas/` (fora do git): `resumo_situacaoN.csv` (paradas, tempo de viagem, de serviço e total, horário de término e distância por entregador) e `rotas_situacaoN.gpkg` (camadas `rotas` e `paradas`, abre direto no QGIS). Os mapas vão para `assets/`. Com `--fator-velocidade`, os arquivos ganham o sufixo `_fatorX`, ao lado dos originais.

## Resultados

Sem fator (ruas livres, velocidades do OpenStreetMap):

| Situação | Rotas | Paradas por entregador | Viagem | Distância | Total |
| --- | --- | --- | --- | --- | --- |
| 1 | 1 | Marcone 23 | 31,6 min | 28,6 km | 376,6 min |
| 2 | 2 | Aline 2, Marcone 21 | 36,7 min | 32,4 km | 381,7 min |
| 3 | 2 | Pedro 13, Marcone 10 | 37,5 min | 33,7 km | 612,5 min |

Com `--fator-velocidade 0.6`:

| Situação | Rotas | Paradas por entregador | Viagem | Distância | Total |
| --- | --- | --- | --- | --- | --- |
| 1 | 1 | Marcone 23 | 52,7 min | 28,6 km | 397,7 min |
| 2 | 2 | Pedro 13, Marcone 10 | 62,5 min | 33,7 km | 407,5 min |
| 3 | 2 | Pedro 13, Marcone 10 | 62,5 min | 33,7 km | 637,5 min |

O objetivo do solver é minimizar o tempo total, não equilibrar a carga entre entregadores. Por isso a divisão das paradas pode variar entre soluções de custo parecido, como na situação 2 com e sem fator.

## O que esperar de diferente do ArcGIS

- **Tempos de viagem**: aqui vêm de velocidades do OpenStreetMap, sem trânsito. O ArcGIS usa o próprio modelo de velocidades. Compare quantos entregadores foram usados, quem atende o quê, a ordem das paradas e o tempo total, mais do que os minutos de cada trecho.
- **Posição das paradas**: geocodificadores diferentes colocam o mesmo endereço em pontos um pouco diferentes.
- **Solver**: os dois resolvem um VRP, mas com heurísticas diferentes. Soluções parecidas em custo podem ter divisões diferentes de paradas.

## Limitação: ruas sempre livres

O OpenStreetMap informa a velocidade da via, não o trânsito: o tempo de cada trecho assume ruas livres. Tempos com histórico ou trânsito em tempo real exigem serviços pagos (Google Routes API, TomTom, HERE, Mapbox) ou o Waze for Cities, restrito ao setor público. A escolha aqui foi manter tudo aberto e gratuito.

### Aproximando o efeito do trânsito: `--fator-velocidade`

Para não ficar só com o cenário de ruas livres, a opção `--fator-velocidade` multiplica a velocidade de todas as vias. O valor usado nos resultados acima é **0,6**, ou seja, ruas 40% mais lentas.

De onde vem o 0,6:

- **Calibração empírica sobre este problema.** Dividindo quilômetros por minutos de viagem, o ArcGIS andou a cerca de 31 km/h nas três situações e o código aberto a cerca de 54 km/h. A razão é cerca de 0,58. Com 0,6, o tempo por quilômetro fica próximo ao do ArcGIS (1,84 contra 1,93 min/km na situação 1).
- **Ordem de grandeza compatível com outros dados.** As velocidades médias de pico da TomTom em capitais brasileiras ficam entre 16 e 24 km/h, bem abaixo do fluxo livre.
- **O método é conhecido na literatura** (calibrar um fator de congestão pela razão entre tempo congestionado e tempo livre), mas não encontrei um valor consagrado para usar. O 0,6 é uma escolha deste projeto, não uma constante da literatura.

Esse fator **não é trânsito real**: ele é uma redução uniforme, sem variar por horário, via ou região. Serve como cenário de sensibilidade.

O que o fator mostra: ele aproxima os tempos de viagem do ArcGIS, mas **não muda o número de rotas** (1, 2 e 2). A diferença que sobra entre as ferramentas está na distância percorrida, não na velocidade.

## Status

Executado localmente com os dados deste repositório: geocodificação com geocodebr, rede do OpenStreetMap e as três situações, sem fator e com fator 0,6. Os mapas em `assets/` e as tabelas em `saidas/` vêm dessa execução.

Autora: [@bcandeia](https://github.com/bcandeia)
