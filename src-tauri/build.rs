fn main() {
    println!("cargo:rerun-if-changed=../dist/web");
    // Recent MinGW GCC injects another executable manifest. Keep Tauri's
    // common-controls manifest without changing any global linker settings.
    if std::env::var("CARGO_CFG_TARGET_ENV").as_deref() == Ok("gnu") {
        let linker = std::env::var_os("RUSTC_LINKER").unwrap_or_else(|| "gcc".into());
        if let Ok(output) = std::process::Command::new(linker)
            .arg("-dumpspecs")
            .output()
        {
            let specs = String::from_utf8_lossy(&output.stdout);
            let injection = "%{!shared:%:if-exists(default-manifest.o%s)}";
            if let Some(end) = specs.lines().find(|line| line.contains(injection)) {
                let path = std::path::PathBuf::from(std::env::var_os("OUT_DIR").unwrap())
                    .join("palm.specs");
                std::fs::write(
                    &path,
                    format!("*endfile:\n{}\n\n", end.replace(injection, "")),
                )
                .unwrap();
                println!("cargo:rustc-link-arg=-specs={}", path.display());
            }
        }
    }
    tauri_build::build()
}
