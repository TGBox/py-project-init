# Browser-Erweiterungen (Firefox & Chrome) Entwicklungs-Richtlinien

1. **Manifest & Berechtigungen**:
   - Fordere in `static/manifest.json` nur Berechtigungen an, die der Code tatsächlich verwendet. Bevorzuge `activeTab` und eng gefasste `matches` gegenüber `<all_urls>`.
   - Pflege die Versionsnummer nur in `package.json`. Der Build trägt sie ins Manifest ein.

2. **Hintergrundskript**:
   - Der Browser beendet das Hintergrundskript bei Inaktivität. Lege Zustand in `storage` ab, nicht in globalen Variablen, und nutze `alarms` statt langer Timer.
   - Registriere alle Event-Listener synchron auf oberster Ebene, sonst gehen Ereignisse nach einem Neustart des Skripts verloren.
   - In Chrome läuft es als Service Worker ohne DOM. Firefox unterstützt `background.service_worker` nicht und verwendet `background.scripts`.

3. **Sicherheit**:
   - Lade und führe keinen Code aus dem Netz aus. Alle Skripte gehören ins Paket; Inline-Skripte blockiert die Content Security Policy.
   - Behandle Inhalte von Webseiten und Nachrichten aus Content Scripts als nicht vertrauenswürdig. Prüfe Nachrichten vor der Verarbeitung und setze Texte mit `textContent` statt `innerHTML`.
   - Hinterlege keine Zugangsdaten im Code, denn das Paket ist für jeden lesbar.

4. **Testbarkeit & Veröffentlichung**:
   - Trenne Logik von der Browser-API, damit sie mit `vitest` ohne Browser getestet werden kann.
   - Firefox: Halte `browser_specific_settings.gecko.id` nach der ersten Signierung stabil und passe `data_collection_permissions` an, sobald Daten erhoben oder übertragen werden.
   - Chrome: Halte `description` im Manifest bei höchstens 132 Zeichen und erhöhe die Version vor jedem Upload.
