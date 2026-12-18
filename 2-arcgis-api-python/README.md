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
- **Tempos idênticos às 09:00 e às 15:00.** A Situação 2 repete a viagem e a divisão da Situação 1, só deslocadas no relógio. O serviço não mostrou efeito de horário nos tempos de viagem; o que está por trás disso não está na documentação que consultei.
- **Na Situação 1, 2 rotas não eram obrigatórias.** O total (442 min) cabe nos 720 min de um único entregador. O serviço dividiu mesmo assim, por algum critério que a documentação não explica.

## Custo

Cada execução do Planejar Rotas consumiu 2 créditos nas Situações 1 e 2 e 3 na Situação 3, segundo o retorno do serviço. A geocodificação também consome créditos; não medi o valor. As coordenadas ficam salvas em `saidas/coordenadas_geocodificadas.csv`, então só a primeira execução geocodifica.

## Pontos de atenção

- O horário de partida é lido como relógio local do ponto de partida. Enviá-lo como horário UTC (com `tz="UTC"`) faz 09:00 ser 09:00 em Pernambuco; sem isso, a rota saía 3 horas adiantada.
- As rotas sem paradas não têm geometria; o GeoJSON só inclui as rotas usadas.
- O serviço devolve a camada de paradas não atribuídas apenas quando alguma parada fica sem rota.

Autora: [@bcandeia](https://github.com/bcandeia)
