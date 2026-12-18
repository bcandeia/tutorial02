# Abordagem 2: ArcGIS API for Python

Mesmo problema da [abordagem 1 (ArcGIS Online)](../1-arcgis-online-interface/README.md): 5 entregadores saem do Centro de Distribuição em Cabo de Santo Agostinho (PE), atendem 23 destinos e terminam o turno em casa.

A diferença é só a forma de executar. Em vez de clicar em "Planejar Rotas" no mapa, o script chama a mesma ferramenta por código, com os mesmos dados e parâmetros. O resultado é reprodutível e pode ser versionado.

## Como funciona

| Etapa | Ferramenta | O que faz |
| --- | --- | --- |
| Login | `arcgis.gis.GIS` | Conecta ao ArcGIS Online, com a conta ativa no ArcGIS Pro (`--pro`), um perfil salvo (`--perfil`) ou usuário e senha |
| Geocodificação | `batch_geocode` (World Geocoder) | Converte os 28 endereços em coordenadas |
| Roteamento | `plan_routes` (Planejar Rotas) | Atribui as paradas, ordena e calcula tempos e distâncias |

As camadas de entrada (paradas, início, fins) são montadas em memória, sem publicar nada na conta. O CD é marcado à mão, como no tutorial.

## Regras do problema

As mesmas do [artigo do tutorial](https://www.linkedin.com/pulse/tutorial02-planejar-rotas-para-entregadores-de-bruna-candeia-wvdsf/), em `CENARIOS` no topo do script: modo Tempo do percurso, até 5 veículos, até 200 paradas por veículo, saída do CD e chegada na residência de cada entregador, data de partida 26/05/2025.

| Situação | Partida | Tempo por parada | Tempo máximo por veículo |
| --- | --- | --- | --- |
| 1 | 09:00 | 15 min | 720 min |
| 2 | 15:00 | 15 min | 360 min |
| 3 | 15:00 | 25 min | 360 min |

## Como rodar

**Consome créditos do ArcGIS Online.** Por padrão o script só estima o custo; para executar de verdade, use `--executar`.

O jeito mais simples é usar o Python que já vem com o ArcGIS Pro, que traz a biblioteca `arcgis` e aproveita o login do Pro (sem senha no código). A partir desta pasta:

```powershell
& "C:\Users\<usuario>\AppData\Local\Programs\ArcGIS\Pro\bin\Python\Scripts\propy.bat" rotas_arcgis_api.py --pro --cenario 1
& "C:\Users\<usuario>\AppData\Local\Programs\ArcGIS\Pro\bin\Python\Scripts\propy.bat" rotas_arcgis_api.py --pro --executar
```

O primeiro comando só estima os créditos da Situação 1. O segundo executa as três situações. O caminho do `propy.bat` muda conforme a instalação do Pro.

Opções de diagnóstico: `--hora HH:MM` troca o horário de partida da situação, `--data AAAA-MM-DD` troca a data, `--modo NOME` troca o modo de viagem e `--entregadores NOME[,NOME]` usa só esses entregadores (ex.: `--cenario 1 --executar --hora 03:00` ou `--entregadores Marcone`).

Sem o Pro, instale as dependências (`pip install -r requirements.txt`) e rode sem `--pro`: o script pede usuário e senha do ArcGIS Online. Outra opção é `--perfil NOME`, com um perfil salvo da API.

Para cada situação, em `saidas/` (fora do git): `situacaoN_rotas.csv`, `situacaoN_paradas.csv`, `situacaoN_rotas.geojson` e `resumo_situacaoN.csv`, com as mesmas colunas da [abordagem 3](../3-open-source/README.md).

## Resultados

| Situação | Rotas usadas | Paradas por entregador | Viagem | Distância | Término |
| --- | --- | --- | --- | --- | --- |
| 1 | 2 de 5 | Pedro 17, Marcone 6 | 97 min | 50,4 km | 14:15 |
| 2 | 2 de 5 | Pedro 17, Marcone 6 | 97 min | 50,4 km | 20:15 |
| 3 | 3 de 5 | Pedro 12, Aline 5, Marcone 6 | 107 min | 56,0 km | 20:42 |

- **O aviso do artigo se reproduz.** Nas Situações 1 e 2 o serviço devolve "só 2 das 5 rotas são necessárias", o mesmo aviso da interface. Isso confirma que a API e o mapa usam a mesma ferramenta.
- **Nenhuma rota termina depois das 21h**, a regra de negócio do artigo.
- **Nas chamadas feitas aqui, o tempo de viagem não variou com o horário.** Veja os testes de diagnóstico abaixo: o resultado foi idêntico com partida às 03:00, 09:00, 15:00 e 18:00, e também com data futura. A Situação 2 repete a viagem e a divisão da Situação 1, só deslocadas no relógio. Isso diverge do que a documentação da Esri indica (veja abaixo) e a causa ainda não foi identificada.
- **Na Situação 1, 2 rotas não eram obrigatórias.** O total (442 min) cabe nos 720 min de um único entregador. O serviço dividiu mesmo assim, por um critério que a documentação que consultei não explica.

## Testes de diagnóstico (Situação 1)

Dois testes para entender o comportamento do serviço, rodados com as opções `--hora` e `--entregadores` do script. Os arquivos saem em `saidas/` com sufixo (`_h0300`, `_h1800`, `_so-Marcone`) e não sobrescrevem os das situações.

**1. O horário muda os tempos de viagem?**

| Partida | Rotas | Viagem | Distância |
| --- | --- | --- | --- |
| 03:00 | 2 (Pedro 17, Marcone 6) | 97,2 min | 50,44 km |
| 09:00 | 2 (Pedro 17, Marcone 6) | 97,2 min | 50,44 km |
| 15:00 | 2 (Pedro 17, Marcone 6) | 97,2 min | 50,44 km |
| 18:00 | 2 (Pedro 17, Marcone 6) | 97,2 min | 50,44 km |

| Partida | Rotas | Viagem | Distância |
| --- | --- | --- | --- |
| 21/12/2026 (data futura) 03:00 | 2 (Pedro 17, Marcone 6) | 97,2 min | 50,44 km |
| 21/12/2026 (data futura) 18:00 | 2 (Pedro 17, Marcone 6) | 97,2 min | 50,44 km |

Não: nem os tempos nem a divisão das paradas mudaram, com data passada (26/05/2025) ou futura. Isso vale para a chamada usada aqui, com `travel_mode="Driving Time"`; outros modos não foram testados.

**O que a documentação da Esri diz, e o que não explica**

- O Brasil está na categoria **Predictive Traffic** (dados históricos, ao vivo e preditivos, fornecidos pela TomTom) no [mapa de cobertura do ArcGIS Online](https://doc.esri.com/en/arcgis-online/latest/reference/network-coverage.html).
- A documentação do [Plan Routes](https://doc.esri.com/en/arcgis-online/latest/analyze/plan-routes-mv.html) diz que o horário de partida tem impacto na velocidade de viagem e que o trânsito **não** é usado para atribuir paradas às rotas nem para ordená-las, só para calcular tempos e trajetos. Isso explica por que a divisão das paradas não muda com o horário, mas **não explica** por que os tempos também não mudaram.
- **O serviço de rotas simples (Route) responde ao horário nesta região.** Em um teste direto, com dois trajetos de 18 a 22 km, o tempo subiu entre 6% e 7% (6,5% e 6,9%) entre as 03:00 e as 18:00 (28,4 e 30,3 min no trajeto do CD ao destino mais distante; 33,6 e 35,9 min entre os dois destinos mais distantes). O resultado foi o mesmo sem modo de viagem, com o texto `"Driving Time"` e com o modo "Tempo do Percurso" (o nome na conta em português). Ou seja, há trânsito na região e o nome do modo não é a causa.
- **O Plan Routes, com a mesma data e os mesmos horários, não variou.** Repeti a Situação 1 às 03:00 e às 18:00 com `--modo "Tempo do Percurso"`: 97,2 min e 50,44 km nas duas, as mesmas rotas. Se o Plan Routes usasse o trânsito que o serviço simples usa, esperaria-se uma oscilação de alguns minutos.
- Descartadas como causa: data no passado, nome do modo de viagem e ausência de dados de trânsito na região. **A causa continua desconhecida.** O que está documentado e observado é uma divergência entre a documentação (o horário de partida tem impacto na velocidade) e o resultado do Plan Routes chamado pela API. Não foi testado se a interface do ArcGIS Online (a abordagem 1) se comporta igual.

**2. O ArcGIS consegue atender tudo com um único entregador?**

| | Viagem | Distância | Total (viagem + serviço) |
| --- | --- | --- | --- |
| 2 rotas (padrão da Situação 1) | 97,2 min | 50,4 km | 442,2 min |
| 1 rota (só Marcone, `--entregadores Marcone`) | 85,4 min | 36,6 km | 430,4 min |

Consegue, dentro do limite de 720 min. A divisão em 2 rotas, que o serviço escolheu sozinho, deu 14 km e 12 min de viagem a mais que a rota única do próprio ArcGIS, e 12 min a mais no total. A documentação declara como objetivo visitar as paradas "no menor tempo possível" e diz que o balanceamento de carga é controlado pelos parâmetros de máximo de paradas e de tempo por veículo; ela não descreve o algoritmo nem explica esse resultado. Uma hipótese, não verificada: preferir jornadas mais curtas por entregador (430 min com 1 rota, 315 min com 2).

Comparando com o código aberto, a diferença de 22 km da Situação 1 (50,4 contra 28,6 km) se divide em cerca de 8 km que já aparecem com uma rota só (rede viária, geocodificação e ordem das paradas) e cerca de 14 km que vêm da divisão em 2 rotas.

## Custo

Cada execução do Planejar Rotas consumiu 2 créditos nas Situações 1 e 2 e 3 na Situação 3, segundo o retorno do serviço. Os testes de diagnóstico custaram 2 créditos cada (horários) e 1 crédito (rota única). A geocodificação também consome créditos; não medi o valor. As coordenadas ficam salvas em `saidas/coordenadas_geocodificadas.csv`, então só a primeira execução geocodifica.

## Pontos de atenção

- O horário de partida é lido como relógio local do ponto de partida. Enviá-lo como horário UTC (com `tz="UTC"`) faz 09:00 ser 09:00 em Pernambuco; sem isso, a rota saía 3 horas adiantada.
- As rotas sem paradas não têm geometria; o GeoJSON só inclui as rotas usadas.
- O serviço devolve a camada de paradas não atribuídas apenas quando alguma parada fica sem rota.

Autora: [@bcandeia](https://github.com/bcandeia)
