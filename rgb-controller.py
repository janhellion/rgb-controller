#!/usr/bin/env python3
"""
RGB UI Controller — KDE Plasma System Tray App
Controla cooler, logo del case y mouse via OpenRGB SDK.
Arquitectura expandible para más dispositivos.
"""

import sys
import json
import math
import colorsys
import time
import subprocess
import threading
import hashlib
import random
from pathlib import Path
from copy import deepcopy

from PySide6.QtWidgets import (
    QApplication, QSystemTrayIcon, QMenu, QWidget, QVBoxLayout,
    QHBoxLayout, QPushButton, QSlider, QLabel, QTabWidget,
    QGroupBox, QGridLayout, QCheckBox, QComboBox,
    QSpinBox, QFrame, QMainWindow, QScrollArea,
    QMessageBox, QButtonGroup, QRadioButton,
    QSplitter, QSizePolicy, QWidget as QWidge,
)
from PySide6.QtGui import (
    QIcon, QAction, QPainter, QColor, QPixmap, QFont,
    QPalette, QBrush, QPen,
)
from PySide6.QtCore import Qt, QTimer, Signal, QRectF

# ── OpenRGB SDK ──
try:
    from openrgb import OpenRGBClient
    from openrgb.utils import RGBColor
except ImportError:
    print("ERROR: python-openrgb not installed. Run: yay -S python-openrgb")
    sys.exit(1)

# ── Constantes ──
OPENRGB_PORT = 6742
CONFIG_FILE = Path.home() / ".hermes-setup" / "rgb-config.json"

# ── Paletas de colores (coolors.co style) ──
COLOR_PALETTES = {
    "🌡️ Termal (default)": {
        "hues": [200, 140, 50, 15],
        "span": [20, 15, 12, 10],
        "temp_based": True,
        "desc": "Auto: blue→green→orange→red by temp"
    },
    "🌊 Ocean": {
        "hues": [210, 200, 190, 220, 180],
        "span": 20,
        "desc": "Deep blues to turquoise"
    },
    "🌿 Forest": {
        "hues": [140, 130, 150, 120, 110],
        "span": 15,
        "desc": "Emerald green to lime"
    },
    "🔥 Fire": {
        "hues": [50, 45, 55, 40, 35],
        "span": 12,
        "desc": "Amber orange to gold"
    },
    "🌋 Lava": {
        "hues": [15, 10, 20, 5, 0],
        "span": 10,
        "desc": "Crimson red to deep orange"
    },
    "🌈 Rainbow": {
        "hues": [0, 30, 60, 120, 180, 240, 300],
        "span": 25,
        "desc": "Full spectrum — continuous cycle"
    },
    "🌸 Pastel": {
        "hues": [200, 280, 340, 60, 180],
        "span": 30,
        "desc": "Soft tones: lavender, pink, sky blue"
    },
    "💜 Neon": {
        "hues": [300, 180, 60, 330, 270],
        "span": 15,
        "desc": "Vibrant: magenta, cyan, lime"
    },
    "🌅 Sunset": {
        "hues": [350, 30, 60, 0, 330],
        "span": 20,
        "desc": "Orange, pink, purple — sun gradient"
    },
    "❄️ Ice": {
        "hues": [200, 220, 180, 240, 160],
        "span": 15,
        "desc": "Ice blue, cyan, frost white"
    },
    "🍬 Candy": {
        "hues": [30, 15, 350, 340, 20],
        "span": 18,
        "desc": "Reds, oranges, warm pinks"
    },
    "🔮 Aurora": {
        "hues": [140, 180, 240, 120, 200],
        "span": 22,
        "desc": "Northern lights green to purple"
    },
    "🍋 Citrus": {
        "hues": [60, 80, 120, 50, 40],
        "span": 20,
        "desc": "Bright yellows, lime greens"
    },
    "🪐 Synthwave": {
        "hues": [300, 330, 270, 240, 200],
        "span": 18,
        "desc": "Retro: magenta neon, electric blue"
    },
    "⚪ Warm white": {
        "hues": [40, 30, 50, 20, 35],
        "span": 8,
        "desc": "Warm whites, soft amber"
    },
}

# ── Zonas configurables ──
DEFAULT_ZONES = [
    {"id": "cooler_logo", "device": 0, "zone": 1, "leds": 7, "name": "Cooler + Logo", "enabled": True},
    {"id": "mouse",       "device": 1, "zone": 0, "leds": 3, "name": "Mouse", "enabled": True},
]


# ═══════════════════════════════════════════
#  Efectos y funciones de onda
# ═══════════════════════════════════════════

# Tabla precomputada de seno (256 entradas)
SIN_TABLE = [math.sin(i * 2 * math.pi / 256) for i in range(256)]

def triwave8(i):
    """Triangle wave 0→255→0. Wraparound gratis con & 0xFF."""
    i = i & 0xFF
    return i * 2 if i < 128 else 255 - (i - 128) * 2

def quadwave8(i):
    """Quadratic in/out — casi seno, 66% del CPU."""
    i = i & 0xFF
    x = i * 2 if i < 128 else 255 - (i - 128) * 2
    return (x * x) >> 8

def cubicwave8(i):
    """Cubic — más contraste que seno."""
    i = i & 0xFF
    if i < 128:
        x = i * 2
        return ((x * x * x) >> 16) + 128
    else:
        x = 255 - (i - 128) * 2
        return 255 - (((x * x * x) >> 16) + 128)

def fast_sin8(i):
    """Seno 8-bit vía lookup table. i 0-255 = un ciclo completo."""
    return SIN_TABLE[i & 0xFF]

def ease_in_out(t):
    """Smoothstep: t 0→1 con suavizado al inicio y final."""
    return t * t * (3 - 2 * t)

def ease_in_out_cubic(t):
    """Cubic ease in/out — más marcado."""
    if t < 0.5:
        return 4 * t * t * t
    return 1 - ((-2 * t + 2) ** 3) / 2

def lerp(a, b, t):
    return a + (b - a) * t

def lerp_color(c1, c2, t):
    """Interpolación lineal entre dos RGBColor."""
    return RGBColor(
        int(lerp(c1.red, c2.red, t)),
        int(lerp(c1.green, c2.green, t)),
        int(lerp(c1.blue, c2.blue, t)),
    )

def hue_lerp(h1, h2, t):
    """Interpolación de hue respetando wrapping de 360°."""
    diff = (h2 - h1) % 360
    if diff > 180:
        diff -= 360
    return (h1 + diff * t) % 360


# ── Efectos ──

def effect_rainbow(led_idx, total, t, center=0, span=360, speed=1.0, direction=1):
    """Gradiente rotatorio — cada LED un color distinto, el patrón rota."""
    offset = (t * speed * 30 * direction) % 360
    return (center + (led_idx / total) * span * direction + offset) % 360

def effect_comet(led_idx, total, t, length=3):
    """Cometa: punto brillante con estela que se mueve."""
    pos = (t * 15) % (total + length)
    dist = abs(led_idx - pos)
    if dist > length:
        return None
    return max(0, 1.0 - dist / length)

def effect_fire(led_idx, total, t, seed=0, center=15, span=20):
    """Fuego: rojo/naranja con parpadeo tipo llama."""
    flicker = 0.7 + 0.3 * SIN_TABLE[int((t * 8 + led_idx * 13 + seed) * 4) & 0xFF]
    heat = 1.0 - (led_idx / total)
    noise_val = SIN_TABLE[int((t * 3 + led_idx * 7 + seed) * 2) & 0xFF]
    # Usar center/span de la paleta en vez de valores fijos
    hue = center + noise_val * span * 0.5
    brightness = heat * flicker * (0.7 + 0.3 * (noise_val * 0.5 + 0.5))
    return (hue % 360, brightness)

def effect_aurora(led_idx, total, t, center=140, span=40, seed=0):
    """Aurora boreal — movimientos orgánicos con noise."""
    n1 = SIN_TABLE[int((t * 2 + led_idx * 3 + seed) * 2) & 0xFF]
    n2 = SIN_TABLE[int((t * 3 + led_idx * 5 + seed * 2 + 64) * 2) & 0xFF]
    noise_val = (n1 * 0.7 + n2 * 0.3) / 255.0
    hue = center + span * (noise_val - 0.5) * 2
    return (hue % 360, 0.6 + 0.4 * ((n1 + n2) / 510.0))

def effect_twinkle(led_idx, total, t, density=0.08, seed=0):
    """Twinkle: LEDs parpadean aleatoriamente como estrellas."""
    h = hashlib.md5(f"{led_idx}{seed}".encode()).digest()
    r = (h[0] + h[1] * 256) / 65536.0
    if r > density:
        return None
    phase = (t * 4 + r * 100) % (2 * math.pi)
    return max(0, math.cos(phase))

def effect_ripple(led_idx, total, t, speed=0.8, seed=0):
    """Ripple: ondas expandiéndose."""
    center = ((seed % total) + t * 3 * speed) % total
    dist = abs(led_idx - center)
    phase = (dist * 0.8 - t * speed * 2) % (2 * math.pi)
    brightness = max(0, math.cos(phase))
    return brightness

def effect_pulse(led_idx, total, t, center=0, span=30):
    """Pulso: todos los LEDs del mismo color, respirando suave."""
    b = quadwave8(int(t * 8) & 0xFF) / 255.0
    hue = center + span * (fast_sin8(int(t * 2) & 0xFF) * 0.5 + 0.5 - 0.5)
    return (hue % 360, 0.3 + 0.7 * b)


# ── Nombres de efectos para el UI ──
EFFECT_NAMES = [
    "Rainbow 🌈",
    "Comet ☄️",
    "Fire 🔥",
    "Aurora 🌊",
    "Twinkle ✨",
    "Ripple 💧",
    "Pulse 💓",
]
EFFECT_MAP = {name: i for i, name in enumerate(EFFECT_NAMES)}
EFFECT_REVERSE = {i: name for i, name in enumerate(EFFECT_NAMES)}
EFFECT_KEY_MAP = {0: "rainbow", 1: "comet", 2: "fire", 3: "aurora", 4: "twinkle", 5: "ripple", 6: "pulse"}
EFFECT_KEY_REVERSE = {v: k for k, v in EFFECT_KEY_MAP.items()}

EASING_NAMES = ["Linear", "Smooth (smoothstep)", "Cubic", "Quadratic"]
EASING_MAP = {"Linear": "linear", "Smooth (smoothstep)": "smooth", "Cubic": "cubic", "Quadratic": "quad"}
EASING_REVERSE = {"linear": 0, "smooth": 1, "cubic": 2, "quad": 3}


# ═══════════════════════════════════════════
#  Config Manager
# ═══════════════════════════════════════════

class ConfigManager:
    """Maneja la configuración activa y la pendiente (staged)."""

    def __init__(self):
        self._active = self._defaults()
        self._staged = self._defaults()
        self._listeners = []

    def _defaults(self):
        return {
            "enabled": True,
            "control_mode": "all",  # "all" o "per_device"
            "temp_based": True,
            "palette": "🌡️ Termal (default)",
            "speed": 0.05,
            "intensity": 1.0,
            "breath_depth": 0.15,
            "breath_min": 0.85,
            "direction": "forward",
            "gradient": "smooth",
            "effect": "rainbow",
            "easing": "smooth",
            "custom_hue": 200,
            "custom_span": 20,
            "zones": deepcopy(DEFAULT_ZONES),
            # Per-device overrides (solo cuando control_mode="per_device")
            "per_device": {
                "cooler_logo": {
                    "enabled": True, "speed": 0.05, "intensity": 1.0,
                    "breath_depth": 0.15, "breath_min": 0.85,
                    "direction": "forward", "gradient": "stepped",
                    "hue": 50, "span": 12,
                },
                "mouse": {
                    "enabled": True, "speed": 0.05, "intensity": 1.0,
                    "breath_depth": 0.15, "breath_min": 0.85,
                    "direction": "forward", "gradient": "stepped",
                    "hue": 50, "span": 12,
                },
            }
        }

    @property
    def active(self):
        return self._active

    @property
    def staged(self):
        return self._staged

    def stage(self, key, value):
        """Actualiza un valor en la config staged."""
        self._staged[key] = value

    def stage_per_device(self, zone_id, key, value):
        """Actualiza un valor per-device en staged."""
        if zone_id in self._staged["per_device"]:
            self._staged["per_device"][zone_id][key] = value

    def stage_zone(self, zone_id, **kwargs):
        """Actualiza propiedades de una zona en staged."""
        for z in self._staged["zones"]:
            if z["id"] == zone_id:
                z.update(kwargs)

    def apply(self):
        """Copia staged → active y notifica."""
        self._active = deepcopy(self._staged)
        for cb in self._listeners:
            cb(self._active)
        return True

    def load(self):
        """Carga configuración desde archivo."""
        if CONFIG_FILE.exists():
            try:
                data = json.loads(CONFIG_FILE.read_text())
                self._staged.update(data)
                self._active = deepcopy(self._staged)
                return True
            except Exception:
                pass
        return False

    def save(self):
        """Guarda la config activa a archivo."""
        CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
        CONFIG_FILE.write_text(json.dumps(self._active, indent=2, default=str))
        return True

    def on_apply(self, cb):
        self._listeners.append(cb)

    def reset_staged(self):
        self._staged = deepcopy(self._active)


# ═══════════════════════════════════════════
#  OpenRGB Controller Thread
# ═══════════════════════════════════════════

class RGBController(threading.Thread):
    """Hilo que maneja la comunicación con OpenRGB SDK."""

    def __init__(self, config_mgr):
        super().__init__(daemon=True)
        self._running = False
        self._paused = False
        self.cfg = config_mgr
        self.client = None

    def connect(self):
        try:
            self.client = OpenRGBClient(port=OPENRGB_PORT, protocol_version=0)
            return True
        except Exception as e:
            print(f"OpenRGB connect error: {e}")
            return False

    def run(self):
        self._running = True

        # Connection retry
        for attempt in range(10):
            if self.connect():
                break
            print(f"OpenRGB connect attempt {attempt+1}/10 failed, retrying...")
            time.sleep(3)
        else:
            print("Could not connect to OpenRGB SDK after 10 attempts")
            return

        frame = 0
        last_log = ""
        reconnect_count = 0

        while self._running:
            if self._paused:
                time.sleep(0.1)
                continue

            try:
                cfg = self.cfg.active
                t = time.time()

                if not cfg.get("enabled", True):
                    time.sleep(0.5)
                    continue

                # Temperatura
                try:
                    cpu = self._read_cpu()
                    gpu = self._read_gpu()
                    temps = [v for v in (cpu, gpu) if v is not None]
                    max_temp = max(temps) if temps else 35
                except Exception:
                    max_temp = 35

                if cfg["control_mode"] == "all":
                    self._apply_all(t, cfg, max_temp)
                else:
                    self._apply_per_device(t, cfg, max_temp)

                # Log cada ~1s
                if frame % 20 == 0:
                    label = f"CPU={max_temp:.0f}°C  mode={cfg['control_mode']}  grad={cfg.get('gradient','?')}  speed={cfg.get('speed',0):.2f}"
                    if label != last_log:
                        ts = time.strftime("%H:%M:%S")
                        print(f"[{ts}] {label}")
                        last_log = label

                reconnect_count = 0

            except (AttributeError, IndexError, KeyError) as e:
                # Probablemente perdió conexión — reintentar
                reconnect_count += 1
                if reconnect_count > 100:
                    print(f"Reconnecting... ({e})")
                    self.client = None
                    for attempt in range(5):
                        if self.connect():
                            reconnect_count = 0
                            break
                        time.sleep(3)
                time.sleep(0.1)

            except Exception as e:
                print(f"Controller error: {e}")
                time.sleep(0.5)

            frame += 1
            elapsed = time.time() - t
            time.sleep(max(0, 0.05 - elapsed))

    def _apply_all(self, t, cfg, max_temp):
        """Un solo color/todos los LEDs — según el efecto elegido."""
        if cfg.get("temp_based"):
            h_center, h_span, freq = self._temp_params(max_temp)
        else:
            h_center = cfg.get("custom_hue", 200)
            h_span = cfg.get("custom_span", 20)
            freq = 0.15 + (max(0, min(1, (max_temp - 30) / 55))) * 1.35

        hue_freq = freq * cfg.get("speed", 0.05)
        intensity = cfg.get("intensity", 1.0)
        breath_min = cfg.get("breath_min", 0.85)
        breath_depth = cfg.get("breath_depth", 0.15)
        breath = self._calc_breath(t, freq, breath_min, breath_depth, intensity)

        effect = cfg.get("effect", "rainbow")
        direction = 1 if cfg.get("direction", "forward") == "forward" else -1
        speed_factor = cfg.get("speed", 0.05) * 20  # normalizar velocidad

        for zone_cfg in cfg.get("zones", []):
            if not zone_cfg.get("enabled", True):
                continue
            n = zone_cfg["leds"]
            total_seed = zone_cfg["device"] * 10 + zone_cfg["zone"]

            if effect == "rainbow":
                self._apply_effect_rainbow(zone_cfg, t, n, h_center, h_span, speed_factor, direction, breath, intensity)
            elif effect == "comet":
                self._apply_effect_comet(zone_cfg, t, n, h_center, h_span, speed_factor, breath, intensity)
            elif effect == "fire":
                self._apply_effect_fire(zone_cfg, t, n, speed_factor, total_seed, intensity, h_center, h_span)
            elif effect == "aurora":
                self._apply_effect_aurora(zone_cfg, t, n, h_center, h_span, speed_factor, total_seed, intensity)
            elif effect == "twinkle":
                self._apply_effect_twinkle(zone_cfg, t, n, h_center, h_span, speed_factor, total_seed, intensity)
            elif effect == "ripple":
                self._apply_effect_ripple(zone_cfg, t, n, h_center, h_span, speed_factor, total_seed, intensity)
            elif effect == "pulse":
                self._apply_effect_pulse(zone_cfg, t, n, h_center, h_span, speed_factor, intensity)
            else:
                # fallback a gradiente suave
                hue = self._calc_hue(t, hue_freq, h_center, h_span, cfg)
                r, g, b = self._hsv_to_rgb(hue, 1.0, breath)
                self._set_zone(zone_cfg, r, g, b)

    def _apply_effect_rainbow(self, zc, t, n, center, span, speed, direction, breath, intensity):
        """Gradiente rotatorio — cada LED un color distinto."""
        try:
            dev = self.client.devices[zc["device"]]
            zone = dev.zones[zc["zone"]]
            zone.resize(n)
            colors = []
            for i in range(n):
                h = effect_rainbow(i, n, t, center, span, speed, direction)
                r, g, b = self._hsv_to_rgb(h, 1.0, breath)
                colors.append(RGBColor(r, g, b))
            zone.set_colors(colors)
            dev.show()
        except Exception:
            pass

    def _apply_effect_comet(self, zc, t, n, center, span, speed, breath, intensity):
        """Cometa con estela."""
        try:
            dev = self.client.devices[zc["device"]]
            zone = dev.zones[zc["zone"]]
            zone.resize(n)
            colors = []
            for i in range(n):
                b = effect_comet(i, n, t * speed, length=max(2, n // 3))
                if b is None:
                    colors.append(RGBColor(0, 0, 0))
                else:
                    h = (center + span * (0.5 - (i / n))) % 360
                    r, g, b2 = self._hsv_to_rgb(h, 1.0, b * breath * intensity)
                    colors.append(RGBColor(r, g, b2))
            zone.set_colors(colors)
            dev.show()
        except Exception:
            pass

    def _apply_effect_fire(self, zc, t, n, speed, seed, intensity, center, span):
        """Fuego — llamas parpadeantes."""
        try:
            dev = self.client.devices[zc["device"]]
            zone = dev.zones[zc["zone"]]
            zone.resize(n)
            colors = []
            for i in range(n):
                result = effect_fire(i, n, t * speed, seed, center, span)
                if result:
                    h, b = result
                    r, g, b2 = self._hsv_to_rgb(h, 1.0, b * intensity)
                    colors.append(RGBColor(r, g, b2))
                else:
                    colors.append(RGBColor(0, 0, 0))
            zone.set_colors(colors)
            dev.show()
        except Exception:
            pass

    def _apply_effect_aurora(self, zc, t, n, center, span, speed, seed, intensity):
        """Aurora boreal — movimientos orgánicos."""
        try:
            dev = self.client.devices[zc["device"]]
            zone = dev.zones[zc["zone"]]
            zone.resize(n)
            colors = []
            for i in range(n):
                result = effect_aurora(i, n, t * speed, center, span, seed)
                if result:
                    h, b = result
                    r, g, b2 = self._hsv_to_rgb(h, 1.0, b * intensity)
                    colors.append(RGBColor(r, g, b2))
                else:
                    colors.append(RGBColor(0, 0, 0))
            zone.set_colors(colors)
            dev.show()
        except Exception:
            pass

    def _apply_effect_twinkle(self, zc, t, n, center, span, speed, seed, intensity):
        """Twinkle — estrellas parpadeantes."""
        try:
            dev = self.client.devices[zc["device"]]
            zone = dev.zones[zc["zone"]]
            zone.resize(n)
            colors = []
            for i in range(n):
                b = effect_twinkle(i, n, t * speed, density=0.12, seed=seed)
                if b is None:
                    colors.append(RGBColor(0, 0, 0))
                else:
                    h = (center + span * (fast_sin8(int(i * 37 + t * 10) & 0xFF) * 0.5 + 0.5 - 0.5)) % 360
                    r, g, b2 = self._hsv_to_rgb(h, 1.0, b * intensity)
                    colors.append(RGBColor(r, g, b2))
            zone.set_colors(colors)
            dev.show()
        except Exception:
            pass

    def _apply_effect_ripple(self, zc, t, n, center, span, speed, seed, intensity):
        """Ripple — ondas expandiéndose."""
        try:
            dev = self.client.devices[zc["device"]]
            zone = dev.zones[zc["zone"]]
            zone.resize(n)
            colors = []
            for i in range(n):
                b = effect_ripple(i, n, t * speed, speed=1.0, seed=seed)
                h = (center + span * (0.5 - (i / n))) % 360
                r, g, b2 = self._hsv_to_rgb(h, 1.0, b * intensity)
                colors.append(RGBColor(r, g, b2))
            zone.set_colors(colors)
            dev.show()
        except Exception:
            pass

    def _apply_effect_pulse(self, zc, t, n, center, span, speed, intensity):
        """Pulso — todos los LEDs del mismo color, respirando suave con easing."""
        try:
            dev = self.client.devices[zc["device"]]
            zone = dev.zones[zc["zone"]]
            zone.resize(n)

            # Usar easing para transición suave
            raw = quadwave8(int(t * 8 * speed) & 0xFF) / 255.0
            eased = ease_in_out(raw)

            h = hue_lerp((center - span * 0.7) % 360, (center + span * 0.7) % 360, eased)
            b_val = 0.3 + 0.7 * eased

            r, g, b = self._hsv_to_rgb(h, 1.0, b_val * intensity)
            zone.set_color(RGBColor(r, g, b))
            dev.show()
        except Exception:
            pass

    def _apply_per_device(self, t, cfg, max_temp):
        """Cada zona con su propia configuración."""
        if cfg.get("temp_based"):
            h_center, h_span, freq = self._temp_params(max_temp)
        else:
            h_center = cfg.get("custom_hue", 200)
            h_span = cfg.get("custom_span", 20)
            freq = 0.15 + (max(0, min(1, (max_temp - 30) / 55))) * 1.35

        for zone_cfg in cfg.get("zones", []):
            if not zone_cfg.get("enabled", True):
                self._set_zone(zone_cfg, 0, 0, 0)
                continue

            pd = cfg.get("per_device", {}).get(zone_cfg["id"], {})
            if not pd:
                # Fallback a global
                self._apply_all(t, cfg, max_temp)
                return

            h = pd.get("hue", h_center)
            sp = pd.get("span", h_span)
            spd = pd.get("speed", cfg.get("speed", 0.05))
            inten = pd.get("intensity", cfg.get("intensity", 1.0))
            bmin = pd.get("breath_min", cfg.get("breath_min", 0.85))
            bdepth = pd.get("breath_depth", cfg.get("breath_depth", 0.15))
            direction = pd.get("direction", cfg.get("direction", "forward"))
            gradient = pd.get("gradient", cfg.get("gradient", "stepped"))

            hue_freq = freq * spd
            breath = self._calc_breath(t, freq, bmin, bdepth, inten)

            local_cfg = cfg.copy()
            local_cfg["direction"] = direction
            local_cfg["gradient"] = gradient
            hue = self._calc_hue(t, hue_freq, h, sp, local_cfg)

            r, g, b = self._hsv_to_rgb(hue, 1.0, breath)
            self._set_zone(zone_cfg, r, g, b)

    def _calc_breath(self, t, freq, breath_min, breath_depth, intensity):
        phase = math.sin(t * 2 * math.pi * freq)
        b = breath_min + breath_depth * (0.5 + 0.5 * phase)
        return min(1.0, max(0.0, b)) * intensity

    def _calc_hue(self, t, hue_freq, center, span, cfg):
        direction = cfg.get("direction", "forward")
        gradient = cfg.get("gradient", "stepped")

        if gradient == "solid":
            return center % 360

        if gradient == "stepped":
            if hue_freq <= 0:
                return center % 360
            period = 1.0 / hue_freq
            cycle = (t % period) / period
            if direction == "reverse":
                cycle = 1 - cycle
            elif direction == "bounce":
                cycle = 0.5 - 0.5 * math.cos(cycle * 2 * math.pi)

            # 3 tonalidades con transición suave entre ellas
            n_steps = 3
            pos = cycle * n_steps               # 0→3 continuo
            step_idx = int(pos)                  # 0, 1, 2
            frac = pos - step_idx                # 0→1 dentro del escalón
            if step_idx >= n_steps - 1:
                step_idx = n_steps - 2
                frac = 1.0

            tres_hues = [
                (center - span * 0.7) % 360,
                center % 360,
                (center + span * 0.7) % 360,
            ]
            h1 = tres_hues[step_idx]
            h2 = tres_hues[step_idx + 1]
            # Interpolación suave respetando wrapping del hue
            diff = (h2 - h1) % 360
            if diff > 180:
                diff -= 360
            return (h1 + diff * frac) % 360

        # smooth / default
        phase = (t * 360 * hue_freq) % 360
        if direction == "reverse":
            phase = 360 - phase
        elif direction == "bounce":
            phase = 180 - 180 * math.cos(phase * math.pi / 180)
        return (center - span + (phase / 360) * span * 2) % 360

    def _set_zone(self, zone_cfg, r, g, b):
        try:
            dev = self.client.devices[zone_cfg["device"]]
            zone = dev.zones[zone_cfg["zone"]]
            zone.resize(zone_cfg["leds"])
            zone.set_color(RGBColor(r, g, b))
            dev.show()
        except Exception:
            pass

    def _set_zone_rotating(self, zone_cfg, t, center_hue, span, freq, speed, breath, direction):
        """Cada LED con un color distinto — gradiente que rota."""
        try:
            dev = self.client.devices[zone_cfg["device"]]
            zone = dev.zones[zone_cfg["zone"]]
            n = zone_cfg["leds"]
            zone.resize(n)

            dir_factor = 1
            if direction == "reverse":
                dir_factor = -1

            rot_speed = freq * speed * 30  # velocidad de rotación
            offset = (t * rot_speed * dir_factor) % 360

            colors = []
            for i in range(n):
                # Cada LED ocupa una fracción del círculo cromático
                led_hue = (center_hue + (i / n) * 360 * dir_factor + offset) % 360
                # Opcional: limitar el span para que no sea arcoíris completo
                if span < 180:
                    # Usar span como apertura del gradiente
                    grad_start = (center_hue - span + offset) % 360
                    led_hue = (grad_start + (i / n) * span * 2) % 360
                r, g, b = self._hsv_to_rgb(led_hue, 1.0, breath)
                colors.append(RGBColor(r, g, b))

            zone.set_colors(colors)
            dev.show()
        except Exception:
            pass

    def _temp_params(self, temp):
        if temp < 40:
            return 200, 20, 0.15 + (max(0, temp - 30) / 55) * 1.35
        elif temp < 55:
            return 140, 15, 0.15 + (max(0, temp - 30) / 55) * 1.35
        elif temp < 65:
            return 50, 12, 0.15 + (max(0, temp - 30) / 55) * 1.35
        else:
            return 15, 10, 0.15 + (max(0, temp - 30) / 55) * 1.35

    def _read_cpu(self):
        try:
            with open("/sys/class/hwmon/hwmon2/temp1_input") as f:
                return int(f.read().strip()) / 1000.0
        except Exception:
            return None

    def _read_gpu(self):
        try:
            r = subprocess.run(
                ["nvidia-smi", "--query-gpu=temperature.gpu", "--format=csv,noheader"],
                capture_output=True, text=True, timeout=5
            )
            if r.returncode == 0 and r.stdout.strip():
                return float(r.stdout.strip())
        except Exception:
            return None
        return None

    def _hsv_to_rgb(self, h, s, v):
        r, g, b = colorsys.hsv_to_rgb(h / 360, s, v)
        return int(r * 255), int(g * 255), int(b * 255)

    def stop(self):
        self._running = False

    def pause(self):
        self._paused = True

    def resume(self):
        self._paused = False


# ═══════════════════════════════════════════
#  Widgets personalizados
# ═══════════════════════════════════════════

class ColorPreview(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._r = 0
        self._g = 0
        self._b = 0
        self.setFixedSize(60, 60)

    def set_color(self, r, g, b):
        self._r = max(0, min(255, r))
        self._g = max(0, min(255, g))
        self._b = max(0, min(255, b))
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setBrush(QColor(self._r, self._g, self._b))
        p.setPen(QPen(QColor(60, 60, 60), 2))
        p.drawRoundedRect(QRectF(2, 2, self.width() - 4, self.height() - 4), 8, 8)


class PaletteSwatch(QWidget):
    clicked = Signal(str)

    def __init__(self, name, hues, parent=None):
        super().__init__(parent)
        self._name = name
        self._hues = hues
        self.setFixedHeight(30)
        self.setCursor(Qt.PointingHandCursor)
        self._hovered = False

    def enterEvent(self, event):
        self._hovered = True; self.update()

    def leaveEvent(self, event):
        self._hovered = False; self.update()

    def mousePressEvent(self, event):
        self.clicked.emit(self._name)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        if not self._hues:
            return
        seg = w / len(self._hues)
        for i, hue in enumerate(self._hues):
            r, g, b = colorsys.hsv_to_rgb(hue / 360, 0.8, 0.9)
            p.setBrush(QColor(int(r*255), int(g*255), int(b*255)))
            p.setPen(Qt.NoPen)
            p.drawRect(QRectF(int(i * seg), 0, int(seg + 1), h))
        if self._hovered:
            p.setPen(QPen(QColor(255, 255, 255), 2))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(1, 1, w - 2, h - 2, 4, 4)


# ═══════════════════════════════════════════
#  Slider with label helper
# ═══════════════════════════════════════════

class LabelledSlider(QWidget):
    valueChanged = Signal(int)

    def __init__(self, label, min_v=0, max_v=100, default=50, suffix="%", fmt="{}"):
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.label = QLabel(label)
        self.label.setFixedWidth(120)
        layout.addWidget(self.label)

        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(min_v, max_v)
        self.slider.setValue(default)
        layout.addWidget(self.slider, 1)

        self.value_label = QLabel(fmt.format(default) + suffix)
        self.value_label.setFixedWidth(50)
        self.value_label.setAlignment(Qt.AlignRight)
        layout.addWidget(self.value_label)

        self.slider.valueChanged.connect(self._on_change)

    def _on_change(self, v):
        self.value_label.setText(self.value_label.text().split(":")[0] if ":" in self.value_label.text() else str(v) + ("%" if self.value_label.text().endswith("%") else ""))
        # Re-parse the format
        txt = self.slider.value()
        self.value_label.setText(str(txt) + ("%" if self.parent() else ""))
        self.valueChanged.emit(v)

    def value(self):
        return self.slider.value()

    def setValue(self, v):
        self.slider.setValue(v)

    # Simpler approach
    def set_format(self, fmt_str):
        self._fmt = fmt_str


# ═══════════════════════════════════════════
#  Ventana de configuración
# ═══════════════════════════════════════════

STYLESHEET = """
QMainWindow, QWidget { background-color: #1e1e2e; color: #cdd6f4; }
QGroupBox {
    border: 1px solid #313244; border-radius: 6px;
    margin-top: 12px; font-weight: bold; color: #89b4fa;
}
QGroupBox::title {
    subcontrol-origin: margin; left: 10px; padding: 0 5px;
}
QSlider::groove:horizontal {
    height: 6px; background: #313244; border-radius: 3px;
}
QSlider::handle:horizontal {
    background: #89b4fa; width: 16px; height: 16px;
    margin: -5px 0; border-radius: 8px;
}
QSlider::sub-page:horizontal { background: #89b4fa; border-radius: 3px; }
QCheckBox { spacing: 8px; }
QCheckBox::indicator { width: 18px; height: 18px; border-radius: 4px; }
QRadioButton { spacing: 8px; }
QRadioButton::indicator { width: 16px; height: 16px; border-radius: 8px; }
QComboBox {
    background: #313244; color: #cdd6f4; border: 1px solid #45475a;
    border-radius: 4px; padding: 4px 8px;
}
QComboBox::drop-down { border: none; }
QComboBox QAbstractItemView {
    background: #1e1e2e; color: #cdd6f4; selection-background-color: #313244;
}
QPushButton {
    background: #313244; color: #cdd6f4; border: 1px solid #45475a;
    border-radius: 6px; padding: 6px 16px; font-weight: bold;
}
QPushButton:hover { background: #45475a; }
QPushButton:pressed { background: #585b70; }
QPushButton:checked { background: #89b4fa; color: #1e1e2e; }
QPushButton#applyBtn {
    background: #a6e3a1; color: #1e1e2e; font-size: 13px; padding: 8px 24px;
}
QPushButton#applyBtn:hover { background: #94e2d5; }
QPushButton#applyBtn:disabled { background: #45475a; color: #6c7086; }
QLabel { color: #cdd6f4; }
QSpinBox {
    background: #313244; color: #cdd6f4; border: 1px solid #45475a;
    border-radius: 4px; padding: 2px 4px;
}
QScrollBar:vertical { background: #1e1e2e; width: 8px; }
QScrollBar::handle:vertical { background: #45475a; border-radius: 4px; min-height: 20px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QTabWidget::pane { border: 1px solid #313244; border-radius: 6px; }
QTabBar::tab {
    background: #313244; color: #6c7086; padding: 6px 16px;
    border-top-left-radius: 4px; border-top-right-radius: 4px;
}
QTabBar::tab:selected { background: #1e1e2e; color: #89b4fa; }
"""


class ConfigWindow(QMainWindow):
    def __init__(self, config_mgr, controller):
        super().__init__()
        self.cfg = config_mgr
        self.controller = controller
        self.setWindowTitle("RGB Controller")
        self.setMinimumSize(520, 620)
        self.setMaximumSize(560, 780)
        self.setStyleSheet(STYLESHEET)

        central = QWidget()
        self.setCentralWidget(central)
        self.layout = QVBoxLayout(central)
        self.layout.setContentsMargins(12, 12, 12, 12)
        self.layout.setSpacing(8)

        # ── Preview + status ──
        top = QHBoxLayout()
        self.preview = ColorPreview()
        self.status_label = QLabel("Ready")
        self.status_label.setStyleSheet("color: #a6e3a1; font-size: 11px;")
        top.addWidget(self.preview)
        top.addWidget(self.status_label, 1)
        self.layout.addLayout(top)

        # ── Tabs ──
        self.tabs = QTabWidget()
        self.layout.addWidget(self.tabs)

        self._build_general_tab()
        self._build_zones_tab()
        self._build_palettes_tab()
        self._build_advanced_tab()

        # ── Botones inferiores ──
        btn_row = QHBoxLayout()

        self.apply_btn = QPushButton("✓ APPLY CONFIGURATION")
        self.apply_btn.setObjectName("applyBtn")
        self.apply_btn.clicked.connect(self._apply_config)
        btn_row.addWidget(self.apply_btn)

        self.emergency_btn = QPushButton("🔴 KILL ALL")
        self.emergency_btn.setStyleSheet(
            "QPushButton { background: #f38ba8; color: #1e1e2e; font-weight: bold; padding: 8px 16px; border-radius: 6px; }"
            "QPushButton:hover { background: #eba0ac; }"
        )
        self.emergency_btn.clicked.connect(self._emergency_stop)
        btn_row.addWidget(self.emergency_btn)

        self.reset_btn = QPushButton("↺ Reset")
        self.reset_btn.clicked.connect(self._reset_defaults)
        btn_row.addWidget(self.reset_btn)

        self.layout.addLayout(btn_row)

        # Cargar config existente
        self.cfg.load()
        self._sync_ui_from_staged()

        # Timer preview
        self._preview_timer = QTimer()
        self._preview_timer.timeout.connect(self._refresh_preview)
        self._preview_timer.start(300)

    # ── Pestañas ──

    def _build_general_tab(self):
        tab = QWidget()
        l = QVBoxLayout(tab)
        l.setSpacing(8)

        # Control mode — toggle switch
        self.mode_btn = QPushButton("🎯 All together")
        self.mode_btn.setCheckable(True)
        self.mode_btn.setChecked(True)
        self.mode_btn.setStyleSheet(
            "QPushButton { background: #313244; color: #cdd6f4; font-weight: bold; font-size: 13px; padding: 10px; border-radius: 8px; border: 2px solid #45475a; }"
            "QPushButton:checked { background: #a6e3a1; color: #1e1e2e; border: 2px solid #a6e3a1; }"
            "QPushButton:!checked { background: #f9e2af; color: #1e1e2e; border: 2px solid #f9e2af; }"
        )
        self.mode_btn.toggled.connect(self._on_mode_change)
        l.addWidget(self.mode_btn)

        # Master switch — botón grande
        btn_row = QHBoxLayout()
        self.enable_btn = QPushButton("🔛 SYSTEM ON")
        self.enable_btn.setCheckable(True)
        self.enable_btn.setChecked(True)
        self.enable_btn.setStyleSheet(
            "QPushButton { background: #a6e3a1; color: #1e1e2e; font-weight: bold; font-size: 13px; padding: 10px; border-radius: 8px; }"
            "QPushButton:checked { background: #a6e3a1; color: #1e1e2e; }"
            "QPushButton:!checked { background: #f38ba8; color: #1e1e2e; }"
        )
        self.enable_btn.toggled.connect(self._on_system_toggle)
        btn_row.addWidget(self.enable_btn)

        self.temp_btn = QPushButton("🌡️ AUTO TEMP")
        self.temp_btn.setCheckable(True)
        self.temp_btn.setChecked(True)
        self.temp_btn.setStyleSheet(
            "QPushButton { background: #89b4fa; color: #1e1e2e; font-weight: bold; font-size: 13px; padding: 10px; border-radius: 8px; }"
            "QPushButton:checked { background: #89b4fa; color: #1e1e2e; }"
            "QPushButton:!checked { background: #f9e2af; color: #1e1e2e; }"
        )
        self.temp_btn.toggled.connect(self._on_temp_toggle)
        btn_row.addWidget(self.temp_btn)
        l.addLayout(btn_row)

        # --- Global sliders (siempre visibles) ---
        g1 = QGroupBox("Global — Brightness & breathing")
        gl1 = QGridLayout(g1)
        gl1.setSpacing(4)

        row = 0
        gl1.addWidget(QLabel("Max brightness:"), row, 0)
        self.s_intensity = QSlider(Qt.Horizontal)
        self.s_intensity.setRange(30, 100)
        self.s_intensity.setValue(100)
        self.l_intensity = QLabel("100%")
        self.s_intensity.valueChanged.connect(lambda v: self.l_intensity.setText(f"{v}%"))
        gl1.addWidget(self.s_intensity, row, 1)
        gl1.addWidget(self.l_intensity, row, 2)

        row += 1
        gl1.addWidget(QLabel("Breath depth:"), row, 0)
        self.s_breath = QSlider(Qt.Horizontal)
        self.s_breath.setRange(0, 40)
        self.s_breath.setValue(15)
        self.l_breath = QLabel("15%")
        self.s_breath.valueChanged.connect(lambda v: self.l_breath.setText(f"{v}%"))
        gl1.addWidget(self.s_breath, row, 1)
        gl1.addWidget(self.l_breath, row, 2)

        row += 1
        gl1.addWidget(QLabel("Min brightness:"), row, 0)
        self.s_minbright = QSlider(Qt.Horizontal)
        self.s_minbright.setRange(50, 100)
        self.s_minbright.setValue(85)
        self.l_minbright = QLabel("85%")
        self.s_minbright.valueChanged.connect(lambda v: self.l_minbright.setText(f"{v}%"))
        gl1.addWidget(self.s_minbright, row, 1)
        gl1.addWidget(self.l_minbright, row, 2)

        l.addWidget(g1)

        # --- Ciclo ---
        g2 = QGroupBox("Global — Color cycle")
        gl2 = QGridLayout(g2)
        gl2.setSpacing(4)

        gl2.addWidget(QLabel("Cycle speed:"), 0, 0)
        self.s_speed = QSlider(Qt.Horizontal)
        self.s_speed.setRange(1, 30)
        self.s_speed.setValue(5)
        self.l_speed = QLabel("0.05x")
        self.s_speed.valueChanged.connect(lambda v: self.l_speed.setText(f"{v/100:.2f}x"))
        gl2.addWidget(self.s_speed, 0, 1)
        gl2.addWidget(self.l_speed, 0, 2)

        gl2.addWidget(QLabel("Direction:"), 1, 0)
        self.c_dir = QComboBox()
        self.c_dir.addItems(["Forward", "Reverse", "Bounce"])
        gl2.addWidget(self.c_dir, 1, 1, 1, 2)

        gl2.addWidget(QLabel("Effect:"), 2, 0)
        self.c_effect = QComboBox()
        for name in EFFECT_NAMES:
            self.c_effect.addItem(name)
        gl2.addWidget(self.c_effect, 2, 1, 1, 2)

        gl2.addWidget(QLabel("Transition (easing):"), 3, 0)
        self.c_easing = QComboBox()
        for name in EASING_NAMES:
            self.c_easing.addItem(name)
        gl2.addWidget(self.c_easing, 3, 1, 1, 2)

        gl2.addWidget(QLabel("Gradient (fallback):"), 4, 0)
        self.c_grad = QComboBox()
        self.c_grad.addItems(["3-step", "Smooth sine", "Solid"])
        gl2.addWidget(self.c_grad, 4, 1, 1, 2)

        l.addWidget(g2)
        l.addStretch()
        self.tabs.addTab(tab, "General")

    def _build_zones_tab(self):
        tab = QWidget()
        l = QVBoxLayout(tab)
        l.setSpacing(6)

        self.zone_widgets = {}
        self.zone_tabs = QTabWidget()

        for z in DEFAULT_ZONES:
            ztab = QWidget()
            zl = QVBoxLayout(ztab)
            zl.setSpacing(6)

            # Info
            info = QLabel(f"Device {z['device']}, Zone {z['zone']}")
            info.setStyleSheet("color: #6c7086; font-size: 10px;")
            zl.addWidget(info)

            # Enabled
            cb = QCheckBox("Enabled")
            cb.setChecked(z.get("enabled", True))
            zl.addWidget(cb)

            # LEDs
            led_row = QHBoxLayout()
            led_row.addWidget(QLabel("LED count:"))
            led_spin = QSpinBox()
            led_spin.setRange(1, 60)
            led_spin.setValue(z["leds"])
            led_row.addWidget(led_spin)
            led_row.addStretch()
            zl.addLayout(led_row)

            # Per-device controls (visibles solo en modo "por dispositivo")
            pd_group = QGroupBox("Individual settings")
            pd_l = QGridLayout(pd_group)
            pd_l.setSpacing(4)

            r = 0
            pd_l.addWidget(QLabel("Brightness:"), r, 0)
            s_pdi = QSlider(Qt.Horizontal)
            s_pdi.setRange(30, 100)
            s_pdi.setValue(100)
            l_pdi = QLabel("100%")
            s_pdi.valueChanged.connect(lambda v, ll=l_pdi: ll.setText(f"{v}%"))
            pd_l.addWidget(s_pdi, r, 1)
            pd_l.addWidget(l_pdi, r, 2)

            r += 1
            pd_l.addWidget(QLabel("Speed:"), r, 0)
            s_pds = QSlider(Qt.Horizontal)
            s_pds.setRange(1, 30)
            s_pds.setValue(5)
            l_pds = QLabel("0.05x")
            s_pds.valueChanged.connect(lambda v, ll=l_pds: ll.setText(f"{v/100:.2f}x"))
            pd_l.addWidget(s_pds, r, 1)
            pd_l.addWidget(l_pds, r, 2)

            r += 1
            pd_l.addWidget(QLabel("Hue:"), r, 0)
            s_pdh = QSlider(Qt.Horizontal)
            s_pdh.setRange(0, 360)
            s_pdh.setValue(50)
            l_pdh = QLabel("50°")
            s_pdh.valueChanged.connect(lambda v, ll=l_pdh: ll.setText(f"{v}°"))
            pd_l.addWidget(s_pdh, r, 1)
            pd_l.addWidget(l_pdh, r, 2)

            r += 1
            pd_l.addWidget(QLabel("Span:"), r, 0)
            s_pdsp = QSlider(Qt.Horizontal)
            s_pdsp.setRange(1, 60)
            s_pdsp.setValue(12)
            l_pdsp = QLabel("12°")
            s_pdsp.valueChanged.connect(lambda v, ll=l_pdsp: ll.setText(f"{v}°"))
            pd_l.addWidget(s_pdsp, r, 1)
            pd_l.addWidget(l_pdsp, r, 2)

            zl.addWidget(pd_group)
            zl.addStretch()

            self.zone_tabs.addTab(ztab, z["name"])
            self.zone_widgets[z["id"]] = {
                "group": pd_group, "checkbox": cb, "spin": led_spin,
                "pd_widgets": {
                    "intensity": s_pdi, "speed": s_pds,
                    "hue": s_pdh, "span": s_pdsp,
                    "l_intensity": l_pdi, "l_speed": l_pds,
                    "l_hue": l_pdh, "l_span": l_pdsp,
                }
            }

        l.addWidget(self.zone_tabs)
        self.tabs.addTab(tab, "Zones")

    def _build_palettes_tab(self):
        tab = QWidget()
        l = QVBoxLayout(tab)
        l.setSpacing(4)

        label = QLabel("Pick a color palette (affects ALL devices):")
        label.setStyleSheet("font-weight: bold; color: #89b4fa;")
        label.setWordWrap(True)
        l.addWidget(label)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        pc = QWidget()
        pl = QVBoxLayout(pc)
        pl.setSpacing(3)

        first = True
        for name, data in COLOR_PALETTES.items():
            swatch = PaletteSwatch(name, data["hues"])
            swatch.clicked.connect(lambda n=name: self._select_palette(n))
            pl.addWidget(swatch)
            desc = data.get("desc", "")
            info = QLabel(f"{'▸' if first else ' '} {name} — {desc}")
            info.setStyleSheet("color: #a6adc8; font-size: 10px; padding-left: 4px;")
            pl.addWidget(info)
            first = False

        pl.addStretch()
        scroll.setWidget(pc)
        l.addWidget(scroll, 1)
        self.tabs.addTab(tab, "Palettes")

    def _build_advanced_tab(self):
        tab = QWidget()
        l = QVBoxLayout(tab)
        l.setSpacing(8)

        g = QGroupBox("Fixed color (manual, when not in temperature mode)")
        gl = QGridLayout(g)
        gl.setSpacing(4)

        gl.addWidget(QLabel("Center hue (0-360):"), 0, 0)
        self.s_custom_hue = QSlider(Qt.Horizontal)
        self.s_custom_hue.setRange(0, 360)
        self.s_custom_hue.setValue(200)
        self.l_custom_hue = QLabel("200°")
        self.s_custom_hue.valueChanged.connect(lambda v: self.l_custom_hue.setText(f"{v}°"))
        gl.addWidget(self.s_custom_hue, 0, 1)
        gl.addWidget(self.l_custom_hue, 0, 2)

        gl.addWidget(QLabel("Span (±degrees):"), 1, 0)
        self.s_custom_span = QSlider(Qt.Horizontal)
        self.s_custom_span.setRange(1, 60)
        self.s_custom_span.setValue(20)
        self.l_custom_span = QLabel("20°")
        self.s_custom_span.valueChanged.connect(lambda v: self.l_custom_span.setText(f"{v}°"))
        gl.addWidget(self.s_custom_span, 1, 1)
        gl.addWidget(self.l_custom_span, 1, 2)

        l.addWidget(g)

        info = QLabel(
            "💡 To add more devices:\n"
            "1. Connect the hardware to an ARGB header\n"
            "2. Go to the Zones tab and adjust the LED count\n"
            "3. If it's a new device, edit DEFAULT_ZONES in the script"
        )
        info.setStyleSheet("color: #6c7086; font-size: 10px; padding: 8px;")
        info.setWordWrap(True)
        l.addWidget(info)

        # Guardar/Cargar
        gs = QGroupBox("Configuration management")
        gsl = QVBoxLayout(gs)
        save_btn = QPushButton("💾 Save current config as default")
        save_btn.clicked.connect(self._save_config)
        gsl.addWidget(save_btn)
        load_btn = QPushButton("📂 Load saved config")
        load_btn.clicked.connect(self._load_config)
        gsl.addWidget(load_btn)
        l.addWidget(gs)

        l.addStretch()
        self.tabs.addTab(tab, "Advanced")

    # ── Lógica ──

    def _on_mode_change(self):
        """Control mode changed — apply immediately."""
        is_per_device = self.mode_btn.isChecked()
        mode = "per_device" if is_per_device else "all"
        self.cfg.stage("control_mode", mode)
        self.cfg.apply()
        self.mode_btn.setText("🔧 Per device" if is_per_device else "🎯 All together")
        # Mostrar/ocultar config individual en pestaña Zonas
        for zid, w in self.zone_widgets.items():
            w["group"].setVisible(is_per_device)
        self.status_label.setText(f"Mode: {'Per device' if is_per_device else 'All together'}")
        self.status_label.setStyleSheet("color: #a6e3a1; font-size: 11px;")

    def _on_system_toggle(self, checked):
        """System on/off — apply immediately."""
        self.cfg.stage("enabled", checked)
        self.cfg.apply()
        if not checked:
            # Apagar LEDs físicamente
            try:
                c = OpenRGBClient(port=OPENRGB_PORT, protocol_version=0)
                for d in c.devices:
                    for z in d.zones:
                        z.set_color(RGBColor(0, 0, 0))
                    d.show()
            except Exception:
                pass
            self.status_label.setText("⚠ System OFF")
        else:
            self.status_label.setText("System ON")
        self.status_label.setStyleSheet("color: #a6e3a1" if checked else "color: #f38ba8")

    def _on_temp_toggle(self, checked):
        """Temperature mode — stage + apply immediately."""
        self.cfg.stage("temp_based", checked)
        self.cfg.apply()
        self.status_label.setText(f"Temperature mode: {'ON' if checked else 'OFF'}")
        self.status_label.setStyleSheet("color: #a6e3a1; font-size: 11px;")

    def _select_palette(self, name):
        data = COLOR_PALETTES[name]
        is_temp = data.get("temp_based", False)
        self.cfg.stage("palette", name)
        self.cfg.stage("temp_based", is_temp)
        self.temp_btn.setChecked(is_temp)
        if not is_temp:
            hues = data["hues"]
            center = hues[len(hues) // 2]
            span = data["span"] if isinstance(data.get("span"), int) else 15
            self.cfg.stage("custom_hue", center)
            self.cfg.stage("custom_span", span)
            self.s_custom_hue.setValue(center)
            self.s_custom_span.setValue(span)
        self.status_label.setText(f"Palette: {name}")
        self.status_label.setStyleSheet("color: #a6e3a1; font-size: 11px;")

    def _sync_ui_from_staged(self):
        """Sincroniza los widgets con la config staged."""
        s = self.cfg.staged
        self.enable_btn.setChecked(s.get("enabled", True))
        self.temp_btn.setChecked(s.get("temp_based", True))
        is_all = s.get("control_mode", "all") == "all"
        self.mode_btn.setChecked(not is_all)  # checked = per device
        self.mode_btn.setText("🎯 All together" if is_all else "🔧 Per device")

        self.s_intensity.setValue(int(s.get("intensity", 1.0) * 100))
        self.s_breath.setValue(int(s.get("breath_depth", 0.15) * 100))
        self.s_minbright.setValue(int(s.get("breath_min", 0.85) * 100))
        self.s_speed.setValue(int(s.get("speed", 0.05) * 100))
        self.s_custom_hue.setValue(s.get("custom_hue", 200))
        self.s_custom_span.setValue(s.get("custom_span", 20))

        dir_map = {"forward": "Forward", "reverse": "Reverse", "bounce": "Bounce"}
        grad_map = {"stepped": 0, "smooth": 1, "solid": 2}
        self.c_dir.setCurrentText(dir_map.get(s.get("direction", "forward"), "Adelante"))
        self.c_grad.setCurrentIndex(grad_map.get(s.get("gradient", "smooth"), 1))
        # Effect + easing
        effect_key = s.get("effect", "rainbow")
        self.c_effect.setCurrentIndex(EFFECT_KEY_REVERSE.get(effect_key, 0))
        easing_key = s.get("easing", "smooth")
        self.c_easing.setCurrentIndex(EASING_REVERSE.get(easing_key, 0))

        # Zones
        for zid, w in self.zone_widgets.items():
            pd = s.get("per_device", {}).get(zid, {})
            w["pd_widgets"]["intensity"].setValue(int(pd.get("intensity", 1.0) * 100))
            w["pd_widgets"]["speed"].setValue(int(pd.get("speed", 0.05) * 100))
            w["pd_widgets"]["hue"].setValue(pd.get("hue", 50))
            w["pd_widgets"]["span"].setValue(pd.get("span", 12))
            w["group"].setVisible(not is_all)

            # Zone enabled + LEDs from staged zones
            for zc in s.get("zones", []):
                if zc["id"] == zid:
                    w["checkbox"].setChecked(zc.get("enabled", True))
                    w["spin"].setValue(zc.get("leds", 7))
                    break

    def _gather_ui(self):
        """Lee todos los widgets y los guarda en staged."""
        s = self.cfg.staged
        s["enabled"] = self.enable_btn.isChecked()
        s["temp_based"] = self.temp_btn.isChecked()
        s["control_mode"] = "per_device" if self.mode_btn.isChecked() else "all"
        s["intensity"] = self.s_intensity.value() / 100
        s["breath_depth"] = self.s_breath.value() / 100
        s["breath_min"] = self.s_minbright.value() / 100
        s["speed"] = self.s_speed.value() / 100
        s["custom_hue"] = self.s_custom_hue.value()
        s["custom_span"] = self.s_custom_span.value()

        dir_map = {"Forward": "forward", "Reverse": "reverse", "Bounce": "bounce"}
        grad_map = {0: "stepped", 1: "smooth", 2: "solid"}
        s["direction"] = dir_map.get(self.c_dir.currentText(), "forward")
        s["gradient"] = grad_map.get(self.c_grad.currentIndex(), "smooth")
        # Effect + easing
        s["effect"] = EFFECT_KEY_MAP.get(self.c_effect.currentIndex(), "rainbow")
        easing_text = self.c_easing.currentText()
        s["easing"] = EASING_MAP.get(easing_text, "smooth")

        # Zones
        for zid, w in self.zone_widgets.items():
            for zc in s["zones"]:
                if zc["id"] == zid:
                    zc["enabled"] = w["checkbox"].isChecked()
                    zc["leds"] = w["spin"].value()
                    break
            pd = s.setdefault("per_device", {}).setdefault(zid, {})
            pd["enabled"] = w["checkbox"].isChecked()
            pd["intensity"] = w["pd_widgets"]["intensity"].value() / 100
            pd["speed"] = w["pd_widgets"]["speed"].value() / 100
            pd["hue"] = w["pd_widgets"]["hue"].value()
            pd["span"] = w["pd_widgets"]["span"].value()

    def _apply_config(self):
        self._gather_ui()
        self.cfg.apply()
        self.cfg.save()
        self.apply_btn.setEnabled(False)
        self.status_label.setText("✓ Configuration applied")
        self.status_label.setStyleSheet("color: #a6e3a1; font-size: 11px;")
        QTimer.singleShot(3000, lambda: self.apply_btn.setEnabled(True))

    def _save_config(self):
        self._gather_ui()
        self.cfg.save()
        self.status_label.setText("💾 Config saved")
        self.status_label.setStyleSheet("color: #f9e2af; font-size: 11px;")

    def _load_config(self):
        if self.cfg.load():
            self._sync_ui_from_staged()
            self._apply_config()
            self.status_label.setText("📂 Config loaded")
        else:
            self.status_label.setText("⚠ No saved config found")
        self.status_label.setStyleSheet("color: #a6e3a1; font-size: 11px;")

    def _emergency_stop(self):
        self.cfg.stage("enabled", False)
        self._gather_ui()
        self.cfg.apply()
        self.enable_btn.setChecked(False)
        try:
            c = OpenRGBClient(port=OPENRGB_PORT, protocol_version=0)
            for d in c.devices:
                for z in d.zones:
                    z.set_color(RGBColor(0, 0, 0))
                d.show()
        except Exception:
            pass
        self.status_label.setText("⚠ ALL OFF")
        self.status_label.setStyleSheet("color: #f38ba8; font-size: 11px;")

    def _reset_defaults(self):
        self.cfg.reset_staged()
        self._sync_ui_from_staged()
        self._apply_config()
        self.status_label.setText("↺ Defaults restored")
        self.status_label.setStyleSheet("color: #f9e2af; font-size: 11px;")

    def _refresh_preview(self):
        s = self.cfg.staged
        if s.get("temp_based"):
            hue = 140
        else:
            hue = s.get("custom_hue", 200)
        intensity = s.get("intensity", 1.0)
        r, g, b = colorsys.hsv_to_rgb(hue / 360, 0.9, 0.85 * intensity)
        self.preview.set_color(int(r*255), int(g*255), int(b*255))


# ═══════════════════════════════════════════
#  Aplicación principal
# ═══════════════════════════════════════════

class RGBApp:
    def __init__(self):
        self.app = QApplication(sys.argv)
        self.app.setApplicationName("RGB Controller")
        self.app.setQuitOnLastWindowClosed(False)

        self.cfg = ConfigManager()

        # Controller auto-apagado si no se aplica config
        self.controller = RGBController(self.cfg)
        self.controller.start()

        # Aplicar config guardada al inicio (si existe)
        if self.cfg.load():
            self.cfg.apply()

        # System tray
        if not QSystemTrayIcon.isSystemTrayAvailable():
            self.window = ConfigWindow(self.cfg, self.controller)
            self.window.show()
        else:
            self._setup_tray()
            self.window = ConfigWindow(self.cfg, self.controller)
            self.window.show()

    def _setup_tray(self):
        pixmap = QPixmap(22, 22)
        pixmap.fill(Qt.transparent)
        p = QPainter(pixmap)
        p.setRenderHint(QPainter.Antialiasing)
        p.setBrush(QColor(137, 180, 250))
        p.setPen(Qt.NoPen)
        p.drawEllipse(2, 2, 18, 18)
        p.end()
        icon = QIcon(pixmap)

        self.tray = QSystemTrayIcon(icon)
        self.tray.setToolTip("RGB Controller")

        menu = QMenu()
        menu.setStyleSheet("""
            QMenu { background: #1e1e2e; color: #cdd6f4; border: 1px solid #313244; }
            QMenu::item:selected { background: #313244; }
            QMenu::separator { background: #313244; height: 1px; margin: 4px 8px; }
        """)

        show_a = QAction("🖥 Open panel")
        show_a.triggered.connect(self._show_window)
        menu.addAction(show_a)

        menu.addSeparator()

        self.tray_enable = QAction("✅ System on")
        self.tray_enable.setCheckable(True)
        self.tray_enable.setChecked(True)
        self.tray_enable.triggered.connect(self._tray_toggle)
        menu.addAction(self.tray_enable)

        menu.addSeparator()

        pm = QMenu("🎨 Quick presets", menu)
        pm.setStyleSheet(menu.styleSheet())
        for name in COLOR_PALETTES:
            a = QAction(name)
            a.triggered.connect(lambda checked, n=name: self._tray_preset(n))
            pm.addAction(a)
        menu.addMenu(pm)

        menu.addSeparator()

        quit_a = QAction("Quit")
        quit_a.triggered.connect(self._quit)
        menu.addAction(quit_a)

        self.tray.setContextMenu(menu)
        self.tray.activated.connect(lambda r: self._show_window() if r == QSystemTrayIcon.DoubleClick else None)
        self.tray.show()

    def _show_window(self):
        self.window.show()
        self.window.raise_()
        self.window.activateWindow()

    def _tray_toggle(self, checked):
        self.cfg.stage("enabled", checked)
        self.cfg.apply()
        self.window.enable_btn.setChecked(checked)
        self.tray_enable.setText("✅ System on" if checked else "❌ System off")

    def _tray_preset(self, name):
        self.cfg.stage("palette", name)
        if self.window:
            self.window._select_palette(name)
        self.cfg.apply()
        self.tray.showMessage("RGB Controller", f"Palette: {name}", QSystemTrayIcon.Information, 2000)

    def _quit(self):
        self.controller.stop()
        self.app.quit()

    def run(self):
        return self.app.exec()


def main():
    app = RGBApp()
    sys.exit(app.run())


if __name__ == "__main__":
    main()
