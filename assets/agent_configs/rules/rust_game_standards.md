# Rust Game Development Richtlinien

1. **Entkopplung von Spiellogik & Engine**:
   - Halte die reine Spiellogik (Zustandsautomaten, Bewegung, Kollisionen, Punktestand) in `src/game.rs` oder eigenen Modulen frei von Render- und Window-Abhängigkeiten.
   - Verwende `src/main.rs` für Engine-Initialisierung, Event-Handling und Rendering.

2. **Zeitbasierte Simulation (`dt`)**:
   - Berechne sämtliche Bewegungen, Physik und Timer ausschließlich zeitbasiert mit Delta-Time (`dt` in Sekunden) und niemals frameraten-abhängig.
   - Normalisiere diagonale Bewegungsvektoren vor der Skalierung mit Geschwindigkeit und `dt`.

3. **Fenster- und Vollbildmodus**:
   - Jedes Spiel muss sowohl im skalierbaren Fenstermodus als auch im Vollbildmodus (Toggle via `F11`) zuverlässig funktionieren.
   - Passe Spielfeldgrenzen und Layout dynamisch an die aktuelle Fenster- oder Bildschirmgröße an.

4. **Asset-Management & Fallbacks**:
   - Verwalte Ressourcen strukturiert unter `assets/audio/`, `assets/sprites/` und `assets/fonts/`.
   - Lade Assets beim Start oder in Ladezuständen – niemals pro Frame im Render-Loop – und stelle im Fehlerfall einen Graceful Fallback bereit.

5. **Headless-Tests & Code-Qualität**:
   - Teste Spiellogik headless mit `cargo test` ohne Grafiktreiber-Abhängigkeit.
   - Stelle sicher, dass `cargo fmt --all -- --check` und `cargo clippy --all-targets -- -D warnings` fehlerfrei durchlaufen.
