# Android-Spiele (Kotlin) Richtlinien

1. **Spiellogik & Rendering trennen**:
   - Halte Spielregeln in `game/` frei von Android- und Engine-Klassen, damit sie in JVM-Unit-Tests laufen.
   - Rechne Bewegungen immer zeitbasiert (`speed * delta`) und begrenze lange Frames.

2. **Spielschleife & Performance**:
   - Lege in Schleifen und Zeichenmethoden möglichst keine neuen Objekte an, damit die Garbage Collection keine Ruckler verursacht.
   - Lade Grafiken, Töne und Schriften vor dem Spielstart, niemals während des Zeichnens.
   - Gib libGDX-Ressourcen (`Texture`, `SpriteBatch`, `BitmapFont`, `Sound`) in `dispose()` wieder frei.

3. **Bildschirm & Eingabe**:
   - Arbeite in der virtuellen Auflösung aus `GameState` und rechne Berührungen in Weltkoordinaten um.
   - Skaliere ohne Verzerrung (libGDX `FitViewport` bzw. Letterboxing in `GameView`) und prüfe verschiedene Seitenverhältnisse, Tablets und Aussparungen im Display.

4. **Lebenszyklus**:
   - Halte Spielschleife und Ton an, sobald die Activity pausiert, und setze den Zeitstempel beim Fortsetzen zurück.

5. **Gradle, Ressourcen & Sicherheit**:
   - Verwalte alle Versionen in `gradle/libs.versions.toml`.
   - Lagere sichtbare Texte in `res/values/strings.xml` aus.
   - Committe niemals Keystores (`*.jks`, `*.keystore`), `keystore.properties` oder `local.properties`.
