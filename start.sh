#!/usr/bin/env bash
# Radio Garden no terminal — abre o globo 3D e a lista de radios.
cd "$(dirname "$0")"

if ! command -v python3 >/dev/null; then
    echo "python3 necessario"; exit 1
fi
if ! command -v mpv >/dev/null; then
    echo "Aviso: mpv não instalado; o catálogo abrirá, mas o áudio não tocará."
fi

python3 - <<'EOF'
import json, os
p = os.path.join(os.getcwd(), "state.json")
if not os.path.exists(p):
    with open(p, "w") as f:
        json.dump({"name": "", "country": "", "url": ""}, f)
EOF

if command -v xterm >/dev/null; then
    # Divide a tela ao meio. A geometria do xterm usa caracteres para o tamanho,
    # mas pixels para a posição; calculamos ambos a partir da tela atual.
    dimensions=$(xdpyinfo 2>/dev/null | sed -n 's/.*dimensions:[[:space:]]*\([0-9]*x[0-9]*\).*/\1/p' | head -1)
    screen_width=${dimensions%x*}
    screen_height=${dimensions#*x}
    if [ -z "$dimensions" ] || [ "$screen_width" = "$dimensions" ]; then
        screen_width=1366
        screen_height=768
    fi
    globe_columns=40
    radio_columns=48
    rows=20
    second_x=350

    xterm -fa "DejaVu Sans Mono" -fs 10 -bg "#1e1e2e" -fg "#cdd6f4" -T "Jardim de Rádios - Terra" \
        -geometry "${globe_columns}x${rows}+0+0" -e python3 globe.py &
    xterm -fa "DejaVu Sans Mono" -fs 10 -bg "#1e1e2e" -fg "#cdd6f4" -T "Jardim de Rádios - Estações" \
        -geometry "${radio_columns}x${rows}+${second_x}+0" -e python3 radios.py &
elif command -v gnome-terminal >/dev/null; then
    gnome-terminal --title="Jardim de Rádios - Terra" -- python3 globe.py
    gnome-terminal --title="Jardim de Rádios - Estações" -- python3 radios.py
else
    echo "Nenhum emulador compatível (xterm ou gnome-terminal)."
    echo "Abra dois terminais e rode: python3 globe.py   e   python3 radios.py"
    exit 1
fi

echo "Jardim de Rádios aberto. Feche as duas janelas para encerrar."
