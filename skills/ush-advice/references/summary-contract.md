# Summary contract, ush-advice (schema_version 1)

The ush-advice fields of the summary and the detail file, the shape of the
findings file the model writes, and the ush-advice cases of the shared parts.
The shared contract (files and budget, `sources`, `not_checked`, ids,
baseline, recommendations, the report profile) is in
`<plugin root>/skills/ush-common/references/summary-contract.md`; the report checker reads
the ush-advice rules from `data/report-profile.json`.

The script has no network code. It reads the facts of this machine and
compares them with what the model found online and wrote into the findings
file. It does not check that a finding is true; it checks the file's shape,
whether each address is on a domain of `data/sources.json`, and how each
finding compares with the machine.

## Files and output

One run of `scripts/advice.py` writes to `<data dir>` (the data directory:
`--data-dir`, else `USH_DATA_DIR`, else the plugin data folder (`--default-data-dir`), made
absolute at once; see the shared contract):

- `work/advice-<YYYYmmdd-HHMMSS>.summary.json` - the summary. The same text
  is printed on stdout. The time in the name is UTC.
- `work/advice-<YYYYmmdd-HHMMSS>.detail.json` - the detail file:
  `schema_version`, `skill`, `generated_at`, `sources`, `searches`,
  `machine`, `comparison`, the full lists `updates`, `exploited`,
  `firmware` and `issues` (never truncated), `kev_other`, `query_warnings`,
  `findings` (every finding as written, with `domain` and `listed`), and
  `packages_input`, `packages`, `package_lookups` and `package_counts`
  (never truncated; see "Packages" and "Package lookups").
- `state/ush-advice.json` - the baseline (see "Baseline").
- `state/ush-advice.ids.json` - the stable `p` ids of the packages (the
  shared id map, keyed by the ush-packages item key).

The PowerShell jobs write their results to `work/advice-<stamp>.<job>.json`
(raw captures: never read them). The script changes nothing on the machine
and never runs elevated jobs.

Exit codes: `0` the run finished, also when jobs failed or searches were
not read; `2` a usage error, `data/products.json` or `data/sources.json`
unreadable or of the wrong shape, or a findings file of the wrong shape (the
message names the entry, counted from 0). The data files and the findings
file are checked before any PowerShell runs and before anything is written.

`--detail <id>` prints the item with that id from the newest
`advice-*.detail.json` in `<data dir>/work/` (or from `--detail-file
<path>`, the summary's `detail_file`) and exits 0; an unknown id, or no
detail file, exits 1. It does not start PowerShell. Ids: `u..` updates,
`k..` exploited (`exploited` and then `kev_other`, one numbering), `f..`
firmware, `i..` issues, `w..` findings, `p..` packages.

## Sources

`sources` is a list of `{name, status, reason}`, one per job, in this order:

| Source | What is read | Gives |
|---|---|---|
| `os_version` | `DisplayVersion`, `CurrentBuild`, `UBR`, `EditionID` of `HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion` (not `ProductName`), and the processor architecture (`PROCESSOR_ARCHITEW6432`, else `PROCESSOR_ARCHITECTURE`) | `machine` version fields, `product` |
| `hotfixes` | `HotFixID` of every `Get-HotFix` row; not the computer name, not the install date | `machine.hotfixes` |
| `firmware` | `Manufacturer`, `Model` of `Win32_ComputerSystem`; `SMBIOSBIOSVersion`, `ReleaseDate` (`yyyy-MM-dd`, UTC) of `Win32_BIOS`. Never the serial number, the UUID or the computer name | `machine.firmware` |

A job that fails is `unreadable` and gives `null` in its fields and an item
`job <name>` in `not_checked`. `hotfixes` `empty` is `[]` and no item.
`os_version` `empty` (no row) gives `null` fields and an item; `firmware`
`empty` gives `machine.firmware` `null` as a whole, and an item.

## Top-level fields

Besides the shared fields (`schema_version`, `skill`, `generated_at`,
`sources`, `not_checked`, `summary_file`, `detail_file`, `truncated`):

| Field | Type | Meaning |
|---|---|---|
| `truncated` | int | `issues` items cut from the end of the summary |
| `truncated_exploited` | int | `exploited` items cut from the end of the summary |
| `truncated_packages` | int | `packages` items cut from the end of the summary |
| `truncated_lookups` | int | `package_lookups` items cut from the end of the summary |
| `baseline` | object | the shared baseline object, see "Baseline" |
| `comparison` | object | `{updates, exploited, firmware, issues}`, each `compared`, `no_baseline` or `not_read` |
| `searches` | list or `null` | the state of each search, see "Searches"; `null` without `--findings` |
| `machine` | object | the facts of this machine, see "Machine" |
| `query_warnings` | list or `null` | see "Query warnings"; `null` without `--findings` |
| `kev_other_count` | int or `null` | KEV findings whose CVE is in no update month (they are only in the detail file's `kev_other`); `null` when `exploited` is `null` |
| `updates` | list or `null` | one item per month, newest first; `null` unless the search `release-info` is `read` |
| `exploited` | list or `null` | KEV findings inside the update months; `null` unless `kev`, `msrc` and `release-info` are all `read` |
| `firmware` | list or `null` | firmware findings; `null` unless the search `firmware` is `read` |
| `issues` | list or `null` | known issues; `null` unless the search `release-health` is `read` |
| `packages_input` | object | what was read of the newest ush-packages run, see "Packages" |
| `packages` | list or `null` | the packages of that run, see "Packages"; `null` unless `packages_input.status` is `read` |
| `package_lookups` | list or `null` | `[{manager, name}]`, each manager and name (case ignored) once; `null` when `packages` is |
| `package_counts` | object or `null` | per manager and `all`, see "Package lookups"; `null` without `--findings` or when `packages` is `null` |

A list is `null` (never `[]`) when its search was not read; `[]` is a search
that was read and found nothing. Without `--findings` all four lists,
`searches`, `query_warnings` and `kev_other_count` are `null`, and
`not_checked` has the item `web search` (which also says that no package
was looked up). `packages_input`, `packages` and `package_lookups` do not
depend on `--findings`.

## Packages

The script reads the newest `<data dir>/work/packages-*.detail.json`
written by ush-packages (newest by file name: the UTC stamp in the name
sorts the runs; a normal and an elevated run are both taken). The
baseline of ush-packages is not read: it has no `from_baseline` mark.

`packages_input` is `{status, reason, generated_at, elevated, listed,
skipped, managers}`:

| Field | Meaning |
|---|---|
| `status` | `read`; `none` (ush-packages has not run: no such file); `unreadable` (the file is not a JSON object) |
| `reason` | why it is `none` or `unreadable` (with the exception type), else `null` |
| `generated_at`, `elevated` | of that ush-packages run; `null` unless `read` |
| `listed` | the number of `packages` items; `null` unless `read` |
| `skipped` | `{from_baseline, unreadable, no_version}`: the items left out, per cause, each cause above 0 also a `not_checked` item `packages skipped` with its number; `null` unless `read` |
| `managers` | `{manager: {status, reason}}` for `pip`, `npm`, `pipx`, `uv`, `conda`, `winget` and `vscode`; `null` unless `read` |

`managers` copies the status of each source list from the file's
`sources` (`pip_packages` is `pip`, `npm_packages` is `npm`,
`pipx_packages` is `pipx`, `uv_tools` is `uv`, `conda_packages` is `conda`,
`winget_packages` is `winget`, `vscode_extensions` is `vscode`): `read`,
`empty` (read, nothing there; also a manager that is not present) or
`unreadable`. A source missing from `sources` (an older file), with an
unknown status or without its item list is `unreadable` with that
reason. Each `unreadable` manager gives an item `packages <manager>` in
`not_checked`, and its packages are never counted as 0. Not present is
not told apart from empty: the report says "no packages read", never
"not installed".

The other sources of ush-packages (e.g. `dotnet_tools`, `nuget_packages`,
`psgallery_modules`) are not looked up: when any of them has the status
`read` in `sources`, `not_checked` gets one item `packages of other
managers` with the reason "ush-advice does not look up the ush-packages
sources <names>" (the source names, sorted, joined by `, `). None read: no
such item.

An item is left out when it has `from_baseline` (`from_baseline`), the
status `unreadable` or no name (`unreadable`), or no version
(`no_version`). Every other item is one `packages` item, in the order of
the managers above, then by the ush-packages key:

| Field | Meaning |
|---|---|
| `id` | `p<n>`, stable between runs (keyed by the ush-packages item key) |
| `manager` | one of the managers above |
| `name` | the winget package identifier (`id` of the item), else the item's `name` (for vscode the extension id) |
| `version` | the installed version, as read |

No other field is copied: never a folder, a Python, an environment, a
key or a path. The same name can be listed several times (one per
Python, conda environment, pipx venv or folder), each with its own
version; `package_lookups` names it once.

No file gives `packages_input.status` `none`, an unreadable file
`unreadable`; both give `packages` and `package_lookups` `null` (never
`[]`) and an item `packages` in `not_checked`. A read file with no item
gives `[]`. An id map that could not be read or saved, and items whose
key came twice or was missing, give the shared `stable ids` items.

## Machine

| Field | Meaning |
|---|---|
| `display_version` | e.g. `25H2`, or `null` |
| `build` | `CurrentBuild` as text, e.g. `"26200"`, or `null` |
| `ubr` | `UBR` as an int, or `null` |
| `edition_id` | e.g. `Core`, or `null` |
| `architecture` | e.g. `AMD64`, or `null` |
| `product` | the MSRC product name from `data/products.json` for the key of `display_version` and `architecture` joined by a vertical bar, or `null` |
| `product_reason` | why `product` is `null` (a part not read, or the key not in the map), else `null` |
| `hotfixes` | sorted upper-case update ids (`KB...`), `[]` when none, `null` when not read |
| `firmware` | `{manufacturer, model, bios_version, bios_date}` (each may be `null`), or `null` when not read |

An `os_version` or `firmware` row with an empty field gives an item
`os_version fields` or `firmware fields` naming it; `hotfixes` rows without
an id are left out with an item `hotfixes rows`.

## The findings file

`--findings <path>` reads `{"searches": [...], "findings": [...]}`, exactly
these two keys, both lists. The model writes it to
`<data dir>\work\advice-findings-<YYYYmmdd-HHMMSS>.json`.

Each `searches` entry has exactly `id`, `status` and `reason`:

- `id`: `release-info`, `msrc`, `kev`, `release-health`, `firmware` or `packages`, each at most once;
- `status`: `read`, `partial` (a cut or incomplete document) or
  `unreadable` (the fetch or search failed);
- `reason`: text or `null`; required for `partial` and `unreadable`.

Each `findings` entry has the common fields and the fields of its `kind`,
and no others:

| Field | Shape |
|---|---|
| `kind` | `update`, `exploited`, `firmware`, `issue`, `fault` or `package` |
| `url` | an `https://` address with a host name |
| `title` | non-empty text |
| `query` | the WebSearch query as text, or `null` for a WebFetch |
| `published` | `yyyy-MM-dd` or `null` |

| Kind | Fields |
|---|---|
| `update` | `month` (`yyyy-MM`), `kb` (`KB` and digits), `fixed_build` (`10.0.<build>.<UBR>` as in CVRF, or `<build>.<UBR>` as the "OS Build" of a KB page; nothing else), `release_type` (`security` or `preview`), `cves` (a list of `{cve, severity}`: `CVE-yyyy-n` and text or `null`; or `null` for a row of the `release-info` table, which gives no CVEs) |
| `exploited` | `cve`, `vendor`, `product` (texts), `date_added` (a date), `due_date` (a date or `null`), `ransomware` (text or `null`) |
| `firmware` | `manufacturer`, `model`, `version` (texts), `release_date` (a date or `null`) |
| `issue` | the common fields only |
| `fault` | `fault` (the public fault text, e.g. `CM_PROB_FAILED_POST_START`), `source_item` (the skill and item id that found it, e.g. `ush-health h3`), `advice` (what the page says to do, in the user's language) (texts), `fix` (`available`: the page gives a fix that works today; `none_today`: the page says there is no fix yet; `unknown`: the page does not say) |
| `package` | `manager` (`pip`, `npm`, `pipx`, `uv`, `conda`, `winget` or `vscode`), `package` (the name exactly as in `package_lookups`), `latest_version` (texts) for `pip`, `npm`, `pipx`, `uv` and `conda`: for `pip`, `pipx` and `uv` `info.version` of the PyPI JSON API answer, for `npm` and `conda` the version the registry page names as the latest release, as written there; for `winget` and `vscode` `registry_file` instead (the bare name `advice-registry-<YYYYmmdd-HHMMSS>-<n>.json` of the saved registry answer in `<data dir>/work/`), never `latest_version` (see "Registry files") |

Any other shape, an unknown `kind`, a `fixed_build` of another form, a
`fix` other than `available`, `none_today` or `unknown`, or a `manager`
outside the list exits 2 with the entry's number. So does a `winget` or
`vscode` finding with `latest_version` or without `registry_file`, and
a finding of another manager with `registry_file`; the message names the
field.

`fault` findings belong to no search and fill no list of the summary: they
are only in the detail file's `findings` (ids `w..`, fetched with
`--detail`). A fault lookup that does none of the six searches leaves
them out of `searches`, so each is `missing`, with an item `search <id>` in
`not_checked` for each, `search packages` included.

## Searches

`searches` has six items `{name, status, reason}`, in the order
`release-info`, `msrc`, `kev`, `release-health`, `firmware`, `packages`. `status` is the one from the file, or
`missing` when the file has no entry for it. A search that is not `read`
gives a `null` list and an item `search <id>` in `not_checked`; its findings
stay only in the detail file's `findings`. `packages` fills no list: a
`packages` search that is not `read` (often `partial`, when only some
packages were looked up) gives the item `search packages` too, but its
`package` findings are still matched (see "Package lookups").

| Search | List |
|---|---|
| `release-info` | `updates` (months, KBs, fixed builds) |
| `msrc` | no list of its own: the CVE counts of the months (`cve_count`, `critical_count`), and `exploited` together with `kev` |
| `kev` | `exploited` (also needs `msrc` and `release-info`) |
| `release-health` | `issues` |
| `firmware` | `firmware` |
| `packages` | no list of its own: `checked`, `finding_id`, `latest_version` and `newer_available` on the `packages` items, and `package_counts` |

`kev` `read` with `msrc` or `release-info` not `read` gives `exploited`
`null` and an item `exploited`: there is no CVE list of the months (`msrc`
not read) or no update months (`release-info` not read) to put the KEV
findings in.

## Findings (detail file)

Every finding of the file, in its order, with the id `w<n>`, its fields
(KB and CVE in upper case, texts stripped), `domain` (the host of `url`)
and `listed`: `true` when `domain` equals a domain of `data/sources.json`
or is a subdomain of one. For a `firmware` finding the domains of the
`firmware_domains` entries whose `manufacturer_prefix` starts the
manufacturer of this machine count too. For a `package` finding only the
`package_domains` entry of its `manager` counts (`pypi.org` for `pip`,
`pipx` and `uv`, the npm registry for `npm`, `anaconda.org` for `conda`,
`github.com` for `winget`, the Visual Studio Marketplace for `vscode`);
the general domains do not.

## Package lookups

With `--findings` and a package list, each `packages` item gets
`checked`: `true` when a `package` finding has its `manager` and its
`name` (case ignored), else `false`. A checked item also gets:

| Field | Meaning |
|---|---|
| `finding_id` | the `w..` id of that finding |
| `latest_version` | the finding's `latest_version` |
| `newer_available` | `true` when `latest_version` is greater than `version`, `false` when it is not, `null` when either is not digits separated by dots (a pre-release tag, an epoch, a local version, a `v` prefix or letters): never guessed |

The versions are compared part by part as numbers, the shorter padded
with `0` parts (`1.2` equals `1.2.0`). The same name listed several times
(one per Python or folder) is matched by each item, each compared with
its own `version`. A second finding for the same manager and name is not
used (an item `package finding <id>` in `not_checked`, naming the first);
a finding that matches no listed package gives an item `package finding
<id>` too. Neither leaves `findings`.

`package_counts` is `{manager: {listed, checked, not_checked, newer,
not_comparable}}` for the seven managers, and `all`: `listed` the items of
that manager, `checked` and `not_checked` those with `checked` `true` and
`false`, `newer` those with `newer_available` `true`, `not_comparable`
those with `null`. A manager whose source is `unreadable` has all five
`null` (never 0); `all` sums the other managers, and an item `package_counts
all` in `not_checked` names the ones it leaves out. Without `--findings`
the items have none of these fields and `package_counts` is `null`.

## Registry files

A `winget` or `vscode` finding names in `registry_file` the registry's
answer the model saved; the script reads it: `advice.py` opens it offline, after the
findings are compared and before the packages are matched, and gives the
finding (detail file) `latest_version` and `registry`:

| Field | Meaning |
|---|---|
| `file` | the `registry_file` |
| `status` | `read`, or `unreadable` when the file gives no version |
| `reason` | `null` when `read`, else the cause |
| `versions` | the number of candidate versions (distinct, digits separated by dots); `null` when `unreadable` |
| `not_numeric` | the number of versions left out because they are not digits separated by dots; `null` when `unreadable` |
| `pre_release` | the number of `vscode` versions left out as pre-release; `null` for `winget` and when `unreadable` |

- The file is read only when `registry_file` is a bare name matching
  `advice-registry-[0-9A-Za-z-]+\.json` of an existing file in
  `<data dir>/work/`; a path, another name or a missing file is `unreadable`.
  So is a file that is not JSON or not of the shape below.
- **winget** (the git trees answer of `microsoft/winget-pkgs`,
  `?recursive=1`): an object with a list `tree` and `truncated` `false`; a
  cut answer (`truncated` `true`) is `unreadable`. A version folder is a
  `tree` entry of type `tree` with no `/` in `path` that holds a blob
  `<path>/<package>.yaml` (case ignored); a folder of a sub-package (only
  deeper paths) is not one. No version folder: the answer does not name the
  package, `unreadable`.
- **vscode** (the Marketplace `extensionquery` answer):
  `results[0].extensions` must hold exactly one extension whose
  `publisher.publisherName` `.` `extensionName` equals `package` (case
  ignored); none or several is `unreadable`. A version with the property
  `Microsoft.VisualStudio.Code.PreRelease` = `true` is counted in
  `pre_release` and never chosen. A version listed once per target platform
  is one version.
- `latest_version` is the highest candidate compared part by part as numbers
  (never the order of the answer, never text order). No candidate (only
  pre-release or non-numeric versions) is `unreadable`.
- An `unreadable` file gives `latest_version` `null`, `versions`,
  `not_numeric` and `pre_release` `null`, and an item `package finding <id>`
  in `not_checked` with the reason. Its package stays `checked` `false`: it
  is never counted as `newer` or compared.

## Updates items

One per `month` of the `update` findings, newest first:

| Field | Meaning |
|---|---|
| `id` | `u<n>` |
| `month` | `yyyy-MM` |
| `kbs` | the month's KBs, sorted |
| `fixed_builds` | the month's fixed builds as `<build>.<UBR>`, sorted (security and preview) |
| `cve_count` | the distinct CVEs recorded in the month's findings (what was written down, not what the month fixed); `null` when `msrc` is not `read` or no finding of the month has a `cves` list, and with `msrc` `read` such months are named in an item `updates cve_count` |
| `critical_count` | those of them with a severity `Critical` in any finding; `null` when `cve_count` is |
| `listed` | `true` only when every finding of the month is listed |
| `kb_installed` | the `kbs` that are in `machine.hotfixes`; `null` when `hotfixes` is `null` (item `updates kb_installed`). Information only: `Get-HotFix` does not see every package |
| `applied` | `true`, `false` or `null`, see below |
| `applied_reason` | why `applied` is `null`, else `null` |
| `new` | see "Baseline" |

`applied` takes only the `security` findings of the month (a `preview`
release is optional). A fixed build of another build number than
`machine.build` is left out. The machine's (build, UBR) at or above every
remaining fixed build gives `true`, below every one `false`, in between
`null` ("mixed"). No security fixed build ("no security release"), none for
this build ("build mismatch") or `build` or `ubr` not read gives `null` and
an item `updates applied` in `not_checked`; never `false`.

## Exploited items

KEV findings, one per CVE (a repeated CVE keeps its first finding), whose
CVE is in the `cves` of some update finding:

| Field | Meaning |
|---|---|
| `id` | `k<n>` |
| `cve`, `vendor`, `product`, `date_added`, `due_date`, `ransomware` | from the finding |
| `url`, `listed` | from the finding |
| `in_updates` | `true` here |
| `month` | the earliest month whose findings name the CVE |
| `applied` | `true` when any such month has `applied` `true` (updates are cumulative), else the `applied` of the earliest month |
| `new` | see "Baseline" |

A KEV finding whose CVE is in no month goes to the detail file's
`kev_other` with the same fields (`in_updates` `false`, `month` and
`applied` `null`), its id continuing the `k` numbering after `exploited`;
the summary gives only `kev_other_count`. The script never guesses the
product from its name.

## Firmware items

One per manufacturer, model and version (a repeat keeps its first finding):

| Field | Meaning |
|---|---|
| `id` | `f<n>` |
| `manufacturer`, `model`, `version`, `release_date`, `url`, `listed` | from the finding |
| `model_matches` | manufacturer and model equal those of `machine.firmware`, ignoring case; `null` when they were not read |
| `same_version` | the whole `version`, or a part of it (split at characters outside `[0-9A-Za-z.]`) that holds a digit and either a dot or at least five characters, equals (ignoring case and a leading `v`) the whole `bios_version`, one of its parts, or the last dotted part of one; a shorter part such as a family code (`T70`) or a piece of a date (`20`) never matches alone, unless it is the only part that holds a digit (`BIOS 312`); `null` when `bios_version` was not read |
| `newer` | `false` when `same_version`; else `release_date` > `bios_date`; `null` when `model_matches` is not `true`, a date is missing or the version was not read |
| `new` | see "Baseline" |

Version texts are never compared as numbers.

## Issues items

One per `url` and `title` of the `issue` findings (one release
health page lists several issues; a repeat keeps its first finding): `id` (`i<n>`), `title`,
`published`, `url`, `listed`, `new`.

## Query warnings

`query_warnings` is a list of `{finding_id, reason}`, one per finding and
reason, never with the query itself. A fact is also found after one `v`
(`v1.54`) when no letter or digit stands before that `v`:

- `build`: the `query` or `url` holds `<build>.<UBR>` or
  `10.0.<build>.<UBR>` of this machine as a whole token, or the `query`
  holds `<build>-<UBR>`, or the `url` holds `<build>-<UBR>` once the KB
  page names are cut out of its path (only the path, before `?` or `#`).
  The exception holds only in a KB page name on support.microsoft.com: the
  page names are cut only when the url's authority is exactly
  `support.microsoft.com` (no user info, no port); a url on any other host
  is searched whole. A KB page name is:
  the KB (with `KB` or digits only) of an `update` finding or of
  `machine.hotfixes`, then `-` or `/`, one or more words that each hold a
  letter and end in `-` (`os-build-`, `os-builds-`, or the translated words
  of a localized page), then a five-digit build with its UBR, and at most
  one more after one word: `<KB>-os-build-<build>-<UBR>`,
  `<KB>/os-build-<build>-<UBR>`,
  `<KB>-os-builds-<build>-<UBR>-and-<build2>-<UBR2>`,
  `<KB>-kompilacja-systemu-operacyjnego-<build>-<UBR>`: a KB page names the
  builds of its KB that way;
- `bios_version`: the `query` or `url` holds the whole version of the BIOS
  of this machine, or one of its parts, as a whole token, ignoring case;
  the whole version and each part count only with at least four characters
  and a digit (`1.0` or `324` alone gives no warning);
- `kb`: the `query` holds a KB of `machine.hotfixes` that is the `kb` of no
  `update` finding;
- `device_id`: the `query` or `url` holds a device instance id shape, of a
  finding of any kind (`%5C`, `%23`, `%26`, `%7B` and `%7D` read as the
  characters they encode): a `VID_`, `PID_` or `VEN_` member right after
  `\` or `#` followed, after the next `\` or `#`, by an instance part
  (`USB\VID_<vid>&PID_<pid>\<instance>`, `...#VID_<vid>&PID_<pid>#<instance>#...`),
  or a `{GUID}` in braces followed, after the next `\` or `#`, by an
  instance part holding `&` (`BTHENUM\{<guid>}_LOCALMFG&<n>\<instance>`).
  A hardware id without the instance part (`USB\VID_<vid>&PID_<pid>`), a
  bare GUID in a page path or a class key (`{<guid>}\0001`) gives no
  warning. The warning never carries the id;
- `path`: the `query`, or the `url` with its scheme cut off, holds a local
  path: a drive letter with `:` and `\` or `/` (`%3A` and `%5C` read as
  the characters they encode) with no letter or digit before it, a
  `Users` folder between two separators, or `%USERPROFILE%`;
- `account`: the `query` or `url` holds the value of `USERNAME`,
  `COMPUTERNAME` or `USERDOMAIN` of the environment as a whole token,
  ignoring case; a value counts only with at least three characters. The
  warning never carries the value.

The `build`, `bios_version`, `kb`, `path` and `account` warnings apply to
`fault` and `package` findings as to any other.

Each item also gives an item `query warning <finding_id>` in
`not_checked`. `[]` means no warning.

## Budget

The summary stays within 35 000 characters. `packages` is cut from its
end first, together with `package_lookups` (the same number of items is
kept of each); only when the summary without any package is still too
long is `issues` cut from its end, and only when it is still too long
without any issue is `exploited` cut from its end. `truncated_packages`,
`truncated_lookups`, `truncated` and `truncated_exploited` count the items
cut, and `not_checked` gets an item `<list> cut from the summary` for each
cut list. The detail file has every item.

## Baseline

`state/ush-advice.json`, a normal (non-elevated) baseline only. Sources and
keys:

| Source | Key |
|---|---|
| `updates` | `month` |
| `exploited` | `cve` (of `exploited` and `kev_other`) |
| `firmware` | `manufacturer`, `model` and `version` joined by a vertical bar, in lower case |
| `issues` | `url` and `title` (case ignored) |

A saved `issues` source keyed by `url` alone (an older baseline) is dropped: issues
are `no_baseline` for that run, so no issue comes back as new.

Every item has `new`: `null` unless its list's `comparison` is `compared`,
then `true` for a key not in the baseline and `false` otherwise. The saved
baseline holds the union of the keys of every run, so a key seen once is
never `new` again, also after a run that did not find it. A list that is
`null` (`comparison` `not_read`) keeps its saved keys. A run in which no
list could be built (no search read, or only `kev`, only `msrc`, or both read, since
`exploited` also needs a read `release-info`) does not write the baseline: `baseline.saved` is `false`
and `baseline.reason` says so, with no `not_checked` item. An unreadable
baseline (item `baseline`) or a failed save (item `baseline save`) is
reported as in the shared contract. After an unreadable baseline the new
baseline holds only the keys of this run, and a copy of the old file stays
next to it (`ush-advice.unreadable-<UTC stamp>.json`); keys seen only before it
come back as `new` `true` in a later run, since the lost file cannot say
what was seen.
