use autoflow_core::Result;
use std::{env, fs, io::Write, path::PathBuf};
const MARKER: &str = "X-AutoFlow-Owned=true";

pub fn set(enabled: bool) -> Result<()> {
    let config = env::var_os("XDG_CONFIG_HOME")
        .map(PathBuf::from)
        .filter(|p| p.is_absolute())
        .or_else(|| env::var_os("HOME").map(|value| PathBuf::from(value).join(".config")))
        .ok_or("Pasta de configuração indisponível.")?;
    let dir = config.join("autostart");
    let path = dir.join("org.autoflow.desktop.desktop");
    match fs::symlink_metadata(&path) {
        Ok(meta) => {
            if !meta.is_file()
                || !fs::read_to_string(&path)
                    .map_err(error)?
                    .lines()
                    .any(|line| line == MARKER)
            {
                return Err(
                    "Já existe uma entrada de inicialização que pertence a outro aplicativo."
                        .into(),
                );
            }
            if !enabled {
                return fs::remove_file(&path).map_err(error);
            }
        }
        Err(e) if e.kind() == std::io::ErrorKind::NotFound && !enabled => return Ok(()),
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => {}
        Err(e) => return Err(error(e)),
    }
    let executable = env::var_os("APPIMAGE")
        .map(PathBuf::from)
        .filter(|p| p.is_absolute())
        .map_or_else(env::current_exe, Ok)
        .map_err(error)?;
    let executable = executable
        .to_str()
        .filter(|value| !value.chars().any(char::is_control))
        .ok_or("Caminho de instalação inválido.")?;
    let exec = executable
        .replace('\\', "\\\\")
        .replace('"', "\\\"")
        .replace('`', "\\`")
        .replace('$', "\\$")
        .replace('%', "%%")
        .replace('\\', "\\\\");
    fs::create_dir_all(&dir).map_err(error)?;
    let mut tmp = tempfile::NamedTempFile::new_in(&dir).map_err(error)?;
    writeln!(tmp, "[Desktop Entry]\nType=Application\nName=AutoFlow\nExec=\"{exec}\" --background\nTerminal=false\n{MARKER}").map_err(error)?;
    tmp.persist(path).map_err(|e| error(e.error))?;
    Ok(())
}
fn error(e: std::io::Error) -> String {
    format!("Inicialização automática: {e}")
}
