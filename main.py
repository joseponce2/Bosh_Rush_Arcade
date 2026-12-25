import os
import sys
import math
import json
import random
import traceback
import pygame as pg
import gc

# --- INICIALIZACION SEGURA PARA ANDROID APK NATIVO Y ESCRITORIO (WIN7 32-BIT) ---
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

# --- CONFIGURACION BASE ---
ANCHO_BASE = 800
ALTO_BASE = 600
SCREENRECT = pg.Rect(0, 0, ANCHO_BASE, ALTO_BASE)
FPS = 60

# Estados del juego
ESTADO_MENU = 0
ESTADO_JUEGO = 1
ESTADO_PAUSA = 2
ESTADO_VICTORIA = 3
ESTADO_GAMEOVER = 4

# --- CONTROL TACTIL Y ENTRADA ---
USANDO_TACTIL = False
DEDO_PAD = None
PAD_ACTIVO = False
PAD_CENTRO = (ANCHO_BASE - 90, ALTO_BASE - 90)
PAD_RADIO = 65
DIR_TACTIL = [0.0, 0.0]

BTN_PAUSA_RECT = pg.Rect(20, ALTO_BASE - 70, 50, 50)
BTN_PAUSA_HITBOX = pg.Rect(8, ALTO_BASE - 82, 76, 76)

# Cache global de recursos y fuentes
ASSETS = {}
FUENTES = {}
SONIDOS = {}


def obtener_ruta_ia():
    """Devuelve una ruta con permisos de escritura tanto en Android como en PC."""
    try:
        from android.storage import app_storage_path
        return os.path.join(app_storage_path(), "ia_jefes.json")
    except Exception:
        base = os.path.dirname(os.path.abspath(__file__))
        return os.path.join(base, "ia_jefes.json")


RUTA_IA_JSON = obtener_ruta_ia()


def obtener_fuente(tamano, negrita=True):
    clave = (tamano, negrita)
    if clave not in FUENTES:
        try:
            FUENTES[clave] = pg.font.SysFont("arial", tamano, bold=negrita)
        except Exception:
            FUENTES[clave] = pg.font.Font(None, tamano)
    return FUENTES[clave]


def crear_sonido_sintetico(frecuencias, duracion_ms, volumen=0.1, tipo="square"):
    if not SONIDO_HABILITADO or not pg.mixer.get_init():
        return None
    try:
        init_info = pg.mixer.get_init()
        if not init_info:
            return None
        sample_rate, fmt, channels = init_info
        n_samples = int(sample_rate * (duracion_ms / 1000.0))
        if n_samples <= 0:
            return None
        buf = bytearray(n_samples * 2 * channels)
        amp = int(32767 * max(0.0, min(1.0, volumen)))
        for i in range(n_samples):
            t = i / sample_rate
            progreso = i / n_samples
            idx_freq = min(len(frecuencias) - 1, int(progreso * len(frecuencias)))
            freq = frecuencias[idx_freq]
            fase = (t * freq) % 1.0
            if tipo == "square":
                val = amp if fase < 0.5 else -amp
            elif tipo == "saw":
                val = int(amp * (2.0 * fase - 1.0))
            else:
                val = int(amp * math.sin(2.0 * math.pi * fase))
            val = int(val * (1.0 - progreso * 0.6))
            sample_bytes = val.to_bytes(2, byteorder="little", signed=True)
            offset = i * 2 * channels
            for ch in range(channels):
                buf[offset + ch * 2 : offset + ch * 2 + 2] = sample_bytes
        return pg.mixer.Sound(buffer=bytes(buf))
    except Exception:
        return None


def crear_sonido_campana(volumen=0.24):
    """Genera un timbre de campana metalica armonica sin dependencias externas."""
    if not SONIDO_HABILITADO or not pg.mixer.get_init():
        return None
    try:
        init_info = pg.mixer.get_init()
        if not init_info:
            return None
        sample_rate, fmt, channels = init_info
        duracion_s = 0.55
        n_samples = int(sample_rate * duracion_s)
        buf = bytearray(n_samples * 2 * channels)
        amp = int(32767 * max(0.0, min(1.0, volumen)))
        for i in range(n_samples):
            t = i / sample_rate
            env1 = math.exp(-t * 5.5)
            env2 = math.exp(-t * 11.0)
            onda = (
                0.55 * math.sin(2.0 * math.pi * 1046.5 * t) * env1
                + 0.30 * math.sin(2.0 * math.pi * 2093.0 * t) * env2
                + 0.15 * math.sin(2.0 * math.pi * 3136.0 * t) * env2
            )
            val = max(-32767, min(32767, int(amp * onda)))
            sample_bytes = val.to_bytes(2, byteorder="little", signed=True)
            offset = i * 2 * channels
            for ch in range(channels):
                buf[offset + ch * 2 : offset + ch * 2 + 2] = sample_bytes
        return pg.mixer.Sound(buffer=bytes(buf))
    except Exception:
        return None


def reproducir_sonido(nombre):
    if not SONIDO_HABILITADO:
        return
    snd = SONIDOS.get(nombre)
    if snd is not None:
        try:
            snd.play()
        except Exception:
            pass


# --- NEURONA ARTIFICIAL DE ENTRENAMIENTO CONTINUO (JEFES 1-8 OBSERVAN, 9-10 EJECUTAN) ---
class NeuronaJefeIA:
    """
    Entrena desde el inicio del juego (Jefes 1 al 8 recopilan telemetria del jugador
    y ajustan pesos al ser superados). Los Jefes 9 y 10 ejecutan la IA entrenada
    en tiempo real y siguen refinando sus pesos.
    """

    def __init__(self, ruta_archivo=RUTA_IA_JSON):
        self.ruta = ruta_archivo
        self.estado = {
            "generacion": 1,
            "partidas_entrenadas": 0,
            "jefes_analizados": 0,
            "muestras_movimiento": 0,
            "pesos_patrones": [1.0, 1.0, 1.0, 1.0],
            "preferencia_zona": [0.33, 0.34, 0.33],
            "tendencia_velocidad": 0.0,
            "factor_prediccion": 0.35,
            "tasa_aprendizaje": 0.12,
        }
        self.cargar()

    def cargar(self):
        if os.path.exists(self.ruta):
            try:
                with open(self.ruta, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict):
                    for k in self.estado:
                        if k in data:
                            self.estado[k] = data[k]
            except Exception:
                pass

    def guardar(self):
        try:
            with open(self.ruta, "w", encoding="utf-8") as f:
                json.dump(self.estado, f, indent=2)
        except Exception:
            pass

    def observar_jugador(self, x_jugador, vx_jugador, nivel_actual):
        """Se ejecuta desde el Jefe 1 para aprender zonas favoritas y velocidad de esquive."""
        tercio = ANCHO_BASE / 3.0
        idx = 0 if x_jugador < tercio else (1 if x_jugador < tercio * 2 else 2)
        lr = 0.014
        zonas = self.estado["preferencia_zona"]
        for i in range(3):
            objetivo = 1.0 if i == idx else 0.0
            zonas[i] = max(0.05, min(0.90, zonas[i] + lr * (objetivo - zonas[i])))
        total = sum(zonas) or 1.0
        self.estado["preferencia_zona"] = [round(z / total, 4) for z in zonas]

        # Promedio movil de velocidad lateral del jugador
        vel_prev = self.estado["tendencia_velocidad"]
        self.estado["tendencia_velocidad"] = round(vel_prev * 0.96 + vx_jugador * 0.04, 4)
        self.estado["muestras_movimiento"] += 1

        # Si el jugador esquiva mucho en fases tempranas, aumenta ligeramente el patron asociado
        if abs(vx_jugador) >= 4.0 and 1 <= nivel_actual <= 8:
            patron_jefe = (nivel_actual - 1) % 4
            pesos = self.estado["pesos_patrones"]
            pesos[patron_jefe] = min(5.0, round(pesos[patron_jefe] + 0.004, 4))

    def ajustar_por_boss_superado(self, nivel_superado, tiempo_frames, vidas_restantes):
        """Ajusta los pesos sinapticos cada vez que el jugador derrota a un jefe (1 al 10)."""
        lr = self.estado["tasa_aprendizaje"]
        pesos = self.estado["pesos_patrones"]
        patron_dominante = (nivel_superado - 1) % 4

        # Si el jugador vencio rapido (< 20 seg = 1200 frames) o sin recibir mucho dano,
        # la red refuerza los patrones alternativos y sube la capacidad de prediccion.
        rapidez = max(0.2, min(1.5, 1200.0 / max(180.0, float(tiempo_frames))))
        bonus_supervivencia = 1.0 + (vidas_restantes / 10.0) * 0.35

        for idx in range(4):
            if idx == patron_dominante:
                # El jugador ya domino este patron: reducir ligeramente su peso relativo
                pesos[idx] = max(0.35, round(pesos[idx] - (lr * 0.35), 4))
            else:
                # Potenciar los otros 3 patrones para sorprender al jugador en Jefes 9 y 10
                incremento = lr * 0.45 * rapidez * bonus_supervivencia
                pesos[idx] = min(5.0, round(pesos[idx] + incremento, 4))

        # Ajustar factor de prediccion segun desempeno del jugador
        ajuste_pred = 0.025 * rapidez
        self.estado["factor_prediccion"] = min(0.90, round(self.estado["factor_prediccion"] + ajuste_pred, 4))
        self.estado["jefes_analizados"] += 1
        self.estado["generacion"] = 1 + (self.estado["jefes_analizados"] // 4)
        self.guardar()

    def elegir_patron(self):
        pesos = self.estado["pesos_patrones"]
        total = sum(pesos)
        if total <= 0:
            return random.randint(0, 3)
        r = random.uniform(0, total)
        acum = 0.0
        for idx, p in enumerate(pesos):
            acum += p
            if r <= acum:
                return idx
        return 3

    def reforzar_patron(self, patron_idx, impacto_exitoso):
        lr = self.estado["tasa_aprendizaje"]
        pesos = self.estado["pesos_patrones"]
        if 0 <= patron_idx < 4:
            if impacto_exitoso:
                pesos[patron_idx] = min(5.0, round(pesos[patron_idx] + lr * 1.4, 4))
                self.estado["factor_prediccion"] = min(0.90, round(self.estado["factor_prediccion"] + 0.02, 4))
            else:
                pesos[patron_idx] = max(0.25, round(pesos[patron_idx] - lr * 0.25, 4))

    def predecir_objetivo_x(self, player_x, player_vx):
        zonas = self.estado["preferencia_zona"]
        zona_fav = zonas.index(max(zonas))
        centro_zona = (zona_fav + 0.5) * (ANCHO_BASE / 3.0)
        fp = self.estado["factor_prediccion"]
        vel_combinada = (player_vx * 0.75) + (self.estado["tendencia_velocidad"] * 0.25)
        pred_x = player_x + (vel_combinada * 15.0 * fp) + ((centro_zona - player_x) * 0.24 * fp)
        return max(30.0, min(ANCHO_BASE - 30.0, pred_x))

    def finalizar_sesion_entrenamiento(self):
        self.estado["partidas_entrenadas"] += 1
        self.estado["generacion"] = max(
            self.estado["generacion"],
            1 + (self.estado["partidas_entrenadas"] // 2) + (self.estado["jefes_analizados"] // 4),
        )
        self.guardar()


IA_GLOBAL = NeuronaJefeIA()


def generar_superficie_jefe(nivel):
    colores_boss = [
        (220, 60, 60),
        (230, 120, 40),
        (210, 190, 40),
        (70, 200, 90),
        (50, 190, 210),
        (70, 110, 240),
        (150, 70, 230),
        (220, 60, 170),
        (240, 240, 240),
        (255, 40, 40),
    ]
    idx = (nivel - 1) % len(colores_boss)
    col = colores_boss[idx]
    w = 96 + (idx % 3) * 14
    h = 74 + (idx % 2) * 12
    s = pg.Surface((w, h), pg.SRCALPHA)
    pg.draw.polygon(s, col, [(w // 2, h - 2), (w - 4, 18), (w - 18, 2), (18, 2), (4, 18)])
    pg.draw.polygon(s, (30, 35, 50), [(w // 2, h - 14), (w - 18, 22), (18, 22)])
    pg.draw.circle(s, (255, 230, 90), (w // 2, h // 2), 12)
    pg.draw.circle(s, (255, 50, 50), (w // 2, h // 2), 6)
    return s.convert_alpha()


def limpiar_memoria_fase(*grupos):
    for g in grupos:
        g.empty()
    gc.collect()


def inicializar_assets():
    SONIDOS["disparo"] = crear_sonido_sintetico([100, 140], 10, 0.14, "square")
    SONIDOS["hit"] = crear_sonido_sintetico([240, 180], 20, 0.16, "saw")
    SONIDOS["explosion"] = crear_sonido_sintetico([160, 90, 70, 45], 140, 0.25, "saw")
    SONIDOS["dano"] = crear_sonido_sintetico([220, 75, 70], 90, 0.25, "square")
    SONIDOS["pausa"] = crear_sonido_sintetico([520, 780], 90, 0.16, "sine")
    SONIDOS["victoria"] = crear_sonido_sintetico([440, 554, 659, 880], 350, 0.22, "sine")
    SONIDOS["campana"] = crear_sonido_campana(0.26)

    # Nave del jugador inspirada en la Bandera de Venezuela (Amarillo, Azul con 8 estrellas, Rojo)
    surf_player = pg.Surface((46, 50), pg.SRCALPHA)
    amarillo = (255, 204, 0)
    azul = (0, 51, 160)
    rojo = (207, 20, 43)
    blanco = (255, 255, 255)

    # Punta y alas superiores (Amarillo)
    pg.draw.polygon(surf_player, amarillo, [(23, 2), (34, 18), (12, 18)])
    pg.draw.polygon(surf_player, amarillo, [(12, 18), (3, 30), (14, 24)])
    pg.draw.polygon(surf_player, amarillo, [(34, 18), (43, 30), (32, 24)])

    # Franja central y cabina (Azul)
    pg.draw.polygon(surf_player, azul, [(12, 18), (34, 18), (39, 30), (7, 30)])
    # Arco de 8 estrellas blancas en la franja azul
    for i in range(8):
        ang = math.radians(205 + i * (130.0 / 7.0))
        sx = int(23 + math.cos(ang) * 11)
        sy = int(28 + math.sin(ang) * 6)
        surf_player.set_at((sx, sy), blanco)
        surf_player.set_at((sx + 1, sy), blanco)

    # Base y alerones inferiores (Rojo)
    pg.draw.polygon(surf_player, rojo, [(7, 30), (39, 30), (44, 41), (23, 34), (2, 41)])
    # Propulsores
    pg.draw.rect(surf_player, (255, 140, 40), (15, 37, 5, 10))
    pg.draw.rect(surf_player, (255, 140, 40), (26, 37, 5, 10))
    ASSETS["player"] = surf_player.convert_alpha()

    # Bala jugador (Estrella blanca)
    surf_bala_p = pg.Surface((12, 12), pg.SRCALPHA)
    pg.draw.polygon(
        surf_bala_p,
        (245, 245, 255),
        [(6, 0), (8, 4), (11, 3), (9, 6), (11, 9), (8, 8), (6, 12), (4, 8), (1, 9), (3, 6), (1, 3), (4, 4)],
    )
    ASSETS["bala_player"] = surf_bala_p.convert_alpha()

    # Bala enemigo
    surf_bala_e = pg.Surface((14, 14), pg.SRCALPHA)
    pg.draw.circle(surf_bala_e, (255, 60, 90), (7, 7), 7)
    pg.draw.circle(surf_bala_e, (255, 220, 120), (7, 7), 3)
    ASSETS["bala_enemigo"] = surf_bala_e.convert_alpha()

    # UI Tactil cacheada
    surf_pausa = pg.Surface((50, 50), pg.SRCALPHA)
    pg.draw.rect(surf_pausa, (25, 40, 70, 150), (0, 0, 50, 50), border_radius=12)
    pg.draw.rect(surf_pausa, (0, 255, 200, 210), (0, 0, 50, 50), width=2, border_radius=12)
    pg.draw.rect(surf_pausa, (255, 255, 255, 230), (16, 13, 6, 24), border_radius=2)
    pg.draw.rect(surf_pausa, (255, 255, 255, 230), (28, 13, 6, 24), border_radius=2)
    ASSETS["btn_pausa"] = surf_pausa.convert_alpha()

    surf_play = pg.Surface((50, 50), pg.SRCALPHA)
    pg.draw.rect(surf_play, (25, 70, 50, 180), (0, 0, 50, 50), border_radius=12)
    pg.draw.rect(surf_play, (0, 255, 160, 230), (0, 0, 50, 50), width=2, border_radius=12)
    pg.draw.polygon(surf_play, (255, 255, 255, 240), [(18, 13), (18, 37), (37, 25)])
    ASSETS["btn_play"] = surf_play.convert_alpha()

    tam_pad = PAD_RADIO * 2 + 10
    c = tam_pad // 2
    surf_pad = pg.Surface((tam_pad, tam_pad), pg.SRCALPHA)
    pg.draw.circle(surf_pad, (25, 40, 70, 115), (c, c), PAD_RADIO)
    pg.draw.circle(surf_pad, (0, 255, 200, 175), (c, c), PAD_RADIO, 2)
    pg.draw.circle(surf_pad, (255, 255, 255, 55), (c, c), 14)

    color_flecha = (255, 255, 255, 200)
    d = 42
    t = 10
    pg.draw.polygon(surf_pad, color_flecha, [(c, c - d - t), (c - t, c - d), (c + t, c - d)])
    pg.draw.polygon(surf_pad, color_flecha, [(c, c + d + t), (c - t, c + d), (c + t, c + d)])
    pg.draw.polygon(surf_pad, color_flecha, [(c - d - t, c), (c - d, c - t), (c - d, c + t)])
    pg.draw.polygon(surf_pad, color_flecha, [(c + d + t, c), (c + d, c - t), (c + d, c + t)])
    ASSETS["pad_dir"] = surf_pad.convert_alpha()
    ASSETS["pad_offset"] = c

    surf_knob = pg.Surface((34, 34), pg.SRCALPHA)
    pg.draw.circle(surf_knob, (0, 255, 200, 170), (17, 17), 16)
    pg.draw.circle(surf_knob, (255, 255, 255, 220), (17, 17), 8)
    ASSETS["pad_knob"] = surf_knob.convert_alpha()

    overlay_pausa = pg.Surface((ANCHO_BASE, ALTO_BASE), pg.SRCALPHA)
    overlay_pausa.fill((5, 10, 20, 165))
    ASSETS["overlay_pausa"] = overlay_pausa.convert_alpha()


class Player(pg.sprite.Sprite):
    def __init__(self):
        super().__init__()
        self.image = ASSETS["player"]
        self.rect = self.image.get_rect(midbottom=(ANCHO_BASE // 2, ALTO_BASE - 30))
        self.speed = 6
        self.vidas = 5
        self.max_vidas = 10
        self.invulnerable = 0
        self.cooldown_disparo = 0
        self.nivel_arma = 1
        self.vx_actual = 0.0

    def ajustar_arma_por_nivel_juego(self, nivel_juego):
        """Nivel de arma sube cada 3 jefes vencidos (1 -> 2 -> 3 -> 4 con 8 estrellas)."""
        self.nivel_arma = min(4, 1 + ((nivel_juego - 1) // 3))

    def update(self):
        if self.invulnerable > 0:
            self.invulnerable -= 1
        if self.cooldown_disparo > 0:
            self.cooldown_disparo -= 1

        prev_x = self.rect.x
        if PAD_ACTIVO and (DIR_TACTIL[0] != 0.0 or DIR_TACTIL[1] != 0.0):
            self.rect.x += int(round(DIR_TACTIL[0] * self.speed))
            self.rect.y += int(round(DIR_TACTIL[1] * self.speed))
        else:
            keys = pg.key.get_pressed()
            dx = (keys[pg.K_RIGHT] or keys[pg.K_d]) - (keys[pg.K_LEFT] or keys[pg.K_a])
            dy = (keys[pg.K_DOWN] or keys[pg.K_s]) - (keys[pg.K_UP] or keys[pg.K_w])
            if dx != 0 and dy != 0:
                self.rect.x += int(dx * self.speed * 0.7071)
                self.rect.y += int(dy * self.speed * 0.7071)
            else:
                self.rect.x += dx * self.speed
                self.rect.y += dy * self.speed

        self.rect.clamp_ip(SCREENRECT)
        self.vx_actual = float(self.rect.x - prev_x)

    def puede_disparar(self):
        keys = pg.key.get_pressed()
        disparo_teclado = keys[pg.K_SPACE] or keys[pg.K_z] or keys[pg.K_RETURN]
        return (PAD_ACTIVO or disparo_teclado) and self.cooldown_disparo == 0

    def disparar(self, all_sprites, balas_jugador):
        cx, cy = self.rect.centerx, self.rect.top + 8
        vel = 21.0

        if self.nivel_arma == 1:
            self.cooldown_disparo = 9
            BalaJugador((self.rect.left + 8, cy), 0.0, -vel, all_sprites, balas_jugador)
            BalaJugador((cx, cy - 4), 0.0, -vel, all_sprites, balas_jugador)
            BalaJugador((self.rect.right - 8, cy), 0.0, -vel, all_sprites, balas_jugador)

        elif self.nivel_arma == 2:
            self.cooldown_disparo = 9
            angulos = (-16, -8, 0, 8, 16)
            for deg in angulos:
                rad = math.radians(-90 + deg)
                BalaJugador((cx, cy), math.cos(rad) * vel, math.sin(rad) * vel, all_sprites, balas_jugador)

        elif self.nivel_arma == 3:
            self.cooldown_disparo = 8
            angulos = (-27, -18, -9, 0, 9, 18, 27)
            for deg in angulos:
                rad = math.radians(-90 + deg)
                BalaJugador((cx, cy), math.cos(rad) * vel, math.sin(rad) * vel, all_sprites, balas_jugador)

        else:
            self.cooldown_disparo = 8
            radio_arco = 18.0
            for i in range(8):
                ang_deg = -142.0 + i * (104.0 / 7.0)
                rad = math.radians(ang_deg)
                px = cx + math.cos(rad) * radio_arco
                py = (self.rect.top + 14) + math.sin(rad) * (radio_arco * 0.65)
                BalaJugador((px, py), math.cos(rad) * (vel + 1.0), math.sin(rad) * (vel + 1.0), all_sprites, balas_jugador)

        reproducir_sonido("disparo")


class BalaJugador(pg.sprite.Sprite):
    def __init__(self, pos, vx, vy, *groups):
        super().__init__(*groups)
        self.image = ASSETS["bala_player"]
        self.rect = self.image.get_rect(center=(int(pos[0]), int(pos[1])))
        self.fx = float(pos[0])
        self.fy = float(pos[1])
        self.vx = float(vx)
        self.vy = float(vy)

    def update(self):
        self.fx += self.vx
        self.fy += self.vy
        self.rect.centerx = int(self.fx)
        self.rect.centery = int(self.fy)
        if not SCREENRECT.inflate(20, 20).colliderect(self.rect):
            self.kill()


class ProyectilEnemigo(pg.sprite.Sprite):
    def __init__(self, pos, vx, vy, patron_origen=-1, *groups):
        super().__init__(*groups)
        self.image = ASSETS["bala_enemigo"]
        self.rect = self.image.get_rect(center=pos)
        self.fx = float(self.rect.centerx)
        self.fy = float(self.rect.centery)
        self.vx = float(vx)
        self.vy = float(vy)
        self.patron_origen = patron_origen

    def update(self):
        self.fx += self.vx
        self.fy += self.vy
        self.rect.centerx = int(self.fx)
        self.rect.centery = int(self.fy)
        if not SCREENRECT.inflate(40, 40).colliderect(self.rect):
            if self.patron_origen >= 0:
                IA_GLOBAL.reforzar_patron(self.patron_origen, impacto_exitoso=False)
            self.kill()


class Boss(pg.sprite.Sprite):
    NOMBRES = [
        "CENTINELA ORBITAL",
        "VORTICE IGNEO",
        "AVISPA SOLAR",
        "HIDRA ESMERALDA",
        "ESPECTRO CRIOGENICO",
        "TITAN DE PLASMA",
        "ORACULO DEL VACIO",
        "VALQUIRIA CARMESI",
        "ARCONTE ESTELAR",
        "NUCLEO OMEGA",
    ]

    def __init__(self, nivel):
        super().__init__()
        self.nivel = nivel
        idx = (nivel - 1) % len(self.NOMBRES)
        self.image = generar_superficie_jefe(nivel)
        self.rect = self.image.get_rect(midtop=(ANCHO_BASE // 2, 48))
        self.nombre = self.NOMBRES[idx]
        self.hp_max = 150 + (nivel - 1) * 45
        self.hp = self.hp_max
        self.vx = 2.5 + nivel * 0.35
        self.timer = 0
        self.angulo = 0.0
        self.velc = 0.0
        # Jefes 1 al 8 entrenan observando; Jefes 9 y 10 aplican la IA entrenada
        self.usa_ia = nivel in (9, 10)
        self.ultimo_patron_ia = -1

    def obtener_fase_furia(self):
        ratio = self.hp / float(self.hp_max)
        if ratio <= 0.25:
            return 3
        elif ratio <= 0.50:
            return 2
        elif ratio <= 0.75:
            return 1
        return 0

    def _disparo_abanico(self, cx, cy, objetivo_pos, vel, dispersion, step, patron_id=-1):
        dx = objetivo_pos[0] - cx
        dy = max(40, objetivo_pos[1] - cy)
        base_ang = math.atan2(dy, dx)
        disparos = []
        ang = -dispersion
        while ang <= dispersion + 0.001:
            a = base_ang + ang
            disparos.append(((cx, cy), math.cos(a) * vel, math.sin(a) * vel, patron_id))
            ang += step
        return disparos

    def _disparo_circular(self, cx, cy, cantidad, vel, desfase=0.0, patron_id=-1):
        disparos = []
        for i in range(cantidad):
            a = self.angulo + desfase + (2 * math.pi * i / cantidad)
            disparos.append(((cx, cy), math.cos(a) * vel, math.sin(a) * vel, patron_id))
        return disparos

    def _disparo_espiral(self, cx, cy, brazos, vel, patron_id=-1):
        disparos = []
        for k in range(brazos):
            a = self.angulo * 1.6 + k * (2 * math.pi / brazos)
            disparos.append(((cx, cy), math.cos(a) * vel, abs(math.sin(a)) * vel + 1.8, patron_id))
        return disparos

    def _disparo_lluvia(self, cx, cy, columnas, vel, patron_id=-1):
        disparos = []
        mitad = columnas // 2
        for i in range(-mitad, mitad + 1):
            dx_off = i * 18
            disparos.append(((cx + dx_off, cy), dx_off * 0.03, vel, patron_id))
        return disparos

    def update(self, player_pos, player_vx=0.0):
        furia = self.obtener_fase_furia()
        self.timer += 1
        self.angulo += (0.05 + self.nivel * 0.005) * (1.0 + furia * 0.25)

        # Entrenamiento continuo desde el inicio del juego (Jefes 1 al 10)
        if self.timer % 10 == 0:
            IA_GLOBAL.observar_jugador(player_pos[0], player_vx, self.nivel)

        mult_mov = 1.0 + furia * 0.15
        self.rect.x += int(self.vx * mult_mov)
        if self.rect.left <= 20 or self.rect.right >= ANCHO_BASE - 20:
            self.vx = -self.vx

        self.rect.y = 48 + int(math.sin(self.timer * 0.04) * 18)

        cadencia_base = max(18, 46 - self.nivel * 2)
        cadencia = max(10, int(cadencia_base * (1.0 - furia * 0.16)))

        if self.timer % cadencia != 0:
            return []

        cx, cy = self.rect.centerx, self.rect.bottom - 6
        vel_base = 4.2 + (self.nivel * 0.22) + (furia * 0.65)
        self.velc = round(vel_base, 2)

        if self.usa_ia:
            # Jefes 9 y 10 aplican los pesos y predicciones entrenados desde el Jefe 1
            patron = IA_GLOBAL.elegir_patron()
            self.ultimo_patron_ia = patron
            pred_x = IA_GLOBAL.predecir_objetivo_x(player_pos[0], player_vx)
            objetivo = (pred_x, player_pos[1])
            pid = patron
        else:
            # Jefes 1 al 8 usan su patron base mientras alimentan la neurona
            patron = (self.nivel - 1) % 4
            objetivo = player_pos
            pid = -1

        nuevos_disparos = []

        if patron == 0:
            nuevos_disparos.extend(self._disparo_abanico(cx, cy, objetivo, vel_base, 0.32, 0.16, pid))
            if furia >= 1:
                nuevos_disparos.extend(self._disparo_abanico(cx, cy, objetivo, vel_base + 0.8, 0.24, 0.24, pid))
            if furia >= 2:
                nuevos_disparos.extend(self._disparo_circular(cx, cy, 6 + furia * 2, vel_base * 0.85, 0.0, pid))
            if furia == 3:
                nuevos_disparos.extend(self._disparo_abanico(cx, cy, objetivo, vel_base + 1.5, 0.45, 0.15, pid))

        elif patron == 1:
            cant = 8 + (self.nivel // 2) + (furia * 4)
            nuevos_disparos.extend(self._disparo_circular(cx, cy, cant, vel_base, 0.0, pid))
            if furia >= 1:
                nuevos_disparos.extend(self._disparo_circular(cx, cy, cant, vel_base + 0.9, 0.2, pid))
            if furia >= 2:
                nuevos_disparos.extend(self._disparo_abanico(cx, cy, objetivo, vel_base + 1.2, 0.18, 0.18, pid))
            if furia == 3:
                nuevos_disparos.extend(self._disparo_circular(cx, cy, cant + 6, vel_base + 1.7, 0.4, pid))

        elif patron == 2:
            brazos = 3 + furia
            nuevos_disparos.extend(self._disparo_espiral(cx, cy, brazos, vel_base, pid))
            nuevos_disparos.extend(self._disparo_abanico(cx, cy, objetivo, vel_base + 1.4, 0.0, 0.1, pid))
            if furia >= 2:
                nuevos_disparos.extend(self._disparo_abanico(cx, cy, objetivo, vel_base + 0.6, 0.32, 0.16, pid))
            if furia == 3:
                nuevos_disparos.extend(self._disparo_circular(cx, cy, 12, vel_base * 0.9, 0.0, pid))

        else:
            columnas = 5 + (furia * 2)
            nuevos_disparos.extend(self._disparo_lluvia(cx, cy, columnas, vel_base, pid))
            nuevos_disparos.extend(self._disparo_abanico(cx, cy, objetivo, vel_base + 1.5, 0.0, 0.1, pid))
            if furia >= 1:
                nuevos_disparos.extend(self._disparo_circular(cx, cy, 8 + furia * 4, vel_base * 0.85, 0.0, pid))
            if furia == 3:
                nuevos_disparos.extend(self._disparo_circular(cx, cy, 20, vel_base + 1.1, 0.15, pid))

        return nuevos_disparos


def dibujar_texto_centrado(surf, texto, tamano, color, y_offset=0):
    fuente = obtener_fuente(tamano, True)
    render = fuente.render(texto, True, color)
    rect = render.get_rect(center=(ANCHO_BASE // 2, ALTO_BASE // 2 + y_offset))
    surf.blit(render, rect)


def dibujar_hud(surf, player, boss, nivel, score):
    barra_w = 460
    barra_h = 16
    bx = (ANCHO_BASE - barra_w) // 2
    by = 6
    pg.draw.rect(surf, (40, 45, 65), (bx, by, barra_w, barra_h), border_radius=6)
    ratio = max(0.0, boss.hp / float(boss.hp_max))
    furia = boss.obtener_fase_furia()
    colores_barra = [(255, 65, 85), (255, 130, 40), (255, 40, 140), (255, 255, 70)]
    pg.draw.rect(surf, colores_barra[furia], (bx, by, int(barra_w * ratio), barra_h), border_radius=6)
    for marca in (0.25, 0.50, 0.75):
        mx = bx + int(barra_w * marca)
        pg.draw.line(surf, (20, 25, 40), (mx, by), (mx, by + barra_h), 2)
    pg.draw.rect(surf, (220, 230, 255), (bx, by, barra_w, barra_h), width=2, border_radius=6)

    f_boss = obtener_fuente(15, True)
    if boss.usa_ia:
        etiqueta_ia = f" [IA ACTIVA GEN {IA_GLOBAL.estado['generacion']}]"
    else:
        etiqueta_ia = f" [ENTRENANDO IA: {IA_GLOBAL.estado['muestras_movimiento']}M]"
    txt_boss = f_boss.render(
        f"FASE {nivel}/10 - {boss.nombre}{etiqueta_ia} | HP: {boss.hp}/{boss.hp_max}",
        True,
        (255, 255, 255),
    )
    surf.blit(txt_boss, (bx, by + 19))

    f_hud = obtener_fuente(19, True)
    txt_score = f_hud.render(f"PTS: {score}", True, (0, 255, 210))
    surf.blit(txt_score, (18, 10))

    f_arma = obtener_fuente(15, True)
    txt_arma = f_arma.render(f"ARMA NV.{player.nivel_arma}", True, (255, 215, 60))
    surf.blit(txt_arma, (18, 60))

    for i in range(player.max_vidas):
        col = (0, 230, 255) if i < player.vidas else (55, 65, 85)
        pg.draw.polygon(
            surf,
            col,
            [(24 + i * 20, 38), (30 + i * 20, 50), (18 + i * 20, 50)],
        )


def escalar_punto(pos_ventana, win_w, win_h):
    if win_w <= 0 or win_h <= 0:
        return pos_ventana
    x = int(pos_ventana[0] * ANCHO_BASE / win_w)
    y = int(pos_ventana[1] * ALTO_BASE / win_h)
    return (max(0, min(ANCHO_BASE - 1, x)), max(0, min(ALTO_BASE - 1, y)))


def actualizar_direccion_pad(pos):
    global DIR_TACTIL
    dx = pos[0] - PAD_CENTRO[0]
    dy = pos[1] - PAD_CENTRO[1]
    dist = math.hypot(dx, dy)
    if dist > 8.0:
        DIR_TACTIL = [dx / dist, dy / dist]
    else:
        DIR_TACTIL = [0.0, 0.0]


def ejecutar_juego():
    global USANDO_TACTIL, DEDO_PAD, PAD_ACTIVO, DIR_TACTIL

    es_android = ("ANDROID_ROOT" in os.environ) or ("ANDROID_ARGUMENT" in os.environ)
    if es_android:
        screen = pg.display.set_mode((0, 0), pg.FULLSCREEN)
    else:
        screen = pg.display.set_mode((ANCHO_BASE, ALTO_BASE), pg.RESIZABLE)

    pg.display.set_caption("Boss Rush Arcade - Campana (Win7 32-bit / Android)")
    lienzo = pg.Surface((ANCHO_BASE, ALTO_BASE)).convert()
    clock = pg.time.Clock()

    inicializar_assets()

    estrellas = [
        [random.randint(0, ANCHO_BASE), random.randint(0, ALTO_BASE), random.randint(1, 3)]
        for _ in range(55)
    ]

    estado = ESTADO_MENU
    nivel = 1
    score = 0
    siguiente_meta_vida = 10000
    player = Player()
    boss = Boss(nivel)
    all_sprites = pg.sprite.Group(player, boss)
    balas_jugador = pg.sprite.Group()
    balas_enemigo = pg.sprite.Group()

    def verificar_recompensa_score():
        nonlocal score, siguiente_meta_vida
        while score >= siguiente_meta_vida:
            siguiente_meta_vida += 10000
            if player.vidas < player.max_vidas:
                player.vidas += 1
            else:
                score += 2500
                player.invulnerable = max(player.invulnerable, 120)
            reproducir_sonido("campana")

    def iniciar_partida():
        nonlocal estado, nivel, score, siguiente_meta_vida, player, boss, all_sprites, balas_jugador, balas_enemigo
        global DEDO_PAD, PAD_ACTIVO, DIR_TACTIL
        limpiar_memoria_fase(all_sprites, balas_jugador, balas_enemigo)
        nivel = 1
        score = 0
        siguiente_meta_vida = 10000
        DEDO_PAD = None
        PAD_ACTIVO = False
        DIR_TACTIL = [0.0, 0.0]
        player = Player()
        player.ajustar_arma_por_nivel_juego(nivel)
        boss = Boss(nivel)
        all_sprites = pg.sprite.Group(player, boss)
        balas_jugador = pg.sprite.Group()
        balas_enemigo = pg.sprite.Group()
        estado = ESTADO_JUEGO

    def procesar_toque_inicio(pos, finger_id=None):
        nonlocal estado
        global DEDO_PAD, PAD_ACTIVO, DIR_TACTIL

        if estado in (ESTADO_MENU, ESTADO_VICTORIA, ESTADO_GAMEOVER):
            iniciar_partida()
            return

        if estado in (ESTADO_JUEGO, ESTADO_PAUSA):
            if BTN_PAUSA_HITBOX.collidepoint(pos):
                estado = ESTADO_PAUSA if estado == ESTADO_JUEGO else ESTADO_JUEGO
                reproducir_sonido("pausa")
                if estado == ESTADO_PAUSA:
                    DEDO_PAD = None
                    PAD_ACTIVO = False
                    DIR_TACTIL = [0.0, 0.0]
                return

        if estado == ESTADO_JUEGO:
            dist = math.hypot(pos[0] - PAD_CENTRO[0], pos[1] - PAD_CENTRO[1])
            if dist <= PAD_RADIO + 35:
                PAD_ACTIVO = True
                DEDO_PAD = finger_id
                actualizar_direccion_pad(pos)

    running = True
    while running:
        win_w, win_h = screen.get_size()

        for event in pg.event.get():
            if event.type == pg.QUIT:
                running = False

            elif event.type == pg.KEYDOWN:
                if event.key == pg.K_ESCAPE:
                    if estado == ESTADO_JUEGO:
                        estado = ESTADO_PAUSA
                        reproducir_sonido("pausa")
                    elif estado == ESTADO_PAUSA:
                        estado = ESTADO_JUEGO
                        reproducir_sonido("pausa")
                    else:
                        running = False
                elif event.key == pg.K_p:
                    if estado in (ESTADO_JUEGO, ESTADO_PAUSA):
                        estado = ESTADO_PAUSA if estado == ESTADO_JUEGO else ESTADO_JUEGO
                        reproducir_sonido("pausa")
                elif event.key in (pg.K_RETURN, pg.K_SPACE):
                    if estado in (ESTADO_MENU, ESTADO_VICTORIA, ESTADO_GAMEOVER):
                        iniciar_partida()

            elif event.type == pg.FINGERDOWN:
                USANDO_TACTIL = True
                pos = (int(event.x * ANCHO_BASE), int(event.y * ALTO_BASE))
                procesar_toque_inicio(pos, event.finger_id)

            elif event.type == pg.FINGERMOTION:
                if PAD_ACTIVO and event.finger_id == DEDO_PAD:
                    pos = (int(event.x * ANCHO_BASE), int(event.y * ALTO_BASE))
                    actualizar_direccion_pad(pos)

            elif event.type == pg.FINGERUP:
                if event.finger_id == DEDO_PAD:
                    DEDO_PAD = None
                    PAD_ACTIVO = False
                    DIR_TACTIL = [0.0, 0.0]

            elif event.type == pg.MOUSEBUTTONDOWN and not USANDO_TACTIL:
                if event.button == 1:
                    pos = escalar_punto(event.pos, win_w, win_h)
                    procesar_toque_inicio(pos, None)

            elif event.type == pg.MOUSEMOTION and not USANDO_TACTIL:
                if PAD_ACTIVO:
                    pos = escalar_punto(event.pos, win_w, win_h)
                    actualizar_direccion_pad(pos)

            elif event.type == pg.MOUSEBUTTONUP and not USANDO_TACTIL:
                if event.button == 1:
                    PAD_ACTIVO = False
                    DIR_TACTIL = [0.0, 0.0]

        lienzo.fill((8, 12, 26))
        for est in estrellas:
            if estado != ESTADO_PAUSA:
                est[1] += est[2]
                if est[1] > ALTO_BASE:
                    est[1] = 0
                    est[0] = random.randint(0, ANCHO_BASE)
            brillo = 120 + est[2] * 40
            pg.draw.circle(lienzo, (brillo, brillo, 255), (est[0], est[1]), 1 if est[2] < 3 else 2)

        if estado == ESTADO_MENU:
            dibujar_texto_centrado(lienzo, "BOSS RUSH ARCADE", 50, (0, 255, 210), -110)
            dibujar_texto_centrado(lienzo, "10 JEFES EPICOS - MODO CAMPANA", 22, (220, 230, 255), -55)
            dibujar_texto_centrado(
                lienzo,
                f"IA NEURONAL GEN {IA_GLOBAL.estado['generacion']} | JEFES ANALIZADOS: {IA_GLOBAL.estado['jefes_analizados']}",
                18,
                (255, 204, 0),
                -15,
            )
            dibujar_texto_centrado(lienzo, "DESARROLLADOR: JOSE PONCE", 20, (0, 255, 210), 25)
            dibujar_texto_centrado(lienzo, "TOCA O PRESIONA ENTER PARA COMENZAR", 26, (255, 220, 80), 100)

        elif estado in (ESTADO_JUEGO, ESTADO_PAUSA):
            if estado == ESTADO_JUEGO:
                player.update()
                if player.puede_disparar():
                    player.disparar(all_sprites, balas_jugador)

                nuevos_disparos = boss.update(player.rect.center, player.vx_actual)
                for pos_d, vx, vy, pid in nuevos_disparos:
                    ProyectilEnemigo(pos_d, vx, vy, pid, all_sprites, balas_enemigo)

                balas_jugador.update()
                balas_enemigo.update()

                choques = pg.sprite.groupcollide(balas_jugador, balas_enemigo, True, True)
                if choques:
                    score += 5 * len(choques)
                    reproducir_sonido("hit")
                    verificar_recompensa_score()

                impactos_jefe = pg.sprite.spritecollide(boss, balas_jugador, True)
                if impactos_jefe:
                    boss.hp -= len(impactos_jefe)
                    score += 15 * len(impactos_jefe)
                    verificar_recompensa_score()

                    if boss.hp <= 0:
                        reproducir_sonido("explosion")
                        score += 2500 * nivel
                        verificar_recompensa_score()
                        if player.vidas < player.max_vidas:
                            player.vidas += 1

                        # Ajustar pesos neuronales en CADA jefe superado (1 al 10)
                        IA_GLOBAL.ajustar_por_boss_superado(nivel, boss.timer, player.vidas)
                        if boss.usa_ia:
                            IA_GLOBAL.finalizar_sesion_entrenamiento()

                        limpiar_memoria_fase(balas_enemigo, balas_jugador)

                        if nivel >= 10:
                            reproducir_sonido("victoria")
                            limpiar_memoria_fase(all_sprites)
                            estado = ESTADO_VICTORIA
                        else:
                            nivel += 1
                            arma_anterior = player.nivel_arma
                            player.ajustar_arma_por_nivel_juego(nivel)
                            if player.nivel_arma > arma_anterior:
                                reproducir_sonido("campana")
                            boss.kill()
                            limpiar_memoria_fase(all_sprites)
                            boss = Boss(nivel)
                            all_sprites = pg.sprite.Group(player, boss)

                if player.invulnerable == 0:
                    golpe_bala = pg.sprite.spritecollide(player, balas_enemigo, True)
                    golpe_cuerpo = player.rect.colliderect(boss.rect)
                    if golpe_bala or golpe_cuerpo:
                        if boss.usa_ia:
                            for b in golpe_bala:
                                if b.patron_origen >= 0:
                                    IA_GLOBAL.reforzar_patron(b.patron_origen, impacto_exitoso=True)
                        player.vidas -= 1
                        player.invulnerable = 75
                        reproducir_sonido("dano")
                        if player.vidas <= 0:
                            if boss.usa_ia:
                                IA_GLOBAL.finalizar_sesion_entrenamiento()
                            else:
                                IA_GLOBAL.guardar()
                            limpiar_memoria_fase(all_sprites, balas_jugador, balas_enemigo)
                            estado = ESTADO_GAMEOVER

            for spr in all_sprites:
                if spr is player and player.invulnerable > 0 and (player.invulnerable // 5) % 2 == 0:
                    continue
                lienzo.blit(spr.image, spr.rect)

            dibujar_hud(lienzo, player, boss, nivel, score)

            if estado == ESTADO_PAUSA:
                lienzo.blit(ASSETS["overlay_pausa"], (0, 0))
                dibujar_texto_centrado(lienzo, "JUEGO PAUSADO", 48, (0, 255, 200), -25)
                dibujar_texto_centrado(lienzo, "Toca el boton inferior izquierdo para continuar", 22, (255, 255, 255), 30)
                lienzo.blit(ASSETS["btn_play"], BTN_PAUSA_RECT.topleft)
            else:
                lienzo.blit(ASSETS["btn_pausa"], BTN_PAUSA_RECT.topleft)

            off = ASSETS["pad_offset"]
            lienzo.blit(ASSETS["pad_dir"], (PAD_CENTRO[0] - off, PAD_CENTRO[1] - off))
            if PAD_ACTIVO and estado == ESTADO_JUEGO:
                kx = int(PAD_CENTRO[0] + DIR_TACTIL[0] * 26) - 17
                ky = int(PAD_CENTRO[1] + DIR_TACTIL[1] * 26) - 17
                lienzo.blit(ASSETS["pad_knob"], (kx, ky))

        elif estado == ESTADO_VICTORIA:
            dibujar_texto_centrado(lienzo, "VICTORIA GALACTICA", 50, (0, 255, 160), -70)
            dibujar_texto_centrado(lienzo, f"PUNTUACION FINAL: {score}", 28, (255, 255, 255), -10)
            dibujar_texto_centrado(
                lienzo,
                f"IA ENTRENADA: GENERACION {IA_GLOBAL.estado['generacion']} | PESOS: {IA_GLOBAL.estado['pesos_patrones']}",
                18,
                (255, 204, 0),
                30,
            )
            dibujar_texto_centrado(lienzo, "TOCA O PRESIONA ENTER PARA JUGAR DE NUEVO", 24, (255, 220, 80), 80)

        elif estado == ESTADO_GAMEOVER:
            dibujar_texto_centrado(lienzo, "NAVE DESTRUIDA", 52, (255, 70, 90), -70)
            dibujar_texto_centrado(lienzo, f"FASE ALCANZADA: {nivel}/10  |  PTS: {score}", 24, (255, 255, 255), -10)
            dibujar_texto_centrado(
                lienzo,
                f"IA ENTRENADA: GENERACION {IA_GLOBAL.estado['generacion']} | JEFES ANALIZADOS: {IA_GLOBAL.estado['jefes_analizados']}",
                18,
                (255, 204, 0),
                30,
            )
            dibujar_texto_centrado(lienzo, "TOCA O PRESIONA ENTER PARA REINTENTAR", 24, (255, 220, 80), 80)

        if (win_w, win_h) == (ANCHO_BASE, ALTO_BASE):
            screen.blit(lienzo, (0, 0))
        else:
            pg.transform.scale(lienzo, (win_w, win_h), screen)

        pg.display.flip()
        clock.tick(FPS)

    IA_GLOBAL.guardar()
    pg.quit()


def main():
    try:
        ejecutar_juego()
    except Exception:
        err_text = traceback.format_exc()
        try:
            if not pg.display.get_init():
                pg.display.init()
            screen = pg.display.set_mode((0, 0), pg.FULLSCREEN)
            font = pg.font.Font(None, 24)
            lineas = err_text.splitlines()[-18:]
            inicio = pg.time.get_ticks()
            while pg.time.get_ticks() - inicio < 12000:
                for ev in pg.event.get():
                    if ev.type == pg.QUIT:
                        return
                screen.fill((30, 0, 0))
                y = 20
                for linea in lineas:
                    surf = font.render(linea[:95], True, (255, 220, 220))
                    screen.blit(surf, (15, y))
                    y += 24
                pg.display.flip()
        except Exception:
            pass
        finally:
            try:
                pg.mixer.quit()
            except Exception:
                pass
            pg.quit()


if __name__ == "__main__":
    main()
