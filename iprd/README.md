# IPRD — International Public Radio Directory

Dataset alternativo de URLs de rádio, baixado e convertido em 2026-08-07.

Fonte: https://iprd-org.github.io/iprd/ · https://github.com/iprd-org/IPRD

## Estrutura

- `raw/` — playlists `.m3u` originais, um por código de país (ISO 3166-1)
- `stations/` — mesma informação convertida para o formato JSON usado pelo `radios.py`:
  `stations_<cc>.json` por país (ex.: `stations_br.json`)
- `countries.json` — manifest com `name`, `iso_3166_1` e `stationcount`

## Campos de cada estação

`name`, `url`, `url_resolved`, `homepage`, `favicon`, `tags`, `country`,
`countrycode`, `state`, `language`, `codec`, `bitrate`, `geo_lat`, `geo_long`,
`stationuuid`.

Campos sem informação (homepage, codec, bitrate, geo, etc.) vêm vazios ou null.
`stationuuid` é um hash md5 derivado de país+URL, não o UUID do Radio Browser.

## Números

- 24.391 estações
- 225 países
