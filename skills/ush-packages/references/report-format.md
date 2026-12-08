# Report format (ush-packages)

The report is Markdown in the language the user addressed the skill in. It is
saved as `<data dir>/reports/packages-<YYYY-MM-DD-HHMM>.md` (local time of
the run) and checked with
`python -B "<plugin root>/skills/ush-common/scripts/check_report.py" <report>` (or
`--default-data-dir "<plugin data>" --latest --skill ush-packages` for the newest `packages-*.md`), which
reads the ush-packages rules from `data/report-profile.json`.
Follow `<plugin root>/skills/ush-common/references/report-style.md`: it says how every
report is written (time, numbers, dash, recommendation layout, language);
this file says what the ush-packages report contains.
`<data dir>` is the data directory (`--data-dir`, else `USH_DATA_DIR`, else
the plugin data folder (`--default-data-dir`)); its absolute value is the directory above
`work/` in the summary's `summary_file`. The report text outside code blocks
writes it as `&lt;data dir>` in plain text, never in inline code (a `<`
before a letter fails the check, and inline code shows `&lt;` as it is), and
never the expanded path: it contains the account name, which a report must
not carry. The expanded path appears only in the `ush:summary` marker.

The markers below are HTML comments: they do not depend on the report
language and do not show in a preview. Each marker stands on its own line,
outside quotes and lists; no other HTML comment is allowed. This file stays
in English; the report translates every heading and label, the table header
included.

## Numbers

Every number in the report comes from the summary JSON, or from a detail item
fetched with `--detail <id>` and named in an `ush:detail` line. The checker is
shared by all skills (see `<plugin root>/skills/ush-health/references/report-format.md`,
"Numbers", for the full list); in short:

- Every run of digits is a separate number: `2.32.0` is 2, 32 and 0,
  `2026-11-09` is 2026, 11 and 9. A version is written as the JSON has it
  (it is a name, not a decimal number), with its dots.
- Names back their own digits: a package's `name`, `version`, `python`
  (`PythonCore/3.12`), `venv` and `environment` (`py312`), a change's
  `name`, `version` and `fields`, and the other text values of the summary.
  `summary_file`, `detail_file`, `folder`, `entry`, `prefix_from`,
  `install_path`, `reference_file` and `looked_in` back no number (the profile's `path_keys`): a number in a folder path is
  never written as a reading.
- Item ids (`k1`, `c2`) are not numbers when they name an item of the
  summary, an item named in `ush:detail` or an item cut from the summary
  (`truncated`, `truncated_changes`). A word of that shape that is no such
  id is checked as a number.
- Write every number in digits: a number word (`dwa`, `trzy`, `two`, in any
  case or form) outside code fails the check unless the same word is in a
  text value of the summary (a name). `ten`, `jeden`, `one` and `oba` are
  not number words.
- No numbered lists: use `-` bullets. A numbered heading (`## 2. Changes`)
  is fine when the numbering of its level counts from 1 in order. The first
  cell of a table row is ignored when it equals the row's position among the
  table's data rows, so never put a count there.
- Fenced code blocks are not checked: never put a finding's number in one.
- No HTML and no links outside code blocks: write a literal `<` as `&lt;`
  and a literal `]` before `(` or `:` as `&rsqb;`.

## Items the report must name

Every `packages[*].id` (`k..`) and `changes[*].id` (`c..`) of the summary
appears in a visible line of the report, as a word of its own (`k12` does
not name `k1`). Several ids on one line are fine. A mention inside a fenced
code block or on a marker line does not count. The check lists each missing
id as `not named in the report: <id> (<list>)` and fails. Items cut from the
summary and items fetched with `--detail` are not required. The summary must
also have `managers` (the profile's `required_keys`): a summary of an older
shape without it fails the check.

## Layout

The summary section of rule 15 "Summary first" in `report-style.md` comes
first, directly after the header (the `ush:summary` line, the title and its
line) and before the dashboard, which follows it under a `##` heading of
its own (item 2; the section runs to the next `##` heading, so nothing
without a heading may stand below it). The `<!-- ush:attention -->` line
stands directly above its `##` heading. Part 1 names each high or medium
recommendation of this report by its main source (the first id of its
`Dowód`). Part 2 says „nie dotyczy: decyzje sprawdza ush-runall”: this
skill checks no decisions. Part 3 names the open plans of
`<data dir>/plans/` (not `done/`) in a fenced code block. The last line
gives the count of low recommendations whose main source no line names.

1. First line, exactly:

   ```
   <!-- ush:summary <absolute summary_file path> -->
   ```

   Then the title with the time of the run (`generated_at`, in local time
   with the UTC time in brackets, rule 1 of `report-style.md`), and one
   line: that the packages were read offline from the files on disk (no
   package manager ran, nothing went online), and whether the run was
   elevated (`elevated`).

2. Dashboard, directly after the summary section, under its own `## Overview`
   heading (in a Polish report `## Przegląd`): a table with one row per
   manager of `managers`, in the summary's order, with its state and its
   package count:

   | Manager | State | Packages |
   |---|---|---|
   | pip | read | PythonCore/3.12: 12 |
   | npm | read | 0 |
   | pipx | read | 3 (home %USERPROFILE%\pipx) |
   | uv | not present | — |
   | conda | read | 41 (environments miniconda3, contoso) |
   | winget | read | 15 recorded by winget (catalog contoso.source) |
   | go | read | 2 go programs (folder %USERPROFILE%\go\bin) |
   | vscode | read | 24 (folder %USERPROFILE%\.vscode\extensions) |
   | dotnet-tools | read | 2 (folder %USERPROFILE%\.dotnet\tools) |
   | nuget | read | 130 (folder %USERPROFILE%\.nuget\packages, 1 without a complete version) |
   | psgallery | read | 4 (user-powershell 3, allusers-windowspowershell 1; 52 other modules) |
   | choco | read | 6 (root %ProgramData%\chocolatey) |
   | scoop | read | 9 (user 7, global 2) |
   | pnpm | read | 3 (layout 5: 3; folder %LOCALAPPDATA%\pnpm\global) |
   | yarn | read | 2 (folder %LOCALAPPDATA%\Yarn\Data\global) |
   | bun | not present | — |
   | cargo | read | 2 (folder %USERPROFILE%\.cargo) |
   | gem | read | 3 (ruby-3.3.0: 3) |
   | composer | not present | — |
   | vcpkg | not present | — |

   - pip: the cell names each Python of `managers.pip.pythons` with its
     `count`, or „not read” when a `count` is `null`; never add them up.
   - npm: `managers.npm.count`; `null` is „not read”, never 0. `status`
     `empty` (the global `node_modules` folder exists and holds no package)
     is „read” with 0. No global `node_modules` folder is `state`
     `not_present`, written as every other `not_present` manager (below):
     „not present” in the State cell, „—” in the Packages cell.
   - pipx: `managers.pipx.count`, with the homes of `managers.pipx.homes`
     whose `status` is `read` (raw, as `%USERPROFILE%\pipx`); `null` is „not
     read”, never 0.
   - uv: `managers.uv.count`, with the tool folder `managers.uv.folder`
     (raw); `null` is „not read”, never 0.
   - conda: `managers.conda.count`, with the environments of
     `managers.conda.environments` named by their `label`, never by their
     `folder` (an expanded path with the account name); an environment whose
     `status` is `absent` is named as „folder absent”, one whose `status` is
     `unreadable` as „could not be read”. `null` is „not read”, never 0; the
     count is for the whole manager, never split per environment.
   - winget: `managers.winget.count` as „recorded by winget”, with the
     catalogs of `managers.winget.catalogs` named by their `source` label;
     a catalog whose `status` is `unreadable` is named as „could not be
     read”, one with `wal_present` `true` as „latest records not merged”.
     `null` is „not read”, never 0; the count is for the whole manager.
     Never write „installed” for these packages: winget's records are not
     checked against the installed programs („Not checked”).
   - vscode: `managers.vscode.count` (the VS Code extensions), with the
     extensions folder: `%USERPROFILE%\.vscode\extensions` for
     `folder_from` `default`, „folder from VSCODE_EXTENSIONS” for
     `VSCODE_EXTENSIONS`. `null` is „not read”, never 0; an empty list is 0.
   - dotnet-tools: `managers.dotnet-tools.count` (the .NET global tools),
     with the tools folder: `%USERPROFILE%\.dotnet\tools` for `folder_from`
     `default`, „folder from DOTNET_CLI_HOME” for `DOTNET_CLI_HOME`.
     `null` is „not read”, never 0; a tools folder without a tool is 0.
   - nuget: `managers.nuget.count` (the packages of the NuGet global
     packages folder), with the folder: `%USERPROFILE%\.nuget\packages` for
     `folder_from` `default`, „folder from NUGET_PACKAGES” for
     `NUGET_PACKAGES`; with `incomplete` above 0, that many package folders
     „without a complete version” (no `.nupkg.metadata`: not counted as
     packages). `null` is „not read”, never 0. Never write „installed in a
     project” for these: the folder is NuGet's download cache for every
     project of the account.
   - For both, `unreadable` above 0: that many ids could not be read (named
     in „Not checked”), never counted in `incomplete`.
   - psgallery: `managers.psgallery.count` (the PowerShell modules installed
     through PowerShellGet or PSResourceGet), with the module folders of
     `managers.psgallery.folders` named by their `source` label and `count`;
     a folder whose `status` is `unreadable` is named as „could not be read”.
     With `other_modules` above 0, that many „other modules” (no
     `PSGetModuleInfo.xml`: shipped with Windows or copied by hand, not
     counted as packages). `null` is „not read”, never 0; the count is for
     the whole manager. Name the folders by their label or as
     `%ProgramFiles%` / „Documents”, never by an expanded path.
   - choco: `managers.choco.count` (the Chocolatey packages), with the root:
     `%ProgramData%\chocolatey` for `folder_from` `default`, „root from
     ChocolateyInstall” for `ChocolateyInstall`; with `incomplete` above 0,
     that many package folders „without a nuspec” (not counted as packages);
     with `unreadable` above 0, that many package folders could not be read
     or hold an unfinished install (`.chocolateyPending`; each named in „Not
     checked”), never counted in `incomplete`. `null` is „not
     read”, never 0; a root without a package is 0.
   - vcpkg: `managers.vcpkg.count` (the packages of the classic vcpkg
     install), with „root from VCPKG_ROOT” or „root from vcpkg.path.txt”
     (`folder_from`), never the expanded root; with `update_files` above 0,
     that many update files applied; with `unreadable` above 0, that many
     installed packages without a version (named in „Not checked”), not
     counted in `count`. `null` is „not read”, never 0; a root
     without a status database is 0.
   - scoop: `managers.scoop.count` (the Scoop apps), with the roots of
     `managers.scoop.roots` named by their `source` label (`user`,
     `global`) and `count`; a root whose `status` is `unreadable` is named
     as „could not be read”; a root from `SCOOP` or `SCOOP_GLOBAL`
     (`folder_from`) is „root from SCOOP” / „root from SCOOP_GLOBAL”, never
     the expanded path. With `incomplete` above 0, that many app folders
     „without a current version” (not counted as apps); with `unreadable`
     above 0, that many apps could not be read (each named in „Not
     checked”), never counted in `incomplete`. `null` is „not read”, never
     0; the count is for the whole manager; a root without an app is 0.
   - pnpm: `managers.pnpm.count` (the global packages of every layout
     folder), with the parts of `managers.pnpm.parts` named by their
     `source` label („layout 5”) and `count`; a part whose `status` is
     `unreadable` is named as „could not be read”; the folder is
     `%LOCALAPPDATA%\pnpm\global` for `folder_from` `default`, else
     „folder from PNPM_HOME”, never the expanded path. With `unreadable`
     above 0, that many global packages whose `package.json` could not be
     read or gives no version (each named in „Not checked”), not counted in
     `count`. `null` is „not read”, never 0; a global folder without a
     layout folder is 0.
   - yarn and bun: `managers.yarn.count` / `managers.bun.count` (the global
     packages: the `dependencies` of the global folder's `package.json`),
     with the folder: `%LOCALAPPDATA%\Yarn\Data\global` /
     `%USERPROFILE%\.bun\install\global` for `folder_from` `default`,
     else „folder from YARN_GLOBAL_FOLDER”, „folder from
     BUN_INSTALL_GLOBAL_DIR” or „folder from BUN_INSTALL”, never the
     expanded path. With `unreadable` above 0, that many global packages
     whose `package.json` could not be read or gives no version (each named
     in „Not checked”), not counted in `count`. `null` is „not read”, never
     0; a global folder without a `package.json` or without `dependencies`
     is 0.
   - cargo: `managers.cargo.count` (the crates of `.crates.toml`), with the
     folder: `%USERPROFILE%\.cargo` for `folder_from` `default`, else
     „folder from CARGO_INSTALL_ROOT” or „folder from CARGO_HOME”, never the
     expanded path. With `unreadable` above 0, that many `.crates.toml` keys
     that could not be split (each named in „Not checked”), not counted in
     `count`. `null` is „not read”, never 0; a root without `.crates.toml`,
     or with an empty one, is 0.
   - composer: `managers.composer.count` (the global packages: the `require`
     keys with `/` of the global `composer.json`), with the folder:
     `%APPDATA%\Composer` for `folder_from` `default`, else „folder from
     COMPOSER_HOME”, never the expanded path. With `unreadable` above 0,
     that many global packages without a version in
     `vendor\composer\installed.json` (each named in „Not checked”), not
     counted in `count`. `null` is „not read”, never 0; a home without
     `composer.json` or without `require` is 0.
   - gem: `managers.gem.count` (the gems of every gem folder read), with
     each part of `managers.gem.parts` by its label (`source`: `GEM_HOME`,
     `GEM_PATH-<n>`, `user-<abi>`, `xdg-<abi>`, `ruby-<abi>`) and its count,
     never the expanded path. A part with `status` `unreadable` is „could not
     be read” in the cell (its reason in „Not checked”); `count` is then
     `null`, „not read”, never 0. With `unreadable` above 0, that many
     gemspec files that could not be read or give no name and version (each
     named in „Not checked”), not counted in `count`. A gem folder without
     `specifications` is 0.
   - go: `managers.go.count` as „go programs” (the programs `go install`
     put into the go bin folder), with the folder: `%USERPROFILE%\go\bin`
     for `folder_from` `default`, else „folder from GOBIN”, „folder from
     GOPATH”, „folder from go env GOBIN” or „folder from go env GOPATH”,
     never the expanded path. With `unreadable` above 0, that many programs
     whose build information or file could not be read (each named in „Not
     checked”), not counted in `count`; with `other_files` above 0, that
     many „other .exe files” (no Go build information: not counted as
     programs). `null` is „not read”, never 0; a bin folder without a
     program is 0.
   - A manager with `state` `not_present` (none of its disk locations
     exists) is „not present” in the State cell and „—” in the Packages
     cell, never 0, „none”, „not read yet” or „could not be read”; the places
     looked in are its `looked_in`.
   - A manager with `state` `not_read` is „not read yet” in the State cell
     and „not read” in the Packages cell, never „not present”, „none” or 0.
   - `state` `unreadable`: „could not be read”, with the reason in „Not
     checked”.

   Under the table, one line with `counts.packages` and `counts.changes`.

3. Changes since the last run. One line on the comparison: with
   `baseline.status` `compared`, the baseline's `created_at` (rule 1 of
   `report-style.md`) and `age_days`, and with `baseline.reference` other
   than `latest` that the run compared with the saved state of
   `baseline.reference`. Then every change of `changes`, one bullet each:
   its id, `name`, the Python for pip (`python`), the venv for pipx
   (`venv`), the environment label for conda (`environment`), the catalog
   label for winget (`catalog`), the module folder label for psgallery
   (`module_folder`), the root label and bucket for scoop (`root`, `bucket`),
   the triplet for vcpkg (`triplet`), the layout label for pnpm
   (`layout`), the source kind for cargo (`source_kind`, left out when
   `null`), the gem folder label for gem (`gem_dir`), the module and Go
   version for go (`module`, `go_version`), and what changed: `added`
   with `version`, `removed` with `version`, `changed` with `fields.version`
   `before` and `after`. With `truncated_changes` above 0, one line: how
   many changes were cut and that the detail file has them. A source with
   comparison `no_baseline` (a first run) or `not_read` gives no changes:
   say so for that source, never „no changes”.

4. Packages, one `###` heading per manager with packages (pip,
   npm, pipx, uv, conda, winget, vscode, dotnet-tools, nuget, psgallery, choco,
   scoop, vcpkg, pnpm, yarn, bun, cargo, gem, composer, go); the section heading never says
   „installed”, because the winget items are only recorded by winget;
   each package of `packages` one bullet with its id,
   `name`, `version`, and the place: for pip the Python (`python`) and the
   folder (`install` or `user`), for npm „global folder”, for pipx the venv
   (`venv`, and „injected” when `injected` is `true`), for uv „tool
   folder”, for conda the environment label (`environment`), for winget
   „recorded by winget” and the catalog label (`source`), for vscode
   „VS Code extension”, for dotnet-tools „.NET global tool”, for nuget
   „NuGet global packages folder”, for psgallery „PowerShell module”, the
   module folder label (`module_folder`) and the repository (`repository`),
   for choco „Chocolatey package”, for scoop „Scoop app”, the root label
   (`root`) and the bucket (`bucket`, left out when `null`), for vcpkg
   „vcpkg package” and the triplet
   (`triplet`), for pnpm „pnpm global package” and the layout label
   (`layout`), for yarn „yarn global package”, for bun „bun global
   package”, for cargo „cargo crate” and the source kind (`source_kind`,
   left out when `null`), for gem „Ruby gem” and the gem folder label
   (`gem_dir`), for composer „global Composer package”, for go „go
   program”, the module (`module`, when it differs from `name`) and the
   Go version (`go_version`);
   with `versions_found` above 1 (dotnet-tools, nuget, psgallery, gem), that many
   versions were found and `version` is the highest.
   Every package carries the words „not
   checked for updates” (in a Polish report „nie sprawdzono pod kątem
   aktualizacji”): packages are checked for updates only in an
   ush-advice run with findings. Rule 7 (long lists) of
   `<plugin root>/skills/ush-common/references/report-style.md` applies: with
   many packages, the ones you say something about come in full and the
   rest of a manager in one compact line of ids and names, still marked
   „not checked for updates” once for the line. With `truncated` above 0,
   one line: how many packages were cut and that the detail file has them.

   A package is worth a look only for a fact of the JSON: `unreadable`
   (its metadata could not be read, with `reason`), a second entry of the
   same name in one folder (a key ending in `|<entry>`), or `from_baseline`
   (kept from the baseline because its folder could not be read in this
   run, or, for winget, its catalog had rows without an id). Say which fact and why it matters. Never call a package removable,
   unused or old without such a fact.

   A winget item in the detail file also has `versions_recorded`: the
   catalog's rows for that id (winget may keep a row per version it
   installed); `version` is the highest of them. It is no finding; name it
   only from a detail item fetched with `--detail` (and named in
   `ush:detail`), never as a count of installed copies.

5. Recommendations, where you have any: each with `weight`, `kind`, `risk`,
   `evidence` (ids and values from the JSON), `permissions` and `rollback`
   in the layout of rule 4 of `<plugin root>/skills/ush-common/references/report-style.md`
   (the fields are in `<plugin root>/skills/ush-common/references/summary-contract.md`,
   "Recommendations"); with none, write the sentence of rule 14 there. This
   skill gives no block: installing, updating or removing a package is the
   user's step outside this skill.

6. Items fetched with `--detail`: name every id you used, on one or more
   lines anywhere in the report:

   ```
   <!-- ush:detail k3 c1 -->
   ```

   A named id that is not in the detail file fails the check.

7. Not checked, always last. Its marker stands directly before (or right
   after) the section heading:

   ```
   <!-- ush:not-checked -->
   ## Not checked
   ```

   It lists every `not_checked` item with its `what` and `reason` (every
   manager not read yet among them), names every `unreadable` source, and
   says that no package was checked for a newer version (packages are
   checked for updates only in an ush-advice run with findings).

## Account names

A report never carries the account name, except in the `ush:summary`
marker, which the checker needs. A `folder` of an npm package, an `entry`
and a `not_checked` reason often start with the profile folder,
`C:\Users\` followed by the account name: write that folder as
`%USERPROFILE%` (`%USERPROFILE%\AppData\Roaming\npm`); so is a `folder` of a
VS Code extension set by `VSCODE_EXTENSIONS`. A conda environment
is named by its label (`environment`, `managers.conda.environments[*].label`);
when its folder must be written, the prefix and the `folder` of a conda
package are expanded paths: write the profile folder as `%USERPROFILE%`
(`%USERPROFILE%\miniconda3\conda-meta`).

## Values that are not readings

- `null` is „not read”, in words, never „no”, „none” or „0”.
- A field in `unread_fields` is unknown in this run; never judge from it.
- `state` `not_read`: the manager was not read by this skill yet. It is
  „not read yet”, never absent, missing or not installed.
- `state` `not_present`: none of the manager's disk locations (`looked_in`)
  exists. It is „not present”, never „not read yet”, „could not be read” or
  0 packages, and it is no finding; the places outside `looked_in` were not
  searched („Not checked”). `not_present` and `not_read` are never swapped.
- `from_baseline` `true`: the item is the previous baseline's, kept because
  its folder could not be read in this run (for winget: its catalog could
  not be read, or had rows without an id); it is not a new reading.

## Degradation cases

Never report missing data as „none” or „nothing there”:

- pip `status` `unreadable` (`pythons` `null`): the PEP 514 registrations
  could not be read, or every registered Python is a Microsoft Store install
  or has no InstallPath, so none was read (their packages are kept from the
  baseline); give the reason from „Not checked”, name each such Python as
  registered but not read, never „no Python”.
- pip `pythons` `[]`: no Python whose packages were read. When „Not
  checked” names a `pip_packages registration` entry, name each such Python
  as registered but not read; only with none is it „no Python registered”.
- A Python whose `count` is `null`: one of its folders could not be
  listed; its packages there are kept from the baseline (`from_baseline`).
- npm `state` `not_present` (no global `node_modules` at the prefix read)
  follows the `not_present` rule above; npm `status` `empty` (the folder
  exists and holds no package) is read with 0 packages. With either, say,
  from „Not checked”, that the other prefixes (the global or builtin npmrc
  and the folder of node.exe) were not searched, so npm may still be
  installed elsewhere.
- npm `status` `unreadable` or a `count` of `null`: „could not be read”,
  never 0; give the reason from „Not checked”.
- pipx, uv or conda `state` `unreadable` (`count` `null`): a home, the tool
  folder or `environments.txt` exists but could not be read; their packages
  are kept from the baseline. Give the reason from „Not checked”, never „not
  present” or 0.
- A uv `count` or conda `count` of `null` with `state` `read`: a tool's
  folder or an environment's `conda-meta` could not be listed (named in „Not
  checked”); its packages are kept from the baseline (`from_baseline`).
- winget `state` `unreadable` (`count` `null`): `LocalState` exists but
  could not be listed, or no tracking catalog could be read; the packages
  are kept from the baseline. Give the reason from „Not checked”, never
  „not present” or 0.
- A winget `count` of `null` with `state` `read`: a catalog could not be
  read (SQLite failed, or „tracking catalog schema <value> not known”); its
  packages are kept from the baseline (`from_baseline`), the other catalogs
  are read and compared.
- A winget `unreadable` above 0 with `state` `read`: manifest rows of a
  catalog gave no id (or an id gave no version) and were not read; give the
  number beside the count, never the count alone as all winget holds (a
  `count` of 0 is then „0 read”, never „no packages”). Only when „Not
  checked” names `winget_packages <label> rows without an id`: a package of
  the previous run not found in that catalog is kept from the baseline
  (`from_baseline`), never „removed”. Ids without a version carry nothing.
- A winget catalog with `wal_present` `true`: winget's latest writes are
  still in its `-wal` file, which an immutable read does not see; say that
  the newest changes of that catalog may be missing.
- vscode `state` `unreadable` (`count` `null`): the extensions folder exists
  but its `extensions.json` is missing, could not be read, has no entry with an id or is not a JSON
  list; the extensions are kept from the baseline. Give the reason from
  „Not checked”, never „not present” or 0.
- dotnet-tools or nuget `state` `unreadable` (`count` `null`): the tools
  folder (or its `.store`) or the global packages folder exists but could
  not be listed; the packages are kept from the baseline. Give the reason
  from „Not checked”, never „not present” or 0.
- dotnet-tools or nuget `state` `not_present`: say, from „Not checked”, what
  was not searched (dotnet local tools and `--tool-path` folders; a NuGet
  folder set in `NuGet.Config`, fallback folders and the http-cache), so the
  manager may still keep packages elsewhere.
- psgallery `state` `unreadable` (`count` `null`): no module folder could be
  read; the modules are kept from the baseline. Give the reason from „Not
  checked”, never „not present” or 0.
- A psgallery `count` of `null` with `state` `read`: a module folder could
  not be listed, or the Documents folder (the user's shell folder setting)
  could not be read, so the two `user-` folders were not looked at; their
  modules are kept from the baseline (`from_baseline`), the other folders
  are read and compared.
- psgallery `state` `not_present`: none of the four standard module folders
  exists; say, from „Not checked”, that other folders of `PSModulePath` were
  not searched.
- choco or vcpkg `state` `unreadable` (`count` `null`): the Chocolatey root
  or its `lib` folder could not be listed, or `vcpkg.path.txt` or a file of
  the vcpkg status database could not be read; the packages are kept from
  the baseline. Give the reason from „Not checked”, never „not present” or 0.
- choco or vcpkg `state` `not_present`: say, from „Not checked”, what was not
  read (Chocolatey `lib-bad` and `lib-bkp`; vcpkg manifest-mode
  `vcpkg_installed` folders in projects).
- scoop `state` `unreadable` (`count` `null`): neither Scoop root could be
  listed; the apps are kept from the baseline. Give the reason from „Not
  checked”, never „not present” or 0.
- A scoop `count` of `null` with `state` `read`: one root could not be
  listed; its apps are kept from the baseline (`from_baseline`), the other
  root is read and compared.
- scoop `state` `not_present`: neither the user nor the global Scoop root
  exists.
- pnpm `state` `unreadable` (`count` `null`): the global folder could not be
  listed, or no layout folder could be read; the packages are kept from the
  baseline. Give the reason from „Not checked”, never „not present” or 0.
- A pnpm `count` of `null` with `state` `read`: one layout folder could not
  be read; its packages are kept from the baseline (`from_baseline`), the
  other layout folders are read and compared.
- pnpm `state` `not_present`: the global folder does not exist; say, from
  „Not checked”, that a global folder set in the pnpm rc file was not looked
  at, so pnpm may still keep global packages elsewhere.
- yarn or bun `state` `unreadable` (`count` `null`): the global folder or its
  `package.json` could not be read, is not JSON or its `dependencies` is not
  an object; the packages are kept from the baseline. Give the reason from
  „Not checked”, never „not present” or 0.
- yarn or bun `state` `not_present`: the global folder does not exist; say,
  from „Not checked”, that a global folder set in `.yarnrc` (yarn) or
  `bunfig.toml` (bun) was not looked at, so the manager may still keep
  global packages elsewhere.
- cargo or composer `state` `unreadable` (`count` `null`): cargo's
  `.crates.toml` could not be read, is not TOML or its `v1` is not a table;
  composer's `composer.json` or `vendor\composer\installed.json` could not
  be read, is not JSON or has another shape. The packages are kept from the
  baseline. Give the reason from „Not checked”, never „not present” or 0.
- cargo `state` `not_present`: the install root does not exist; say, from
  „Not checked”, that an install root set in cargo's `config.toml` was not
  looked at, so cargo may still keep crates elsewhere.
- composer `state` `not_present`: the Composer home does not exist; say,
  from „Not checked”, that a vendor folder set in `config.json`,
  `COMPOSER_VENDOR_DIR` or `COMPOSER` was not looked at.
- go `state` `unreadable` (`count` `null`): the go bin folder exists but
  could not be listed; the programs are kept from the baseline. Give the
  reason from „Not checked”, never „not present” or 0.
- go `state` `not_present`: the go bin folder (`looked_in`) does not exist:
  no program was installed with `go install` there. Never „go is not
  installed”: the go command itself is not looked for.
- gem `state` `read` with `count` `null`: a gem folder (or a parent folder
  `user`, `xdg`, `ruby`, or the uninstall keys) could not be read; its gems
  are kept from the baseline. Name the part and the reason from „Not
  checked”, never 0 or „none”.
- gem `state` `unreadable`: no gem folder could be read and at least one
  (or the uninstall keys) could not be; the gems are kept from the
  baseline. Give the reason from „Not checked”, never „not present” or 0.
- gem `state` `not_present`: no gem folder exists (`GEM_HOME`, `GEM_PATH`,
  the two user gem folders and every Ruby of the uninstall keys looked at).
  Ruby's default gems (`specifications\default`) are never listed: say so
  from „Not checked” when gems are listed.
- A conda environment with `status` `absent`: the line of
  `environments.txt` names a folder that does not exist; it has no packages
  and is not unreadable.
- A first run (`baseline.status` `none`, comparison `no_baseline`): no
  changes can be given; say that this run is the baseline for the next.
- `baseline.status` `unreadable` or `baseline.saved` `false`: say so with
  the reason; the next run may report changes against an older state.
- Packages or changes cut (`truncated` or `truncated_changes` above 0):
  give the numbers and say that the detail file has them.
- A `stable ids` or `stable ids save` item: the ids of this run may differ
  from those of earlier or later reports; say so in „Not checked”.
