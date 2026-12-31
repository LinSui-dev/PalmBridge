# Run from a checkout with npm ci, .venv and a Rust toolchain installed.
$ErrorActionPreference = 'Stop'
Push-Location (Join-Path $PSScriptRoot '..')
try {
    npm run typecheck
    if ($LASTEXITCODE) { throw 'Vue type check failed' }
    npm run web
    if ($LASTEXITCODE) { throw 'Vue build failed' }
    cargo build --manifest-path src-tauri/Cargo.toml --release --locked
    if ($LASTEXITCODE) { throw 'Rust build failed' }
    $target = if ($env:CARGO_TARGET_DIR) { $env:CARGO_TARGET_DIR } else { 'src-tauri/target' }
    $stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
    $out = New-Item -ItemType Directory "dist/PalmBridge-$stamp"
    .venv/Scripts/pyinstaller --console --name PalmBridgeCore --distpath $out.FullName --icon windows/assets/palmbridge.ico --collect-all aiortc windows/engine.py
    if ($LASTEXITCODE) { throw 'Engine build failed' }
    Rename-Item -LiteralPath (Join-Path $out.FullName 'PalmBridgeCore') -NewName core
    Copy-Item -LiteralPath "$target/release/palmbridge.exe" -Destination "$out/PalmBridge.exe"
    if (Test-Path "$target/release/WebView2Loader.dll") {
        Copy-Item -LiteralPath "$target/release/WebView2Loader.dll" -Destination $out.FullName
    }
    Compress-Archive -Path "$out/*" -DestinationPath "$out.zip"
    Write-Output "$out.zip"
} finally {
    Pop-Location
}
