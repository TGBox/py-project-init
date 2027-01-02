# Changelog

## SemVer v5.4.0

- 2027-01-02 (199fb83): feat: raise android app template to API level 36 with matching gradle plugin
- 2027-01-02 (5c041e2): Merge pull request #37 from TGBox/claude/project-thread-m2ukdj
- 2027-01-02 (6f4d42b): Merge pull request #36 from TGBox/claude/project-thread-0qdt59
- 2027-01-02 (3700edd): feat: add git alias "cm" to every new project
- 2027-01-02 (4a6b6db): feat: add Kotlin template for Android games with optional libGDX
- 2026-12-31 (0a719c5): Merge pull request #35 from TGBox/fix-main-branch-rename

## SemVer v5.3.0

- 2026-12-31 (82c422f): fix: fix main branch renaming not working

## SemVer v5.2.0

- 2026-12-31 (f78cba2): Merge pull request #34 from TGBox/master-branch-fix
- 2026-12-31 (b26b776): fix: fix github not accepting master default branch if different default branch is set
- 2026-12-31 (756f1b2): Merge pull request #33 from TGBox/chrome-and-firefox-extensions-templates
- 2026-12-31 (0b8dd5a): feat: add new templates for extensions for chrome and firefox
- 2026-12-31 (83cf0c7): Merge pull request #32 from TGBox/optimization-fixes
- 2026-12-31 (492f7db): fix: fix naming, paths and other small fixes
- 2026-12-31 (1b66821): Merge pull request #31 from TGBox/optimization-fixes
- 2026-12-31 (c763b30): feat: add new profiles for work and private repos to have them separated logically
- 2026-12-31 (960d496): fix: prevent wrongfully setting a token for a new git address
- 2026-12-31 (5b30241): Merge pull request #30 from TGBox/fix-build-artifact-file-details
- 2026-12-31 (b991a69): fix: ensure that the generated build artifact of the project will get created with appropriate file details so that author, licence, version, etc. are correctly preconfigured

## SemVer v5.1.0

- 2026-12-31 (1f9fb8e): Merge pull request #29 from TGBox/readme-badges
- 2026-12-31 (6abb9e7): feat: add option to create the readme with automatically updated badges to reflect semver and licences - turned on by default, can be disabled

## SemVer v5.0.0

- 2026-12-26 (a619189): Merge pull request #28 from TGBox/intergrate-py-ico
- 2026-12-26 (31df924): feat: add py-ico with full functionality to the project scaffolder app - allows the user to create the icon file that will get added to the project folder, before adding it

## SemVer v4.0.0

- 2026-12-26 (0d72a6e): Merge pull request #27 from TGBox/executable-build-script
- 2026-12-26 (38359b5): feat: add new script to allow each template to create a new tag, link/push the newest progress and create a release from that, including an executable file to download directly

## SemVer v3.8.0

- 2026-12-26 (04170b6): Merge pull request #26 from TGBox/new-project
- 2026-12-26 (a1e17f9): feat: add a new button to clear all non-persistent fields and selections to start with a clean slate

## SemVer v3.7.0

- 2026-12-26 (c612e5a): Merge pull request #25 from TGBox/icon-config
- 2026-12-26 (03553cd): feat: add new option to add an icon file for the created app in the project scaffolder ui

## SemVer v3.6.1

- 2026-12-26 (ee42f00): Merge pull request #24 from TGBox/fix-pre-push-indicate
- 2026-12-26 (cceda33): fix: fix pre-push hook only indicating how many files contain errors, but not, which files contain errors
- 2026-12-24 (0e71660): Merge pull request #23 from TGBox/value-reset-fix
- 2026-12-24 (fafead4): chore: update pyproject.toml and uv.lock file
- 2026-12-24 (47bdc2e): fix: fix gui resetting itself when test suite gets executed

## SemVer v3.6.0

- 2026-12-23 (ca53f93): Merge pull request #22 from TGBox/godot-template
- 2026-12-23 (4f44bf6): feat: add new godot template for creating godot based games

## SemVer v3.5.0

- 2026-12-23 (239afbd): Merge pull request #21 from TGBox/main-add-prevent
- 2026-12-23 (d0c0488): feat: extend git hooks in templates so that commits on main are also already prohibited, if the branch is protected from direct pushes
- 2026-12-21 (df575cb): Merge pull request #20 from TGBox/fix-icon-usage
- 2026-12-21 (3a2ecc1): fix: fix icon usage in window and task bar

## SemVer v3.4.4

- 2026-12-20 (ce71c5b): Merge pull request #19 from TGBox/wasm
- 2026-12-18 (301ca90): feat: add new template for wasm web assembly

## SemVer v3.4.3

- 2026-12-16 (68bf01d): Merge pull request #18 from TGBox/fix-token-permission-explanation
- 2026-12-16 (1ac0d84): fix: fix app not explaining the missing permissions correctly when token is insufficient
- 2026-12-14 (787e2d3): Merge pull request #17 from TGBox/git-retry
- 2026-12-14 (02739dc): fix: add retry logic for failed attempts that would have been viable
- 2026-12-14 (feb2901): Merge pull request #16 from TGBox/android-template
- 2026-12-14 (c5c53bd): feat: add new template to create an android app project
- 2026-12-14 (b4e0c84): Merge pull request #15 from TGBox/fix-icon
- 2026-12-14 (2bd4ba8): fix: change app icon, adjust spec file to use new icon
- 2026-12-13 (fa7d5ae): Merge pull request #14 from TGBox/ide-and-ai-transfer
- 2026-12-10 (7df649e): feat: adjust app to allow for transferring the new project to the claude desktop app and to open the project folder in a new antigravity folder

## SemVer v3.4.2

- 2026-12-10 (7910d78): Merge pull request #13 from TGBox/column-width-fix
- 2026-12-10 (8e19989): fix: fix column width requiring scrolling when not necessary
- 2026-12-09 (b73ff05): Merge pull request #12 from TGBox/hide-subprocesses
- 2026-12-09 (b4627c1): fix: fix multiple console windows opening and stealing focus while project is created - all get moved to background threads

## SemVer v3.4.1

- 2026-12-05 (cd5ee60): Merge pull request #11 from TGBox/url-persist
- 2026-12-05 (f329ead): fix: fix url resetting after successfull connection test, fix url not persisting through app close and re-open

## SemVer v3.4.0

- 2026-12-05 (ab2aa9c): Merge pull request #10 from TGBox/tool-installer
- 2026-12-05 (2cb4527): feat: add tool installer option by clicking on the framework badges that are red

## SemVer v3.3.0

- 2026-12-03 (b7e7949): Merge pull request #9 from TGBox/juce-template
- 2026-12-03 (46cb09c): Merge branch 'master' into juce-template
- 2026-12-03 (a05dbdc): feat: add new C++ with JUCE template for creating VST Plugins
- 2026-11-30 (826cd4c): Merge pull request #8 from TGBox/rust-game-dev
- 2026-11-30 (4c35223): feat: add new rust game-dev templates

## SemVer v3.2.0

- 2026-11-18 (36b2213): Merge branch 'master' of <https://github.com/TGBox/py-project-init>
- 2026-11-18 (50559e7): feat: add new empty project template for creating a skeleton project without having to decide on the language up front

## SemVer v3.1.3

- 2026-11-17 (137a912): feat: add new icon and update spec file
- 2026-11-12 (7afd8a1): feat: add new template for vscode extension projects
- 2026-11-03 (991e6e4): fix: update uv.lock
- 2026-11-02 (8957ffd): Merge pull request #7 from TGBox/linter-extensions
- 2026-11-02 (e1df7d7): feat: update current fine granular hook configurations to include optional markdownlinter and json linter, which are always selected by default, add additional yaml linter and regular code linter (like ruff and clippy), add corresponding ui elements to support the new options, add new test suites, bump semver

## SemVer v3.0.3

- 2026-11-02 (91c9789): fix: update spec file to generate a stand alone exe instead of a folder, update spec file to complete processing without having to confirm that old files can get deleted
- 2026-11-01 (b3313c6): fix: fix unclear ui input fields and add personalized fallback

## SemVer v3.0.2

- 2026-11-01 (50dfdd2): Merge pull request #6 from TGBox/fix/changelog-link
- 2026-11-01 (93b0e6b): fix: fix changelog repeatedly getting a raw url after it was commited without proper formatting - added additional linting step at the end

## SemVer v3.0.1

- 2026-10-28 (96e5c69): Merge pull request #5 from TGBox/finegranular-setup
- 2026-10-28 (ad12cfc): feat: add a more fine granular configuration option for the git hook lifecycle
- 2026-10-26 (ff1a42b): Merge pull request #4 from TGBox/smart-tests
- 2026-10-26 (4a8c5cf): fix: change pre push hook templates to check for changed code files before starting a full test suite
- 2026-10-26 (0342028): Merge pull request #3 from TGBox/ai-decide
- 2026-10-26 (d34165d): fix: fix deprecated default model selection for gemini, feat: add manual key verification button, add automated saving of the key on first successful call with direct feedback via info dialog
- 2026-10-26 (b71e11c): feat: add new ai advisor where the user can enter and safely store ai keys for local or external ai models to provide advice on the selection of an ai framework or a project title, add ui integration, add testsuites
- 2026-10-26 (50478ce): Merge pull request #2 from TGBox/github
- 2026-10-26 (1b9de17): feat: add option to directly create the external repo on github as well, utilizing PATs, feat: allow for branching in the same way as for gitlab, feat: add cli options for all new actions, feat: add new tests and update README.md
- 2026-10-26 (d9c57c1): feat: add new plan for github integration
- 2026-10-25 (8345867): fix: adjust project templates to remove unused import statements from the file templates, to avoid an initial push directly failing the linter check in an external repo
- 2026-10-24 (3381342): feat: add new unity game dev template
- 2026-10-20 (900fa79): fix: update git hooks to show the semver before bumping it and again afterwards so the user sees exactly, what the current version is
- 2026-10-17 (2417341): fix!: fix templates generating code that does not pass the provided linter and typecheck tests after initializing
- 2026-10-17 (233e93f): fix: fix incorrect formatting in web frontend template
- 2026-10-17 (7bcdc08): feat: add new templates for multiple different program types, update and specify the agent rules templates to match the new formats, update the script commands for the different types and languages
- 2026-10-17 (f7b54c0): feat: add new planning documents
- 2026-10-16 (ebb38e7): fix: fix project.scripts block in python project config having too many empty lines
- 2026-10-16 (fcd063e): fix: remove problematic additional check against missing key authority in our gitlab certificate authority
- 2026-10-16 (8f0e920): fix: update uv.lock file
- 2026-10-16 (e605be6): feat!: add new feature to create gitlab repositories directly and prevent empty ones
- 2026-10-16 (8745192): fix: hook changes
- 2026-10-15 (0f5816e): fix!: fix git hooks not accounting for correct semver bumping on projects that aren't python
- 2026-10-15 (cb10ef6): Merge pull request #1 from TGBox/develop
- 2026-10-15 (aadbfc5): feat: add new todo.txt file with a new todo
- 2026-10-15 (b3dc928): feat: test commit from powershell
- 2026-10-13 (18517c3): feat(templates)!: fix wrongfully configured template files for setup, fix(output): fix output to inform user what errors have occurred
- 2026-10-11 (515d235): fix(uv): add changed lock file
- 2026-10-11 (956e7ff): fix(toml): bump semver

## SemVer v3.0.0

- 2026-10-11 (7aa191d): fix(preview)!: live preview is now working correctly
- 2026-10-11 (aa47622): fix: update uv.lock with new specs
- 2026-10-11 (73325af): fix: update semver manually

## SemVer v2.0.1

- 2026-10-11 (1c682fc): fix(config): new projects are now not getting their dashes replaced by underscores in the script names and subfolders, feat!(scripts): added new default selection of scripts to include in the newly generated projects
- 2026-10-10 (e9ffd5a): fix(hooks): optimize hook workflow to prevent a semver bump when a commit message was configured incorrectly
- 2026-10-10 (f030481): fix(changelog): add newly generated changelog file

## SemVer v2.0.0

- 2026-10-10 (2fe1390): feat: apply post upgrade to own project repo

## SemVer v1.0.0

- 2026-10-11 (ec11295): fix!: hook logic adjustments to allow for semver bumps as major, adjust spec file for new version
- 2026-10-10 (c08fd7d): feat(hooks): update post-commit hook template and add new option in the setup to configure automated tagging in git
- 2026-10-10 (bb0ac39): fix generation of the agents.md file so that it adheres to markdownlint standards
- 2026-10-09 (4137bb3): changed agent reference skill files
- 2026-10-09 (66bc8fa): feat(ui): optimize GUI layout with 2-column master-detail splitter, tabs, and live inspector card
- 2026-10-09 (ce708f3): feat: add explicit GPLv3 license warning modal and switch option for PyQt6
- 2026-10-09 (951ad51): feat: add live preview, IDE launchers, headless CLI, retrofit mode, and template creator
- 2026-10-09 (9a70b58): feat(hooks): integrate comprehensive client-side git hooks suite and tests
- 2026-10-09 (8270419): bump semver

## SemVer v0.1.0

- 2026-10-09 (ee86c65): big rework of the app, add git hook selections, add agents rules and skills for modular selection, optimize command order
- 2026-09-27 (d2c90dd): update readme file
- 2026-09-27 (cebe9b0): docs: add comprehensive README.md
- 2026-09-27 (984b0dd): update spec file
- 2026-09-27 (ed6efe0): refactor: apply ponytail audit optimizations (streamline generator, native Qt explorer, remove unused code)
- 2026-09-27 (5afd565): feat: implement nice-to-have features (dark theme, QSettings, cancel, custom templates, fullscreen)
- 2026-09-27 (b5f63e7): fix user feedback not clear, fix project name character validation, fix hook console output, fix template descriptions
- 2026-09-27 (f4760dd): fix missing template files, fix conditional configs
- 2026-09-27 (ea73bfb): create first draft with some templates
- 2026-09-27 (61b96dd): initial commit
