# Run after assembleRelease. Secrets stay in this Windows user's local profile.
$ErrorActionPreference = 'Stop'
$dir = Join-Path $env:LOCALAPPDATA 'PalmBridge/signing'
$store = Join-Path $dir 'release.p12'
$secret = Join-Path $dir 'password.dpapi'
$apk = Join-Path $PSScriptRoot 'app/build/outputs/apk/release/app-release-unsigned.apk'
$out = Join-Path $PSScriptRoot 'app/build/outputs/apk/release/PalmBridge.apk'
$keytool = Join-Path $env:JAVA_HOME 'bin/keytool.exe'
$signer = Join-Path $env:ANDROID_HOME 'build-tools/36.0.0/apksigner.bat'
foreach ($file in $apk,$keytool,$signer) { if (!(Test-Path -LiteralPath $file)) { throw "Missing $file" } }
if (!(Test-Path $dir)) { New-Item -ItemType Directory -Path $dir | Out-Null }
if ((Test-Path $store) -ne (Test-Path $secret)) { throw 'Incomplete signing backup. Restore both files.' }
try {
    if (!(Test-Path $store)) {
        $bytes = New-Object byte[] 36
        $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
        $rng.GetBytes($bytes)
        $rng.Dispose()
        $env:PALM_SIGN = [Convert]::ToBase64String($bytes)
        $secure = ConvertTo-SecureString $env:PALM_SIGN -AsPlainText -Force
        ConvertFrom-SecureString $secure | Set-Content $secret -Encoding ASCII -NoNewline
        & $keytool -genkeypair -alias palmbridge -keystore $store -storetype PKCS12 -keyalg RSA -keysize 3072 -validity 12000 -dname 'CN=PalmBridge' -storepass:env PALM_SIGN -keypass:env PALM_SIGN
        if ($LASTEXITCODE) { throw 'Key generation failed' }
    } else {
        $secure = ConvertTo-SecureString (Get-Content $secret -Raw)
        $env:PALM_SIGN = [System.Net.NetworkCredential]::new('', $secure).Password
    }
    & $signer sign --ks $store --ks-key-alias palmbridge --ks-pass env:PALM_SIGN --out $out $apk
    if ($LASTEXITCODE) { throw 'Signing failed' }
    & $signer verify --verbose $out
    if ($LASTEXITCODE) { throw 'Verification failed' }
} finally {
    Remove-Item Env:PALM_SIGN -ErrorAction SilentlyContinue
}
