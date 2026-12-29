import errno
import os
import stat
from pathlib import Path
from tempfile import NamedTemporaryFile

from domain.exceptions import ExpenseExportConflict, ExpenseExportError


def _already_published(directory: int, filename: str, data: bytes) -> bool:
    try:
        descriptor = os.open(filename, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
    except FileNotFoundError:
        return False
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise ExpenseExportConflict("Ya existe un archivo con ese nombre. Muévelo o elige otra carpeta") from exc
        raise

    try:
        if stat.S_ISREG(os.fstat(descriptor).st_mode):
            with os.fdopen(descriptor, "rb", closefd=False) as file:
                if file.read(len(data) + 1) == data:
                    return True
    finally:
        os.close(descriptor)
    raise ExpenseExportConflict("Ya existe un archivo con ese nombre. Muévelo o elige otra carpeta")


def publish_export_file(path: str, data: bytes, prefix: str = ".export-") -> bool:
    target = Path(path)
    directory = os.open(target.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        if _already_published(directory, target.name, data):
            return False
        _publish_new_file(directory, target, data, prefix)
        os.fsync(directory)
        return True
    finally:
        os.close(directory)


def _publish_new_file(directory: int, target: Path, data: bytes, prefix: str) -> None:
    published = False
    try:
        with NamedTemporaryFile(dir=target.parent, prefix=prefix, suffix=".tmp") as temporary:
            temporary.write(data)
            temporary.flush()
            os.fsync(temporary.fileno())
            try:
                os.link(temporary.name, target.name, dst_dir_fd=directory, follow_symlinks=False)
            except FileExistsError:
                if not _already_published(directory, target.name, data):
                    raise OSError("The destination changed during publication")
            published = True
    except OSError as exc:
        if published:
            raise
        raise ExpenseExportError("No se pudo escribir el archivo. Comprueba los permisos y el espacio de la carpeta") from exc


def ensure_export_directory(directory: str) -> None:
    try:
        info = os.lstat(directory)
    except FileNotFoundError:
        try:
            os.mkdir(directory)
        except FileExistsError:
            info = os.lstat(directory)
        except OSError as exc:
            raise ExpenseExportError("No se pudo crear la carpeta del mes. Comprueba los permisos de la carpeta de destino") from exc
        else:
            return
    except OSError as exc:
        raise ExpenseExportError("No se pudo comprobar la carpeta del mes") from exc
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
        raise ExpenseExportConflict("La carpeta del mes ya existe y no es un directorio local. Muévela o elige otra carpeta")
