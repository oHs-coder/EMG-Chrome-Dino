# Control por señales EMG del juego Chrome Dino

![ESP32](https://img.shields.io/badge/MCU-ESP32-red) ![Python](https://img.shields.io/badge/GUI-Python-blue) ![License](https://img.shields.io/badge/License-MIT-green)

> *Surface-EMG interface that plays the Chrome Dino game: analog front-end (AD620 + 20 Hz HPF + 150 Hz LPF + 60 Hz notch), RMS on an ESP32, UDP streaming and a Python GUI that injects key presses.*

Proyecto de **Bioinstrumentación 2** (Ingeniería Electrónica, Universidad Distrital Francisco José de Caldas). Dos electrodos de superficie sobre los bíceps controlan el juego sin usar teclado: el **bíceps derecho hace saltar** al dinosaurio y el **izquierdo lo hace agacharse**.

<p align="center"><img src="docs/poster_vista_previa.png" width="85%" alt="Póster del proyecto"></p>

📄 [Póster completo (PDF)](docs/poster_EMG_Chrome_Dino.pdf)

## Cómo funciona

```
Electrodos ─▶ AD620 (G=1000) ─▶ HPF 20 Hz ─▶ LPF 150 Hz ─▶ Notch 60 Hz ─▶ ESP32 (ADC 12 b, RMS) ─UDP/WiFi─▶ GUI Python ─▶ tecla
```

| Etapa | Diseño |
|---|---|
| Amplificación | AD620 (amplificador de instrumentación), ganancia 1000, 3 electrodos por canal |
| Nivel DC | Pedestal de 2,5 V (divisor resistivo + seguidor LF353N), para digitalizar señal bipolar con un ADC unipolar |
| Pasa-altos | 2.º orden, 20 Hz. Elimina artefactos de movimiento |
| Pasa-bajos | 4.º orden, 150 Hz. Elimina ruido de alta frecuencia |
| Notch | 4.º orden, 60 Hz. Elimina la interferencia de la red |
| Digitalización | ADC de 12 bits del ESP32; RMS por ventana: `RMS = sqrt(1/N · Σ xᵢ²)` |
| Transporte | Datagramas UDP por WiFi. Se eligió UDP por su baja latencia: perder un paquete es tolerable, el retardo de TCP no |
| Decisión | Dos umbrales configurables sobre el RMS: salto (umbral alto) y agacharse (umbral bajo), con tiempo de reenfriamiento ajustable. Las teclas se envían con `pynput` |

### Esquemático

<p align="center"><img src="hardware/esquematico_acondicionamiento_EMG.png" width="100%" alt="Esquemático del acondicionamiento EMG"></p>

### Salida de la interfaz

El ESP32 reporta el RMS de cada canal y la GUI muestra el estado (`reposo` / `activo`) de cada acción:

<p align="center"><img src="docs/salida_serial_jump_duck.png" alt="Salida JUMP/DUCK"></p>

Según el póster, durante la sesión de prueba los valores RMS del estado activo superan consistentemente 360 y los de reposo se mantienen por debajo de 260, una separación suficiente para clasificar sin ambigüedad.

## Resultados y limitaciones

- El juego se juega completo con contracciones musculares, sin ningún dispositivo de entrada externo.
- **La colocación de los electrodos es el factor crítico.** Una ubicación imprecisa genera comandos erróneos o ninguna activación. Hace falta un protocolo de colocación por usuario antes de cada sesión.
- Los umbrales se calibran por usuario desde la GUI.

## Trabajo futuro

Mapear más grupos musculares a más acciones. Aplicación concreta en accesibilidad: personas con ausencia de miembros superiores podrían jugar o controlar otras plataformas sin periféricos convencionales.

## Estado del repositorio

Este repositorio documenta el diseño con el póster y el esquemático. **El firmware del ESP32 y la GUI en Python todavía no están publicados aquí.**

## Autores

Hosman Javier Nieto Cruz · Joel Eduardo Reyes Barrios · Estefanía Polo Molano. Universidad Distrital Francisco José de Caldas, Bogotá.

## Licencia y atribución

[MIT](LICENSE). **Si usas o te basas en este trabajo, menciona a sus autores** ([`CITATION.cff`](CITATION.cff)).
