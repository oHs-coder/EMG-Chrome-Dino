"""
process_sprites.py
Ejecutar cuando tengas nuevas imágenes de sprites para procesar.

Uso:
  python process_sprites.py mi_imagen.png nombre_salida

Hace:
  - Quita el fondo negro (o blanco) → transparente
  - Escala a altura 80px manteniendo aspect ratio
  - Guarda en assets/nombre_salida.png

Ejemplo:
  python process_sprites.py espinosaurio_run.png spinosaurus_run
"""

import sys
from PIL import Image
import numpy as np
import os

ASSETS_DIR = os.path.join(os.path.dirname(__file__), "assets")
TARGET_H   = 80   # altura en píxeles para el juego


def process(input_path: str, output_name: str,
            bg_color: str = "black", threshold: int = 30):
    img  = Image.open(input_path).convert("RGBA")
    data = np.array(img)
    r, g, b = data[:,:,0], data[:,:,1], data[:,:,2]

    if bg_color == "black":
        mask = (r < threshold) & (g < threshold) & (b < threshold)
    elif bg_color == "white":
        mask = (r > 255 - threshold) & (g > 255 - threshold) & (b > 255 - threshold)
    else:
        raise ValueError("bg_color debe ser 'black' o 'white'")

    data[mask, 3] = 0
    result = Image.fromarray(data)

    w, h   = result.size
    new_h  = TARGET_H
    new_w  = int(w * new_h / h)
    result = result.resize((new_w, new_h), Image.NEAREST)

    out_path = os.path.join(ASSETS_DIR, f"{output_name}.png")
    result.save(out_path)
    print(f"Guardado: {out_path}  ({new_w}×{new_h}px)")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(1)

    bg = "black"
    if len(sys.argv) >= 4:
        bg = sys.argv[3]

    process(sys.argv[1], sys.argv[2], bg_color=bg)
