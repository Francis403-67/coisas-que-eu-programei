use crate::Result;
use cap_std::{ambient_authority, fs::Dir};
use rustix::fs::{Mode, OFlags, RenameFlags};
use std::{
    cell::RefCell,
    collections::BTreeMap,
    ffi::{OsStr, OsString},
    fs,
    io::{Read, Write},
    path::{Component, Path, PathBuf},
    sync::atomic::{AtomicBool, Ordering},
    time::{Duration, Instant},
};
use uuid::Uuid;

const MAX_FILES: usize = 10_000;
const MAX_DEPTH: usize = 32;
const MAX_PLANNED_PATHS: usize = 50_000;

pub fn authorize(roots: &[String]) -> Result<Vec<String>> {
    if roots.len() > 32 {
        return Err("Autorize no máximo 32 pastas.".into());
    }
    let mut result = Vec::new();
    for root in roots {
        let path = fs::canonicalize(root).map_err(|e| format!("Pasta {root}: {e}"))?;
        if !path.is_dir() || path == Path::new("/") {
            return Err("Selecione uma pasta específica.".into());
        }
        let value = path
            .to_str()
            .ok_or("Escolha uma pasta cujo nome esteja em UTF-8.")?
            .to_string();
        if !result.contains(&value) {
            result.push(value);
        }
    }
    result.sort();
    Ok(result)
}

pub struct Files<'a> {
    roots: &'a [String],
    cancel: &'a AtomicBool,
    deadline: Option<Instant>,
    planned: RefCell<BTreeMap<PathBuf, EntryKind>>,
}
struct Location {
    dir: Dir,
    relative: PathBuf,
    absolute: PathBuf,
    root: PathBuf,
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum EntryKind {
    Absent,
    File,
    Folder,
    Other,
}
impl From<cap_std::fs::FileType> for EntryKind {
    fn from(value: cap_std::fs::FileType) -> Self {
        if value.is_file() {
            Self::File
        } else if value.is_dir() {
            Self::Folder
        } else {
            Self::Other
        }
    }
}

impl Location {
    fn parent(&self) -> Result<(Dir, &OsStr)> {
        let leaf = self
            .relative
            .file_name()
            .ok_or("Não é permitido substituir a pasta autorizada.")?;
        let parent = self.relative.parent().ok_or("Caminho inválido.")?;
        let dir = open_chain(&self.dir, parent)?;
        Ok((dir, leaf))
    }
    fn metadata(&self) -> Result<cap_std::fs::Metadata> {
        if self.relative == Path::new(".") {
            return self.dir.dir_metadata().map_err(io);
        }
        let (dir, leaf) = self.parent()?;
        dir.symlink_metadata(leaf).map_err(io)
    }
}

impl<'a> Files<'a> {
    pub fn new(roots: &'a [String], cancel: &'a AtomicBool) -> Self {
        Self {
            roots,
            cancel,
            deadline: None,
            planned: RefCell::default(),
        }
    }

    pub fn with_deadline(mut self, deadline: Instant) -> Self {
        self.deadline = Some(deadline);
        self
    }

    fn plan(
        &self,
        changes: impl IntoIterator<Item = (PathBuf, EntryKind)>,
        size: usize,
    ) -> Result<()> {
        let mut planned = self.planned.borrow_mut();
        if planned.len() + size > MAX_PLANNED_PATHS {
            return Err("A simulação atingiu o limite de caminhos previstos.".into());
        }
        planned.extend(changes);
        Ok(())
    }

    fn locate(&self, value: &str) -> Result<Location> {
        let path = Path::new(value);
        if !path.is_absolute()
            || path
                .components()
                .any(|part| matches!(part, Component::ParentDir))
        {
            return Err(format!("Use um caminho absoluto sem '..': {value}"));
        }
        let root = self
            .roots
            .iter()
            .filter(|root| path.starts_with(root))
            .max_by_key(|root| root.len())
            .ok_or_else(|| format!("O caminho está fora das pastas autorizadas: {value}"))?;
        let root_path = Path::new(root);
        let mount = Dir::open_ambient_dir("/", ambient_authority()).map_err(io)?;
        let mut dir = mount;
        for part in root_path.components() {
            if let Component::Normal(name) = part {
                dir = open_child(&dir, name).map_err(|e| {
                    format!("Não foi possível abrir a pasta autorizada {root}: {e}")
                })?;
            }
        }
        let relative = path
            .strip_prefix(root_path)
            .map_err(|_| "Caminho inválido.")?;
        Ok(Location {
            dir,
            relative: if relative.as_os_str().is_empty() {
                ".".into()
            } else {
                relative.into()
            },
            absolute: path.components().collect(),
            root: root_path.into(),
        })
    }

    pub fn mkdir(&self, value: &str, simulate: bool) -> Result<String> {
        let dest = self.locate(value)?;
        if simulate {
            let mut additions = Vec::new();
            for ancestor in dest
                .absolute
                .ancestors()
                .take_while(|path| *path != dest.root)
            {
                match self.preview_kind(&dest, ancestor)? {
                    EntryKind::Folder => break,
                    EntryKind::Absent => additions.push((ancestor.into(), EntryKind::Folder)),
                    _ => return Err("Um componente do caminho não é uma pasta comum.".into()),
                }
            }
            let size = additions.len();
            self.plan(additions, size)?;
        } else {
            let mut dir = dest.dir;
            for part in dest.relative.components() {
                if let Component::Normal(name) = part {
                    self.check()?;
                    match dir.create_dir(name) {
                        Ok(()) => {}
                        Err(error) if error.kind() == std::io::ErrorKind::AlreadyExists => {}
                        Err(error) => return Err(io(error)),
                    }
                    dir = open_child(&dir, name)?;
                }
            }
        }
        Ok(format!("Criar pasta {value}"))
    }

    pub fn transfer(
        &self,
        source: &str,
        target: &str,
        moving: bool,
        rename_only: bool,
        simulate: bool,
    ) -> Result<String> {
        let from = self.locate(source)?;
        let to = self.locate(target)?;
        if rename_only && from.absolute.parent() != to.absolute.parent() {
            return Err("Para renomear, informe um novo nome na mesma pasta.".into());
        }
        if simulate {
            if self.preview_kind(&from, &from.absolute)? != EntryKind::File {
                return Err("Selecione um arquivo comum, sem link simbólico.".into());
            }
            self.preview_destination(&to)?;
            let changes = [(to.absolute, EntryKind::File)]
                .into_iter()
                .chain(moving.then_some((from.absolute, EntryKind::Absent)));
            self.plan(changes, if moving { 2 } else { 1 })?;
        } else {
            if !from.metadata()?.is_file() {
                return Err("Selecione um arquivo comum, sem link simbólico.".into());
            }
            let (from_dir, from_leaf) = from.parent()?;
            let (to_dir, to_leaf) = to.parent()?;
            if moving {
                rename(&from_dir, Path::new(from_leaf), &to_dir, Path::new(to_leaf))?;
            } else {
                self.copy(&from_dir, Path::new(from_leaf), &to_dir, Path::new(to_leaf))?;
            }
        }
        let action = if rename_only {
            "Renomear"
        } else if moving {
            "Mover"
        } else {
            "Copiar"
        };
        Ok(format!("{action} {source} → {target}"))
    }

    fn copy(&self, from: &Dir, source: &Path, to: &Dir, target: &Path) -> Result<()> {
        let fd = rustix::fs::openat(
            from,
            source,
            OFlags::RDONLY | OFlags::NOFOLLOW | OFlags::NONBLOCK | OFlags::CLOEXEC,
            Mode::empty(),
        )
        .map_err(|e| format!("Abertura do arquivo: {e}"))?;
        let mut input = fs::File::from(fd);
        if !input.metadata().map_err(io)?.is_file() {
            return Err("Selecione um arquivo comum.".into());
        }
        let staging = PathBuf::from(format!(".autoflow-{}", Uuid::new_v4()));
        let fd = rustix::fs::openat(
            to,
            &staging,
            OFlags::WRONLY | OFlags::CREATE | OFlags::EXCL | OFlags::CLOEXEC,
            Mode::RUSR | Mode::WUSR,
        )
        .map_err(|e| format!("Criação da cópia: {e}"))?;
        let mut output = fs::File::from(fd);
        let result = (|| {
            let mut buffer = vec![0_u8; 128 * 1024];
            loop {
                self.check()?;
                let read = input.read(&mut buffer).map_err(io)?;
                if read == 0 {
                    break;
                }
                output.write_all(&buffer[..read]).map_err(io)?;
            }
            output.sync_all().map_err(io)?;
            self.check()?;
            rename(to, &staging, to, target)
        })();
        if result.is_err() {
            let _ = to.remove_file(&staging);
        }
        result
    }

    pub fn backup(&self, source: &str, target: &str, simulate: bool) -> Result<String> {
        let from = self.locate(source)?;
        let to = self.locate(target)?;
        let kind = if simulate {
            self.preview_kind(&from, &from.absolute)?
        } else {
            from.metadata()?.file_type().into()
        };
        match kind {
            EntryKind::File => {
                self.transfer(source, target, false, false, simulate)?;
            }
            EntryKind::Folder => {
                if to.absolute.starts_with(&from.absolute) {
                    return Err("A pasta de backup deve ficar fora da origem.".into());
                }
                if simulate {
                    self.preview_destination(&to)?;
                    let mut tree = vec![(to.absolute.clone(), EntryKind::Folder)];
                    self.preview_tree(&from, &from.absolute, &to.absolute, 0, &mut tree)?;
                    let size = tree.len();
                    self.plan(tree, size)?;
                } else {
                    let source_dir = open_chain(&from.dir, &from.relative)?;
                    let (dest_dir, dest_leaf) = to.parent()?;
                    ensure_free(&dest_dir, Path::new(dest_leaf))?;
                    let staging = PathBuf::from(format!(".autoflow-{}", Uuid::new_v4()));
                    dest_dir.create_dir(&staging).map_err(io)?;
                    let mut count = 0;
                    let result = (|| {
                        let stage_dir = open_child(&dest_dir, staging.as_os_str())?;
                        self.copy_tree(&source_dir, &stage_dir, 0, &mut count)?;
                        self.check()?;
                        rename(&dest_dir, &staging, &dest_dir, Path::new(dest_leaf))
                    })();
                    if result.is_err() {
                        let _ = dest_dir.remove_dir_all(&staging);
                    }
                    result?;
                }
            }
            _ => return Err("A origem do backup deve ser um arquivo ou pasta comum.".into()),
        }
        Ok(format!("Fazer backup de {source} → {target}"))
    }

    fn copy_tree(&self, from: &Dir, to: &Dir, depth: usize, count: &mut usize) -> Result<()> {
        if depth > MAX_DEPTH {
            return Err("O backup excedeu 32 níveis de pastas.".into());
        }
        for entry in from.entries().map_err(io)? {
            self.check()?;
            *count += 1;
            if *count > MAX_FILES {
                return Err("O backup excedeu 10.000 itens.".into());
            }
            let entry = entry.map_err(io)?;
            let name = entry.file_name();
            let path = Path::new(&name);
            let ty = entry.file_type().map_err(io)?;
            if ty.is_dir() {
                let child = open_child(from, &name)?;
                to.create_dir(path).map_err(io)?;
                let dest = open_child(to, path.as_os_str())?;
                self.copy_tree(&child, &dest, depth + 1, count)?;
            } else if ty.is_file() {
                self.copy(from, path, to, path)?;
            } else {
                return Err("O backup encontrou um link simbólico ou arquivo especial.".into());
            }
        }
        Ok(())
    }

    pub fn organize(&self, value: &str, simulate: bool) -> Result<String> {
        let location = self.locate(value)?;
        let dir = if simulate {
            None
        } else {
            Some(open_chain(&location.dir, &location.relative)?)
        };
        let entries = match &dir {
            Some(dir) => self.read_entries(dir)?,
            None => self.preview_entries(&location, &location.absolute)?,
        };
        let mut moves = Vec::new();
        for (name, kind) in entries {
            self.check()?;
            if kind != EntryKind::File || name.to_string_lossy().starts_with('.') {
                continue;
            }
            let folder = extension_folder(&name);
            let dest = Path::new(&folder).join(&name);
            if let Some(dir) = &dir {
                match dir.symlink_metadata(&folder) {
                    Ok(meta) if meta.is_dir() => ensure_free(dir, &dest)?,
                    Err(error) if error.kind() == std::io::ErrorKind::NotFound => {}
                    Ok(_) => {
                        return Err(format!(
                            "Já existe um item que impede a criação da pasta {folder}."
                        ))
                    }
                    Err(error) => return Err(io(error)),
                }
            } else {
                let folder_path = location.absolute.join(&folder);
                if !matches!(
                    self.preview_kind(&location, &folder_path)?,
                    EntryKind::Folder | EntryKind::Absent
                ) {
                    return Err(format!(
                        "Já existe um item que impede a criação da pasta {folder}."
                    ));
                }
                if self.preview_kind(&location, &location.absolute.join(&dest))?
                    != EntryKind::Absent
                {
                    return Err(format!("O destino já existe: {}", dest.display()));
                }
            }
            moves.push((name, folder));
        }
        for (name, folder) in &moves {
            self.check()?;
            if let Some(dir) = &dir {
                match dir.create_dir(folder) {
                    Ok(()) => {}
                    Err(error) if error.kind() == std::io::ErrorKind::AlreadyExists => {}
                    Err(error) => return Err(io(error)),
                }
                let target = open_child(dir, OsStr::new(folder))?;
                rename(dir, Path::new(name), &target, Path::new(name))?;
            } else {
                let folder = location.absolute.join(folder);
                let create_folder = self.preview_kind(&location, &folder)? == EntryKind::Absent;
                let changes = [
                    (location.absolute.join(name), EntryKind::Absent),
                    (folder.join(name), EntryKind::File),
                ]
                .into_iter()
                .chain(create_folder.then_some((folder, EntryKind::Folder)));
                self.plan(changes, if create_folder { 3 } else { 2 })?;
            }
        }
        Ok(format!("Organizar {} arquivo(s) em {value}", moves.len()))
    }

    fn preview_kind(&self, location: &Location, absolute: &Path) -> Result<EntryKind> {
        let relative = absolute
            .strip_prefix(&location.root)
            .map_err(|_| "Caminho inválido.")?;
        if relative.as_os_str().is_empty() {
            return Ok(EntryKind::Folder);
        }
        let planned = self.planned.borrow();
        if let Some(kind) = planned.get(absolute) {
            return Ok(*kind);
        }
        if absolute
            .ancestors()
            .skip(1)
            .any(|path| planned.contains_key(path))
        {
            return Ok(EntryKind::Absent);
        }
        let mut dir = location.dir.try_clone().map_err(io)?;
        let mut parts = relative.iter().peekable();
        while let Some(name) = parts.next() {
            match dir.symlink_metadata(name) {
                Ok(meta) if parts.peek().is_none() => return Ok(meta.file_type().into()),
                Ok(meta) if meta.is_dir() => dir = open_child(&dir, name)?,
                Ok(_) => return Err("Um componente do caminho não é uma pasta comum.".into()),
                Err(error) if error.kind() == std::io::ErrorKind::NotFound => {
                    return Ok(EntryKind::Absent)
                }
                Err(error) => return Err(io(error)),
            }
        }
        Ok(EntryKind::Folder)
    }

    fn preview_destination(&self, location: &Location) -> Result<()> {
        if self.preview_kind(location, &location.absolute)? != EntryKind::Absent {
            return Err(format!(
                "O destino já existe: {}",
                location.absolute.display()
            ));
        }
        let parent = location.absolute.parent().ok_or("Destino inválido.")?;
        if self.preview_kind(location, parent)? != EntryKind::Folder {
            return Err("A pasta de destino precisa existir antes da transferência.".into());
        }
        Ok(())
    }

    fn read_entries(&self, dir: &Dir) -> Result<BTreeMap<OsString, EntryKind>> {
        let mut entries = BTreeMap::new();
        for (index, entry) in dir.entries().map_err(io)?.enumerate() {
            self.check()?;
            if index >= MAX_FILES {
                return Err("A pasta excede 10.000 itens.".into());
            }
            let entry = entry.map_err(io)?;
            entries.insert(entry.file_name(), entry.file_type().map_err(io)?.into());
        }
        Ok(entries)
    }

    fn preview_entries(
        &self,
        location: &Location,
        absolute: &Path,
    ) -> Result<BTreeMap<OsString, EntryKind>> {
        if self.preview_kind(location, absolute)? != EntryKind::Folder {
            return Err("Selecione uma pasta comum.".into());
        }
        let planned = self.planned.borrow();
        let mut entries = if planned.contains_key(absolute) {
            BTreeMap::new()
        } else {
            self.read_entries(&open_chain(
                &location.dir,
                absolute
                    .strip_prefix(&location.root)
                    .map_err(|_| "Caminho inválido.")?,
            )?)?
        };
        for (path, kind) in planned
            .range(absolute.to_path_buf()..)
            .take_while(|(path, _)| path.starts_with(absolute))
        {
            if path.parent() != Some(absolute) {
                continue;
            }
            if let Some(name) = path.file_name() {
                if *kind == EntryKind::Absent {
                    entries.remove(name);
                } else {
                    entries.insert(name.to_os_string(), *kind);
                }
            }
        }
        if entries.len() > MAX_FILES {
            return Err("A pasta excede 10.000 itens.".into());
        }
        Ok(entries)
    }

    fn preview_tree(
        &self,
        location: &Location,
        origin: &Path,
        target: &Path,
        depth: usize,
        output: &mut Vec<(PathBuf, EntryKind)>,
    ) -> Result<()> {
        if depth > MAX_DEPTH {
            return Err("O backup excedeu 32 níveis de pastas.".into());
        }
        for (name, kind) in self.preview_entries(location, origin)? {
            self.check()?;
            if output.len() > MAX_FILES {
                return Err("O backup excedeu 10.000 itens.".into());
            }
            if !matches!(kind, EntryKind::File | EntryKind::Folder) {
                return Err("O backup encontrou um link simbólico ou arquivo especial.".into());
            }
            let dest = target.join(&name);
            output.push((dest.clone(), kind));
            if kind == EntryKind::Folder {
                self.preview_tree(location, &origin.join(&name), &dest, depth + 1, output)?;
            }
        }
        Ok(())
    }

    pub fn snapshot(&self, value: &str) -> Result<Snapshot> {
        let location = self.locate(value)?;
        let mut files = BTreeMap::new();
        let mut parent = None;
        let metadata = if location.relative == Path::new(".") {
            location.dir.dir_metadata()
        } else {
            let (dir, name) = location.parent()?;
            let metadata = dir.symlink_metadata(name);
            parent = Some(dir);
            metadata
        };
        match metadata {
            Ok(meta) if meta.is_dir() => {
                let dir = if let Some(parent) = parent {
                    open_child(
                        &parent,
                        location.relative.file_name().ok_or("Arquivo inválido.")?,
                    )?
                } else {
                    location.dir
                };
                for (index, entry) in dir.entries().map_err(io)?.enumerate() {
                    if index >= MAX_FILES {
                        return Err("O monitoramento excede 10.000 itens na pasta.".into());
                    }
                    let entry = entry.map_err(io)?;
                    let name = entry.file_name();
                    if !name.to_string_lossy().starts_with(".autoflow-")
                        && entry.file_type().map_err(io)?.is_file()
                    {
                        let path = location.absolute.join(name);
                        if let Some(path) = path.to_str() {
                            files.insert(
                                path.to_string(),
                                fingerprint(&entry.metadata().map_err(io)?),
                            );
                        }
                    }
                }
            }
            Ok(meta) if meta.is_file() => {
                files.insert(value.into(), fingerprint(&meta));
            }
            Ok(_) => return Err("O monitoramento exige um arquivo comum ou uma pasta.".into()),
            Err(e) if e.kind() == std::io::ErrorKind::NotFound && parent.is_some() => {}
            Err(e) => return Err(io(e)),
        }
        Ok(files)
    }
    pub fn check(&self) -> Result<()> {
        if self.cancel.load(Ordering::Relaxed) {
            Err("Execução interrompida.".into())
        } else if self
            .deadline
            .is_some_and(|deadline| Instant::now() >= deadline)
        {
            Err("A execução atingiu o limite de uma hora.".into())
        } else {
            Ok(())
        }
    }
}

fn extension_folder(name: &OsStr) -> String {
    Path::new(name)
        .extension()
        .and_then(OsStr::to_str)
        .filter(|extension| {
            !extension.is_empty()
                && extension.len() <= 24
                && extension.bytes().all(|byte| byte.is_ascii_alphanumeric())
        })
        .map_or_else(|| "sem-extensao".to_string(), str::to_ascii_lowercase)
}

fn open_child(dir: &Dir, name: &OsStr) -> Result<Dir> {
    let fd = rustix::fs::openat(
        dir,
        name,
        OFlags::RDONLY | OFlags::DIRECTORY | OFlags::NOFOLLOW | OFlags::CLOEXEC,
        Mode::empty(),
    )
    .map_err(|e| format!("Acesso à pasta: {e}"))?;
    Ok(Dir::from_std_file(fd.into()))
}
fn open_chain(dir: &Dir, path: &Path) -> Result<Dir> {
    let mut current = dir.try_clone().map_err(io)?;
    for part in path.components() {
        if let Component::Normal(name) = part {
            current = open_child(&current, name)?;
        }
    }
    Ok(current)
}

pub type Snapshot = BTreeMap<String, (u64, Option<Duration>, Option<Duration>, u64)>;
fn fingerprint(meta: &cap_std::fs::Metadata) -> (u64, Option<Duration>, Option<Duration>, u64) {
    use cap_std::fs::MetadataExt;
    (
        meta.len(),
        meta.modified()
            .ok()
            .and_then(|t| t.into_std().duration_since(std::time::UNIX_EPOCH).ok()),
        (meta.ctime() >= 0 && meta.ctime_nsec() >= 0)
            .then(|| Duration::new(meta.ctime() as u64, meta.ctime_nsec() as u32)),
        meta.ino(),
    )
}
fn io(err: std::io::Error) -> String {
    format!("Operação de arquivo: {err}")
}
fn ensure_free(dir: &Dir, target: &Path) -> Result<()> {
    match dir.symlink_metadata(target) {
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => Ok(()),
        Err(e) => Err(io(e)),
        Ok(_) => Err(format!("O destino já existe: {}", target.display())),
    }
}
fn rename(from: &Dir, source: &Path, to: &Dir, target: &Path) -> Result<()> {
    rustix::fs::renameat_with(from, source, to, target, RenameFlags::NOREPLACE)
        .map_err(|e| format!("Não foi possível gravar {}: {e}. O destino deve ser novo e movimentações exigem o mesmo sistema de arquivos.", target.display()))
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::os::unix::fs::symlink;
    #[test]
    fn simulation_applies_file_changes_to_later_steps() {
        let temp = tempfile::tempdir().unwrap();
        let as_path = |relative: &str| temp.path().join(relative).to_string_lossy().into_owned();
        let roots = authorize(&[as_path("")]).unwrap();
        let cancel = AtomicBool::new(false);
        let files = Files::new(&roots, &cancel);
        let current = as_path("origem.txt");
        let moved = as_path("nova/atual.txt");
        fs::write(&current, "conteúdo").unwrap();
        assert!(files.transfer(&current, &moved, true, false, true).is_err());
        files.mkdir(&as_path("nova"), true).unwrap();
        files.transfer(&current, &moved, true, false, true).unwrap();
        assert!(files
            .transfer(&current, &as_path("outro"), false, false, true)
            .is_err());
        files.organize(&as_path("nova"), true).unwrap();
        files
            .backup(&as_path("nova"), &as_path("backup"), true)
            .unwrap();
        files
            .transfer(
                &as_path("backup/txt/atual.txt"),
                &as_path("final.txt"),
                false,
                false,
                true,
            )
            .unwrap();
        assert!(Path::new(&current).is_file());
        assert!(!Path::new(&as_path("nova")).exists());
        assert!(!Path::new(&as_path("backup")).exists());
    }

    #[test]
    fn simulation_collision_and_escape() {
        let tmp = tempfile::tempdir().unwrap();
        let root = tmp.path().join("permitida");
        fs::create_dir(&root).unwrap();
        fs::write(root.join("origem.txt"), "conteúdo").unwrap();
        fs::write(tmp.path().join("privado.txt"), "privado").unwrap();
        symlink(tmp.path(), root.join("atalho")).unwrap();
        let roots = authorize(&[root.display().to_string()]).unwrap();
        let cancel = AtomicBool::new(false);
        let files = Files::new(&roots, &cancel);
        let from = root.join("origem.txt");
        let to = root.join("destino.txt");
        let transfer = |source: &Path, target: &Path, simulate| {
            files.transfer(
                source.to_str().unwrap(),
                target.to_str().unwrap(),
                false,
                false,
                simulate,
            )
        };
        assert!(transfer(&from, &to, true).is_ok());
        assert!(!to.exists());
        assert!(transfer(&root.join("atalho/privado.txt"), &to, false).is_err());
        assert!(transfer(&from, &root.join("atalho/gravacao.txt"), false).is_err());
        assert!(transfer(&from, &to, false).is_ok());
        assert!(transfer(&from, &to, false).is_err());
        assert_eq!(fs::read_to_string(&to).unwrap(), "conteúdo");
        assert!(!tmp.path().join("gravacao.txt").exists());
    }
}
