# Ghostscript WebAssembly & Browser-Worker Richtlinien

1. **Worker-Isolation & Hauptthread-Schutz**:
   - Führe alle Ghostscript-WASM-Operationen (`initWGhostscript`, `loadGhostscriptWASM`, `callMain`) ausschließlich in einem dedizierten Web Worker (`type: 'module'`) aus, niemals auf dem Browser-Hauptthread.
   - Übertrage Eingabe- und Ausgabepuffer per `Transferable` (`ArrayBuffer`) und klone Eingabedaten vor dem Transfer (`.slice()`), damit der Buffer beim Aufrufer nicht detached wird.

2. **MEMFS-Hygiene & Dateisicherheit**:
   - Bereinige benutzergenerierte Dateinamen vor der Verwendung im virtuellen Emscripten-Dateisystem (`sanitizeFileName`), um Pfad-Traversal zu verhindern.
   - Verwende bei Emscripten-`FS`-Aufrufen pro Job ein isoliertes Arbeitsverzeichnis (`/work_<id>`) und räume dieses immer in einem `finally`-Block auf.

3. **Vite-, Server- & Browser-Konfiguration**:
   - Konfiguriere `worker: { format: 'es' }` und schließe vorcompilierte WASM-npm-Pakete in `optimizeDeps.exclude` aus, damit `import.meta.url` und `.wasm`-Assets im Dev-Server korrekt aufgelöst werden.
   - Stelle auf Produktionsservern (z. B. Nginx) den MIME-Type `application/wasm` für `*.wasm`-Dateien sicher und setze `COOP`/`COEP`-Header, falls `SharedArrayBuffer` oder Multi-Threading benötigt wird.

4. **UI, Vollbildmodus & Speicherbereinigung**:
   - Biete in der Benutzeroberfläche sowohl einen Fenster- als auch einen Vollbildmodus (Button + `F11` über die Browser Fullscreen API) an.
   - Gib erzeugte `URL.createObjectURL(...)`-Instanzen konsequent über `URL.revokeObjectURL(...)` wieder frei.

5. **Lizenz-Compliance**:
   - Ghostscript steht unter der **GNU AGPL-3.0** bzw. einer kommerziellen Lizenz von Artifex Software, Inc. Dokumentiere bei Netzwerkbereitstellung (`@wasmedia/wghostscript`, `@bentopdf/gs-wasm`) die Lizenzanforderungen transparent.
