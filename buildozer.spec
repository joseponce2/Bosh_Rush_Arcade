[app]

title = Boss Rush Arcade
package.name = bossrusharcade
package.domain = org.arcade
source.dir = .
source.include_exts = py,png,jpg,kv,atlas,json,wav,ogg
version = 1.2

# Icono de la nave tricolor y pantalla de bienvenida
icon.filename = %(source.dir)s/icon.png
presplash.filename = %(source.dir)s/presplash.png
presplash.color = #080C1A

requirements = python3==3.10.12,hostpython3==3.10.12,android,pygame,png,jpeg

orientation = landscape
fullscreen = 1

android.permissions = INTERNET,WRITE_EXTERNAL_STORAGE,READ_EXTERNAL_STORAGE

android.api = 33
android.minapi = 21
android.ndk = 25b
android.accept_sdk_license = True

p4a.bootstrap = sdl2
p4a.branch = master

android.archs = arm64-v8a
android.allow_backup = True

[buildozer]

log_level = 2
warn_on_root = 1
