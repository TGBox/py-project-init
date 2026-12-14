# Android & Kotlin (Jetpack Compose) Richtlinien

1. **Jetpack Compose & Material 3 (UDF)**:
   - Folge konsequent dem Unidirectional-Data-Flow-Muster (UDF): ViewModels exponieren unveränderliche UI-Zustände als `StateFlow<UiState>`, Composables lesen per `collectAsStateWithLifecycle()` und melden Ereignisse über Lambda-Callbacks nach oben.
   - Halte Screen-Composables zustandslos und testbar (z. B. Trennung von `Route`/`NavHost` und reinem Screen-Composable mit `UiState` + `@Preview`).
   - Verwende konsequent Material 3 Komponenten (`Scaffold`, `TopAppBar`, `NavigationBar`) und aktiviere Edge-to-Edge (`enableEdgeToEdge()`) unter Beachtung von `innerPadding` / `WindowInsets`.

2. **Coroutines & Threading**:
   - Starte UI-gebundene asynchrone Aufgaben ausschließlich über `viewModelScope.launch`.
   - Blockiere niemals den Main-Thread; nutze `suspend`-Funktionen mit `Dispatchers.IO` (oder Room/Retrofit `suspend`-APIs) in der Data-/Repository-Schicht.
   - Vermeide `GlobalScope` und unstrukturierte Side-Effects innerhalb von `@Composable`-Funktionen (`LaunchedEffect` nur für gezielte lebenszyklusgebundene Effekte).

3. **Architektur & Dependency Injection**:
   - Trenne UI (`ui/`), Domain/State (`MainViewModel`, `MainUiState`) und Datenzugriff (`data/repository/`, `data/local/`, `data/remote/`) sauber voneinander.
   - Injecte Repositories über Schnittstellen (`SampleRepository`), sodass Tests problemlos Fake-Implementierungen einsetzen können.
   - Bevorzuge KSP statt `kapt` für Annotation Processing (Hilt, Room).

4. **Gradle Kotlin DSL & Version Catalog**:
   - Verwalte alle Plugin- und Library-Versionen zentral in `gradle/libs.versions.toml` als Single Source of Truth.
   - Halte `app/build.gradle.kts` frei von hartkodierten Versionsnummern für Abhängigkeiten.

5. **Ressourcen, Sicherheit & Testing**:
   - Lagere benutzersichtbare Texte in `res/values/strings.xml` aus statt UI-Strings hart zu kodieren.
   - Committe niemals Keystores (`*.jks`, `*.keystore`) oder lokale SDK-Pfade (`local.properties`).
   - Sichere ViewModels mit JVM-Unit-Tests (`app/src/test/`, `kotlinx.coroutines.test`) und kritische UI-Flows mit Compose-UI-Tests (`app/src/androidTest/`, `createComposeRule()`).
