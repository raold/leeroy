# This file is part of leeroy, released under the GNU GPL v2. See LICENSE.
# Shared by configure/build: a receipt must describe committed sources, not
# merely the HEAD that happened to exist beside an uncommitted experiment.
function Get-DojoCleanRevisions([System.Collections.IDictionary] $Roots) {
    $result = [ordered]@{}
    $names = @('source', 'core', 'playerbots')
    if ($Roots.Contains('dungeonclear')) { $names += 'dungeonclear' }
    foreach ($name in $names) {
        $root = [string] $Roots[$name]
        if (-not $root) { throw "missing $name source root" }
        $status = @(& git -c core.fsmonitor=false -C $root status --porcelain --untracked-files=normal 2>$null)
        if ($LASTEXITCODE -ne 0) { throw "cannot inspect $name source tree" }
        if ($status.Count -ne 0) { throw "$name source tree is dirty; commit the candidate before building" }
        $head = & git -c core.fsmonitor=false -C $root rev-parse HEAD 2>$null
        if ($LASTEXITCODE -ne 0 -or "$head".Trim() -notmatch '^[0-9a-f]{40}$') {
            throw "cannot identify $name source revision"
        }
        $result[$name] = "$head".Trim()
    }
    return $result
}

function Assert-DojoSameRevisions([System.Collections.IDictionary] $Before,
                                 [System.Collections.IDictionary] $After) {
    $names = @('source', 'core', 'playerbots')
    if (($Before -and $Before.Contains('dungeonclear')) -or ($After -and $After.Contains('dungeonclear'))) {
        $names += 'dungeonclear'
    }
    foreach ($name in $names) {
        if (-not $Before -or -not $After -or -not $Before[$name] -or $Before[$name] -cne $After[$name]) {
            throw "$name revision changed or lacks clean-source evidence; configure and build the candidate again"
        }
    }
}

# What git ignores in the places a server is made from, by root: a sentence that names it, or '' for none. A plain
# `git status` says nothing of a file .gitignore covers, so its checkout counts as clean, and the file still reaches
# the server: AzerothCore ignores src/server/scripts/Custom/*, which CMake compiles, conf/*, whose config.cmake it
# includes, data/sql/custom/*, which the world applies at its next start, and modules/*. So nothing ignored may lie
# there, whatever its ending, but what a refused patch, a merge or Python leaves (.rej, .orig, .pyc). What lies behind
# a link in the core's modules/ is asked in the checkout it leads to; the preflight holds each link to its place.
function Get-DojoIgnoredProblems([System.Collections.IDictionary] $Roots) {
    $result = [ordered]@{}
    $places = 'src', 'conf', 'deps', 'data/sql'
    $cmake = '*.cmake', 'CMakeLists.txt'
    $inside = "(($($places -join '|'))/|data/$)"  # a clone at data/ itself has its sql/ inside
    foreach ($name in 'source', 'core', 'playerbots', 'dungeonclear') {
        $root = if ($Roots.Contains($name)) { [string] $Roots[$name] } else { '' }
        if (-not $root -or -not (Test-Path -LiteralPath $root -PathType Container)) { continue }
        $links = @()
        # Git lists an ignored repository whatever it is asked about: one counts only in such a place ($counts).
        if ($name -eq 'source') {
            $asked = @($places | ForEach-Object { ":(glob)modules/*/$_/**" }) +
                @($cmake | ForEach-Object { ":(glob)modules/*/$_" })
            $counts = "^modules/[^/]+/($inside|$)"
        } else {
            $asked = $places + @($cmake | ForEach-Object { ":(glob)$_" })
            $counts = "^$inside"
        }
        if ($name -eq 'core') {
            $asked += 'modules'
            $counts = "^($inside|modules/)"
            $links = @(Get-ChildItem -LiteralPath "$root/modules" -Directory -Force -ErrorAction SilentlyContinue |
                Where-Object { $_.LinkType -in 'Junction', 'SymbolicLink' } | ForEach-Object { $_.Name })
        }
        $raw = @(& git -c core.fsmonitor=false -C $root status --porcelain=v1 -z --ignored --untracked-files=all `
            @asked 2>$null) -join "`n"
        if ($LASTEXITCODE -ne 0) {
            $result[$name] = "git cannot list the ignored files of $root"
            continue
        }
        $ignored = @($raw.Split([char]0) | Where-Object { $_ -clike '!! *' } | ForEach-Object { $_.Substring(3) })
        $found = @($ignored | Where-Object {
            $behindLink = $_ -match '^modules/([^/]+)' -and $Matches[1] -in $links
            -not $behindLink -and $_ -notmatch '\.(rej|orig|pyc)$' -and (-not $_.EndsWith('/') -or $_ -match $counts) })
        if ($found.Count -eq 0) {
            $result[$name] = ''
            continue
        }
        $named = ($found | Select-Object -First 20) -join ', '
        if ($found.Count -gt 20) { $named += ", $($found.Count - 20) more" }
        $way = 'remove or commit it'
        if ($name -eq 'core' -and @($found -like 'modules/*').Count -gt 0) {
            $way += ', and link a module from its checkout'
        }
        $result[$name] = "git ignores this below $root, where the build or the updater reads: $named; $way"
    }
    return $result
}

# The compilers at these paths, each once, with the version its file carries: null when it has none or is gone.
function Get-DojoCompilers([string[]] $Paths) {
    $found = @($Paths | Where-Object { $_ } | Sort-Object -Unique | ForEach-Object {
        $item = Get-Item -LiteralPath $_ -ErrorAction SilentlyContinue
        $version = if ($item) { $item.VersionInfo.FileVersion } else { $null }
        [ordered]@{ path = $_.Replace('\', '/'); version = if ($version) { $version } else { $null } }
    })
    return , $found
}

# What a build says of its compilers: those that ran in it and, when it kept objects, those its predecessor's receipt
# names ($Previous, null after a clean build), so after an update both stand there. A receipt older than the field names
# none; the note says so, in every build after it until a clean one.
function Get-DojoCompilerRecord($Ran, $Previous) {
    $all = [System.Collections.Generic.List[object]]::new()
    $note = $null
    if ($null -ne $Previous) {
        if ($Previous.Contains('compilers')) {
            foreach ($one in @($Previous['compilers'])) { $all.Add($one) }
            $note = $Previous['compilers_note']
        } else {
            $note = 'objects were kept from a build whose receipt names no compiler'
        }
    }
    foreach ($one in @($Ran)) {
        $known = @($all | Where-Object { $_.path -eq $one.path -and $_.version -eq $one.version })
        if ($known.Count -eq 0) { $all.Add($one) }
    }
    return [ordered]@{ compilers = $all.ToArray(); compilers_note = $note }
}

# Compilers that ran in this build and that its receipt cannot name.
function Get-DojoCompilerProblems([int] $Peak, $Ran) {
    if ($Peak -gt 0 -and @($Ran).Count -eq 0) { "up to $Peak cl.exe ran at once and none could be named" }
    foreach ($one in @($Ran)) {
        if (-not $one.version) { "no version could be read from the compiler $($one.path)" }
    }
}

function Test-DojoTrustedBuild([string] $Build) {
    return $null -ne (Get-DojoTrustedReceipt $Build)
}

# The receipt of the build whose objects the next one may keep, or null.
function Get-DojoTrustedReceipt([string] $Build) {
    # A failed/interrupted/unattested build must not lend its object files to a
    # later receipt, even if somebody reverted its source edits before retrying.
    if (Test-Path -LiteralPath "$Build/dojo-build.pending.json") { return $null }
    try {
        $previous = Get-Content -LiteralPath "$Build/dojo-build.json" -Raw | ConvertFrom-Json -AsHashtable
        foreach ($name in @('source', 'core', 'playerbots')) {
            if ($previous.clean_revisions[$name] -notmatch '^[0-9a-f]{40}$') { return $null }
        }
        if ($previous.exit_code -ne 0 -or @($previous.problems).Count -ne 0) { return $null }
        $hash = (Get-FileHash -LiteralPath "$Build/bin/RelWithDebInfo/worldserver.exe" -Algorithm SHA256).Hash.ToLowerInvariant()
        if ($hash -ceq $previous.artifacts['worldserver.exe'].sha256) { return $previous }
        return $null
    } catch { return $null }
}
