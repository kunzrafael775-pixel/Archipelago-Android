[app]
title = Archipelago
package.name = archipelago
package.domain = org.archipelago.unofficial
source.dir = .
source.include_exts = py,png,jpg,kv,atlas,json,yaml,yml,txt,apworld,ttf,md
source.include_patterns = Archipelago/*,sd_card.py,background_loading.py
version = 0.6.8
android.numeric_version = 1012
requirements = python3,android,kivy==2.3.1,kivymd==2.0.0,websockets,colorama,pyyaml,jellyfish,schema,certifi,platformdirs,typing_extensions,jinja2,markupsafe,pillow,requests,urllib3,cymem,bsdiff4,pathspec,orjson,materialyoucolor==3.0.4,materialshapes,asynckivy==0.6.4,asyncgui==0.6.3,exceptiongroup,pycairo
orientation = portrait
android.permissions = INTERNET
android.api = 33
android.minapi = 24
android.archs = arm64-v8a
android.accept_sdk_license = True
android.manifest.intent_filters = intent_filters.xml

[buildozer]
log_level = 2
warn_on_root = 1
