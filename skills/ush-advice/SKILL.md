---
name: ush-advice
description: Check this Windows machine against what Microsoft, CISA and the hardware manufacturer publish - whether the latest monthly security update is installed (by build and UBR), whether known exploited vulnerabilities fixed in those updates are patched here, whether the manufacturer offers a newer BIOS, which known issues Windows release health lists, and whether the public registry of a package manager offers a newer version of a package ush-packages listed - and what is new since the last check. Use when the user asks whether Windows is up to date, whether the machine is patched against exploited vulnerabilities, whether there is a newer BIOS, what known problems the current Windows version has, or whether installed pip, npm, pipx, uv, conda or winget packages or VS Code extensions have newer versions. The only ush skill that goes online, and only the model does; a script reads the machine facts and compares the model's findings with them; read-only, it installs nothing.
---

# ush-advice

A script reads the facts of this machine without any network: the Windows
version, build and UBR, edition, architecture, the MSRC product name, the
installed update ids, and the manufacturer, model, version and date of the
BIOS. You then fetch the sources of `data/sources.json` and search the web
with general queries, write what you found into a findings file, and run the
script again with `--findings`. It checks the file's shape, marks every
finding as from a listed source or not, compares the findings with the
machine (is the month's update applied, is an exploited vulnerability fixed
here, is there a newer BIOS) and remembers what it saw before. You judge and
write a Markdown report; the user decides what to act on.

## Plugin paths

- Plugin root: `${CLAUDE_PLUGIN_ROOT}`
- Data folder: `${CLAUDE_PLUGIN_DATA}`

The references write these two folders as `<plugin root>` and
`<plugin data>`: fill them in from the two lines above. A block for the user
starts with `Set-Location "<absolute plugin root>"`, the plugin root above.

If writing a file to the data folder is refused (a hook or a permission
rule blocks the Write or Edit tool), stop there. Never change a settings file
yourself. Tell the user that nothing was saved and why, and give them one
line to type in this session, without quotes: `/add-dir <data folder>`, the
absolute data folder written with forward slashes. It allows the folder for
this session only, with no settings file edit. To allow it for good, they can
add the same forward-slash path to `permissions.additionalDirectories` in
their user settings `~/.claude/settings.json` (never in a project's `.claude`
folder); that applies from the next session, so after only that change the
skill is run again in a new session. Write the file again with the same tool
only after the user says they ran `/add-dir`. If it is refused again, stop the
skill and tell the user that nothing was saved and why. Never write the file
another way (a shell command, another folder).

## When to use

- The user asks whether Windows is up to date, or whether the latest
  security update is installed.
- The user asks whether the machine is patched against vulnerabilities that
  are exploited in the wild.
- The user asks whether the manufacturer has a newer BIOS for this machine.
- The user asks what known issues the installed Windows version has, or
  what is new in advice since the last check.
- The user asks whether the packages ush-packages listed (pip, npm, pipx,
  uv, conda, winget, VS Code extensions) have newer versions in their
  public registries.
- Another ush skill found a fault the machine cannot explain offline (a
  device problem code, a crash code of a process) and the user asks to look
  it up online ("sprawdz w sieci"): see "Fault lookup" under Steps.

Not for: installing updates or a BIOS, running Windows Update, Office, Edge,
.NET or drivers, the update history and failures of this machine
(`ush-health`), settings (`ush-settings`), installed programs
(`ush-inventory`). Say so if the user asks for these.

## Rules

- **Only you go online, never the script.** Use WebFetch on the addresses
  of `data/sources.json` (`release-info`, `msrc`, `kev`, `release-health`)
  and WebSearch for
  the rest (the BIOS page of the manufacturer, a KB page). The one
  exception is the pip, pipx, uv, winget and vscode package lookup, sent
  with `Invoke-RestMethod` (next rules). No upload, no online tool that takes a
  file; a query holds only the facts that the query rule below allows,
  and the one thing read from this machine beyond them is the package
  names of the package lookups (never their installed version).
- **A winget or vscode package lookup uses `Invoke-RestMethod`** (built
  into PowerShell, no dependency), only to the `package_domains` addresses
  of that manager, with the two requests of the `packages` step. Its answer
  is saved with `-OutFile` into
  `<data dir>\work\advice-registry-<YYYYmmdd-HHMMSS>-<n>.json` (the UTC
  stamp of this run's findings file, `<n>` counting from 1), so a file of
  an earlier run is never taken for today's answer. The script reads the
  `advice-registry` file, so you need not open it (see "Registry files" in
  `references/summary-contract.md`).
- **A pip, pipx or uv package lookup uses `Invoke-RestMethod`** too: one
  plain GET per package to the PyPI JSON API address of the `packages`
  step, with the name exactly as in `package_lookups`, never a version.
  Send it as it is: no browser impersonation, no other way past a bot
  check. Read only `info.version` of the answer (e.g. a loop that prints
  `<name> <info.version>` per package), never the whole answer into the
  chat, and write it as the finding's `latest_version`. In such a loop
  each request runs in its own `try` with `-ErrorAction Stop` and its own
  fresh variable, and a failure prints `<name> FAILED <error>`, so an
  answer is never carried over to the next package. A request that
  fails (an error, a 404) gives no finding: the package stays not checked,
  and `packages` is `partial`, with the reason naming the failed packages
  and why.
- **A winget id without a `.` is a Microsoft Store product id** of the
  `msstore` catalog and stays not checked, never sent to
  `microsoft/winget-pkgs`, which has no folder for it. The `packages`
  reason counts these ids apart from the failed lookups.
- **A query holds only facts shared by every such machine**: `Windows 11`,
  the version (`25H2`), the architecture (`x64`), the month (`2026-09`);
  for firmware also the manufacturer and the model from
  `machine.firmware`; for a fault lookup also the public fault text (the
  problem code or status, the process or component name); for a package
  lookup also the package name exactly as in `package_lookups` (never its
  version).
- **A query or a fetched address never holds** the build with its UBR
  (`26200.6899`, also written `26200-6899`) that you put there yourself, a KB number read from this machine, the BIOS version, the
  serial number, a device instance id (`USB\VID_...&PID_...\<instance>`),
  the computer name, the account name or a local path. The script reads no
  serial number, so this rule is yours to keep; it warns about a local
  path (`path`) and the account, computer or domain name (`account`), but
  that warning is a backstop, not permission.
- **A package lookup is one exact-name lookup in its manager's registry.**
  For each `package_lookups` item, look its `name` up exactly as listed in
  the public registry of its `manager` (`package_domains` in
  `data/sources.json`: PyPI for pip, pipx and uv, the npm registry for npm,
  anaconda.org for conda, the `microsoft/winget-pkgs` manifests on
  github.com for winget, the Visual Studio Marketplace for vscode), never
  with a general web search. The installed version never goes into a query
  or a fetched address: it never leaves the machine, and the script
  compares it.
- **The `packages` search may be `partial`.** Every package is listed and
  none has to be looked up; when only some were, `packages` is `partial`
  with the reason (which managers or how many were looked up). The
  findings of a `partial` search are still used, and the packages without
  a finding are counted as not checked in `package_counts`.
- **A winget or vscode request that fails** (an error, a 404 because the id
  has no manifest folder, a GitHub limit message) gives no file and no
  finding: the package stays not checked, and `packages` is `partial`, with
  the reason naming how many lookups failed and why. Never guess a version
  from another source.
- **Not defended against: a private package name.** A package built or
  installed from a local folder (a private pip project, a private npm
  package) has a name its owner chose, and its exact name is still sent to
  the public registry in a lookup; its version never is. When the user names
  a package as private, do not look it up; `packages` is then `partial`.
- **Public ids taken from a fetched source may be used.** A KB or CVE you
  read in an MSRC document, the `release-info` table or a KB page may go
  into a query or an address; a KB that you know only from
  `machine.hotfixes` may not. The script warns about a KB of this machine
  in a query unless it is the `kb` of an `update` finding, so put into a
  query only a KB that is the `kb` of one of your `update` findings; never
  record a finding only to use its KB in a query.
- **An address taken from a fetched source may be fetched as it is**: a
  link from the `release-info` table, the MSRC document or a search result,
  even when the name of a KB page holds the build of that KB
  (`...-kb5099901-os-build-26200-6899-...`). The script gives no `build`
  warning for the hyphen form only in a KB page name on support.microsoft.com,
  in the path of an address whose host is exactly `support.microsoft.com`
  (any other host is searched whole and warns), that joins the KB of an `update` finding or a KB of
  `machine.hotfixes` (OOB and hotpatch items too) to its builds
  (`kb5099901-os-build-26200-6899`,
  `kb5099901-os-builds-26200-6899-and-26100-6899`, or the translated words
  of a localized page, `kb5099901-kompilacja-systemu-operacyjnego-26200-6899`);
  a search address with a
  KB and the build, or the build again elsewhere in the address, still
  warns. That silence is no permission: the KB in the address still comes
  from a fetched source, and a KB that you know only from
  `machine.hotfixes` may not go into an address.
- **Every finding goes into the `--findings` file.** A finding that is not
  in the file does not go into the report, not even as a remark.
- **A finding from outside the list is unverified.** The script marks it
  `listed: false`; the report puts it in the "Unverified" section (in a
  Polish report "Niezweryfikowane", not to be confused with "Nie sprawdzono"),
  never as a fact.
- **A search that failed or returned a cut document is never `read`.** In
  `searches` it has the status `unreadable` (with the error) or `partial`
  (with what was cut), so its list is `null`, never `[]`.
- **kev is checked only for the CVEs of your `update` findings**, one
  question per CVE about the KEV catalogue (it is too large to read whole).
  A CVE has an answer only when the fetch says it is listed, or says it is
  not listed in a document it read to the end. "Not listed" from a cut or
  summarised document, or a fetch that cannot say whether it saw the whole
  feed, is no answer. `kev` is `read` only when every one of those CVEs got
  an answer; otherwise it is `partial`.
- **release-info is `read` only when the release history table of
  `machine.display_version` was read to the end.** When
  `machine.display_version` is `null`, record no `update` finding from it
  and give `release-info` the status `unreadable` with the reason.
- **msrc is `read` only when the whole document was read**: WebFetch
  returned the month's MSRC (CVRF) document whole, neither cut nor
  summarised (it says so, and the last entry of its `Vulnerability` list is
  there), and you collected the CVEs for `machine.product` from every entry.
  The document gives no CVE count per product, so a count you make yourself
  proves nothing on its own. Otherwise it is `partial`.
  Today the month's CVRF document is larger than the WebFetch limit: when
  WebFetch fails on it, `msrc` is `unreadable` with that error; when it
  returns the document cut or summarised, `msrc` is `partial`. When `machine.product` is
  `null` there is no product to count for: record no `update` finding from
  the MSRC document and give `msrc` the status `unreadable` with
  `product_reason` as its reason. Unless `msrc` is `read`, record no
  `update` finding from the MSRC document at all: its months, KBs and
  builds come only from `release-info`.
- **Read only the summary JSON.** Never open the raw captures in
  `<data dir>/work/`. Single items come from `--detail <id>`.
- **The data directory.** `<data dir>` below is where the script writes:
  `--data-dir` when given, else `USH_DATA_DIR` (an absolute path), else
  the plugin data folder (`--default-data-dir`). Take its absolute value from the summary's
  `summary_file` (the directory above `work/`). In the report text outside
  code blocks write it as `&lt;data dir>` in plain text, never the expanded
  path: it contains the account name (`references/report-format.md`).
- **Every number in the report comes from the JSON**: from the summary, or
  from a detail item you fetched with `--detail` and named in the report's
  `<!-- ush:detail ... -->` line. A number you read on a web page reaches
  the report only through the findings file and the script's summary. The
  digits of a `title`, `url` or `query` back no number.
- **`applied` is decided by the build, not by the KB list.** `Get-HotFix`
  does not see every package, so `kb_installed` is information only.
  `applied` `null` is "not known", never "missing".
- **`newer` comes from the version first, then the date.** A BIOS with
  `newer` `null` is "not known"; never compare BIOS versions yourself.
- **Every recommendation carries** `weight`, `kind`, `risk`, `evidence`,
  `permissions` and `rollback`, as defined in the shared contract
  `${CLAUDE_PLUGIN_ROOT}/skills/ush-common/references/summary-contract.md` ("Recommendations").
  The skill never installs anything: the user does, and you read the state
  back with a new run.
- **Empty is not unreadable.** A `null` list, a search not `read`, a job
  `unreadable`, a `query_warnings` item, a comparison `not_read` or
  `no_baseline`, or `truncated` > 0 must be reported as such (see the
  degradation cases in `references/report-format.md`), never as "none" or
  "up to date".

## Steps

1. From the project root run, in a normal (non-elevated) shell, without
   flags:

   ```
   python -B "${CLAUDE_PLUGIN_ROOT}/skills/ush-advice/scripts/advice.py" --default-data-dir "${CLAUDE_PLUGIN_DATA}"
   ```

   It prints the summary JSON on stdout (the field meanings are in
   `references/summary-contract.md`). Note `machine.display_version`,
   `machine.architecture`, `machine.product` and `machine.firmware`
   (manufacturer and model); these are what your queries may use.

2. Fetch and search, following the rules above:
   - `release-info`: WebFetch the `url` of the source `release-info` in
     `data/sources.json` and find the release history table of
     `machine.display_version`. For each month you record (at least the
     newest month with a `B` row), write one `update` finding per `B` or
     `D` row of that month: `month` from the update type column, `B` ->
     `release_type` `security`, `D` -> `preview`, `kb`, the "Build" column
     as `fixed_build`, `cves` `null` and the page as `url`. Skip OOB rows
     and the hotpatch calendar table; take rows only from the table of
     `machine.display_version`.
   - `msrc`: WebFetch the `url` of the source `msrc` in `data/sources.json`, then the
     CVRF document of each month you check (the latest month at least).
     First check that the whole document was read and collect the CVEs it
     lists for `machine.product`; that sets the status of `msrc` (see the
     rules). Only when `msrc` is `read`, record for
     `machine.product` the KB, the fixed build, the release type and the CVEs
     with their severity as `update` findings; otherwise record nothing from
     the document, only the status of `msrc` with its reason. Skip hotpatch
     and out-of-band KBs, as in the `release-info` step.
   - `kev`: when no `update` finding has a CVE, do not ask; give `kev` the
     status `unreadable` with the reason "no `update` finding has a CVE".
     Otherwise, for each CVE of your `update` findings, ask the KEV catalogue
     address of `data/sources.json` whether it lists that CVE and whether
     the document it read was complete; record each listed one. A "not
     listed" from a document that was not read to the end makes `kev`
     `partial` (see the rules).
   - `release-health`: WebFetch the release health address and find the
     known issues of `machine.display_version`.
   - `firmware`: WebSearch for the BIOS page of the manufacturer and the
     model (no version, no serial number) and record the newest BIOS it
     offers. In the finding, `manufacturer` and `model` are copied exactly
     from `machine.firmware`, and a marketing name from the page goes only
     into `title`; `version` is the version alone as the page writes it
     (`312`, `F.21`), without words such as "BIOS" or "Version" and
     without a date.
   - `packages`: when `packages` is not `null`, look up the items of
     `package_lookups` (see the rules): one exact-name lookup per package
     in its manager's registry, the installed version never in the query
     or the address. Write one `package` finding per package you looked up:
     `manager` and `package` copied word for word from the
     `package_lookups` item (never the name the registry page shows: PyPI
     shows `typing-extensions` for an installed `typing_extensions`),
     and the page as `url`. For npm and conda, `latest_version` is the
     version the registry page names as the latest release, as written
     there.
     - pip, pipx and uv: `Invoke-RestMethod -Uri 'https://pypi.org/pypi/<name>/json'`
       (see the rules), `<name>` exactly as in `package_lookups`;
       `latest_version` is `info.version` of the answer, as written there,
       and `url` is that request address.

     For winget and vscode, pick the findings
     file's UTC stamp now and save each answer with `Invoke-RestMethod`
     into `<data dir>\work\advice-registry-<YYYYmmdd-HHMMSS>-<n>.json`
     (see the rules); each request carries the package name exactly as in
     `package_lookups` and nothing else from this machine:
     - winget: `GET https://api.github.com/repos/microsoft/winget-pkgs/git/trees/master:manifests/<first letter of the id, lower case>/<id with every . replaced by />?recursive=1`,
       sent as `Invoke-RestMethod -Uri '<address>' -OutFile '<file>'`.
     - vscode: `Invoke-RestMethod -Method Post -Uri https://marketplace.visualstudio.com/_apis/public/gallery/extensionquery -Headers @{Accept='application/json;api-version=3.0-preview.1'} -ContentType 'application/json' -Body '{"filters":[{"criteria":[{"filterType":7,"value":"<publisher>.<name>"}]}],"flags":17}' -OutFile '<file>'`.
     - The winget or vscode finding has `manager`, `package`,
       `registry_file` (the bare file name) and as `url` the request
       address. You never write `latest_version` for winget and vscode, and
       never pick or copy a version from any page: the script reads the
       file (see "Registry files" in `references/summary-contract.md`).

     When `packages` is `null`, give `packages` the status `unreadable`
     with `packages_input.reason`.

3. Write what you found to
   `<data dir>\work\advice-findings-<YYYYmmdd-HHMMSS>.json` (UTC time; when
   step 2 saved `advice-registry` files, the same stamp as theirs), in
   the shape of "The findings file" in `references/summary-contract.md`:
   one entry in `searches` for each of the six searches `release-info`,
   `msrc`, `kev`, `release-health`, `firmware` and `packages`,
   with the status `read`, `partial` (a cut document, with what
   was cut as the reason) or `unreadable` (with the error as the reason),
   and every finding in `findings`.

4. Run the script again with the file:

   ```
   python -B "${CLAUDE_PLUGIN_ROOT}/skills/ush-advice/scripts/advice.py" --data-dir "<absolute data dir>" --findings "<absolute path of the findings file>"
   ```

   `<absolute data dir>` is the one of step 1 (the directory above `work/`
   in its `summary_file`), so both runs use the same baseline.

   Exit 2 names the entry of the file that has the wrong shape: correct the
   file and run again. Check `query_warnings`: an item means a query or an
   address held a fact of this machine (`path` a local path, `account` the
   account, computer or domain name); tell the user which finding and why,
   and keep that fact out of every later query.

   For an item you need in full (a finding's query, a KEV entry outside the
   update months, an item cut from the summary), fetch it:

   ```
   python -B "${CLAUDE_PLUGIN_ROOT}/skills/ush-advice/scripts/advice.py" --default-data-dir "${CLAUDE_PLUGIN_DATA}" --detail <id> --detail-file <detail_file>
   ```

   Ids: `u..` months, `k..` exploited vulnerabilities (also those outside
   the update months, in `kev_other`), `f..` firmware, `i..` known issues,
   `w..` the findings as written, `p..` packages. Remember every id you fetched and used.

5. Before writing, list `<data dir>/plans/` (not `done/`): its open repair plans,
   by file name, are part 3 of the report's summary section (rule 15 "Summary
   first" of `${CLAUDE_PLUGIN_ROOT}/skills/ush-common/references/report-style.md`).
   This skill writes no plans of its own, so it reads nothing back. If
   `plans/` cannot be listed, say so in part 3, give the reason under "Not
   checked", and never write "nic" there. A missing `plans/` folder is read
   and empty: "nic".
   Write the report in the language the user addressed you in, following
   `references/report-format.md`, and save it as
   `<data dir>/reports/advice-<YYYY-MM-DD-HHMM>.md` (local time of the run).
   The first line is `<!-- ush:summary <summary_file> -->` with the absolute
   `summary_file` path from the summary of step 4. Then run:

   ```
   python -B "${CLAUDE_PLUGIN_ROOT}/skills/ush-common/scripts/check_report.py" "<absolute data dir>/reports/advice-<YYYY-MM-DD-HHMM>.md"
   ```

   In Windows PowerShell, the same command first sets
   `[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false);` so the
   Polish letters of the printed section reach the chat unchanged; in a POSIX shell
   the command runs as it is.

   (`python -B "${CLAUDE_PLUGIN_ROOT}/skills/ush-common/scripts/check_report.py" --default-data-dir "${CLAUDE_PLUGIN_DATA}" --latest --skill ush-advice`
   checks the newest `advice-*.md` instead.)
   Correct the report and run the check again until it prints `OK`. `OK`
   means each number occurs somewhere in the JSON, not that it is used for
   the right thing, so the rules above still bind you. Do not hand the
   report to the user before it prints `OK`.

6. Tell the user where the report is (the absolute path of the report file, in the chat answer
   only): the chat answer is the summary section that `check_report.py` printed after `OK` when
   it checked the report, word for word, followed by that path, with nothing added.

7. After the user says they installed an update or a BIOS, repeat steps 1-6
   with a new findings file. The read-back is the new summary: the month
   has `applied` `true`, or the BIOS finding has `newer` `false`. A message
   from Windows Update or the BIOS tool is not a read-back.

### Fault lookup

Use this step when another ush skill reported a fault and the user asks to
look it up online. It replaces steps 2 and 3 for that fault; steps 4 and 5
stay.

1. Take the fault from the other skill's report: its public fault text (a
   problem code such as `CM_PROB_FAILED_POST_START`, a status or exception
   code such as `0xc00001ad`, the process or component name such as
   `dwm.exe`) and the skill and item id that found it (`ush-health h3`).
2. Build a general query from public fault text only: the problem code or
   status, the process or component name, `Windows 11` and the version
   (`25H2`) from `machine.display_version`. Example:
   `CM_PROB_FAILED_POST_START Windows 11 25H2 USB hub`.
3. The query and every fetched address must never hold a device instance id
   (`USB\VID_1234&PID_5678\5&...`), a serial number, a driver or BIOS
   version read from this machine, or any other identifier of this machine
   or its devices. The script warns about a device instance id
   (`query_warnings` reason `device_id`), but that warning is a backstop,
   not permission.
4. Read the sources the search gives (Microsoft Learn and support pages
   first). Write one `fault` finding per source you read, with `fault`
   (the public fault text), `source_item` (the skill and item id),
   `advice` (what the page says to do, in the user's language) and `fix`:
   `available` when the page gives a fix that works today, `none_today`
   when it says there is none yet (a known issue still open), `unknown`
   when it does not say. Put the findings into a findings file as in step
   3; leave out of `searches` the searches you did not do (the script
   reports them as `missing`, and the report names them under "Not
   checked").
5. Run `advice.py --findings` with that file as in step 4 and check
   `query_warnings`. Fetch each `fault` finding with `--detail w<n>` and
   name its id in the report's `<!-- ush:detail ... -->` line.
6. In the report (step 5), give per fault the plan in plain words with its
   source (`url`): "napraw tak (A/B)" (the steps of `advice` of a finding
   with `fix` `available`) or "nie ma dzis naprawy, obserwujemy" (only
   `none_today` or `unknown`). A fix itself goes through a repair plan with
   its undo block; this skill changes nothing.
