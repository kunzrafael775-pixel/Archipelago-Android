[app]
title = Archipelago
package.name = archipelago
package.domain = org.archipelago.unofficial
source.dir = .
source.include_exts = py,png,jpg,kv,atlas,json,yaml,yml,txt,apworld,ttf,md
source.include_patterns = Archipelago/*,sd_card.py,background_loading.py,native_shims.py
version = 0.6.8
android.numeric_version = 1015
# KEINE nativen Pakete ohne ARM64-Recipe: orjson, jellyfish, bsdiff4
# und cymem brachten x86-64-ELF-Dateien in die arm64-APK (APK 21) und
# toeteten den Worlds-Import. Ersatz: native_shims.py (reines Python).
# markupsafe==3.0.3 und pyyaml (lokales Recipe) werden fuer ARM64
# gebaut statt als x86-64-Wheel eingepackt. requests==2.32.3 nutzt
# charset-normalizer statt chardet (chardet brachte x86-64-.so mit).
# websockets==13.1 ist die Upstream-Version; sein optionales
# speedups-Modul faellt bei ImportError auf reines Python zurueck.
requirements = python3,android,kivy==2.3.1,kivymd==2.0.0,websockets==13.1,colorama,pyyaml,schema,certifi,platformdirs,typing_extensions,jinja2,markupsafe==3.0.3,pillow,requests==2.32.3,urllib3,pathspec,materialyoucolor==3.0.4,materialshapes,asynckivy==0.6.4,asyncgui==0.6.3,exceptiongroup,pycairo
orientation = portrait
android.permissions = INTERNET
android.api = 33
android.minapi = 24
android.archs = arm64-v8a
android.accept_sdk_license = True
android.manifest.intent_filters = intent_filters.xml
p4a.local_recipes = ./p4a-recipes

[buildozer]
log_level = 2
warn_on_root = 1
