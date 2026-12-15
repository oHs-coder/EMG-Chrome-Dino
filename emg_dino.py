"""
EMG Dino — Juego controlado por señal EMG
Bioingeniería II — Grupo 2

Teclado (sin ESP32):  ESPACIO = saltar  |  S = agacharse
UDP: float32 4 bytes, puerto 4242
"""

import pygame, socket, struct, threading, random, math, os, sys

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ASSETS   = os.path.join(BASE_DIR, "assets")

W, H        = 800, 450
FPS         = 60
GROUND_Y    = 380
GRAVITY     = 1600.0   # reducida (era 1800) → salto más suave a menor velocidad
JUMP_VY     = -870.0   # reducida (era -920) → proporcional a la velocidad

C_BG     = (245, 240, 225)
C_GROUND = (175, 158, 118)
C_SOIL   = (145, 125,  90)
C_DARK   = ( 60,  50,  40)
C_ACCENT = ( 90, 130, 100)
C_WHITE  = (255, 255, 255)
C_GRAY   = (160, 150, 140)
C_RED    = (180,  60,  50)
C_AMBER  = (200, 160,  50)

UDP_PORT      = 4242

# ── Protocolo ESP32 → Python ──────────────────────────────────────────────────
# Cada paquete UDP son 2 bytes:
#   Byte 0 — CANAL:  0x01 = músculo SALTAR  |  0x02 = músculo AGACHARSE
#   Byte 1 — ESTADO: 0x01 = contracción activa  |  0x00 = reposo
#
# Fallback de compatibilidad: si llegan 4 bytes (float legacy) se ignoran
# los umbrales y se usan los valores RMS con los thresholds originales.
# ─────────────────────────────────────────────────────────────────────────────
CANAL_SALTAR    = 0x01
CANAL_AGACHAR   = 0x02
ESTADO_ACTIVO   = 0x01
ESTADO_REPOSO   = 0x00

# Solo para el fallback de float legacy
RMS_JUMP_TH   = 80.0
RMS_DUCK_TH   = 40.0
RMS_SMOOTHING = 0.25


# ══════════════════════════════════════════════════════════════════════════════
class UDPReceiver(threading.Thread):
    """
    Recibe paquetes UDP del ESP32.

    Protocolo principal (2 bytes):
        [canal: 1B][estado: 1B]
        canal  = 0x01 → saltar    | 0x02 → agacharse
        estado = 0x01 → activo    | 0x00 → reposo

    Fallback (4 bytes, float32 legacy):
        Se interpreta como RMS en mV y se aplican los umbrales.
    """
    def __init__(self):
        super().__init__(daemon=True)
        # Estado binario directo — lo que usa el juego
        self.jump_active = False   # músculo 1 contraído
        self.duck_active = False   # músculo 2 contraído

        # Expuesto para la barra RMS del HUD (solo modo legacy)
        self.rms       = 0.0
        self._rms_raw  = 0.0

        self.connected       = False
        self.packets_received = 0       # diagnóstico: paquetes recibidos total
        self.last_sender      = "—"     # última IP:puerto que envió datos
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._sock.settimeout(0.05)
        try:
            self._sock.bind(("", UDP_PORT))
            self.connected = True
            print(f"[UDP] Escuchando en :{UDP_PORT}")
        except OSError as e:
            print(f"[UDP] Error: {e}")

    def run(self):
        while True:
            try:
                data, addr = self._sock.recvfrom(64)
                
                # --- AGREGA ESTE PRINT PARA DEPURAR ---
                print(f"[DEBUG UDP] Llegaron {len(data)} bytes desde {addr[0]}")
                
                self.packets_received += 1
                self.last_sender = f"{addr[0]}:{addr[1]}"

                if len(data) == 2:
                    # ── Protocolo principal: 2 bytes ──────────────────────────
                    canal, estado = data[0], data[1]
                    activo = (estado == ESTADO_ACTIVO)
                    if canal == CANAL_SALTAR:
                        self.jump_active = activo
                    elif canal == CANAL_AGACHAR:
                        self.duck_active = activo

            except (socket.timeout, Exception) as e:
                # Si es timeout lo ignoramos, pero si es otro error, lo imprimimos
                if not isinstance(e, socket.timeout):
                    print(f"[DEBUG ERROR HILO] {e}")

# ══════════════════════════════════════════════════════════════════════════════
def load_img(name: str, scale: float = 1.0) -> pygame.Surface:
    path = os.path.join(ASSETS, name)
    if os.path.exists(path):
        img = pygame.image.load(path).convert_alpha()
        # Si la escala no es 1.0, cambiamos el tamaño de la imagen
        if scale != 1.0:
            w, h = img.get_size()
            img = pygame.transform.scale(img, (int(w * scale), int(h * scale)))
        return img
    # Placeholder si falta el archivo
    s = pygame.Surface((64, 64), pygame.SRCALPHA)
    s.fill((200, 50, 50, 180))
    return s

def load_all_sprites() -> dict:
    # 0.7 significa que será el 70% de su tamaño original. 
    # Cambia este número a 0.5 si lo quieres a la mitad, o 0.8 si lo quieres un poco más grande.
    escala_dino = 0.7 

    return {
        # Carnotauro (aplicamos la escala)
        "carno_run":  [load_img("carno_run0.png", escala_dino), load_img("carno_run1.png", escala_dino)],
        "carno_jump": [load_img("carno_jump.png", escala_dino)],
        "carno_duck": [load_img("carno_duck.png", escala_dino)],
        "carno_idle": [load_img("carno_run0.png", escala_dino)],

        # Espinosaurio (mismo factor de escala)
        "spino_run":  [load_img("spino_run0.png", escala_dino), load_img("spino_run1.png", escala_dino)],
        "spino_jump": [load_img("spino_jump.png", escala_dino)],   # reusar hasta tener sprite propio
        "spino_duck": [load_img("spino_duck.png", escala_dino)],   # ídem
        "spino_idle": [load_img("spino_run0.png", escala_dino)],

        # Enemigos (se quedan en tamaño normal sin escala)
        "skull_small": [load_img("enemy_skull_small.png")],
        "skull_large": [load_img("enemy_skull_large.png")],
        "ribcage":     [load_img("enemy_ribcage.png")],
        "tarpit":      [load_img("enemy_tarpit_0.png"), load_img("enemy_tarpit_1.png")],
        "ptero":       [load_img("enemy_ptero_up.png"), load_img("enemy_ptero_down.png")],
    }

# ══════════════════════════════════════════════════════════════════════════════
class AnimSprite:
    """Animador simple: cicla frames a una velocidad dada."""
    def __init__(self, frames: list, fps: float = 8.0):
        self.frames = frames
        self.fps    = fps
        self._t     = 0.0
        self._idx   = 0

    def update(self, dt: float):
        if len(self.frames) < 2:
            return
        self._t += dt
        if self._t >= 1.0 / self.fps:
            self._t   = 0.0
            self._idx = (self._idx + 1) % len(self.frames)

    @property
    def image(self) -> pygame.Surface:
        return self.frames[self._idx]

    def reset(self):
        self._t = 0.0; self._idx = 0


# ══════════════════════════════════════════════════════════════════════════════
class Player:
    ANIM_FPS = 10.0

    def __init__(self, sprites: dict, char: str = "carnotaurus"):
        self.char = char  # Guardamos el personaje actual
        
        # Elegir prefijo según personaje seleccionado
        prefix = "spino" if char == "spinosaurus" else "carno"

        self.anims = {
            "run":  AnimSprite(sprites[f"{prefix}_run"],  fps=self.ANIM_FPS),
            "jump": AnimSprite(sprites[f"{prefix}_jump"], fps=self.ANIM_FPS),
            "duck": AnimSprite(sprites[f"{prefix}_duck"], fps=self.ANIM_FPS),
            "idle": AnimSprite(sprites[f"{prefix}_idle"], fps=4.0),
        }
        self.state    = "idle"
        self.vy       = 0.0
        self.x        = 90.0
        self.on_floor = True

        # Calcular floor_y con el sprite de run
        spr_h    = sprites[f"{prefix}_run"][0].get_height()
        self.y   = float(GROUND_Y - spr_h)
        self._floor_y = self.y

    # ── update ────────────────────────────────────────────────────────────────
    def update(self, dt: float, jump: bool, duck: bool):
        # Gravedad
        if not self.on_floor:
            self.vy += GRAVITY * dt
        self.y = min(self.y + self.vy * dt, self._floor_y)
        if self.y >= self._floor_y:
            self.y = self._floor_y
            self.vy = 0.0
            self.on_floor = True

        # Salto (flanco gestionado externamente)
        if jump and self.on_floor and self.state != "duck":
            self.vy = JUMP_VY
            self.on_floor = False

        # Estado
        if not self.on_floor:
            self.state = "jump"
        elif duck and self.on_floor:
            self.state = "duck"
        else:
            self.state = "run"

        self.anims[self.state].update(dt)

    # ── hitbox ────────────────────────────────────────────────────────────────
    def rects(self) -> list:
        spr    = self.anims[self.state].image
        sw, sh = spr.get_width(), spr.get_height()
        x      = int(self.x)
        y      = int(self.y)

        # =====================================================================
        # LÓGICA DEL ESPINOSAURIO
        # =====================================================================
        if self.char == "spinosaurus":
            # Márgenes del Spino
            off_l   = int(sw * 0.25)
            off_r   = int(sw * 0.35)
            inner_w = sw - off_l - off_r

            rect_body = pygame.Rect(
                x + off_l,
                y + int(sh * 0.45),
                inner_w,
                int(sh * 0.50),
            )

            if self.state == "duck":
                return [rect_body]

            # Hitbox del Cuello (exclusivo del Spino)
            neck_l = off_l + int(inner_w * 0.20)
            neck_r = off_r + int(inner_w * 0.30)
            rect_neck = pygame.Rect(
                x + 30 + neck_l,
                y + int(sh * 0.08),
                sw - neck_l - neck_r,
                int(sh * 0.30),
            )

            # Hitbox de la Cabeza
            head_l = off_l + int(inner_w * 0.50)
            head_r = off_r + int(inner_w * 0.20)
            rect_head = pygame.Rect(
                x + 80 + head_l,
                y + int(sh * 0.08),
                sw - head_l - head_r,
                int(sh * 0.30),
            )

            return [rect_body, rect_neck, rect_head]

        # =====================================================================
        # LÓGICA ORIGINAL DEL CARNOTAURO
        # =====================================================================
        else:
            # Márgenes horizontales compartidos
            off_l   = int(sw * 0.07) + int(sw * 0.12)
            off_r   = int(sw * 0.20) + int(sw * 0.08)
            inner_w = sw - off_l - off_r

            rect_body = pygame.Rect(
                x + off_l,
                y + int(sh * 0.45),
                inner_w,
                int(sh * 0.50),
            )

            if self.state == "duck":
                return [rect_body]

            head_l = off_l + int(inner_w * 0.90)
            head_r = off_r + int(inner_w * 0.10)
            rect_head = pygame.Rect(
                x + head_l,
                y + int(sh * 0.10),
                sw + 25 - head_l - head_r,
                int(sh * 0.34),
            )

            return [rect_body, rect_head]

    def draw(self, surf: pygame.Surface):
        spr = self.anims[self.state].image
        # Bob al correr
        bob = int(math.sin(pygame.time.get_ticks() * 0.015) * 2) if self.state == "run" else 0
        surf.blit(spr, (int(self.x), int(self.y) + bob))
# ══════════════════════════════════════════════════════════════════════════════
class Obstacle:
    def __init__(self, x: float, speed: float, anim: AnimSprite,
                 ground_offset: int = 0, air_y: float = None):
        self.x      = x
        self.speed  = speed
        self.anim   = anim
        self.alive  = True
        # Si air_y definido → obstáculo aéreo; si no → en suelo
        self._air_y      = air_y
        self._ground_off = ground_offset  # px sobre el suelo
        self._wave_t     = 0.0

    def update(self, dt: float):
        self.x -= self.speed * dt
        self.anim.update(dt)
        self._wave_t += dt
        if self.x + self.anim.image.get_width() < -10:
            self.alive = False

    def _pos(self):
        img = self.anim.image
        if self._air_y is not None:
            ay = self._air_y + math.sin(self._wave_t * 3.0) * 12
            return int(self.x), int(ay)
        else:
            return int(self.x), GROUND_Y - img.get_height() - self._ground_off

    def rect(self) -> pygame.Rect:
        img = self.anim.image
        ox, oy = self._pos()
        # 20% de margen horizontal y 15% vertical → hitbox más pequeño que el sprite
        mx = int(img.get_width()  * 0.20)
        my = int(img.get_height() * 0.15)
        return pygame.Rect(ox+mx, oy+my, img.get_width()-mx*2, img.get_height()-my*2)

    def draw(self, surf: pygame.Surface):
        ox, oy = self._pos()
        surf.blit(self.anim.image, (ox, oy))


# ══════════════════════════════════════════════════════════════════════════════
class Spawner:
    def __init__(self, sprites: dict):
        self._spr   = sprites
        self._timer = 0.0
        self._next  = 2.0
        self._rng   = random.Random()

    # Ahora aceptamos el parámetro player_char
    def update(self, dt: float, speed: float, obstacles: list, player_char: str):
        self._timer += dt
        if self._timer < self._next:
            return
        self._timer = 0.0
        mn = max(0.85, 2.4 - speed/580)
        mx = max(1.5,  4.0 - speed/580)
        self._next = self._rng.uniform(mn, mx)

        kind = self._rng.choices(
            ["skull_s","ribcage","tarpit","ptero"],
            weights=[30, 20, 12, 20]
        )[0]

        if kind == "skull_s":
            obs = Obstacle(W+10, speed, AnimSprite(self._spr["skull_small"], fps=1))
        elif kind == "ribcage":
            obs = Obstacle(W+10, speed, AnimSprite(self._spr["ribcage"], fps=1), ground_offset=2)
        elif kind == "tarpit":
            obs = Obstacle(W+10, speed, AnimSprite(self._spr["tarpit"], fps=4), ground_offset=-4)
        else:  # ptero
            ptero_h = self._spr["ptero"][0].get_height()
            dino_h  = self._spr["carno_run"][0].get_height()
            
            # Altura base original (para el carno)
            base_air_y = GROUND_Y - dino_h + int(dino_h * 0.28) - ptero_h
            
            air_y = base_air_y
            
            # ── LÓGICA PARA SUBIR EL PTERO AL SPINO ──
            if player_char == "spinosaurus":
                # Subimos el ptero 35 pixeles para que libre la aleta en teoría
                # pero que aún requiera agacharse.
                air_y -= 20
                
            obs = Obstacle(W+10, speed, AnimSprite(self._spr["ptero"], fps=6), air_y=air_y)

        obstacles.append(obs)

# ══════════════════════════════════════════════════════════════════════════════
class Background:
    def __init__(self):
        # Repartimos las nubes en un rango vertical más alto (de 20 a 180)
        self._clouds = [(random.randint(0, W), random.randint(20, 180)) for _ in range(6)]
        self._cacti  = [(random.randint(0, W), random.randint(55, 95)) for _ in range(4)]

    def update(self, dt: float, speed: float):
        self._clouds = [((x - speed*0.07*dt) % (W+90) - 45, y) for x,y in self._clouds]
        self._cacti  = [((x - speed*0.28*dt) % (W+70) - 35, h) for x,h in self._cacti ]

    def draw(self, surf: pygame.Surface):
        # Subimos y hacemos un poquito más grande el sol
        pygame.draw.circle(surf, (255, 228, 150), (680, 65), 30)
        # Nubes
        for x, y in self._clouds:
            for dx, dy, r in [(0,0,16),(17,0,20),(-13,5,13),(28,5,13)]:
                pygame.draw.circle(surf, (228, 222, 208), (int(x+dx), int(y+dy)), r)
        # Cactus decorativos
        for x, h in self._cacti:
            _draw_cactus(surf, int(x), GROUND_Y, h, C_GRAY)
def _draw_cactus(surf, x, base, h, color):
    pygame.draw.rect(surf, color, (x-4, base-h,   8, h))
    pygame.draw.rect(surf, color, (x-16, base-h+h//3, 12, 5))
    pygame.draw.rect(surf, color, (x-16, base-h+h//3-h//5, 5, h//5))
    pygame.draw.rect(surf, color, (x+4,  base-h+h//2, 12, 5))
    pygame.draw.rect(surf, color, (x+11, base-h+h//2-h//6, 5, h//6))


# ══════════════════════════════════════════════════════════════════════════════
def draw_rms_bar(surf, udp, x, y, bw, bh, font):
    """Muestra estado EMG + diagnóstico de red en el HUD."""
    half = bw // 2 - 4

    # ── Botón SALTAR ──────────────────────────────────────────────────────────
    col_up = C_ACCENT if udp.jump_active else C_GRAY
    pygame.draw.rect(surf, col_up, (x, y, half, bh), border_radius=3)
    lu = font.render("▲ SALTAR", True, C_WHITE if udp.jump_active else C_DARK)
    surf.blit(lu, (x + 4, y + 1))

    # ── Botón AGACHARSE ───────────────────────────────────────────────────────
    col_dn = C_RED if udp.duck_active else C_GRAY
    pygame.draw.rect(surf, col_dn, (x + half + 8, y, half, bh), border_radius=3)
    ld = font.render("▼ AGACH.", True, C_WHITE if udp.duck_active else C_DARK)
    surf.blit(ld, (x + half + 12, y + 1))

    # ── Diagnóstico de red ────────────────────────────────────────────────────
    if udp.packets_received == 0:
        # Nunca recibió nada → advertencia roja
        warn = font.render(f"UDP:{UDP_PORT} SIN DATOS — verifica IP/firewall", True, C_RED)
        surf.blit(warn, (x, y - 14))
    else:
        # Mostrar contador y última IP que envió
        info = font.render(f"UDP ok  pkts={udp.packets_received}  de {udp.last_sender}", True, C_ACCENT)
        surf.blit(info, (x, y - 14))


# ══════════════════════════════════════════════════════════════════════════════
def screen_selection(surf, clock, sprites, udp):
    """
    Navegación con dos botones EMG (salto = ARRIBA, agacharse = ABAJO).
    Se agregó un COOLDOWN de 5 segundos después de cada acción para evitar rebotes musculares.
    """
    DOUBLE_WINDOW = 5.0    # Ventana para hacer el doble pulso (segundos)
    COOLDOWN_TIME = 5.0    # Bloqueo tras acción de 1 pulso (cambio de personaje)

    font_t = pygame.font.SysFont("monospace", 26, bold=True)
    font_s = pygame.font.SysFont("monospace", 14)
    font_x = pygame.font.SysFont("monospace", 11)

    chars  = ["carnotaurus", "spinosaurus"]
    labels = ["CARNOTAURO", "ESPINOSAURIO"]
    sel    = 0

    idle_anims = {
        "carnotaurus": AnimSprite(sprites["carno_run"], fps=6),
        "spinosaurus": AnimSprite(sprites["spino_run"], fps=6),
    }

    _prev_up   = False 
    _prev_dn   = False 
    _up_count  = 0 
    _dn_count  = 0 
    _up_timer  = 0.0 
    _dn_timer  = 0.0 
    
    _cooldown  = 0.0       # <--- Nuevo temporizador de bloqueo

    _feedback_msg  = ""
    _feedback_time = 0.0
    FEEDBACK_DUR   = 0.8 

    _show_up = False
    _show_dn = False

    while True:
        dt = clock.tick(60) / 1000.0
        for anim in idle_anims.values():
            anim.update(dt)

        for ev in pygame.event.get():
            if ev.type == pygame.QUIT:
                pygame.quit(); sys.exit()
            if ev.type == pygame.KEYDOWN:
                if ev.key == pygame.K_RIGHT: sel = (sel + 1) % len(chars)
                if ev.key == pygame.K_LEFT:  sel = (sel - 1) % len(chars)
                if ev.key in (pygame.K_RETURN, pygame.K_SPACE):
                    return chars[sel]
                if ev.key == pygame.K_ESCAPE:
                    pygame.quit(); sys.exit()

        # ── Lógica de Bloqueo (Cooldown) ──────────────────────────────────────
        if _cooldown > 0:
            _cooldown -= dt
            # Mientras haya cooldown, ignoramos la señal de los músculos
            btn_up = False
            btn_dn = False
            _show_up = False
            _show_dn = False
        else:
            # Si no hay cooldown, leemos los músculos normalmente
            keys    = pygame.key.get_pressed()
            btn_up  = udp.jump_active or keys[pygame.K_SPACE] or keys[pygame.K_UP]
            btn_dn  = udp.duck_active or keys[pygame.K_s]     or keys[pygame.K_DOWN]
            
            _show_up = btn_up
            _show_dn = btn_dn

        # ── Detectar flancos de subida ────────────────────────────────────────
        up_edge = btn_up and not _prev_up
        dn_edge = btn_dn and not _prev_dn
        _prev_up = btn_up
        _prev_dn = btn_dn

        # ── Lógica de ventana de doble pulsación ARRIBA ───────────────────────
        if up_edge:
            _up_count += 1
            if _up_count == 1:
                _up_timer = 0.0
            elif _up_count >= 2:
                # Segundo pulso dentro de la ventana → acción inmediata
                return chars[sel]
        if _up_count == 1:
            _up_timer += dt
            if _up_timer > DOUBLE_WINDOW:
                # Ventana expiró con solo 1 pulso → cambio de personaje
                sel = (sel + 1) % len(chars)
                _feedback_msg  = "CAMBIO DE PERSONAJE"
                _feedback_time = FEEDBACK_DUR
                _cooldown = COOLDOWN_TIME
                _up_count = 0
                _up_timer = 0.0

        # ── Lógica de ventana de doble pulsación ABAJO ────────────────────────
        if dn_edge:
            _dn_count += 1
            if _dn_count == 1:
                _dn_timer = 0.0
            elif _dn_count >= 2:
                # Segundo pulso dentro de la ventana → salir inmediato
                pygame.quit(); sys.exit()
        if _dn_count == 1:
            _dn_timer += dt
            if _dn_timer > DOUBLE_WINDOW:
                # Ventana expiró con solo 1 pulso → ignorar
                _dn_count = 0
                _dn_timer = 0.0

        if _feedback_time > 0:
            _feedback_time -= dt

        # ══════════════════════════════════════════════════════════════════════
        # RENDER
        # ══════════════════════════════════════════════════════════════════════
        surf.fill(C_BG)

        tl = font_t.render("ELIGE TU DINOSAURIO", True, C_DARK)
        surf.blit(tl, (W//2 - tl.get_width()//2, 18))

        card_xs = [W//3, 2*W//3]
        for i, (cx, lbl) in enumerate(zip(card_xs, labels)):
            active = (i == sel)
            cr = pygame.Rect(cx - 95, 58, 190, 175)

            if active:
                pulse = int(abs(math.sin(pygame.time.get_ticks() * 0.004)) * 4)
                cr_glow = cr.inflate(pulse * 2, pulse * 2)
                pygame.draw.rect(surf, (*C_ACCENT, 80), cr_glow, border_radius=12)

            pygame.draw.rect(surf, C_ACCENT if active else (210, 204, 195), cr, border_radius=10)
            pygame.draw.rect(surf, C_DARK,   cr, 2, border_radius=10)

            spr = idle_anims[chars[i]].image
            sx  = cx - spr.get_width() // 2
            sy  = 72 + (130 - spr.get_height()) // 2
            surf.blit(spr, (sx, sy))

            for li, line in enumerate(lbl.split("\n")):
                col = C_WHITE if active else C_DARK
                lt  = font_s.render(line, True, col)
                surf.blit(lt, (cx - lt.get_width() // 2, 203 + li * 17))

        _draw_button_indicators(surf, _show_up, _show_dn,
                                _up_count, _dn_count,
                                _up_timer, _dn_timer, DOUBLE_WINDOW, font_x)

        y_hint = H - 110
        
        # Muestra una advertencia si los músculos están bloqueados
        if _cooldown > 0:
            msg = f"MÚSCULOS BLOQUEADOS... RELAJA EL BRAZO ({int(_cooldown + 1)}s)"
            warn = font_x.render(msg, True, C_RED)
            surf.blit(warn, (W//2 - warn.get_width()//2, y_hint - 20))

        hints = [
            ("▲  ×1  →  Cambiar personaje",  C_ACCENT),
            ("▲  ×2  →  ¡JUGAR!",            C_ACCENT),
            ("▼  ×2  →  Salir",              C_RED),
        ]
        for hi, (txt, col) in enumerate(hints):
            ht = font_x.render(txt, True, col)
            surf.blit(ht, (W//2 - ht.get_width()//2, y_hint + hi * 16))

        if _feedback_time > 0:
            alpha = min(255, int(_feedback_time / FEEDBACK_DUR * 255))
            fb = font_s.render(_feedback_msg, True, C_ACCENT)
            surf.blit(fb, (W//2 - fb.get_width()//2, H//2 - 10))

        draw_rms_bar(surf, udp, 16, H - 26, 190, 14, font_x)
        pygame.display.flip()


def _draw_button_indicators(surf, up_active, dn_active,
                             up_count, dn_count,
                             up_timer, dn_timer, window, font):
    """Dibuja dos botones visuales con contador de pulsos y barra de ventana."""
    bw, bh = 56, 30
    pad    = 12
    x_base = W - bw * 2 - pad * 3
    y_base = H - bh - pad

    for idx, (label, active, count, timer) in enumerate([
        ("▲ SALTAR", up_active, up_count, up_timer),
        ("▼ AGACH.",  dn_active, dn_count, dn_timer),
    ]):
        bx = x_base + idx * (bw + pad)
        by = y_base

        # Fondo del botón
        col_bg  = C_ACCENT if active else C_GRAY
        col_brd = C_DARK
        pygame.draw.rect(surf, col_bg,  (bx, by, bw, bh), border_radius=6)
        pygame.draw.rect(surf, col_brd, (bx, by, bw, bh), 2, border_radius=6)

        # Texto del botón
        lt = font.render(label, True, C_WHITE)
        surf.blit(lt, (bx + bw//2 - lt.get_width()//2, by + 4))

        # Contador de pulsos (puntitos)
        for d in range(min(count, 2)):
            dot_x = bx + 10 + d * 14
            dot_y = by + bh - 8
            pygame.draw.circle(surf, C_WHITE, (dot_x, dot_y), 4)
            pygame.draw.circle(surf, C_DARK,  (dot_x, dot_y), 4, 1)

        # Barra de progreso de la ventana temporal
        if count > 0 and timer < window:
            ratio  = timer / window
            bar_w  = int(bw * (1.0 - ratio))   # se vacía al pasar el tiempo
            bar_col = (220, 180, 60)
            if bar_w > 0:
                pygame.draw.rect(surf, bar_col, (bx, by + bh + 2, bar_w, 3))


# ══════════════════════════════════════════════════════════════════════════════
def screen_game_over(surf, clock, score, hi, udp):
    DOUBLE_WINDOW = 5.0    # Ventana para hacer el doble pulso (segundos)

    font_b = pygame.font.SysFont("monospace", 34, bold=True)
    font_m = pygame.font.SysFont("monospace", 18)
    font_s = pygame.font.SysFont("monospace", 14)
    font_x = pygame.font.SysFont("monospace", 11)

    # Para no saturar la transparencia al dibujarla repetidamente,
    # tomamos una "foto" del último frame del juego.
    bg_snapshot = surf.copy()
    
    ov = pygame.Surface((W, H), pygame.SRCALPHA)
    ov.fill((245, 240, 225, 210))

    # Variables de estado para los botones
    _prev_up   = False
    _prev_dn   = False
    _up_count  = 0
    _dn_count  = 0
    _up_timer  = 0.0
    _dn_timer  = 0.0

    _show_up = False
    _show_dn = False

    while True:
        dt = clock.tick(60) / 1000.0

        for ev in pygame.event.get():
            if ev.type == pygame.QUIT:
                pygame.quit(); sys.exit()
            # Teclas rápidas por si se necesita probar en teclado
            if ev.type == pygame.KEYDOWN:
                if ev.key == pygame.K_ESCAPE:
                    return "menu"
                if ev.key in (pygame.K_r, pygame.K_RETURN):
                    return "restart"

        # ── Leer botones ──────────────────────────────────────────────────────
        keys    = pygame.key.get_pressed()
        btn_up  = udp.jump_active or keys[pygame.K_SPACE] or keys[pygame.K_UP]
        btn_dn  = udp.duck_active or keys[pygame.K_s]     or keys[pygame.K_DOWN]

        _show_up = btn_up
        _show_dn = btn_dn

        up_edge = btn_up and not _prev_up
        dn_edge = btn_dn and not _prev_dn
        _prev_up = btn_up
        _prev_dn = btn_dn

        # ── Lógica doble pulsación ARRIBA -> REINICIAR ────────────────────────
        if up_edge:
            _up_count += 1
            if _up_count == 1:
                _up_timer = 0.0
            elif _up_count >= 2:
                return "restart"
        if _up_count == 1:
            _up_timer += dt
            if _up_timer > DOUBLE_WINDOW:
                # Ventana expiró con 1 pulso → ignorar
                _up_count = 0
                _up_timer = 0.0

        # ── Lógica doble pulsación ABAJO -> MENÚ ──────────────────────────────
        if dn_edge:
            _dn_count += 1
            if _dn_count == 1:
                _dn_timer = 0.0
            elif _dn_count >= 2:
                return "menu"
        if _dn_count == 1:
            _dn_timer += dt
            if _dn_timer > DOUBLE_WINDOW:
                # Ventana expiró con 1 pulso → ignorar
                _dn_count = 0
                _dn_timer = 0.0

        # ══════════════════════════════════════════════════════════════════════
        # RENDER
        # ══════════════════════════════════════════════════════════════════════
        surf.blit(bg_snapshot, (0, 0)) # Pintar el último frame del juego
        surf.blit(ov, (0, 0))          # Pintar capa semitransparente encima

        t1 = font_b.render("JUEGO TERMINADO", True, C_DARK)
        surf.blit(t1, (W//2 - t1.get_width()//2, 65))

        t2 = font_m.render(f"Puntaje  {score:05d}     Récord  {hi:05d}", True, C_ACCENT)
        surf.blit(t2, (W//2 - t2.get_width()//2, 125))

        # Texto central de instrucciones
        hints = [
            ("▲  ×2  →  REINICIAR", C_ACCENT),
            ("▼  ×2  →  MENÚ",      C_RED),
        ]
        for hi_idx, (txt, col) in enumerate(hints):
            ht = font_m.render(txt, True, col)
            surf.blit(ht, (W//2 - ht.get_width()//2, 200 + hi_idx * 35))

        # Reutilizamos la barra RMS y los botones del menú general
        draw_rms_bar(surf, udp, 16, H - 26, 190, 14, font_x)
        _draw_button_indicators(surf, _show_up, _show_dn,
                                _up_count, _dn_count,
                                _up_timer, _dn_timer, DOUBLE_WINDOW, font_x)

        pygame.display.flip()

# ══════════════════════════════════════════════════════════════════════════════
def run_game(surf, clock, sprites, udp, char: str = "carnotaurus") -> int:
    player    = Player(sprites, char)
    bg        = Background()
    spawner   = Spawner(sprites)
    obstacles = []

    font_score = pygame.font.SysFont("monospace", 17, bold=True)
    font_small = pygame.font.SysFont("monospace", 11)

    speed   = 300.0   # velocidad inicial 
    score   = 0.0
    score_t = 0.0
    _prev_jump = False
    _debug_hitbox = False   # presionar D para ver hitboxes

    DUCK_HOLD_MIN = 1.0   # segundos mínimos que se mantiene el agache
    _duck_hold_t  = 0.0   # temporizador de hold activo
    _duck_held    = False # True mientras el hold está corriendo

    while True:
        dt = min(clock.tick(FPS) / 1000.0, 0.05)

        for ev in pygame.event.get():
            if ev.type == pygame.QUIT:
                pygame.quit(); sys.exit()
            if ev.type == pygame.KEYDOWN:
                if ev.key == pygame.K_ESCAPE:
                    return int(score)
                if ev.key == pygame.K_d:          # toggle debug hitbox
                    _debug_hitbox = not _debug_hitbox

        keys = pygame.key.get_pressed()
        k_jump = keys[pygame.K_SPACE] or keys[pygame.K_UP]
        k_duck = keys[pygame.K_s]     or keys[pygame.K_DOWN]

        # Botones EMG — directamente del receptor (ya son booleanos)
        emg_jump = udp.jump_active
        emg_duck = udp.duck_active

        # ── Duck hold de 2 s ─────────────────────────────────────────────────
        raw_duck = emg_duck or k_duck
        if raw_duck:
            # Señal activa: arrancar o reiniciar el hold
            _duck_held   = True
            _duck_hold_t = 0.0
        elif _duck_held:
            # Señal ya cesó pero el hold sigue corriendo
            _duck_hold_t += dt
            if _duck_hold_t >= DUCK_HOLD_MIN:
                _duck_held   = False
                _duck_hold_t = 0.0
        effective_duck = _duck_held
        # ─────────────────────────────────────────────────────────────────────

        jump_edge  = (emg_jump or k_jump) and not _prev_jump
        _prev_jump = emg_jump or k_jump

        player.update(dt, jump_edge, effective_duck)
        bg.update(dt, speed)
        # Le pasamos el 'char' (nombre del dino) al spawner
        spawner.update(dt, speed, obstacles, char)
        for obs in obstacles: obs.update(dt)
        obstacles = [o for o in obstacles if o.alive]

        # Puntaje y dificultad
        score_t += dt
        if score_t >= 0.1:
            score_t = 0.0; score += 1
            if int(score) % 100 == 0:
                speed = min(speed + 10, 500)   # máx 500, sube de 10 en 10

        # Colisión — hitbox compuesto (cuerpo + cabeza)
        obs_r = [obs.rect() for obs in obstacles]
        for pr in player.rects():
            for or_ in obs_r:
                if pr.colliderect(or_):
                    return int(score)

        # ── Render ────────────────────────────────────────────────────────────
        surf.fill(C_BG)
        bg.draw(surf)

        # Suelo
        pygame.draw.rect(surf, C_GROUND, (0, GROUND_Y,     W, 8))
        pygame.draw.rect(surf, C_SOIL,   (0, GROUND_Y + 8, W, H - GROUND_Y - 8))
        pygame.draw.line(surf, C_DARK,   (0, GROUND_Y), (W, GROUND_Y), 2)

        for obs in obstacles: obs.draw(surf)
        player.draw(surf)

        # Debug hitbox — presionar D para activar/desactivar
        if _debug_hitbox:
            for pr in player.rects():
                pygame.draw.rect(surf, C_RED, pr, 2)
            for obs in obstacles:
                pygame.draw.rect(surf, (50, 100, 220), obs.rect(), 2)
            dbg = font_small.render("HITBOX ON (D)", True, C_RED)
            surf.blit(dbg, (W//2 - dbg.get_width()//2, 8))

        # HUD
        sc = font_score.render(f"{int(score):05d}", True, C_DARK)
        surf.blit(sc, (W - sc.get_width() - 18, 12))
        spd = font_small.render(f"vel {speed:.0f} px/s", True, C_GRAY)
        surf.blit(spd, (W - spd.get_width() - 18, 34))
        draw_rms_bar(surf, udp, 14, H-24, 185, 13, font_small)

        pygame.display.flip()


# ══════════════════════════════════════════════════════════════════════════════
def main():
    pygame.init()
    surf  = pygame.display.set_mode((W, H), pygame.FULLSCREEN | pygame.SCALED)
    pygame.display.set_caption("EMG Dino — Bioingeniería II")
    clock = pygame.time.Clock()

    udp = UDPReceiver(); udp.start()
    sprites  = load_all_sprites()
    hi_score = 0

    action = "menu"  # Inicia obligando a pasar por el menú

    while True:
        # Solo muestra la selección si el jugador eligió volver al menú
        if action == "menu":
            char = screen_selection(surf, clock, sprites, udp)
        
        # Ejecutar el juego con el personaje elegido
        score  = run_game(surf, clock, sprites, udp, char)
        hi_score = max(hi_score, score)
        
        # Evaluar decisión de la pantalla de pérdida: "restart" o "menu"
        action = screen_game_over(surf, clock, score, hi_score, udp)

if __name__ == "__main__":
    main()