# Local interpreter picker for a trusted starter or source checkout.
[CmdletBinding()]
param(
    [string] $Python,
    [switch] $List,
    [switch] $Apply
)
if ($MyInvocation.InvocationName -eq '.') { throw '请直接运行脚本，不要点源加载。' }
$ErrorActionPreference = 'Stop'
if ($List -and ($Python -or $Apply)) { throw '-List 仅用于列出候选。' }

function Test-ZwSetupLocalPath([string] $Item) {
    if ($Item -notmatch '^[a-zA-Z]:[\\/]' -or $Item -match '[\x00-\x1F]' -or
        $Item.Substring(2) -match ':' -or $Item -match '[\\/](?:WindowsApps|\.\.?)(?:[\\/]|$)') {
        return $false
    }
    try {
        $volume = [System.IO.DriveInfo]::new($Item.Substring(0, 3))
        if ($volume.DriveType -ne 'Fixed') { return $false }
        $path = $volume.RootDirectory.FullName
        foreach ($part in ($Item.Substring(3) -split '[\\/]')) {
            if (!$part -or $part -match '[ .]$') { return $false }
            $path = [System.IO.Path]::Combine($path, $part)
            if ([System.IO.File]::GetAttributes($path) -band [System.IO.FileAttributes]::ReparsePoint) {
                return $false
            }
        }
        return $true
    } catch { return $false }
}

function Get-ZwSetupPython {
    $files = @(
        "$HOME\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe",
        "$HOME\.workbuddy\binaries\python\envs\default\Scripts\python.exe",
        "$HOME\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe"
    )
    $bases = @(
        "$HOME\AppData\Local\Programs\Python",
        "$HOME\AppData\Local\Python",
        "$env:ProgramFiles"
    )
    foreach ($base in $bases) {
        if (!(Test-ZwSetupLocalPath $base)) { continue }
        foreach ($dir in (Get-ChildItem -LiteralPath $base -Directory -Filter 'Python*' -ErrorAction SilentlyContinue)) {
            if ($dir.Name -notmatch '^Python(?:Core-)?3\.?\d{2,}(?:-64)?$') { continue }
            $files += [System.IO.Path]::Combine($dir.FullName, 'python.exe')
        }
    }
    foreach ($path in $files) {
        if (!(Test-ZwSetupLocalPath $path)) { continue }
        try { $info = [System.Diagnostics.FileVersionInfo]::GetVersionInfo($path) } catch { continue }
        if ($info.FileMajorPart -eq 3 -and $info.FileMinorPart -ge 11) { $path }
    }
}

if (!$Python) {
    $choices = @(Get-ZwSetupPython | Sort-Object -Unique)
    if (!$choices.Count) {
        Write-Output '常用目录未发现 Python 3.11+。请安装可信 64 位 Python，或用 -Python 指定已核实的 python.exe 绝对路径。'
        exit 2
    }
    for ($index=0; $index -lt $choices.Count; $index++) {
        Write-Output ('[{0}] {1}' -f ($index + 1), $choices[$index])
    }
    if ($List) { exit 0 }
    $answer = Read-Host '输入已核实可信的 Python 编号以运行环境助手，直接回车取消'
    if ($answer -notmatch '^[1-9]\d{0,3}$' -or [int]$answer -gt $choices.Count) {
        Write-Output '已取消。'
        exit 2
    }
    $Python = $choices[[int]$answer - 1]
}
if (!(Test-ZwSetupLocalPath $Python) -or [System.IO.Path]::GetFileName($Python) -ne 'python.exe' -or
    ![System.IO.File]::Exists($Python)) {
    throw '请指定可信的本机 Python 3.11+ python.exe 绝对路径，不能使用链接、WindowsApps 占位符或网络目录。'
}
$base = Split-Path -Parent $PSScriptRoot
$entry = @(foreach ($leaf in 'scripts\setup100.py','zw3d-native-modeling\scripts\setup100.py') {
    $path = [System.IO.Path]::Combine($base, $leaf)
    if ((Test-ZwSetupLocalPath $path) -and [System.IO.File]::Exists($path)) { $path }
})
if ($entry.Count -ne 1) { throw '找不到唯一的本机环境助手，请检查启动包是否完整，或直接用可信 Python 运行 scripts/setup100.py。' }
$flags = @()
if ($Apply) { $flags += '--apply' }
& $Python -I -B -S -X utf8 $entry[0] @flags
exit $LASTEXITCODE
