# Control por señales EMG del juego Chrome Dino

![ESP32](https://img.shields.io/badge/MCU-ESP32-red) ![Python](https://img.shields.io/badge/Juego-Python%20%2B%20pygame-blue) ![License](https://img.shields.io/badge/License-MIT-green)

> *Surface-EMG controller for a Chrome-Dino-style game: analog front-end (AD620 + 20 Hz HPF + 150 Hz LPF + 60 Hz notch), RMS and hysteresis detection on an ESP32, UDP events and a game written in Python (pygame).*

Proyecto de **Bioingeniería II** (Ingeniería Electrónica, Universidad Distrital Francisco José de Caldas). Electrodos de superficie sobre los bíceps controlan, sin usar teclado, un juego propio inspirado en el dinosaurio de Chrome: el **bíceps derecho hace saltar** al dinosaurio y el **izquierdo lo hace agacharse**.

<p align="center"><img src="docs/poster_vista_previa.png" width="85%" alt="Póster del proyecto"></p>

📄 [Póster completo (PDF)](docs/poster_EMG_Chrome_Dino.pdf)

## Cómo funciona

```
Electrodos ─▶ AD620 (G≈970) ─▶ HPF 20 Hz ─▶ LPF 150 Hz ─▶ Notch 60 Hz ─▶ ESP32 (ADC 12 b, RMS, histéresis) ─UDP/WiFi─▶ juego en pygame
```

| Etapa | Diseño |
|---|---|
| Amplificación | AD620 (amplificador de instrumentación), ganancia ≈ 970 (Rg = 51 Ω), 3 electrodos por canal |
| Nivel DC | Pedestal de 2,0 V (divisor resistivo desde 4 V + seguidor LF353N), para digitalizar señal bipolar con un ADC unipolar |
| Pasa-altos | 2.º orden, 20 Hz. Elimina artefactos de movimiento |
| Pasa-bajos | 4.º orden, 150 Hz. Elimina ruido de alta frecuencia |
| Notch | 4.º orden, 60 Hz. Elimina la interferencia de la red |
| Digitalización | ADC de 12 bits del ESP32 a 1 kHz por canal (GPIO34 y GPIO35); RMS en ventanas de 50 ms: `RMS = sqrt(1/N · Σ xᵢ²)` |
| Transporte | Datagramas UDP por WiFi. Se eligió UDP por su baja latencia: perder un paquete es tolerable, el retardo de TCP no |
| Decisión | En el ESP32, con histéresis independiente por canal: saltar ON 295 / OFF 275 mV, agacharse ON 200 / OFF 80 mV |
| Protocolo | 2 bytes por evento, solo al cambiar de estado: canal (`0x01` saltar, `0x02` agacharse) y estado (`0x01` activo, `0x00` reposo). Puerto 4242 |

### Esquemático

<p align="center"><img src="hardware/esquematico_acondicionamiento_EMG.png" width="100%" alt="Esquemático del acondicionamiento EMG"></p>

### Salida del firmware

El ESP32 reporta por el puerto serie el RMS de cada canal (mV) y su estado (`reposo` / `activo`):

<p align="center"><img src="docs/salida_serial_jump_duck.png" alt="Salida JUMP/DUCK"></p>

En esta captura, el canal de salto marca entre 317,5 y 352,1 mV al activarse y entre 194,9 y 256,6 mV en reposo. El canal de agacharse marca entre 364,0 y 368,3 mV estando activo.

## Cómo ejecutarlo

### Juego

Requiere Python 3.

```bash
pip install -r requirements.txt
python emg_dino.py
```

| Acción | EMG | Teclado |
|---|---|---|
| Saltar | Bíceps derecho | `Espacio` o `↑` |
| Agacharse | Bíceps izquierdo | `S` o `↓` |
| Cambiar de personaje (menú) | Saltar ×1 | `←` / `→` |
| Jugar (menú) | Saltar ×2 | `Enter` |
| Reiniciar (fin del juego) | Saltar ×2 | `R` o `Enter` |
| Volver al menú (fin del juego) | Agacharse ×2 | `Esc` |

Se puede probar sin ESP32 usando el teclado. `D` muestra las zonas de colisión.

### Firmware

1. Abre `firmware/emg_dual_channel/emg_dual_channel.ino` en Arduino IDE con el core **ESP32 3.x**.
2. Copia `secrets.example.h` como `secrets.h`, en la misma carpeta, y escribe tu red WiFi y la IP del PC. `secrets.h` está en `.gitignore`.
3. Carga el firmware. El PC y el ESP32 deben estar en la misma red, y el firewall debe permitir UDP en el puerto 4242.

## Resultados y limitaciones

- El juego se juega completo con contracciones musculares, sin ningún dispositivo de entrada externo.
- **La colocación de los electrodos es el factor crítico.** Una ubicación imprecisa genera comandos erróneos o ninguna activación. Hace falta un protocolo de colocación por usuario antes de cada sesión.
- Los umbrales están fijos en el firmware. Para ajustarlos a cada usuario hay que cambiar las constantes `THRESHOLD_*` y volver a cargarlo.
- Es un prototipo académico, no un dispositivo médico.

## Trabajo futuro

Mapear más grupos musculares a más acciones. Aplicación concreta en accesibilidad: personas con ausencia de miembros superiores podrían jugar o controlar otras plataformas sin periféricos convencionales.

## Estructura del repositorio

```
├── emg_dino.py            Juego y receptor UDP
├── process_sprites.py     Utilidad para preparar sprites
├── assets/                Sprites del juego
├── firmware/              Firmware del ESP32
├── hardware/              Esquemático
└── docs/                  Póster y capturas
```

> **Nota sobre el póster:** menciona `pynput`, umbrales configurables desde la interfaz y un pedestal de 2,5 V. El código publicado aquí usa un juego propio en `pygame`, umbrales en el firmware y un pedestal de 2,0 V, como muestra el esquemático.

## Autores

[Hosman Javier Nieto Cruz](https://github.com/oHs-coder) · [Joel Eduardo Reyes Barrios](https://github.com/joel05reyes) · [Estefanía Polo Molano](https://github.com/Esteffannia). Universidad Distrital Francisco José de Caldas, Bogotá.

## Licencia y atribución

[MIT](LICENSE). **Si usas o te basas en este trabajo, menciona a sus autores** ([`CITATION.cff`](CITATION.cff)).
