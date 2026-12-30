"""Exercise the actual PowerShell build admission against real dirty git trees."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


HELPER = Path(__file__).resolve().parents[2] / "scripts/dojo/source-state.ps1"


@unittest.skipUnless(shutil.which("pwsh"), "PowerShell is required for the Windows build helper")
class CleanBuildTest(unittest.TestCase):
    def powershell(self, body: str, *args: str):
        """What a script prints as JSON with the helper loaded. Its own errors fail the test."""
        with tempfile.TemporaryDirectory() as directory:
            script = Path(directory) / "check.ps1"
            script.write_text("param($Helper, $A, $B)\n$ErrorActionPreference = 'Stop'\nSet-StrictMode -Version 3.0\n"
                              f". $Helper\n{body}\n", encoding="utf-8")
            result = subprocess.run(["pwsh", "-NoProfile", "-File", str(script), str(HELPER), *args],
                                    capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return json.loads(result.stdout)

    def test_the_receipt_names_each_compiler_that_ran_once(self):
        """A Visual Studio update changes the binary of the same commits. The paths come from the build's own processes,
        and one that is gone by then, or that carries no version, has none."""
        with tempfile.TemporaryDirectory() as directory:
            here, gone = str(Path(directory) / "cl.exe"), str(Path(directory) / "gone.exe")
            Path(here).write_text("no real compiler", encoding="utf-8")
            said = self.powershell("""
$real = Join-Path $PSHOME 'pwsh.dll'
@{ none = Get-DojoCompilers @(); seen = Get-DojoCompilers @($B, $null, $A, '', $A); real = Get-DojoCompilers @($real)
   version = [System.Diagnostics.FileVersionInfo]::GetVersionInfo($real).FileVersion } | ConvertTo-Json -Depth 4""",
                                   here, gone)
        self.assertEqual((said["none"], said["seen"]), ([], [
            dict(path=path.replace("\\", "/"), version=None) for path in (here, gone)]))
        self.assertRegex(said["version"], r"^\d+\.\d+")
        self.assertEqual([one["version"] for one in said["real"]], [said["version"]])

    def test_a_build_that_keeps_objects_keeps_their_compilers(self):
        """Most builds are incremental: after an update the server is made of both compilers' objects (review of #831,
        I2). A receipt from before the field names none, and that stays said until a clean build."""
        old, new = dict(path="C:/VC/14.44/cl.exe", version="19.44"), dict(path="C:/VC/14.50/cl.exe", version="19.50")
        updated = dict(old, version="19.45")
        unnamed = "names no compiler"
        cases = [([new], None, [new], None),
                 ([new], dict(compilers=[old], compilers_note=None), [old, new], None),
                 ([updated], dict(compilers=[old], compilers_note=None), [old, updated], None),
                 ([old], dict(compilers=[old], compilers_note=None), [old], None),
                 ([], dict(compilers=[old, new], compilers_note=None), [old, new], None),
                 ([new], dict(exit_code=0), [new], unnamed),
                 ([], dict(exit_code=0), [], unnamed),
                 ([new], dict(compilers=[old], compilers_note=f"it {unnamed}"), [old, new], unnamed)]
        said = self.powershell("""
$cases = ConvertFrom-Json -InputObject $A -AsHashtable
@($cases | ForEach-Object { Get-DojoCompilerRecord $_.seen $_.previous }) | ConvertTo-Json -Depth 4 -AsArray""",
                               json.dumps([dict(seen=seen, previous=previous) for seen, previous, _, _ in cases]))
        self.assertEqual(len(said), len(cases))
        for (seen, previous, compilers, note), record in zip(cases, said):
            with self.subTest(seen=seen, previous=previous):
                self.assertEqual(record["compilers"], compilers)
                if note:
                    self.assertIn(note, record["compilers_note"] or "")
                else:
                    self.assertIsNone(record["compilers_note"])

    def test_a_compiler_that_ran_and_is_not_named_is_a_problem(self):
        """Judged on this build's own compilers: those of an older receipt would hide that none was named."""
        named, bare = dict(path="C:/VC/cl.exe", version="19.44"), dict(path="C:/VC/bare/cl.exe", version=None)
        cases = [(0, [], ""), (4, [named], ""), (4, [], "4 cl.exe"), (4, [named, bare], bare["path"])]
        said = self.powershell("""
$cases = ConvertFrom-Json -InputObject $A -AsHashtable
@($cases | ForEach-Object { , @(Get-DojoCompilerProblems $_.peak $_.seen) }) | ConvertTo-Json -Depth 4 -AsArray""",
                               json.dumps([dict(peak=peak, seen=seen) for peak, seen, _ in cases]))
        for (peak, seen, names), problems in zip(cases, said, strict=True):
            with self.subTest(peak=peak, seen=seen):
                self.assertEqual(len(problems), 1 if names else 0, problems)
                self.assertIn(names, " ".join(problems))

    def test_the_build_takes_its_compilers_and_the_ignored_files_from_the_helper(self):
        """No test runs build.ps1: a compile would. What it does with the functions above is held by its text."""
        build = (HELPER.parent / "build.ps1").read_text(encoding="utf-8")
        for line in (r"\$fields = 'ProcessId', 'ParentProcessId', 'Name', 'ExecutablePath'",
                     r"        \$procs = @\(Get-CimInstance Win32_Process -Property \$fields -ErrorAction Stop\)",
                     r"\$previous = Get-DojoTrustedReceipt \$build", r"\$cleanFirst = \$null -eq \$previous",
                     r"\$cleanArg = if \(\$cleanFirst\) \{ ' --clean-first' \} else \{ '' \}",
                     r"\$ran = Get-DojoCompilers @\(\$compilers\)",
                     r"\$record = Get-DojoCompilerRecord \$ran \$previous",
                     r"foreach \(\$one in Get-DojoCompilerProblems \$peak \$ran\) \{ \$problems\.Add\(\$one\) \}",
                     r"    compilers += \$record\.compilers", r"    compilers_note += \$record\.compilers_note"):
            with self.subTest(line=line):
                self.assertRegex(build, rf"\n{line}\n")
        self.assertRegex(build, r"Name -eq 'cl\.exe'\) \{[^}]*\$compilers\.Add\(\$c\.ExecutablePath\)")
        self.assertIn(" --config RelWithDebInfo$cleanArg -- ", build)

    def test_the_build_asks_for_ignored_files_before_it_starts_and_when_it_is_done(self):
        """Second look at #831, N2 and N5. Before it, about every root of the layout, or a file only the second question
        reaches would cost a clean build each time. What it finds afterwards is a problem in the receipt."""
        build = (HELPER.parent / "build.ps1").read_text(encoding="utf-8")
        self.assertIn("""
$hidden = @((Get-DojoIgnoredProblems $DojoLayout.roots).Values | Where-Object { $_ })
if ($hidden.Count -gt 0) { Stop-DojoBuild ($hidden -join '; ') }
""", build[:build.index("state = 'building'")])
        self.assertIn("""
$ignored = Get-DojoIgnoredProblems $DojoLayout.roots
foreach ($name in $ignored.Keys) { if ($ignored[$name]) { $problems.Add($ignored[$name]) } }
""", build[build.index("$child.WaitForExit()"):build.index("$receipt = ")])

    def test_a_build_stays_pending_until_it_is_verified(self):
        """Second look at #831, N3: the next one trusts no objects while the pending file is there."""
        build = (HELPER.parent / "build.ps1").read_text(encoding="utf-8")
        removed = "Remove-Item -LiteralPath $pending"
        self.assertEqual(build.count(removed), 1)
        self.assertIn(f"\n{removed}\n", build[build.index('    Stop-DojoBuild "not verified; '):])

    def test_dirty_build_then_revert_cannot_borrow_a_receipt(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            script = root / "check.ps1"
            script.write_text(r'''
param($Helper, $Root)
Set-StrictMode -Version 3.0
$ErrorActionPreference = 'Stop'
. $Helper
function Check($Condition, $Message) { if (-not $Condition) { throw $Message } }
$repo = Join-Path $Root 'repo'
New-Item -ItemType Directory $repo | Out-Null
git -C $repo init -q
git -C $repo config user.email test@example.invalid
git -C $repo config user.name Test
Set-Content "$repo/tracked" 'original'
git -C $repo add tracked
git -C $repo commit -qm initial
$roots = @{ source=$repo; core=$repo; playerbots=$repo }
$clean = Get-DojoCleanRevisions $roots
Assert-DojoSameRevisions $clean (Get-DojoCleanRevisions $roots)
foreach ($kind in @('modified', 'staged', 'untracked')) {
    if ($kind -eq 'untracked') { Set-Content "$repo/new" 'new' }
    else { Set-Content "$repo/tracked" 'changed' }
    if ($kind -eq 'staged') { git -C $repo add tracked }
    $rejected = $false
    try { $null = Get-DojoCleanRevisions $roots } catch { $rejected = $_.Exception.Message -like '*dirty*' }
    Check $rejected "accepted $kind sources"
    git -C $repo reset -q --hard HEAD
    if (Test-Path "$repo/new") { Remove-Item -LiteralPath "$repo/new" }
}
Set-Content "$repo/tracked" 'next revision'
git -C $repo add tracked
git -C $repo commit -qm next
$rejected = $false
try { Assert-DojoSameRevisions $clean (Get-DojoCleanRevisions $roots) } catch { $rejected = $true }
Check $rejected 'accepted changed HEAD during build'
$build = Join-Path $Root 'build'
New-Item -ItemType Directory "$build/bin/RelWithDebInfo" -Force | Out-Null
Set-Content "$build/bin/RelWithDebInfo/worldserver.exe" 'fixture binary'
Check (-not (Test-DojoTrustedBuild $build)) 'trusted missing receipt'
Set-Content "$build/dojo-build.json" '{}'
Check (-not (Test-DojoTrustedBuild $build)) 'trusted malformed receipt'
$receipt = @{ clean_revisions=$clean; exit_code=0; problems=@(); artifacts=@{
    'worldserver.exe'=@{sha256=(Get-FileHash "$build/bin/RelWithDebInfo/worldserver.exe").Hash.ToLowerInvariant()}} }
$receipt | ConvertTo-Json -Depth 5 | Set-Content "$build/dojo-build.json"
Check (Test-DojoTrustedBuild $build) 'rejected attested prior build'
Check ((Get-DojoTrustedReceipt $build).exit_code -eq 0) 'attested prior build without its receipt'
foreach ($fault in @(@{ exit_code=1 }, @{ problems=@('a compiler without a name') })) {
    $bad = $receipt.Clone()
    foreach ($key in $fault.Keys) { $bad[$key] = $fault[$key] }
    $bad | ConvertTo-Json -Depth 5 | Set-Content "$build/dojo-build.json"
    Check (-not (Test-DojoTrustedBuild $build)) "trusted a receipt with $($fault.Keys)"
}
$receipt | ConvertTo-Json -Depth 5 | Set-Content "$build/dojo-build.json"
Check (Test-DojoTrustedBuild $build) 'rejected attested prior build once it was back'
Set-Content "$build/dojo-build.pending.json" '{}'
Check (-not (Test-DojoTrustedBuild $build)) 'trusted interrupted build after source revert'
Remove-Item -LiteralPath "$build/dojo-build.pending.json"
Set-Content "$build/bin/RelWithDebInfo/worldserver.exe" 'dirty build output'
Check (-not (Test-DojoTrustedBuild $build)) 'trusted replaced binary'
''', encoding="utf-8")
            result = subprocess.run(["pwsh", "-NoProfile", "-File", str(script), str(HELPER), str(root)],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
