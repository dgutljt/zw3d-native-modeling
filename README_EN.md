# ZW3D Native Modeling

Use this **ZW3D Agent Skill** to give dimensions in Chinese and build a part in a local ZW3D session. Describe the next change, keep the previous version and save a new **Z3PRT** or **STEP** file.

**[Try an edit in the browser](https://dgutljt.github.io/zw3d-native-modeling/#18)** · **[Download the V10.1.1 Starter ZIP](https://github.com/dgutljt/zw3d-native-modeling/releases/download/v10.1.1/ZW3D-Starter_v10.1.1.zip)** · [Worked examples](examples/README.md) · **[Feedback](#feedback)** · [MIT License](LICENSE) · [简体中文](README.md)

The ZIP includes the skill, offline gallery, drawing pages, setup check and installer. Browse in a web browser. Bring 64-bit Python 3.11+ for script previews. Native builds also require Windows x64, licensed ZW3D 2026, its C++ SDK and Zig 0.13.0. [Check your setup](references/setup100.md).

> **“Tilt the lug to 24°, use four ribs and leave the mounting slots where they are.”**

[![Two actual STEP exports of a bracket, rotating together. The angle changes from 17 to 24 degrees and three ribs become four. The mounting slots stay put.](docs/bracket.gif)](https://dgutljt.github.io/zw3d-native-modeling/#1)

The small blind hole on the sloping face moves with the lug because its position is defined relative to the bore. The next request can be as short as `工艺孔深度改为6` (make that hole 6 mm deep). [Inspect all three versions](https://dgutljt.github.io/zw3d-native-modeling/#1) or [see the Chinese instructions](examples/README.md). The colors highlight the changes.

## Optional local MCP

Use the [local scripting interface](references/clients.md) directly or use [MCP over stdio](references/mcp.md). Both call the same ZW3D engine. Generate a [client snippet](references/mcp_clients.md) for Codex, WorkBuddy, DSH, Claude Code or Cursor. The default connection only checks setup and previews dimensions. Native work requires an explicit workspace, native mode and user approval. No MCP package is required. [Compare local benchmarks and context costs](examples/benchmark101.md).

## Try it without CAD

Open the [guide plate](https://dgutljt.github.io/zw3d-native-modeling/#18), click **拖动修改这版**, drag the slot near the top of the drawing to the right and select **带入预览指令** to see the generated edit. The 3D view shows the original STEP export. Build the edited solid locally.

All 102 versions of 30 parts were built, reopened and exported in ZW3D 2026. For 94 of them you can adjust dimensions on the drawing and download the original STEP. [Get the offline viewer](https://github.com/dgutljt/zw3d-native-modeling/releases/download/v10.1.1/ZW3D-examples_v10.1.1.html) · [Draw a plate](https://dgutljt.github.io/zw3d-native-modeling/plate.html) · [Sketch a turned part](https://dgutljt.github.io/zw3d-native-modeling/lathe.html)

Extract the starter and open `ZW3D-Starter/START.html`. Choose Codex, WorkBuddy, DeepSeek Harness, Claude Code or Cursor. Tests for Claude Code and Cursor cover local folder installation and script execution only. [Client guide](references/clients.md). [Starter checksum](https://github.com/dgutljt/zw3d-native-modeling/releases/download/v10.1.1/ZW3D-Starter_v10.1.1.zip.sha256) · [Client setup](references/clients.md) · [Runtime notes](references/runtime.md) · [Upgrade or roll back](UPGRADE.md)

## Feedback

[🐛 Bug report](https://github.com/dgutljt/zw3d-native-modeling/issues/new?template=bug.yml) · [💡 Feature request](https://github.com/dgutljt/zw3d-native-modeling/issues/new?template=feature.yml) · [📐 Modeling case](https://github.com/dgutljt/zw3d-native-modeling/issues/new?template=modeling.yml) · [💬 Ask a question](https://github.com/dgutljt/zw3d-native-modeling/issues/new?template=help.yml) · [⭐ User experience](https://github.com/dgutljt/zw3d-native-modeling/issues/new?template=experience.yml)

Choose a form and write one sentence in English or Chinese. [View issues and replies](https://github.com/dgutljt/zw3d-native-modeling/issues). The **反馈** button in the [gallery](https://dgutljt.github.io/zw3d-native-modeling/) includes the example ID. Issues are public. Keep private drawings, models and logs out of your report. Without a GitHub account, [copy a note](https://dgutljt.github.io/zw3d-native-modeling/feedback.html#copy) and send it to the person who shared the project.

## Pick your starting point

**Build independent parts together.** Try `-- --brief --batch --example 10 --also --example 9 --also --example 30`. Review the preview. For authorized execution, place `--out jobs --execute --step` directly after `--batch`. One local ZW3D session processes 2–12 parts in order. Each has its own directory. Add one or more --then edits to a part before the next --also. The batch builds the final state of each item. The gallery can queue several sizes of the same design. [Batch examples and timings](references/batch98.md).

**Use a short example ID.** Run `-- --brief --example 10.2` through the local client to preview the [counterbored plate](https://dgutljt.github.io/zw3d-native-modeling/#10) in its second state. Add `--then "孔1沉孔直径改为14"` to change the first counterbore to 14 mm. All 102 designs are included. No STEP reader is needed for the recipes. [Example IDs](references/examples97.md).

**Edit a flange or a hub.** Choose the first state of the [six-hole flange](https://dgutljt.github.io/zw3d-native-modeling/#30). Download its STEP, then try `--from-step ZW3D-30-1.stp --then "PCD改为90，端面孔直径改为10" --sketch edit.html`. Axial holes track the two edited faces. Select individual holes in the end view. Only a complete regular circle supports a PCD edit. This reconstructs an editable design, without recovering the original CAD history. [Limits and examples](references/flange96.md).

**Rebuild a simple part from a single STEP.** Try the [inclined plate](https://dgutljt.github.io/zw3d-native-modeling/#15) or the [guide plate](https://dgutljt.github.io/zw3d-native-modeling/#18). Open a state and choose 保存示例 STEP. Use `--from-step file.stp --sketch edit.html` to detect a fully turned solid or a constant-section plate, keeping its original position. The optional OCP reader can run in a separate local Python environment. Edit independent holes, through-slots and windows. Use `--design-file file.txt` to resume from a saved text design without OCP. Single-sided flat-bottom recesses, round blind pockets and concentric counterbores are supported on plates. Two-sided machining, conical seats and multiple solids stop this reconstruction path. [Examples](references/from_step95.md).

**Try an existing turned part.** Open the [tilted sleeve](https://dgutljt.github.io/zw3d-native-modeling/#25) or [inclined bell mouth](https://dgutljt.github.io/zw3d-native-modeling/#26). Each state has a sample STEP download. Use `--turn-step sample.stp --sketch inspect.html` for a local profile editor. This optional reader uses OCP. Its trusted interpreter can be shared across clients with `--ocp-python` and `--ocp-dir`. The profile retains the source axis and location. Off-axis holes, extra solids, keyways and incomplete revolutions are refused.

The editor can save one complete text command. On the receiving machine, `--turn-file profile.txt` previews it without OCP. A new ZW3D revolve will use this profile. Material, history, mates and an angular datum cannot be inferred from the STEP. [Walkthrough](references/turn94.md).

[Draw a turned part](https://dgutljt.github.io/zw3d-native-modeling/lathe.html) or edit a [stepped shaft](https://dgutljt.github.io/zw3d-native-modeling/#19). Plot Z and radius in mm, join straight segments and three-point arcs and inspect a cutaway. The design record rebuilds a single ZW3D revolve. Keep the job or handoff to continue editing. The profile points do not become native variables. [Six examples](examples/turn.md).

[Sketch a plate](https://dgutljt.github.io/zw3d-native-modeling/plate.html) in your browser or open `assets/plate.html` from the ZIP. Move bores, adjust a pattern or add one horizontal or vertical through slot. Rotate the schematic and check its calculated volume before copying the Chinese request. The [machine-side walkthrough](examples/guide.md) shows how to try edits and return to saved versions.

Try [a rounded plate with 18 holes](https://dgutljt.github.io/zw3d-native-modeling/#16) or [an irregular plate with windows and pockets](https://dgutljt.github.io/zw3d-native-modeling/#14). The first uses native variables for the two independent bores, the rectangular pattern and the plate itself. The second rebuilds from the saved design, including moved vertices and points on arcs. [Reproduce the edits](examples/interactive.md).

## Keep outputs separate

Open your working directory before writing a sketch or a job. Keep the absolute path to `scripts/client.py` in `$entry`. Files saved in a skill installation can block upgrades. For a single combined onboarding check, add `--require native` to `--welcome`. This lists missing SDK files and possible tool locations if the active configuration is incomplete. It never runs a candidate or installs software.

## Edit a driven plate

The [two-hole plate](https://dgutljt.github.io/zw3d-native-modeling/#11) uses nine native ZW3D variables for the length, width, thickness and each hole's centre and diameter. Pass `--do "原生参数板120×80×12，通孔(-28,0)D12，通孔(28,14)D10，材料Q235，命名双孔底板" --sketch board.html` after `client.py --`. Open the local file to select features and copy the proposed edits. The drawing stays at its original dimensions until you run another preview. To create the same geometry with switches, use `--plate --size 120 80 12 --hole -28 0 12 --hole 28 14 10 --material Q235`. The [four-state example](examples/native-plate.md) includes timings and limitations.

For a more complex outline, try the [layered DXF example](https://dgutljt.github.io/zw3d-native-modeling/#9) and its [dimension picker](https://dgutljt.github.io/zw3d-native-modeling/panel.html). Give through-windows and blind pockets separate layers. Use `--pocket-depth` to set the initial depth from the top face. Individual pocket depths can then change independently. Keep the job folder for further edits to these profiles.

## Start with dimensions

Try a [rectangular hole array](https://dgutljt.github.io/zw3d-native-modeling/#8) or a [tangent profile](https://dgutljt.github.io/zw3d-native-modeling/#7). Enter the first hole centre, pitch, row count and column count, then change an individual bore. A pitch change preserves that bore's offset from the grid. The generated Z3PRT can combine adjacent equal holes into one cut. Retain the job directory to edit holes individually. The [timing example](examples/performance.md) includes the exact commands and measurement scope.

For a one-off run, pass both `--zw3d-home` and `--zig` before the separator. This uses local tools for one invocation without saving a configuration. Add `--lean` in the same position to trim the pair of generated precompiled headers after a successful session with a new output directory.

## Turn a DXF outline into a part

Save the DXF from the [interactive rocker example](https://dgutljt.github.io/zw3d-native-modeling/#6), use [the included sample generator](scripts/make_rocker.py) or an existing millimetre DXF. List layers with `--dxf rocker.dxf --layers`, then pass `--dxf rocker.dxf --thickness 12 --outline-layer OUTLINE --holes-layer HOLES --sketch check.svg` after the client separator. The result is a numbered 2D preview, generated locally with the Python standard library. Change `--sketch check.svg` to `--out runA --step --execute` only after completing native setup and reviewing the execution notes below.

This [DXF workflow](references/dxf88.md) accepts one closed planar boundary and an explicit layer for circular through-holes. It does not infer holes from annotation circles. You can move individual centres, set an oblong slot angle and [continue editing in one session](references/live84.md).

## Try a preview

Download the runtime ZIP and its SHA-256 file from Releases. Check the digest and extract into a fresh directory. In PowerShell, open the folder containing `SKILL.md`. If you need to [locate Python](references/clients.md#第一次用), the first block there only lists files. Check the source before selecting an absolute path to a trusted 64-bit Python 3.11 or later. The following example only needs the standard library.

~~~powershell
$Py = 'C:\Tools\Python312\python.exe'
$entry = (Resolve-Path '.\scripts\client.py').Path
& $Py -I -B -X utf8 $entry --welcome
~~~

The welcome command displays the active entry point, Python, package versions in the three default client directories and an offline preview. To change the sample yourself, edit the following commands.

~~~powershell
$job = @('--do','新建原生止口盘','--then','中心孔改为34','--then','盘厚加2，六孔改八孔，沉孔跟随')
& $Py -I -B -X utf8 $entry -- --brief @job
~~~

This asks for a flange with a 34 mm bore, a plate 2 mm thicker than the original and eight counterbored holes in place of six. The final plate is 16 mm thick. Chinese commands use supported phrases. The preview checks supported parameter steps up to the first operation requiring actual geometry. Later operations are explicitly deferred. To preserve an existing installation, run from the extracted folder or see [the optional per-client upgrade tool](UPGRADE.md).

## Native run

Use Windows x64, licensed ZW3D 2026, its matching C++ SDK and a trusted Zig 0.13.0 installation. Start with `--check`. Reuse an existing trusted setup if the required files are present. For first-time setup, [follow the guide](references/clients.md). `--setup` lists possible locations without launching a compiler. Supply explicit verified locations and add `--apply` only after reviewing the preview. Licensing and actual CAD execution require a local test.

To reuse the Zig runtime cache across jobs, create a private local directory outside the skill and job folders. Pass `--zig-cache <trusted-absolute-path>` before `--` on each native run. All three clients can use the same directory. The option only affects this invocation and rejects a conflicting `ZIG_GLOBAL_CACHE_DIR`. Use `--check` to confirm the path.

Read the [execution conditions](references/runtime.md#每次原生执行) before running. You need permission to compile and load a temporary plugin. Close ZW3D yourself, leave TCP port 8000 free and work on trusted copies. Use a short, writable directory outside the skill on the same drive as APPDATA. Native paths and part names must round-trip through the system ANSI code page. The Chinese examples require a compatible locale. Even with an ASCII job path, the default flange uses a Chinese part name and material. A preview with an ASCII part name and material is available via `--do "零件Flange;材料Q355B;圆盘D120厚18;中心孔D40;孔圈PCD84均布6孔D8"`. Native execution on a non-Chinese Windows installation has not been tested.

~~~powershell
# Replace with an existing writable directory on the APPDATA drive
Set-Location -LiteralPath 'C:\ZwJobs' -ErrorAction Stop
& $Py -I -B -X utf8 $entry --host workbuddy -- --brief @job --step --out .\runA --execute
& $Py -I -B -X utf8 $entry --host dsh -- --brief --next .\runA --do "中心孔改为36"
~~~

The first command creates three separate revisions in one background session. The last deliverables are in `runA\r03\pack`. The second command previews a 36 mm bore based on that revision. Preserve the full job or export a [handoff](references/handoff83.md) to retain editable relationships.

Use [`--final-only`](references/batches86.md) for supported parameter changes when intermediate files are unnecessary. Use [`--live --brief`](references/live84.md) when each decision depends on the preceding result. An imported STEP file carries geometry, and recovery of an original feature tree is outside the scope of this project. Automatic assembly proposals require review.

To inspect a trusted single-solid STEP file without opening CAD, use `--view part.stp --out part.png` after the client separator. This [optional renderer](references/view86.md) requires matching OCP, NumPy and Pillow packages. Add `--back` for the opposite view. For a rotating local comparison, use `--view new.stp --before old.stp --out review.html`. The file includes both display meshes. Share it only with authorized recipients.

[Planar profiles](references/profile87.md) support lines and three-point arcs in any specified workplane, through-holes, and through or blind slots. Use the [link plate and angled arm](examples/README.md) as starting points. Each profile must have one closed outer loop.

## Development

From the full checkout, run `python -I -B -X utf8 tools/offline_ci.py` on Windows with a trusted interpreter. CI tests the standard-library path and the reproducible runtime archive without launching CAD. Optional geometry and PDF tests are skipped where their dependencies are unavailable. This project uses the [MIT License](LICENSE). Retain the copyright and permission notices in copies or substantial portions. ZW3D, its SDK and third-party dependencies have their own licenses. See [third-party notices](NOTICE.md) and [privacy guidance](PRIVACY.md).
