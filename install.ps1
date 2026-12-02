param (
    [switch]$Silent
)

$ErrorActionPreference = "Stop"

$AppName = "DNet Meter"
$AppId = "DNetMeter"
$Version = "2.6.0"
$Publisher = "Md Daud Ibrahim"
$SourceDir = Split-Path -Parent $MyInvocation.MyCommand.Path

# Target installation directory: %LOCALAPPDATA%\Programs\DNet Meter
$InstallDir = Join-Path $env:LOCALAPPDATA "Programs\$AppName"

# 1. Close any running instances
Get-Process -Name "DNetMeter", "InternetSpeedMeter" -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
Start-Sleep -Milliseconds 500

# 2. Create Target Directory
if (!(Test-Path -Path $InstallDir)) {
    New-Item -ItemType Directory -Path $InstallDir -Force | Out-Null
}

# 3. Copy Application Files
$ExeSource = Join-Path $SourceDir "dist\DNetMeter.exe"
if (!(Test-Path $ExeSource)) {
    $ExeSource = Join-Path $SourceDir "DNetMeter.exe"
}
if (!(Test-Path $ExeSource)) {
    Write-Error "DNetMeter.exe not found! Please build the executable first."
    exit 1
}

Copy-Item -Path $ExeSource -Destination (Join-Path $InstallDir "DNetMeter.exe") -Force

foreach ($f in @("app_icon.ico", "app_icon.png", "dnetmeter_icon.png", "dnetmeter_icon.ico", "config.json")) {
    $src = Join-Path $SourceDir $f
    if (!(Test-Path $src)) {
        $src = Join-Path (Join-Path $SourceDir "dist") $f
    }
    if (Test-Path $src) {
        Copy-Item -Path $src -Destination (Join-Path $InstallDir $f) -Force
    }
}

# 4. Create Uninstall Script in InstallDir
$UninstallPs1 = Join-Path $InstallDir "uninstall.ps1"
$UninstallBat = Join-Path $InstallDir "uninstall.bat"

$uninstallScript = @"
param([switch]`$Quiet)
Get-Process -Name "DNetMeter", "InternetSpeedMeter" -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
Start-Sleep -Milliseconds 600

# Remove registry entries
Remove-Item -Path "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\$AppId" -Recurse -Force -ErrorAction SilentlyContinue
Remove-ItemProperty -Path "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run" -Name "$AppId" -ErrorAction SilentlyContinue
Remove-ItemProperty -Path "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run" -Name "InternetSpeedMeter" -ErrorAction SilentlyContinue

# Remove shortcuts
`$StartMenu = Join-Path `"`$env:APPDATA\Microsoft\Windows\Start Menu\Programs`" "$AppName.lnk"
`$Desktop = Join-Path `"`$env:USERPROFILE\Desktop`" "$AppName.lnk"
Remove-Item -Path `$StartMenu -Force -ErrorAction SilentlyContinue
Remove-Item -Path `$Desktop -Force -ErrorAction SilentlyContinue

# Schedule self-deletion of folder
Start-Process cmd.exe -ArgumentList "/c timeout /t 1 /nobreak >nul & rmdir /s /q `"`$PSScriptRoot`"" -WindowStyle Hidden
if (-not `$Quiet) {
    Add-Type -AssemblyName System.Windows.Forms
    [System.Windows.Forms.MessageBox]::Show("$AppName has been uninstalled.", "Uninstalled", [System.Windows.Forms.MessageBoxButtons]::OK, [System.Windows.Forms.MessageBoxIcon]::Information) | Out-Null
}
"@
Set-Content -Path $UninstallPs1 -Value $uninstallScript -Encoding UTF8

$uninstallBatContent = @"
@echo off
powershell.exe -ExecutionPolicy Bypass -WindowStyle Hidden -File "%~dp0uninstall.ps1" %*
"@
Set-Content -Path $UninstallBat -Value $uninstallBatContent -Encoding ASCII

# 5. Create Shortcuts (Start Menu & Desktop)
$WshShell = New-Object -ComObject WScript.Shell

# Start Menu Shortcut
$StartMenuDir = [System.IO.Path]::Combine($env:APPDATA, "Microsoft\Windows\Start Menu\Programs")
$StartShortcut = $WshShell.CreateShortcut([System.IO.Path]::Combine($StartMenuDir, "$AppName.lnk"))
$StartShortcut.TargetPath = Join-Path $InstallDir "DNetMeter.exe"
$StartShortcut.WorkingDirectory = $InstallDir
$StartShortcut.IconLocation = "$(Join-Path $InstallDir 'app_icon.ico'),0"
$StartShortcut.Description = "Real-time taskbar network speed meter"
$StartShortcut.Save()

# Desktop Shortcut
$DesktopDir = [System.IO.Path]::Combine($env:USERPROFILE, "Desktop")
$DesktopShortcut = $WshShell.CreateShortcut([System.IO.Path]::Combine($DesktopDir, "$AppName.lnk"))
$DesktopShortcut.TargetPath = Join-Path $InstallDir "DNetMeter.exe"
$DesktopShortcut.WorkingDirectory = $InstallDir
$DesktopShortcut.IconLocation = "$(Join-Path $InstallDir 'app_icon.ico'),0"
$DesktopShortcut.Description = "Real-time taskbar network speed meter"
$DesktopShortcut.Save()

# 6. Register into Windows "Apps & features" (Registry)
$RegKey = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\$AppId"
if (!(Test-Path $RegKey)) {
    New-Item -Path $RegKey -Force | Out-Null
}

$ExePath = Join-Path $InstallDir "DNetMeter.exe"
$IconPath = Join-Path $InstallDir "app_icon.ico"
$EstimatedSizeKB = [int]((Get-Item $ExePath).Length / 1024)

Set-ItemProperty -Path $RegKey -Name "DisplayName" -Value $AppName
Set-ItemProperty -Path $RegKey -Name "DisplayVersion" -Value $Version
Set-ItemProperty -Path $RegKey -Name "Publisher" -Value $Publisher
Set-ItemProperty -Path $RegKey -Name "DisplayIcon" -Value "$IconPath,0"
Set-ItemProperty -Path $RegKey -Name "InstallLocation" -Value $InstallDir
Set-ItemProperty -Path $RegKey -Name "UninstallString" -Value "`"$UninstallBat`""
Set-ItemProperty -Path $RegKey -Name "QuietUninstallString" -Value "`"$UninstallBat`" /quiet"
Set-ItemProperty -Path $RegKey -Name "EstimatedSize" -Value $EstimatedSizeKB -Type DWord
Set-ItemProperty -Path $RegKey -Name "NoModify" -Value 1 -Type DWord
Set-ItemProperty -Path $RegKey -Name "NoRepair" -Value 1 -Type DWord

# 7. Start application if not silent
if (-not $Silent) {
    Start-Process -FilePath $ExePath -WorkingDirectory $InstallDir
}

Write-Host "=============================================" -ForegroundColor Green
Write-Host " $AppName has been successfully INSTALLED!" -ForegroundColor Green
Write-Host " Installed to: $InstallDir"
Write-Host " Added to Windows Apps & features list."
Write-Host " Desktop and Start Menu shortcuts created."
Write-Host "=============================================" -ForegroundColor Green
