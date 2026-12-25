[app]
title = Boss Rush Arcade
package.name = bossrusharcade
package.domain = org.arcade
source.dir = .
source.include_exts = py,png,jpg,kv,atlas,json,wav,ogg
version = 1.0

# Python 3.10.12 evita errores de compilacion con Pygame en Android
requirements = python3==3.10.12,hostpython3==3.10.12,pygame,sdl2,sdl2_image,sdl2_mixer,sdl2_ttf,png,jpeg

orientation = landscape
fullscreen = 1
android.permissions = INTERNET,WRITE_EXTERNAL_STORAGE,READ_EXTERNAL_STORAGE
android.api = 33
android.minapi = 21
android.ndk = 25b
android.accept_sdk_license = True

# Bootstrap obligatorio para apps puras de Pygame (sin Kivy)
p4a.bootstrap = sdl2

# Usa solo 64-bit para acelerar la compilacion y asegurar compatibilidad moderna
android.archs = arm64-v8a

[buildozer]
log_level = 2
warn_on_root = 1

