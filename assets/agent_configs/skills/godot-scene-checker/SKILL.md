---
name: godot-scene-checker
description: Prüft Godot-4-Projekte auf konsistente project.godot-Einträge, gültige res://-Pfade in Szenen, Vollbild-Toggle, Git-Hygiene und C#-Projektkonsistenz.
---

# Godot Scene & Project Checker Skill

Dieser Skill überprüft die strukturelle Integrität eines Godot-4-Projekts für lokale Entwicklung und CI/CD.

## Prüfschritte

1. **`project.godot` validieren**:
   - Prüfe `config_version=5`, `run/main_scene` und `config/version` (SemVer `X.Y.Z`).
   - Stelle sicher, dass alle unter `[autoload]` referenzierten `res://`-Skripte tatsächlich im Projekt vorhanden sind.

2. **Szenen- & Ressourcen-Pfade prüfen (`.tscn` / `.tres`)**:
   - Durchsuche alle `[ext_resource ... path="res://..."]`-Einträge.
   - Melde fehlende Dateien oder abweichende Groß-/Kleinschreibung (kritisch für Linux-CI und Exports).

3. **Fenster- & Vollbildmodus kontrollieren**:
   - Prüfe, ob `ScreenModeController` als Autoload registriert ist und `F11` / `Alt+Enter` (`toggle_fullscreen`) unterstützt.
   - Prüfe `window/stretch/mode` und `window/stretch/aspect` in `project.godot`.

4. **Git- & Asset-Hygiene prüfen**:
   - Stelle sicher, dass `.godot/`, `export_presets.cfg`, `bin/` und `obj/` in `.gitignore` stehen.
   - Prüfe, dass in `assets/*/` keine versehentliche `.gdignore`-Datei liegt.

5. **C#-Konsistenz prüfen (falls `.csproj` vorhanden)**:
   - Gleiche `project/assembly_name` in `project.godot` mit dem Namen der `.csproj`-Datei und der `.sln`-Referenz ab.
   - Verifiziere, dass `tests/**` per `<DefaultItemExcludes>` in der Haupt-`.csproj` ausgeschlossen ist und `GameState.cs` frei von `using Godot;` bleibt.
