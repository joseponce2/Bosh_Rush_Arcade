import sys
import random
import math
import gc
import array
import os
import pygame as pg

# --- INICIALIZACION SEGURA PARA ANDROID APK NATIVO Y ESCRITORIO ---
os.environ.setdefault("SDL_VIDEO_ALLOW_SCREENSAVER", "0")

try:
    pg.mixer.pre_init(44100, -16, 2, 1024)
except Exception:
    pass

pg.init()

SONIDO_HABILITADO = False
try:
    pg.mixer.init()
    SONIDO_HABILITADO = True
except Exception:
    SONIDO_HABILITADO = False

# --- CONFIGURACION GLOBAL ---
ANCHO_BASE = 800
ALTO_BASE = 600
SCREENRECT = pg.Rect(0, 0, ANCHO_BASE, ALTO_BASE)
FPS = 60

# --- ESTADOS DEL JUEGO ---
ESTADO_MENU = 0
ESTADO_JUEGO = 1
ESTADO_PANTALLA_FINAL = 2

# --- VARIABLES DE CONTROL GENERAL ---
SCORE = 0
VIDAS = 5  
FASE_ACTUAL = 1  
ESTADO_ACTUAL = ESTADO_MENU
GANASTE_JUEGO = False
JUEGO_PAUSADO = False

# --- CONTROL TACTIL ANDROID ---
TOQUE_ACTIVO = False
DEDO_ACTUAL = None
USANDO_TACTIL = False  # Evita doble disparo FINGERDOWN + MOUSEBUTTONDOWN en Android

# Boton Pausa: Esquina inferior izquierda (visual 50x50, area tactil ampliada 74x74)
BTN_PAUSA_RECT = pg.Rect(20, ALTO_BASE - 70, 50, 50)
BTN_PAUSA_HITBOX = BTN_PAUSA_RECT.inflate(24, 24)

# Cruceta / Joystick: Esquina inferior derecha
PAD_CENTRO = (ANCHO_BASE - 85, ALTO_BASE - 85)
PAD_RADIO = 65
PAD_RECT = pg.Rect(PAD_CENTRO[0] - PAD_RADIO - 5, PAD_CENTRO[1] - PAD_RADIO - 5, (PAD_RADIO + 5) * 2, (PAD_RADIO + 5) * 2)
DIR_TACTIL = [0.0, 0.0]

# --- CACHE GLOBAL DE RECURSOS ---
ASSETS = {}
SONIDOS = {}

def _crear_onda(frec_ini, frec_fin, duracion, volumen=0.2, tipo='seno'):
    sample_rate = 22050
    n_samples = int(sample_rate * duracion)
    buf = array.array('h')
    max_amp = int(32767 * volumen)
    fase = 0.0
    for i in range(n_samples):
        progreso = i / n_samples
        frec = frec_ini + (frec_fin - frec_ini) * progreso
        envolvente = (1.0 - progreso) ** 1.5
        fase += (2.0 * math.pi * frec) / sample_rate
        if tipo == 'seno':
            val = math.sin(fase)
        else:
            val = 1.0 if math.sin(fase) >= 0 else -1.0
        buf.append(int(val * max_amp * envolvente))
    return pg.mixer.Sound(buffer=buf)

def inicializar_sonidos():
    try:
        if not pg.mixer.get_init():
            pg.mixer.init(frequency=22050, size=-16, channels=1, buffer=512)
        SONIDOS['disparo'] = _crear_onda(520, 240, 0.06, 0.14, 'seno')
        SONIDOS['hit'] = _crear_onda(220, 140, 0.04, 0.16, 'seno')
        SONIDOS['dano'] = _crear_onda(190, 75, 0.18, 0.28, 'cuadrada')
        SONIDOS['explosion'] = _crear_onda(260, 680, 0.25, 0.25, 'seno')
        SONIDOS['pausa'] = _crear_onda(440, 580, 0.05, 0.15, 'seno')
    except Exception:
        SONIDOS.clear()

def reproducir_sonido(nombre):
    snd = SONIDOS.get(nombre)
    if snd:
        try:
            snd.play()
        except Exception:
            pass

def inicializar_assets():
    # Jugador
    surf_player = pg.Surface((40, 40), pg.SRCALPHA)
    pg.draw.polygon(surf_player, (0, 255, 200), [(20, 0), (0, 40), (40, 40)])
    pg.draw.polygon(surf_player, (255, 255, 255), [(20, 10), (12, 30), (28, 30)])
    pg.draw.rect(surf_player, (255, 100, 0), (8, 38, 6, 4))
    pg.draw.rect(surf_player, (255, 100, 0), (26, 38, 6, 4))
    ASSETS['player'] = surf_player.convert_alpha()

    # Proyectil Jugador
    surf_bala_j = pg.Surface((6, 16), pg.SRCALPHA)
    surf_bala_j.fill((0, 255, 255))
    pg.draw.circle(surf_bala_j, (255, 255, 255), (3, 3), 3)
    ASSETS['bala_jugador'] = surf_bala_j.convert_alpha()

    # Proyectil Enemigo
    surf_bala_e = pg.Surface((12, 12), pg.SRCALPHA)
    pg.draw.circle(surf_bala_e, (255, 50, 50), (6, 6), 6)
    pg.draw.circle(surf_bala_e, (255, 255, 255), (6, 6), 2)
    ASSETS['bala_enemigo'] = surf_bala_e.convert_alpha()

    # Jefe 1
    surf_j1 = pg.Surface((100, 100), pg.SRCALPHA)
    pg.draw.circle(surf_j1, (150, 0, 50), (50, 50), 48, 4)
    pg.draw.circle(surf_j1, (255, 0, 100), (50, 50), 40)
    pg.draw.circle(surf_j1, (0, 0, 0), (50, 50), 18)
    pg.draw.circle(surf_j1, (255, 255, 0), (50, 50), 8)
    ASSETS['jefe1'] = surf_j1.convert_alpha()

    # --- UI TACTIL OPTIMIZADA (Superficies pequenas independientes) ---
    # 1. Boton Pausa (50x50 en lugar de 800x600)
    surf_pausa = pg.Surface((BTN_PAUSA_RECT.width, BTN_PAUSA_RECT.height), pg.SRCALPHA)
    pg.draw.rect(surf_pausa, (30, 45, 75, 140), (0, 0, BTN_PAUSA_RECT.width, BTN_PAUSA_RECT.height), 0, 12)
    pg.draw.rect(surf_pausa, (0, 255, 200, 190), (0, 0, BTN_PAUSA_RECT.width, BTN_PAUSA_RECT.height), 2, 12)
    pg.draw.rect(surf_pausa, (255, 255, 255, 210), (16, 13, 6, 24), 0, 2)
    pg.draw.rect(surf_pausa, (255, 255, 255, 210), (28, 13, 6, 24), 0, 2)
    ASSETS['btn_pausa'] = surf_pausa.convert_alpha()

    # 2. Boton Reanudar (Icono Play cuando esta pausado)
    surf_play = pg.Surface((BTN_PAUSA_RECT.width, BTN_PAUSA_RECT.height), pg.SRCALPHA)
    pg.draw.rect(surf_play, (0, 120, 100, 180), (0, 0, BTN_PAUSA_RECT.width, BTN_PAUSA_RECT.height), 0, 12)
    pg.draw.rect(surf_play, (0, 255, 200, 230), (0, 0, BTN_PAUSA_RECT.width, BTN_PAUSA_RECT.height), 2, 12)
    pg.draw.polygon(surf_play, (255, 255, 255, 230), [(18, 13), (18, 37), (37, 25)])
    ASSETS['btn_play'] = surf_play.convert_alpha()

    # 3. Circulo Direccional (140x140 en lugar de 800x600 -> 95% menos pixeles)
    pad_w = PAD_RECT.width
    cx = pad_w // 2
    cy = pad_w // 2
    surf_pad = pg.Surface((pad_w, pad_w), pg.SRCALPHA)
    pg.draw.circle(surf_pad, (30, 45, 75, 110), (cx, cy), PAD_RADIO)
    pg.draw.circle(surf_pad, (0, 255, 200, 160), (cx, cy), PAD_RADIO, 2)
    pg.draw.circle(surf_pad, (255, 255, 255, 60), (cx, cy), 14)

    color_flecha = (255, 255, 255, 190)
    d = 42
    t = 10
    pg.draw.polygon(surf_pad, color_flecha, [(cx, cy - d - t), (cx - t, cy - d), (cx + t, cy - d)])
    pg.draw.polygon(surf_pad, color_flecha, [(cx, cy + d + t), (cx - t, cy + d), (cx + t, cy + d)])
    pg.draw.polygon(surf_pad, color_flecha, [(cx - d - t, cy), (cx - d, cy - t), (cx - d, cy + t)])
    pg.draw.polygon(surf_pad, color_flecha, [(cx + d + t, cy), (cx + d, cy - t), (cx + d, cy + t)])
    ASSETS['pad_dir'] = surf_pad.convert_alpha()

    # 4. Indicador del pulgar (32x32 cacheado)
    surf_knob = pg.Surface((32, 32), pg.SRCALPHA)
    pg.draw.circle(surf_knob, (0, 255, 200, 190), (16, 16), 15)
    pg.draw.circle(surf_knob, (255, 255, 255, 220), (16, 16), 6)
    ASSETS['pad_knob'] = surf_knob.convert_alpha()

    # 5. Overlay de Pausa (Cacheado una sola vez)
    surf_overlay = pg.Surface((ANCHO_BASE, ALTO_BASE))
    surf_overlay.fill((0, 0, 0))
    surf_overlay.set_alpha(150)
    ASSETS['overlay_pausa'] = surf_overlay.convert()

# --- ENTIDADES DEL JUEGO ---
class Player(pg.sprite.Sprite):
    def __init__(self, *groups):
        super().__init__(*groups)
        self.image = ASSETS['player']
        self.rect = self.image.get_rect(midbottom=(SCREENRECT.centerx, SCREENRECT.bottom - 40))
        self.speed = 6
        self.cooldown_disparo = 0
        self.invulnerable = 0  

    def update(self):
        if self.invulnerable > 0:
            self.invulnerable -= 1
            
        if self.cooldown_disparo > 0:
            self.cooldown_disparo -= 1

        if TOQUE_ACTIVO and (DIR_TACTIL[0] != 0.0 or DIR_TACTIL[1] != 0.0):
            self.rect.x += int(round(DIR_TACTIL[0] * self.speed))
            self.rect.y += int(round(DIR_TACTIL[1] * self.speed))
        else:
            keystate = pg.key.get_pressed()
            dx = (keystate[pg.K_RIGHT] or keystate[pg.K_d]) - (keystate[pg.K_LEFT] or keystate[pg.K_a])
            dy = (keystate[pg.K_DOWN] or keystate[pg.K_s]) - (keystate[pg.K_UP] or keystate[pg.K_w])

            if dx != 0 and dy != 0:
                self.rect.move_ip(dx * 4, dy * 4)
            else:
                self.rect.move_ip(dx * self.speed, dy * self.speed)

        self.rect.clamp_ip(SCREENRECT)

class ProyectilJugador(pg.sprite.Sprite):
    def __init__(self, pos, vx=0, *groups):
        super().__init__(*groups)
        self.image = ASSETS['bala_jugador']
        self.rect = self.image.get_rect(center=pos)
        self.speed = -12
        self.vx = vx  

    def update(self):
        self.rect.x += self.vx
        self.rect.y += self.speed
        if self.rect.bottom < 0 or self.rect.left < 0 or self.rect.right > SCREENRECT.width:
            self.kill()

class ProyectilEnemigo(pg.sprite.Sprite):
    def __init__(self, pos, vx, vy, *groups):
        super().__init__(*groups)
        self.image = ASSETS['bala_enemigo']
        self.rect = self.image.get_rect(center=pos)
        self.vx = vx
        self.vy = vy

    def update(self):
        self.rect.x += self.vx
        self.rect.y += self.vy
        if not SCREENRECT.colliderect(self.rect):
            self.kill()

# --- JEFES DE FASE ---
class BossFase1(pg.sprite.Sprite):
    def __init__(self, *groups):
        super().__init__(*groups)
        self.image = ASSETS['jefe1']
        self.rect = self.image.get_rect(center=(SCREENRECT.centerx, 120))
        self.vida_max = 50 #cambiamos 50
        self.vida = self.vida_max
        self.vx = 4
        self.timer_ataque = 0

    def update(self):
        self.rect.x += self.vx
        if self.rect.right >= SCREENRECT.right - 20 or self.rect.left <= 20:
            self.vx = -self.vx

        self.timer_ataque += 1
        if self.timer_ataque >= 45:
            self.timer_ataque = 0
            disparos = []
            for angulo in range(30, 160, 25):
                rad = math.radians(angulo)
                disparos.append((self.rect.center, math.cos(rad) * 5, math.sin(rad) * 5))
            return disparos
        return []

class BossFase2(pg.sprite.Sprite):
    def __init__(self, *groups):
        super().__init__(*groups)
        surf = pg.Surface((110, 110), pg.SRCALPHA)
        pg.draw.polygon(surf, (0, 150, 255), [(55, 0), (110, 55), (55, 110), (0, 55)])
        pg.draw.polygon(surf, (0, 255, 255), [(55, 20), (90, 55), (55, 90), (20, 55)])
        pg.draw.circle(surf, (255, 255, 255), (55, 55), 12)
        self.image = surf.convert_alpha()
        
        self.rect = self.image.get_rect(center=(SCREENRECT.centerx, 150))
        self.vida_max = 80 #cambiamos 80
        self.vida = self.vida_max
        self.angulo_movimiento = 0
        self.timer_ataque = 0

    def update(self, player_pos):
        self.angulo_movimiento += 0.04
        self.rect.x = SCREENRECT.centerx - 55 + int(math.sin(self.angulo_movimiento) * 220)
        self.rect.y = 120 + int(math.cos(self.angulo_movimiento * 1.5) * 40)

        self.timer_ataque += 1
        if self.timer_ataque >= 50:
            self.timer_ataque = 0
            px, py = player_pos
            dx = px - self.rect.centerx
            dy = py - self.rect.centery
            angulo_hacia_jugador = math.atan2(dy, dx)
            
            disparos = []
            for desviacion in [-0.2, 0, 0.2]:
                ang = angulo_hacia_jugador + desviacion
                disparos.append((self.rect.center, math.cos(ang) * 6, math.sin(ang) * 6))
            return disparos
        return []

class BossFase3(pg.sprite.Sprite):
    def __init__(self, *groups):
        super().__init__(*groups)
        surf = pg.Surface((130, 130), pg.SRCALPHA)
        pg.draw.circle(surf, (120, 0, 120), (65, 65), 60, 5)
        pg.draw.polygon(surf, (255, 0, 255), [(65, 5), (80, 50), (125, 65), (80, 80), (65, 125), (50, 80), (5, 65), (50, 50)])
        pg.draw.circle(surf, (255, 255, 255), (65, 65), 18)
        self.image = surf.convert_alpha()
        
        self.rect = self.image.get_rect(center=(SCREENRECT.centerx, 160))
        self.vida_max = 120 #cambiamos 120
        self.vida = self.vida_max
        self.timer_ataque = 0
        self.timer_teleport = 0
        self.angulo_espiral = 0

    def update(self):
        self.timer_teleport += 1
        if self.timer_teleport >= 180:
            self.timer_teleport = 0
            self.rect.centerx = random.randint(150, SCREENRECT.width - 150)
            self.rect.centery = random.randint(100, 240)

        self.timer_ataque += 1
        self.angulo_espiral += 0.15
        
        if self.timer_ataque >= 4:
            self.timer_ataque = 0
            disparos = []
            for i in range(4):
                ang = self.angulo_espiral + (i * math.pi / 2)
                disparos.append((self.rect.center, math.cos(ang) * 4.5, math.sin(ang) * 4.5))
            return disparos
        return []

class BossFase4(pg.sprite.Sprite):
    def __init__(self, *groups):
        super().__init__(*groups)
        surf = pg.Surface((120, 100), pg.SRCALPHA)
        pg.draw.polygon(surf, (255, 120, 0), [(60, 0), (120, 30), (120, 70), (60, 100), (0, 70), (0, 30)])
        pg.draw.circle(surf, (255, 255, 255), (60, 50), 15)
        self.image = surf.convert_alpha()
        
        self.rect = self.image.get_rect(center=(SCREENRECT.centerx, 120))
        self.vida_max = 140 # cambiamos 140
        self.vida = self.vida_max
        self.timer_ataque = 0
        self.tiempo = 0

    def update(self):
        self.tiempo += 0.03
        self.rect.x = SCREENRECT.centerx - 60 + int(math.sin(self.tiempo) * 250)
        self.rect.y = 100 + int(math.cos(self.tiempo) * 80)

        self.timer_ataque += 1
        if self.timer_ataque >= 25:
            self.timer_ataque = 0
            return [
                (self.rect.bottomleft, -1, 6),
                (self.rect.bottomleft, 0, 7),
                (self.rect.bottomright, 1, 6),
                (self.rect.bottomright, 0, 7)
            ]
        return []

class BossFase5(pg.sprite.Sprite):
    def __init__(self, *groups):
        super().__init__(*groups)
        surf = pg.Surface((110, 110), pg.SRCALPHA)
        pg.draw.polygon(surf, (0, 255, 100), [(55, 110), (110, 20), (0, 20)])
        pg.draw.circle(surf, (0, 100, 40), (55, 50), 30)
        pg.draw.circle(surf, (255, 255, 255), (55, 50), 8)
        self.image = surf.convert_alpha()
        
        self.rect = self.image.get_rect(center=(SCREENRECT.centerx, 140))
        self.vida_max = 160 #cambiamos 160
        self.vida = self.vida_max
        self.timer_ataque = 0
        self.v_x = 5
        self.v_y = 2

    def update(self):
        self.rect.x += self.v_x
        self.rect.y += self.v_y
        
        if self.rect.right >= SCREENRECT.right - 10 or self.rect.left <= 10:
            self.v_x = -self.v_x
        if self.rect.top <= 40 or self.rect.bottom >= 240:
            self.v_y = -self.v_y

        self.timer_ataque += 1
        if self.timer_ataque >= 40:
            self.timer_ataque = 0
            disparos = []
            for i in range(-2, 3):
                disparos.append((self.rect.center, i * 2.5, 7.5))
            return disparos
        return []

class BossFase6(pg.sprite.Sprite):
    def __init__(self, *groups):
        super().__init__(*groups)
        surf = pg.Surface((140, 80), pg.SRCALPHA)
        pg.draw.ellipse(surf, (200, 220, 255), (0, 0, 140, 50))
        pg.draw.polygon(surf, (100, 150, 200), [(70, 50), (40, 80), (100, 80)])
        self.image = surf.convert_alpha()
        
        self.rect = self.image.get_rect(center=(SCREENRECT.centerx, 110))
        self.vida_max = 180 #cambiamos 180
        self.vida = self.vida_max
        self.timer_ataque = 0
        self.angulo = 0

    def update(self):
        self.angulo += 0.025
        self.rect.x = SCREENRECT.centerx - 70 + int(math.sin(self.angulo) * 280)
        self.rect.y = 90 + int(math.sin(self.angulo * 2) * 30)

        self.timer_ataque += 1
        if self.timer_ataque >= 12:
            self.timer_ataque = 0
            vx_oscilante = math.sin(self.angulo * 5) * 3
            return [
                (self.rect.center, vx_oscilante, 5),
                (self.rect.center, -vx_oscilante, 5)
            ]
        return []

class BossFase7(pg.sprite.Sprite):
    def __init__(self, *groups):
        super().__init__(*groups)
        surf = pg.Surface((150, 120), pg.SRCALPHA)
        pg.draw.rect(surf, (100, 10, 30), (0, 0, 150, 60), 0, 8)
        pg.draw.polygon(surf, (218, 165, 32), [(15, 60), (45, 110), (75, 75), (105, 110), (135, 60)])
        pg.draw.circle(surf, (255, 255, 255), (75, 40), 20)
        self.image = surf.convert_alpha()
        
        self.rect = self.image.get_rect(center=(SCREENRECT.centerx, 130))
        self.vida_max = 220 #cambiamos 220
        self.vida = self.vida_max
        self.timer_ataque = 0
        self.tiempo = 0

    def update(self):
        self.tiempo += 0.02
        self.rect.x = SCREENRECT.centerx - 75 + int(math.sin(self.tiempo) * 120)
        
        self.timer_ataque += 1
        if self.timer_ataque >= 15: #55  
            self.timer_ataque = 0
            disparos = []
            for angulo in range(20, 170, 20):
                rad = math.radians(angulo)
                disparos.append((self.rect.center, math.cos(rad) * 4.5, math.sin(rad) * 4.5))
            return disparos
        return []

class BossFase8(pg.sprite.Sprite):
    def __init__(self, *groups):
        super().__init__(*groups)
        surf = pg.Surface((160, 160), pg.SRCALPHA)
        pg.draw.circle(surf, (230, 230, 250), (80, 80), 75, 6)
        pg.draw.polygon(surf, (255, 215, 0), [(80, 0), (105, 55), (160, 80), (105, 105), (80, 160), (55, 105), (0, 80), (55, 55)])
        pg.draw.circle(surf, (255, 0, 50), (80, 80), 25)
        pg.draw.circle(surf, (255, 255, 255), (80, 80), 10)
        self.image = surf.convert_alpha()
        
        self.rect = self.image.get_rect(center=(SCREENRECT.centerx, 150))
        self.vida_max = 350 # cambiamos 300
        self.vida = self.vida_max
        self.timer_ataque = 0
        self.angulo_rotacion = 0

    def update(self, player_pos):
        self.rect.x = SCREENRECT.centerx - 80 + random.randint(-4, 4)
        self.rect.y = 130 + random.randint(-2, 2)

        self.timer_ataque += 1
        self.angulo_rotacion += 0.22
        disparos = []

        if self.timer_ataque % 3 == 0:
            for i in range(2):
                ang = self.angulo_rotacion + (i * math.pi)
                disparos.append((self.rect.center, math.cos(ang) * 5, math.sin(ang) * 5))

        if self.timer_ataque >= 45:
            self.timer_ataque = 0
            px, py = player_pos
            dx = px - self.rect.centerx
            dy = py - self.rect.centery
            ang_dir = math.atan2(dy, dx)
            disparos.append((self.rect.center, math.cos(ang_dir) * 8.5, math.sin(ang_dir) * 8.5))

        return disparos

# --- ELEMENTOS DE INTERFAZ GRAFICA (UI) ---
class HUD:
    def __init__(self):
        self.fonts = {
            64: pg.font.Font(None, 64),
            54: pg.font.Font(None, 54),
            36: pg.font.Font(None, 36),
            28: pg.font.Font(None, 28),
            26: pg.font.Font(None, 26),
            24: pg.font.Font(None, 24),
            22: pg.font.Font(None, 22)
        }
        self._ultimo_score = -1
        self._ultima_fase = -1
        self._surf_score = None
        self._surf_fase = None
        self._cache_textos = {}

    def dibujar_texto_centrado(self, screen, text, size, color, offset_y=0):
        key = (text, size, color)
        if key not in self._cache_textos:
            font = self.fonts.get(size) or pg.font.Font(None, size)
            self._cache_textos[key] = font.render(text, True, color)
        
        text_surf = self._cache_textos[key]
        text_rect = text_surf.get_rect(center=(SCREENRECT.centerx, SCREENRECT.centery + offset_y))
        screen.blit(text_surf, text_rect)

    def dibujar_interfaz_combate(self, screen, vida_jefe, vida_max_jefe):
        for i in range(VIDAS):
            pg.draw.rect(screen, (255, 0, 80), (20 + (i * 30), 20, 20, 18), 0, 4)
            
        if SCORE != self._ultimo_score:
            self._ultimo_score = SCORE
            self._surf_score = self.fonts.get(36).render(f"SCORE: {SCORE}", True, (0, 255, 200))
        screen.blit(self._surf_score, (SCREENRECT.width - 180, 20))
        
        if FASE_ACTUAL != self._ultima_fase:
            self._ultima_fase = FASE_ACTUAL
            self._surf_fase = self.fonts.get(24).render(f"FASE {FASE_ACTUAL} / 8", True, (0, 255, 200))
        screen.blit(self._surf_fase, (SCREENRECT.centerx - 40, 45))

        if vida_jefe > 0:
            ancho_total = 400
            alto_barra = 14
            x_barra = SCREENRECT.centerx - (ancho_total // 2)
            y_barra = 3 # 25
            ancho_actual = int((vida_jefe / vida_max_jefe) * ancho_total)
            
            pg.draw.rect(screen, (60, 10, 20), (x_barra, y_barra, ancho_total, alto_barra))
            pg.draw.rect(screen, (255, 30, 80), (x_barra, y_barra, ancho_actual, alto_barra))
            pg.draw.rect(screen, (255, 255, 255), (x_barra, y_barra, ancho_total, alto_barra), 1)

# --- FUNCIONES DE GESTION Y BUCLE PRINCIPAL ---
def crear_jefe(fase, *groups):
    jefes = {
        1: BossFase1,
        2: BossFase2,
        3: BossFase3,
        4: BossFase4,
        5: BossFase5,
        6: BossFase6,
        7: BossFase7,
        8: BossFase8
    }
    clase_jefe = jefes.get(fase, BossFase1)
    return clase_jefe(*groups)

def _escalar_punto(pos_real, win_w, win_h):
    if win_w <= 0 or win_h <= 0:
        return pos_real
    x = int((pos_real[0] / win_w) * ANCHO_BASE)
    y = int((pos_real[1] / win_h) * ALTO_BASE)
    return (x, y)

def _limpiar_grupo(grupo):
    for sprite in list(grupo):
        sprite.kill()
    grupo.empty()

def main():
    global SCORE, VIDAS, FASE_ACTUAL, ESTADO_ACTUAL, GANASTE_JUEGO, JUEGO_PAUSADO
    global TOQUE_ACTIVO, DEDO_ACTUAL, DIR_TACTIL, USANDO_TACTIL

    try:
        pg.mixer.pre_init(44100, -16, 2, 1024) # realizar cambios    (22050, -16, 1, 512)
    except Exception:
        pass

    pg.init()

    es_android = "ANDROID_ROOT" in os.environ or "ANDROID_ARGUMENT" in os.environ
    try:
        if es_android:
            display_surf = pg.display.set_mode((0, 0), pg.FULLSCREEN)
        else:
            display_surf = pg.display.set_mode((ANCHO_BASE, ALTO_BASE), pg.RESIZABLE)
    except Exception:
        display_surf = pg.display.set_mode((ANCHO_BASE, ALTO_BASE))

    pg.display.set_caption("Boss Rush Arcade")
    
    screen = pg.Surface((ANCHO_BASE, ALTO_BASE))
    clock = pg.time.Clock()

    inicializar_assets()
    inicializar_sonidos()
    hud = HUD()

    estrellas = [
        [random.randint(0, ANCHO_BASE), random.randint(0, ALTO_BASE), random.randint(1, 3)]
        for _ in range(55)
    ]

    all_sprites = pg.sprite.Group()
    balas_jugador = pg.sprite.Group()
    balas_enemigo = pg.sprite.Group()

    player = None
    jefe = None

    def iniciar_partida():
        global SCORE, VIDAS, FASE_ACTUAL, ESTADO_ACTUAL, GANASTE_JUEGO, JUEGO_PAUSADO
        global TOQUE_ACTIVO, DEDO_ACTUAL, DIR_TACTIL
        nonlocal player, jefe
        SCORE = 0
        VIDAS = 5
        FASE_ACTUAL = 1
        GANASTE_JUEGO = False
        JUEGO_PAUSADO = False
        TOQUE_ACTIVO = False
        DEDO_ACTUAL = None
        DIR_TACTIL = [0.0, 0.0]

        _limpiar_grupo(balas_jugador)
        _limpiar_grupo(balas_enemigo)
        _limpiar_grupo(all_sprites)
        gc.collect()

        player = Player(all_sprites)
        jefe = crear_jefe(FASE_ACTUAL, all_sprites)
        ESTADO_ACTUAL = ESTADO_JUEGO

    def actualizar_direccion_pad(pos):
        global DIR_TACTIL
        dx = pos[0] - PAD_CENTRO[0]
        dy = pos[1] - PAD_CENTRO[1]
        dist = math.hypot(dx, dy)
        if dist > 8:
            DIR_TACTIL = [dx / dist, dy / dist]
        else:
            DIR_TACTIL = [0.0, 0.0]

    def alternar_pausa():
        global JUEGO_PAUSADO, TOQUE_ACTIVO, DEDO_ACTUAL, DIR_TACTIL
        JUEGO_PAUSADO = not JUEGO_PAUSADO
        reproducir_sonido('pausa')
        if JUEGO_PAUSADO:
            TOQUE_ACTIVO = False
            DEDO_ACTUAL = None
            DIR_TACTIL = [0.0, 0.0]

    def procesar_toque_pad(pos):
        global TOQUE_ACTIVO
        if not JUEGO_PAUSADO:
            dist_pad = math.hypot(pos[0] - PAD_CENTRO[0], pos[1] - PAD_CENTRO[1])
            if dist_pad <= PAD_RADIO + 30:
                TOQUE_ACTIVO = True
                actualizar_direccion_pad(pos)
                return True
        return False

    running = True
    while running:
        win_w, win_h = display_surf.get_size()

        for event in pg.event.get():
            if event.type == pg.QUIT:
                running = False

            elif event.type == pg.KEYDOWN:
                if event.key in (pg.K_ESCAPE, getattr(pg, 'K_AC_BACK', 1073742094)):
                    if ESTADO_ACTUAL == ESTADO_JUEGO:
                        alternar_pausa()
                    else:
                        running = False
                elif event.key in (pg.K_RETURN, pg.K_SPACE):
                    if ESTADO_ACTUAL in (ESTADO_MENU, ESTADO_PANTALLA_FINAL):
                        iniciar_partida()

            elif event.type == pg.FINGERDOWN:
                USANDO_TACTIL = True
                pos = (int(event.x * ANCHO_BASE), int(event.y * ALTO_BASE))
                if ESTADO_ACTUAL in (ESTADO_MENU, ESTADO_PANTALLA_FINAL):
                    iniciar_partida()
                elif ESTADO_ACTUAL == ESTADO_JUEGO:
                    if BTN_PAUSA_HITBOX.collidepoint(pos):
                        alternar_pausa()
                    elif DEDO_ACTUAL is None:
                        if procesar_toque_pad(pos):
                            DEDO_ACTUAL = event.finger_id

            elif event.type == pg.FINGERMOTION:
                if TOQUE_ACTIVO and event.finger_id == DEDO_ACTUAL:
                    pos = (int(event.x * ANCHO_BASE), int(event.y * ALTO_BASE))
                    actualizar_direccion_pad(pos)

            elif event.type == pg.FINGERUP:
                if event.finger_id == DEDO_ACTUAL:
                    DEDO_ACTUAL = None
                    TOQUE_ACTIVO = False
                    DIR_TACTIL = [0.0, 0.0]

            elif event.type == pg.MOUSEBUTTONDOWN and not USANDO_TACTIL:
                pos = _escalar_punto(event.pos, win_w, win_h)
                if ESTADO_ACTUAL in (ESTADO_MENU, ESTADO_PANTALLA_FINAL):
                    iniciar_partida()
                elif ESTADO_ACTUAL == ESTADO_JUEGO:
                    if BTN_PAUSA_HITBOX.collidepoint(pos):
                        alternar_pausa()
                    else:
                        procesar_toque_pad(pos)

            elif event.type == pg.MOUSEMOTION and not USANDO_TACTIL:
                if TOQUE_ACTIVO:
                    pos = _escalar_punto(event.pos, win_w, win_h)
                    actualizar_direccion_pad(pos)

            elif event.type == pg.MOUSEBUTTONUP and not USANDO_TACTIL:
                TOQUE_ACTIVO = False
                DIR_TACTIL = [0.0, 0.0]

        # --- FONDO ---
        screen.fill((10, 12, 24))
        for est in estrellas:
            if not JUEGO_PAUSADO:
                est[1] += est[2]
                if est[1] > ALTO_BASE:
                    est[1] = 0
                    est[0] = random.randint(0, ANCHO_BASE)
            vel = est[2]
            color_est = (100 + vel * 50, 100 + vel * 50, 140 + vel * 35)
            pg.draw.circle(screen, color_est, (int(est[0]), int(est[1])), vel // 2 + 1)

        # --- LOGICA POR ESTADO ---
        if ESTADO_ACTUAL == ESTADO_MENU:
            hud.dibujar_texto_centrado(screen, "BOSS RUSH ARCADE", 64, (0, 255, 200), -140)
            hud.dibujar_texto_centrado(screen, "DESARROLLADOR: JOSE PONCE", 28, (0, 255, 200), -110)
            hud.dibujar_texto_centrado(screen, "DEDICADO A: BELEN PONCE, FAMILIARES Y AMIGOS", 28, (0, 255, 200), -70)
            
            hud.dibujar_texto_centrado(screen, "TOCA LA PANTALLA PARA JUGAR", 28, (255, 255, 255), 30)
            
            hud.dibujar_texto_centrado(screen, "Usa el pad inferior derecho para moverte y disparar", 22, (160, 180, 210), 80)

        elif ESTADO_ACTUAL == ESTADO_JUEGO:
            if not JUEGO_PAUSADO:
                player.update()
                balas_jugador.update()
                balas_enemigo.update()

                keystate = pg.key.get_pressed()
                if (TOQUE_ACTIVO or keystate[pg.K_SPACE]) and player.cooldown_disparo == 0:
                    player.cooldown_disparo = 9
                    ProyectilJugador((player.rect.centerx - 8, player.rect.top), 0, all_sprites, balas_jugador)
                    ProyectilJugador((player.rect.centerx + 8, player.rect.top), 0, all_sprites, balas_jugador)
                    reproducir_sonido('disparo')

                if isinstance(jefe, (BossFase2, BossFase8)):
                    nuevos_disparos = jefe.update(player.rect.center)
                else:
                    nuevos_disparos = jefe.update()

                for pos_d, vx, vy in nuevos_disparos:
                    ProyectilEnemigo(pos_d, vx, vy, all_sprites, balas_enemigo)

                # Colision entre balas del jugador y balas del jefe
                choques_balas = pg.sprite.groupcollide(balas_jugador, balas_enemigo, True, True)
                if choques_balas:
                    SCORE += 2 * len(choques_balas)
                    reproducir_sonido('hit')

                # Colision balas jugador -> jefe
                impactos_jefe = pg.sprite.spritecollide(jefe, balas_jugador, True)
                if impactos_jefe:
                    jefe.vida -= len(impactos_jefe)
                    SCORE += 10 * len(impactos_jefe)
                    reproducir_sonido('hit')

                    if jefe.vida <= 0:
                        reproducir_sonido('explosion')
                        SCORE += 500 * FASE_ACTUAL
                        VIDAS += 1
                        jefe.kill()
                        _limpiar_grupo(balas_enemigo)
                        _limpiar_grupo(balas_jugador)
                        gc.collect()

                        if FASE_ACTUAL < 8:
                            FASE_ACTUAL += 1
                            jefe = crear_jefe(FASE_ACTUAL, all_sprites)
                        else:
                            GANASTE_JUEGO = True
                            ESTADO_ACTUAL = ESTADO_PANTALLA_FINAL

                # Colision balas enemigo o jefe -> jugador
                if player.invulnerable == 0:
                    recibio_dano = (
                        pg.sprite.spritecollideany(player, balas_enemigo) is not None
                        or pg.sprite.collide_rect(player, jefe)
                    )
                    if recibio_dano:
                        VIDAS -= 1
                        player.invulnerable = 90
                        reproducir_sonido('dano')
                        _limpiar_grupo(balas_enemigo)
                        if VIDAS <= 0:
                            GANASTE_JUEGO = False
                            ESTADO_ACTUAL = ESTADO_PANTALLA_FINAL

            # Dibujar entidades
            for sprite in all_sprites:
                if sprite == player and player.invulnerable > 0 and (player.invulnerable // 5) % 2 == 0:
                    continue
                screen.blit(sprite.image, sprite.rect)

            vida_j = jefe.vida if jefe and jefe.alive() else 0
            vida_max_j = jefe.vida_max if jefe else 1
            hud.dibujar_interfaz_combate(screen, vida_j, vida_max_j)

            # Dibujar pad direccional (superficie pequena cacheada)
            screen.blit(ASSETS['pad_dir'], PAD_RECT.topleft)
            if TOQUE_ACTIVO and not JUEGO_PAUSADO:
                knob_x = int(PAD_CENTRO[0] + DIR_TACTIL[0] * 28) - 16
                knob_y = int(PAD_CENTRO[1] + DIR_TACTIL[1] * 28) - 16
                screen.blit(ASSETS['pad_knob'], (knob_x, knob_y))

            # Si esta pausado, dibujar overlay cacheado
            if JUEGO_PAUSADO:
                screen.blit(ASSETS['overlay_pausa'], (0, 0))
                hud.dibujar_texto_centrado(screen, "JUEGO PAUSADO", 54, (0, 255, 200), -20)
                hud.dibujar_texto_centrado(screen, "Toca el boton inferior izquierdo para continuar", 26, (255, 255, 255), 35)
                screen.blit(ASSETS['btn_play'], BTN_PAUSA_RECT.topleft)
            else:
                screen.blit(ASSETS['btn_pausa'], BTN_PAUSA_RECT.topleft)

        elif ESTADO_ACTUAL == ESTADO_PANTALLA_FINAL:
            if GANASTE_JUEGO:
                hud.dibujar_texto_centrado(screen, "VICTORIA TOTAL!", 64, (0, 255, 150), -70)
                hud.dibujar_texto_centrado(screen, "DESARROLLADOR: JOSE PONCE", 22, (0, 255, 150), -45)
            else:
                hud.dibujar_texto_centrado(screen, "FIN DEL JUEGO", 64, (255, 50, 80), -70)

            hud.dibujar_texto_centrado(screen, f"PUNTUACION FINAL: {SCORE}", 36, (255, 255, 255), 0)
            hud.dibujar_texto_centrado(screen, "TOCA LA PANTALLA PARA REINICIAR", 26, (180, 200, 220), 65)
            

        if (win_w, win_h) != (ANCHO_BASE, ALTO_BASE):
            pg.transform.scale(screen, (win_w, win_h), display_surf)
        else:
            display_surf.blit(screen, (0, 0))

        pg.display.flip()
        clock.tick(FPS)

    pg.quit()
    sys.exit()

if __name__ == "__main__":
    main()
