# Jardim de Rádios no terminal

Um catálogo mundial de rádios com duas janelas: uma lista navegável e um globo
3D em Braille/ASCII monocromático que permanece girando como adorno enquanto o áudio toca.

Por padrão, o globo abre em 40×20 e o catálogo em 48×20 caracteres.

Os dados vêm da API pública e comunitária [Radio Browser](https://www.radio-browser.info/)
ou do catálogo IPRD incluído localmente, conforme a opção escolhida ao abrir.
O projeto não usa a API privada do Radio Garden e não é afiliado a ele.
Os contornos geográficos são do projeto público [Natural Earth](https://www.naturalearthdata.com/).
É utilizada a base detalhada 1:50m, rasterizada internamente em 1440×720.

## Requisitos

- Linux com Python 3 (somente biblioteca padrão)
- `mpv` para reproduzir áudio
- `xterm` ou `gnome-terminal` para abrir as duas janelas automaticamente

Em Ubuntu/Debian:

```bash
sudo apt install mpv xterm
```

## Executar

```bash
cd /home/davi/radio-garden
chmod +x start.sh
./start.sh
```

Se preferir, abra dois terminais manualmente e execute `python3 globe.py` em um
e `python3 radios.py` no outro.

Ao abrir a lista, escolha uma das fontes:

- **Validadas (Radio Browser):** estações marcadas como funcionais pela última
  verificação comunitária;
- **Todas (Radio Browser):** inclui também estações não verificadas ou marcadas
  como quebradas;
- **IPRD local:** usa diretamente os arquivos JSON de `iprd/stations`, que era
  o comportamento padrão anterior.

## Teclas

- `↑`/`↓` ou `j`/`k`: navegar
- `Tab` ou `←`/`→`: trocar entre países e estações
- `Enter`: abrir país ou tocar estação
- `/`: buscar país; `Enter` encerra a busca
- `p`: pausar/continuar; `s`: parar; `r`: limpar cache da lista
- `a`: escolher e tocar uma rádio mundial aleatória
- `f`: testar as rádios do local e tocar a primeira que responder com áudio;
  durante o teste, `Esc` cancela
- `v`: validar todas as rádios do país; as que tocam ficam verdes e as que
  falham ficam vermelhas; `Esc` interrompe e mantém os resultados já obtidos
- `m`: voltar ao menu e trocar a fonte das rádios
- `q`: sair

As listas obtidas do Radio Browser são guardadas em `.cache` para acelerar as
próximas aberturas. O catálogo IPRD é lido diretamente dos JSON locais.
