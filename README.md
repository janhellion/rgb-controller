# RGB Controller

A KDE Plasma system tray application for controlling addressable RGB LEDs (ARGB/12V RGB) via the OpenRGB SDK. Supports CPU coolers, case logos, mice, and any other OpenRGB-compatible device.

![screenshot](screenshots/panel.png)

## Features

- **7 effects**: Rainbow 🌈, Comet ☄️, Fire 🔥, Aurora 🌊, Twinkle ✨, Ripple 💧, Pulse 💓
- **15 color palettes**: Thermal, Ocean, Forest, Fire, Lava, Rainbow, Pastel, Neon, Sunset, Ice, Candy, Aurora, Citrus, Synthwave, Warm White
- **Dual mode**: All devices together or per-device independent control
- **Smooth transitions**: Easing functions (smoothstep, cubic, quadratic) — no stepped jumps
- **Temperature-reactive**: Auto color based on CPU/GPU temps (blue→green→orange→red)
- **Breathing**: Adjustable depth and speed
- **Per-device LED count**: Configure exactly how many LEDs each device has
- **Presets**: Quick palette switching from system tray
- **Persistent config**: Saves/loads your settings automatically

## Requirements

- **OpenRGB** running as SDK server (`openrgb --server`)
- **python-openrgb** (`yay -S python-openrgb`)
- **PySide6** for the GUI (`sudo pacman -S pyside6`)
- Linux with KDE Plasma (works with any system tray)

## Installation

```bash
# Dependencies
sudo pacman -S openrgb pyside6
yay -S python-openrgb

# Clone and run
git clone https://github.com/janhellion/rgb-controller.git
cd rgb-controller
python3 rgb-controller.py
```

### Auto-start with KDE

The app auto-registers at first run. To manually enable:

```bash
cp rgb-controller.desktop ~/.config/autostart/
```

### Open as KDE System Settings panel

```bash
cp kcm_rgbcontroller.desktop ~/.local/share/kcm/
```

Then open System Settings → Hardware → RGB Controller.

## Usage

1. Start OpenRGB server: `systemctl --user enable --now openrgb.service`
2. Launch RGB Controller from application menu or system tray
3. Select an effect and palette
4. Adjust brightness, speed, breathing
5. Click **APPLY CONFIGURATION**

### Controls

| Control | Function |
|---------|----------|
| 🔛 SYSTEM ON | Master toggle — kills all LEDs when off |
| 🌡️ AUTO TEMP | Auto color based on CPU/GPU temperature |
| 🎯 All together | Same effect on all devices |
| 🔧 Per device | Independent settings per zone |
| Effect | Rainbow, Comet, Fire, Aurora, Twinkle, Ripple, Pulse |
| Palette | Color gamut the effect works within |
| Max brightness | Overall intensity 30-100% |
| Breath depth | How much the brightness pulses (0-40%) |
| Min brightness | Floor of breathing (50-100%) |
| Cycle speed | How fast colors change |
| Direction | Forward, Reverse, Bounce |
| Easing | Linear, Smoothstep, Cubic, Quadratic |
| Gradient | 3-step, Smooth sine, Solid (fallback) |

## Zones Configuration

Default zones:
- **Cooler + Logo**: Device 0, Zone 1, 7 LEDs (ARGB header)
- **Mouse**: Device 1, Zone 0, 3 LEDs

Edit `DEFAULT_ZONES` in the script to add more devices.

## Color Palettes

Each palette constrains the effect to a specific color gamut (center hue ± span). The Fire effect will show blue/orange/green flames depending on whether you select Ocean/Fire/Forest palette.

## Architecture

```
┌─────────────────┐     ┌──────────────┐     ┌──────────────┐
│  KDE System Tray │────▶│ RGBController │────▶│  OpenRGB SDK  │
│  (PySide6 GUI)   │     │  (Thread)     │     │  (TCP :6742)  │
└─────────────────┘     └──────────────┘     └──────┬───────┘
                                                    │
                                           ┌────────▼────────┐
                                           │  ASUS AURA LED  │
                                           │  Controller USB │
                                           └────────┬────────┘
                                                    │
                                           ┌────────▼────────┐
                                           │  Cooler + Logo  │
                                           │  + Mouse LEDs   │
                                           └─────────────────┘
```

## Technical Details

- **20 Hz update rate** — smooth animation, low USB overhead
- **Batch updates** via `zone.set_colors()` — single SDK call per zone
- **Precomputed sin table** — 256-entry lookup, no float math in hot path
- **Wave functions**: triwave8, quadwave8, cubicwave8 — faster than math.sin
- **OpenRGB protocol v0** — compatible with OpenRGB 1.0rc2 + python-openrgb 0.3.6
- **Auto-reconnect** on connection loss every 100 frames

## License

MIT
