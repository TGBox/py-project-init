# Godot 4 Game Development Richtlinien

1. **Szenen-Komposition & Logik-Entkopplung**:
   - Trenne reine Spiellogik (Zustand, Punktestand, Bewegungsmathematik, Clamping, Regeln) in entkoppelte Klassen wie `GameState` (`RefCounted` in GDScript bzw. Plain C# ohne `using Godot;`).
   - Nutze Szenen-Komposition und Signale („call down, signal up“) statt tiefer Node-Pfade (`get_node("../../..")`).
   - Beschränke Autoloads (`GameManager`, `ScreenModeController`) auf echte globale Dienste.

2. **Strikte Typisierung (GDScript & C#)**:
   - Verwende in GDScript konsequent statische Typ-Annotationen für Variablen, Parameter und Rückgabewerte (`var speed: float = 280.0`, `func add_score(points: int) -> int:`).
   - Aktiviere in C#-Projekten `<Nullable>enable</Nullable>` und trenne Godot-freie Logik von `Node`-Skripten.
   - Verwende für GDScript Tabs (gemäß `.editorconfig` / Godot-Konvention) und für C# 4 Leerzeichen.

3. **Game-Loop & Delta-Time**:
   - Führe Physik- und Bewegungskodierung (`CharacterBody2D`/`3D`, `move_and_slide()`) ausschließlich in `_physics_process(delta)` bzw. `_PhysicsProcess(double delta)` aus.
   - Normalisiere diagonale Eingabevektoren (`Input.get_vector(...)` oder `normalized()`) und skaliere zeitabhängige Berechnungen stets mit `delta`.

4. **Fenster- und Vollbildmodus**:
   - Jedes Spiel muss sowohl im skalierbaren Fenstermodus als auch im Vollbildmodus (`F11` oder `Alt+Enter`) zuverlässig funktionieren.
   - Verwende `DisplayServer.window_set_mode(...)` zentral im `ScreenModeController`, merke dir Fenstergröße und -position und konfiguriere `window/stretch/mode="canvas_items"` sowie `window/stretch/aspect="keep"`.

5. **Szenen- & Ressourcen-Integrität**:
   - Verwende ausschließlich `res://`-Pfade für interne Ressourcen und `user://` für Speicherstände/Konfiguration.
   - Checke `.godot/`, `*.translation`, `export_presets.cfg`, `bin/` und `obj/` niemals in Git ein.
   - Lege keine `.gdignore`-Datei in Asset-Ordnern (`assets/audio/`, `assets/sprites/`, `assets/fonts/`, `assets/materials/`) ab, da Godot diese sonst beim Import ignoriert; nutze stattdessen `.gitkeep`.
   - Verwalte große Binär-Assets über Git LFS (`.gitattributes`).

6. **Headless-Tests & CI**:
   - Teste reine Spiellogik headless ohne Grafiktreiber:
     - GDScript: `godot --headless --path . --script res://tests/run_tests.gd`
     - C#: `dotnet test tests/csharp`
   - Halte `tests/**` in der Haupt-`.csproj` über `<DefaultItemExcludes>` ausgeschlossen.
