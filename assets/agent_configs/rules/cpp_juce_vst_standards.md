# C++ & JUCE VST-Plugin Richtlinien

1. **Echtzeitsicherheit im Audio-Thread (`processBlock`)**:
   - In `processBlock()`, `renderNextBlock()` und allen DSP-Methoden sind Heap-Allokationen (`new`, `delete`, `std::vector::push_back`, `juce::String`-Konstruktion), Mutex-Locks, Datei-/Netzwerk-I/O und Logging (`DBG` in Release-Hotpaths) strikt verboten.
   - Verwende zu Beginn von `processBlock()` immer `juce::ScopedNoDenormals noDenormals;`, um CPU-Spikes durch denormale Gleitkommazahlen zu vermeiden.
   - Allokiere alle benötigten Buffer und Ressourcen ausschließlich in `prepareToPlay()` vorab und gebe sie in `releaseResources()` bzw. im Destruktor frei.

2. **Parameter-Management & Glättung (`APVTS`)**:
   - Verwalte alle Automations-Parameter über `juce::AudioProcessorValueTreeState` (`APVTS`) mit stabilen `juce::ParameterID`-Versionierungen.
   - Lies Parameterwerte im Audio-Thread atomar via `apvts.getRawParameterValue("id")->load()`.
   - Nutze `juce::SmoothedValue` für kontinuierliche Audio-Parameter (Gain, Mix, Cutoff), um Klicks und Zipper-Noise bei schnellen Parameteränderungen zu verhindern.

3. **Thread-Kommunikation (Audio-Thread vs. Message-Thread)**:
   - Trenne DSP-Logik (`source/dsp/`) sauber von Processor (`PluginProcessor`) und UI (`PluginEditor`).
   - Greife niemals direkt vom Audio-Thread auf GUI-Komponenten zu; nutze `std::atomic`, `juce::AbstractFifo` oder `AsyncUpdater` / `Timer` zur entkoppelten Kommunikation.

4. **Editor-Lebenszyklus & RAII**:
   - Deklariere alle `APVTS`-Attachments (`SliderAttachment`, `ButtonAttachment`, `ComboBoxAttachment`) in `PluginEditor.h` **nach** den zugehörigen UI-Steuerelementen, damit C++ sie beim Zerstören in umgekehrter Reihenfolge sicher vor den Widgets freigibt.
   - Halte das Plugin-Fenster skalierbar (`setResizable(true, true)` mit sinnvollen `setResizeLimits`).

5. **CMake, Formatierung & Testing**:
   - Nutze modernes Target-basiertes CMake (`target_sources`, `target_link_libraries`, `target_compile_definitions`) und vermeide globale Einstellungen.
   - Formatiere C++-Quellcode konsistent mit `.clang-format`.
   - Sichere DSP-Algorithmen, State-Persistenz (`getStateInformation`/`setStateInformation`) und Verarbeitungs-Loops mit Catch2 Unit-Tests (`ctest`) sowie Host-Kompatibilitätstests mit `pluginval` ab.
