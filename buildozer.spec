[app]

# Titulo de la aplicacion
title = Boss Rush Arcade

# Nombre del paquete (en minusculas, sin espacios ni guiones)
package.name = bossrusharcade

# Dominio del paquete
package.domain = org.arcade

# Directorio donde se encuentra main.py
source.dir = .

# Extensiones de archivo que se empaquetan en el APK
source.include_exts = py,png,jpg,kv,atlas,json,wav,ogg

# Version de la aplicacion
version = 1.0

# Requisitos exactos compatibles con Pygame y Android (incluye modulo android)
requirements = python3==3.10.12,hostpython3==3.10.12,android,pygame==2.5.2,sdl2,sdl2_image,sdl2_mixer,sdl2_ttf,png,jpeg

# Orientacion horizontal en pantalla completa
orientation = landscape
fullscreen = 1

# Permisos necesarios para almacenamiento interno y red
android.permissions = INTERNET,WRITE_EXTERNAL_STORAGE,READ_EXTERNAL_STORAGE

# Configuracion de SDK y NDK estable para python-for-android
android.api = 33
android.minapi = 21
android.ndk = 25b
android.accept_sdk_license = True

# Bootstrap obligatorio para aplicaciones puras de Pygame (sin Kivy)
p4a.bootstrap = sdl2

# Arquitectura de 64 bits recomendada para Android moderno
android.archs = arm64-v8a

# Permitir respaldos de datos de la app (ia_jefes.json)
android.allow_backup = True

[buildozer]

# Nivel de detalle en consola (2 = verbose para ver cualquier detalle)
log_level = 2

# Evita advertencias al compilar en entornos Docker / GitHub Actions
warn_on_root = 1

      - name: Compilar APK con Buildozer
        run: |
          buildozer -v android debug > build.log 2>&1 || (tail -n 80 build.log && exit 1)
          
