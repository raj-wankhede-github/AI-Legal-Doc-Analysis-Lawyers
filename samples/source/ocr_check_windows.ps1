<#
.SYNOPSIS
  Optional legibility check for samples/03_vegszamla_szkennelt.pdf using the built-in
  Windows OCR engine (Windows 10/11, no installation needed).

.DESCRIPTION
  Windows usually ships only English recognisers, so Hungarian accents come back as the
  nearest English glyphs (á -> å, ő -> ö). The point is to show that a generic engine reads
  every line, identifier, date and amount of the simulated scan; the application itself
  uses Tesseract with the "hun" model (see docs/). Extract the page image first:

    python -c "from pypdf import PdfReader; open('scan.jpg','wb').write(PdfReader('samples/03_vegszamla_szkennelt.pdf').pages[0].images[0].data)"
    powershell -NoProfile -ExecutionPolicy Bypass -File samples/source/ocr_check_windows.ps1 -ImagePath scan.jpg -OutPath scan_ocr.txt

.PARAMETER ImagePath
  JPEG/PNG page image to recognise.
.PARAMETER OutPath
  UTF-8 text file that receives one recognised line per line.
.PARAMETER Language
  BCP-47 tag of an installed OCR language (default en-US; hu-HU if the language pack is installed).
#>
param(
  [Parameter(Mandatory = $true)][string]$ImagePath,
  [Parameter(Mandatory = $true)][string]$OutPath,
  [string]$Language = 'en-US'
)
$ErrorActionPreference = 'Stop'
$image = (Resolve-Path -LiteralPath $ImagePath).ProviderPath
$out = [System.IO.Path]::GetFullPath($OutPath)

Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Await($Operation, [Type]$ResultType) {
  $task = $asTaskGeneric.MakeGenericMethod($ResultType).Invoke($null, @($Operation))
  $task.Wait(-1) | Out-Null
  $task.Result
}
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics, ContentType = WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Globalization.Language, Windows.Globalization, ContentType = WindowsRuntime]

$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage([Windows.Globalization.Language]::new($Language))
if ($null -eq $engine) { throw "OCR language '$Language' is not installed." }
$file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($image)) ([Windows.Storage.StorageFile])
$stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
try {
  $decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
  $bitmap = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
  $result = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
} finally {
  $stream.Dispose()
}
$lines = [string[]]($result.Lines | ForEach-Object { $_.Text })
[System.IO.File]::WriteAllLines($out, $lines, (New-Object System.Text.UTF8Encoding($false)))
Write-Output ("{0} lines recognised -> {1}" -f $lines.Count, $out)
