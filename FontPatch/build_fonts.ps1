param(
    [Parameter(Mandatory = $true)][string] $Managed,
    [Parameter(Mandatory = $true)][string] $Output
)

$ErrorActionPreference = 'Stop'
$Managed = (Resolve-Path -LiteralPath $Managed).Path
$Output = [IO.Path]::GetFullPath($Output)
$netSdk = dotnet --list-sdks | Select-Object -Last 1
if ($LASTEXITCODE -ne 0 -or $netSdk -notmatch '^(\S+) \[(.+)\]$') {
    throw 'A local .NET SDK is required.'
}
$compiler = Join-Path (Join-Path $Matches[2] $Matches[1]) 'Roslyn/bincore/csc.dll'
if (!(Test-Path -LiteralPath $compiler)) {
    throw "C# compiler was not found at $compiler."
}
$scratch = Join-Path ([IO.Path]::GetTempPath()) ('club-low-font-' + [Guid]::NewGuid().ToString('N'))
[IO.Directory]::CreateDirectory($scratch) | Out-Null
try {
    $helper = Join-Path $scratch 'ClubLowLocalization.dll'
    $references = @(
        'mscorlib.dll',
        'netstandard.dll',
        'UnityEngine.CoreModule.dll',
        'UnityEngine.TextRenderingModule.dll',
        'Unity.TextMeshPro.dll'
    ) | ForEach-Object { '/reference:' + (Join-Path $Managed $_) }
    dotnet $compiler /nologo /nostdlib+ /target:library "/out:$helper" @references (Join-Path $PSScriptRoot 'ChineseFonts.cs')
    if ($LASTEXITCODE -ne 0) { throw 'Font helper compilation failed.' }
    dotnet run --project (Join-Path $PSScriptRoot 'PatchFonts.csproj') -- $Managed $helper $Output
    if ($LASTEXITCODE -ne 0) { throw 'Managed font patching failed.' }
}
finally {
    $helperFile = Join-Path $scratch 'ClubLowLocalization.dll'
    [IO.File]::Delete($helperFile)
    [IO.Directory]::Delete($scratch)
}

