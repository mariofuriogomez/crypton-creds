"""
Vault: base de datos de credenciales cifrada de Crypton Creds.

Todo el contenido (grupos y entradas) se mantiene en memoria y se guarda
como un único blob JSON cifrado con la contraseña maestra en un archivo `.ccdb`.
"""

import csv
import io
import json
import os
import shutil
import tempfile
import time
import uuid
from dataclasses import dataclass, field
from typing import Optional

from .crypto import encrypt_blob, decrypt_blob

DB_EXTENSION = ".ccdb"


def _write_encrypted(path: str, blob: bytes, password: str) -> None:
    directory = os.path.dirname(os.path.abspath(path)) or "."
    os.makedirs(directory, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix=".ccdb-", suffix=".tmp", dir=directory)
    try:
        os.chmod(tmp_path, 0o600)
        with os.fdopen(fd, "wb") as fh:
            fd = -1
            fh.write(encrypt_blob(blob, password))
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, path)
        tmp_path = None
        dir_flags = getattr(os, "O_DIRECTORY", 0)
        if dir_flags:
            try:
                dir_fd = os.open(directory, dir_flags)
            except OSError:
                dir_fd = None
            if dir_fd is not None:
                try:
                    os.fsync(dir_fd)
                except OSError:
                    pass
                finally:
                    os.close(dir_fd)
    finally:
        if fd != -1:
            os.close(fd)
        if tmp_path is not None:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass


def _make_backup(path: str) -> None:
    if not os.path.isfile(path):
        return
    backup_dir = os.path.join(os.path.dirname(os.path.abspath(path)), ".backups")
    os.makedirs(backup_dir, mode=0o700, exist_ok=True)
    try:
        os.chmod(backup_dir, 0o700)
    except OSError:
        pass
    stamp = time.time_ns()
    backup = os.path.join(
        backup_dir, f"{os.path.basename(path)}.{stamp}.bak"
    )
    shutil.copy2(path, backup)
    os.chmod(backup, 0o600)
    backups = sorted(
        (
            os.path.join(backup_dir, name)
            for name in os.listdir(backup_dir)
            if name.endswith(".bak")
        ),
        key=os.path.getmtime,
        reverse=True,
    )
    for old in backups[10:]:
        os.remove(old)


@dataclass
class Entry:
    """Una entrada de credencial."""

    id: str
    group_id: Optional[str]
    title: str
    username: str = ""
    password: str = ""
    url: str = ""
    notes: str = ""
    created: float = field(default_factory=time.time)
    updated: float = field(default_factory=time.time)
    history: list = field(default_factory=list)  # [{"password": str, "timestamp": float}]
    # --- Nuevos campos (paridad con KeePassXC) ---
    totp_secret: str = field(default_factory=str)      # Secreto base32 para TOTP (2FA)
    expiry_date: Optional[float] = field(default=None)  # Timestamp de expiración (opcional)
    custom_fields: dict = field(default_factory=dict)   # Pares clave-valor adicionales
    tags: list = field(default_factory=list)            # Etiquetas de organización

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "group_id": self.group_id,
            "title": self.title,
            "username": self.username,
            "password": self.password,
            "url": self.url,
            "notes": self.notes,
            "created": self.created,
            "updated": self.updated,
            "history": self.history,
            "totp_secret": self.totp_secret,
            "expiry_date": self.expiry_date,
            "custom_fields": self.custom_fields,
            "tags": self.tags,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Entry":
        return cls(
            id=data["id"],
            group_id=data.get("group_id"),
            title=data.get("title", ""),
            username=data.get("username", ""),
            password=data.get("password", ""),
            url=data.get("url", ""),
            notes=data.get("notes", ""),
            created=data.get("created", time.time()),
            updated=data.get("updated", time.time()),
            history=data.get("history", []),
            totp_secret=data.get("totp_secret", ""),
            expiry_date=data.get("expiry_date"),
            custom_fields=data.get("custom_fields", {}),
            tags=data.get("tags", []),
        )


@dataclass
class Group:
    """Un grupo (carpeta) dentro de la base de datos."""

    id: str
    name: str
    parent_id: Optional[str] = None

    def to_dict(self) -> dict:
        return {"id": self.id, "name": self.name, "parent_id": self.parent_id}

    @classmethod
    def from_dict(cls, data: dict) -> "Group":
        return cls(id=data["id"], name=data["name"], parent_id=data.get("parent_id"))


class Vault:
    """Base de datos de credenciales."""

    def __init__(self, path: str):
        self.path = path
        self.groups: dict[str, Group] = {}
        self.entries: dict[str, Entry] = {}
        self._password: Optional[str] = None
        self._locked = True

    # ------------------------------------------------------------------ #
    # Creación / apertura / guardado
    # ------------------------------------------------------------------ #

    @classmethod
    def create(cls, path: str, password: str) -> "Vault":
        """Crea una base de datos nueva con un grupo inicial."""
        vault = cls(path)
        vault._password = password
        root = Group(id=uuid.uuid4().hex, name="General")
        vault.groups[root.id] = root
        blob = vault._serialize()
        if os.path.exists(path):
            raise FileExistsError(path)
        _write_encrypted(path, blob, password)
        vault._load_from_blob(blob)
        return vault

    @classmethod
    def unlock(cls, path: str, password: str) -> "Vault":
        """Abre una base de datos existente verificando la contraseña."""
        with open(path, "rb") as fh:
            file_bytes = fh.read()
        blob = decrypt_blob(file_bytes, password)
        vault = cls(path)
        vault._password = password
        vault._load_from_blob(blob)
        return vault

    def save(self, password: Optional[str] = None) -> None:
        """Cifra y escribe la base de datos de forma atómica.

        El nuevo contenido se escribe en un temporal del mismo directorio,
        se sincroniza y solo entonces reemplaza el original. Así, un fallo
        durante el guardado no deja la base existente a medias. Se conserva
        una copia encrypted del anterior y se fijan permisos restringidos.
        """
        pwd = password or self._password
        if not pwd:
            raise ValueError("No se puede guardar sin contraseña maestra.")
        blob = self._serialize()
        try:
            _make_backup(self.path)
        except OSError:
            pass
        _write_encrypted(self.path, blob, pwd)
        self._password = pwd

    def lock(self) -> None:
        """Limpia las credenciales en memoria (bloqueo de la sesión)."""
        for entry in self.entries.values():
            entry.password = ""
            entry.history = []
        self.entries = {}
        self.groups = {}
        self._password = None
        self._locked = True

    @property
    def is_locked(self) -> bool:
        return self._locked

    # ------------------------------------------------------------------ #
    # Serialización interna
    # ------------------------------------------------------------------ #

    def _serialize(self) -> bytes:
        data = {
            "version": 1,
            "groups": [g.to_dict() for g in self.groups.values()],
            "entries": [e.to_dict() for e in self.entries.values()],
        }
        return json.dumps(data, ensure_ascii=False).encode("utf-8")

    def _load_from_blob(self, blob: bytes) -> None:
        data = json.loads(blob.decode("utf-8"))
        self.groups = {g["id"]: Group.from_dict(g) for g in data.get("groups", [])}
        self.entries = {e["id"]: Entry.from_dict(e) for e in data.get("entries", [])}
        self._locked = False

    # ------------------------------------------------------------------ #
    # Operaciones de grupos
    # ------------------------------------------------------------------ #

    def add_group(self, name: str, parent_id: Optional[str] = None) -> Group:
        group = Group(id=uuid.uuid4().hex, name=name.strip(), parent_id=parent_id)
        self.groups[group.id] = group
        return group

    def rename_group(self, group_id: str, new_name: str) -> None:
        if group_id in self.groups:
            self.groups[group_id].name = new_name.strip()

    def delete_group(self, group_id: str) -> None:
        """Elimina el grupo; sus subgrupos y entradas suben al nivel anterior."""
        parent = self.groups[group_id].parent_id if group_id in self.groups else None
        for gid in list(self.groups):
            if gid == group_id or self._is_descendant(gid, group_id):
                del self.groups[gid]
        for entry in self.entries.values():
            if entry.group_id == group_id or (
                entry.group_id and self._is_descendant(entry.group_id, group_id)
            ):
                entry.group_id = parent
                entry.updated = time.time()

    def _is_descendant(self, group_id: str, ancestor_id: str) -> bool:
        current = self.groups.get(group_id)
        while current and current.parent_id:
            if current.parent_id == ancestor_id:
                return True
            current = self.groups.get(current.parent_id)
        return False

    def group_path(self, group_id: str) -> str:
        """Ruta completa del grupo, p. ej. 'Internet / Correo'."""
        names = []
        current = self.groups.get(group_id)
        while current:
            names.append(current.name)
            current = self.groups.get(current.parent_id) if current.parent_id else None
        return " / ".join(reversed(names))

    def find_group_by_path(self, path: str) -> Optional[Group]:
        """Busca un grupo por su ruta completa ('Padre / Hijo / Nieto')."""
        parts = [p.strip() for p in path.split("/") if p.strip()]
        if not parts:
            return None
        if len(parts) == 1:
            matches = [g for g in self.groups.values() if g.name == parts[0]]
            return matches[0] if matches else None
        # Ruta multi-nivel: el primer segmento debe ser un grupo de nivel
        # superior; si no, se engancha un homónimo de otra rama.
        candidates = [
            g for g in self.groups.values()
            if g.name == parts[0] and g.parent_id is None
        ]
        current: Optional[Group] = None
        for part in parts:
            next_candidates = []
            for g in candidates:
                if current is None:
                    next_candidates.append(g)
                else:
                    next_candidates.extend(
                        c for c in self.groups.values()
                        if c.name == part and c.parent_id == current.id
                    )
            if not next_candidates:
                return None
            current = next_candidates[0]
            candidates = next_candidates
        return current

    def _resolve_group_path(self, path: str) -> Group:
        """Devuelve el grupo de `path`, creándolo (y sus padres) si falta.

        Recorre los segmentos jerárquicamente: en cada nivel busca sólo entre
        los hijos del grupo actual, de modo que nombres repetidos en ramas
        distintas no se confundan entre sí ni se dupliquen.
        """
        parts = [p.strip() for p in path.split("/") if p.strip()]
        if not parts:
            raise ValueError("Ruta de grupo vacía.")
        parent: Optional[Group] = None
        group: Optional[Group] = None
        for part in parts:
            if parent is None:
                matches = [g for g in self.groups.values()
                           if g.name == part and g.parent_id is None]
            else:
                matches = [g for g in self.groups.values()
                           if g.name == part and g.parent_id == parent.id]
            group = matches[0] if matches else self.add_group(
                part, parent.id if parent else None
            )
            parent = group
        return group

    # ------------------------------------------------------------------ #
    # Operaciones de entradas
    # ------------------------------------------------------------------ #

    def add_entry(
        self,
        group_id: Optional[str],
        title: str,
        username: str = "",
        password: str = "",
        url: str = "",
        notes: str = "",
        *,
        totp_secret: str = "",
        expiry_date: Optional[float] = None,
        custom_fields: Optional[dict] = None,
        tags: Optional[list] = None,
    ) -> Entry:
        entry = Entry(
            id=uuid.uuid4().hex,
            group_id=group_id,
            title=title.strip(),
            username=username.strip(),
            password=password,
            url=url.strip(),
            notes=notes,
            totp_secret=totp_secret,
            expiry_date=expiry_date,
            custom_fields=dict(custom_fields or {}),
            tags=list(tags or []),
        )
        self.entries[entry.id] = entry
        return entry

    def update_entry(self, entry_id: str, **fields) -> Optional[Entry]:
        """Actualiza campos; archiva la contraseña anterior en el historial."""
        entry = self.entries.get(entry_id)
        if entry is None:
            return None
        new_password = fields.get("password")
        if new_password is not None and new_password != entry.password and entry.password:
            entry.history.append({"password": entry.password, "timestamp": time.time()})
        for key, value in fields.items():
            if key == "password":
                continue
            if hasattr(entry, key) and value is not None:
                setattr(entry, key, value)
        if new_password is not None:
            entry.password = new_password
        entry.updated = time.time()
        return entry

    def delete_entry(self, entry_id: str) -> None:
        self.entries.pop(entry_id, None)

    def get_entry(self, entry_id: str) -> Optional[Entry]:
        return self.entries.get(entry_id)

    def search(self, query: str) -> list:
        """
        Búsqueda insensible a mayúsculas.

        Soporta prefijos de campo:
          title:  buscar solo en el título
          user:   buscar solo en el usuario
          url:    buscar solo en la URL
          notes:  buscar solo en las notas
          tag:    buscar solo en etiquetas
          group:  buscar en el nombre del grupo
        Ejemplo: "title:github user:admin" → AND de ambos criterios.
        Sin prefijo, busca en título, usuario, URL y notas (OR).
        """
        q = query.strip()
        if not q:
            return sorted(self.entries.values(), key=lambda e: e.title.lower())

        terms: dict[str, list[str]] = {}
        plain_terms: list[str] = []
        for token in q.split():
            if ":" in token:
                key, _, value = token.partition(":")
                key = key.strip().lower()
                value = value.strip().lower()
                if value:
                    terms.setdefault(key, []).append(value)
            else:
                plain_terms.append(token.lower())

        result = []
        for entry in self.entries.values():
            ok = True
            for field_name, values in terms.items():
                field_match = False
                for value in values:
                    if field_name == "title" and value in entry.title.lower():
                        field_match = True
                    elif field_name == "user" and value in entry.username.lower():
                        field_match = True
                    elif field_name == "url" and value in entry.url.lower():
                        field_match = True
                    elif field_name == "notes" and value in entry.notes.lower():
                        field_match = True
                    elif field_name == "tag" and any(
                        value in t.lower() for t in entry.tags
                    ):
                        field_match = True
                    elif field_name == "group":
                        gp = self.group_path(entry.group_id) if entry.group_id else ""
                        if value in gp.lower():
                            field_match = True
                if not field_match:
                    ok = False
                    break
            if not ok:
                continue
            if plain_terms:
                haystack = " ".join(
                    [entry.title, entry.username, entry.url, entry.notes]
                ).lower()
                if not any(pt in haystack for pt in plain_terms):
                    continue
            result.append(entry)
        return sorted(result, key=lambda e: e.title.lower())

    def entries_in_group(self, group_id: Optional[str]) -> list:
        if group_id is None:
            return sorted(self.entries.values(), key=lambda e: e.title.lower())
        descendants = {group_id} | {
            gid for gid in self.groups if self._is_descendant(gid, group_id)
        }
        return sorted(
            (e for e in self.entries.values() if e.group_id in descendants),
            key=lambda e: e.title.lower(),
        )

    # ------------------------------------------------------------------ #
    # Utilidades TOTP / expiración / etiquetas
    # ------------------------------------------------------------------ #

    def totp_code(self, entry_id: str, digits: int = 6) -> Optional[str]:
        """Devuelve el código TOTP actual de una entrada, o None si no tiene secreto."""
        entry = self.entries.get(entry_id)
        if not entry or not entry.totp_secret:
            return None
        try:
            import pyotp  # type: ignore
        except ImportError:
            return None
        try:
            totp = pyotp.TOTP(entry.totp_secret, digits=digits)
            return totp.now()
        except Exception:
            return None

    def totp_provisioning_uri(
        self, entry_id: str, account_name: Optional[str] = None,
        issuer: Optional[str] = None,
    ) -> Optional[str]:
        """Devuelve la URI otpauth:// para configurar una app autenticadora."""
        entry = self.entries.get(entry_id)
        if not entry or not entry.totp_secret:
            return None
        try:
            import pyotp  # type: ignore
        except ImportError:
            return None
        try:
            totp = pyotp.TOTP(entry.totp_secret)
            return totp.provisioning_uri(
                name=account_name or entry.username or entry.title,
                issuer_name=issuer or "Crypton Creds",
            )
        except Exception:
            return None

    def verify_totp(self, entry_id: str, code: str) -> bool:
        """Verifica un código TOTP contra el secreto de la entrada."""
        entry = self.entries.get(entry_id)
        if not entry or not entry.totp_secret:
            return False
        try:
            import pyotp  # type: ignore
        except ImportError:
            return False
        try:
            totp = pyotp.TOTP(entry.totp_secret)
            return totp.verify(code)
        except Exception:
            return False

    def generate_totp_secret(self) -> str:
        """Genera un secreto base32 aleatorio para TOTP."""
        try:
            import pyotp  # type: ignore
        except ImportError:
            return ""
        return pyotp.random_base32()

    def is_expired(self, entry_id: str) -> bool:
        """True si la entrada tiene fecha de expiración y ya pasó."""
        entry = self.entries.get(entry_id)
        if not entry or entry.expiry_date is None:
            return False
        return time.time() > entry.expiry_date

    def entries_expiring_soon(self, days: int = 30) -> list:
        """Entradas que expiran dentro de `days` días (o ya expiraron)."""
        threshold = time.time() + days * 86400
        result = []
        for entry in self.entries.values():
            if entry.expiry_date is not None and entry.expiry_date <= threshold:
                result.append(entry)
        return sorted(result, key=lambda e: (e.expiry_date or 0, e.title.lower()))

    def all_tags(self) -> list[str]:
        """Devuelve todas las etiquetas únicas ordenadas alfabéticamente."""
        tags: set[str] = set()
        for entry in self.entries.values():
            tags.update(entry.tags)
        return sorted(tags)

    def entries_with_tag(self, tag: str) -> list:
        """Entradas que tienen la etiqueta dada."""
        tag_l = tag.lower()
        return sorted(
            (e for e in self.entries.values()
             if any(t.lower() == tag_l for t in e.tags)),
            key=lambda e: e.title.lower(),
        )

    # ------------------------------------------------------------------ #
    # Importación / exportación CSV
    # ------------------------------------------------------------------ #

    def export_csv(self) -> str:
        """Exporta todas las entradas a CSV (¡contiene contraseñas en claro!)."""
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["grupo", "titulo", "usuario", "contraseña", "url", "notas"])
        for entry in sorted(self.entries.values(), key=lambda e: e.title.lower()):
            writer.writerow([
                self.group_path(entry.group_id) if entry.group_id else "",
                entry.title, entry.username, entry.password, entry.url, entry.notes,
            ])
        return buf.getvalue()

    def import_csv(self, text: str) -> int:
        """Importa entradas desde CSV. Devuelve el número importado.

        Acepta dos formatos de cabecera: el CSV propio de Crypton Creds
        ('grupo,titulo,usuario,contraseña,url,notas') y el CSV exportado por
        KeePassXC ('Group,Title,Username,Password,URL,Notes,TOTP,Icon,...').
        Los nombres se comparan en minúsculas y sin espacios exteriores; las
        columnas no reconocidas (TOTP, Icon, fechas…) se ignoran.
        """
        reader = csv.DictReader(io.StringIO(text))
        if not reader.fieldnames:
            raise ValueError("El CSV no tiene cabeceras reconocibles.")
        aliases = {
            "grupo": "grupo", "group": "grupo",
            "titulo": "titulo", "title": "titulo",
            "usuario": "usuario", "username": "usuario",
            "contraseña": "contraseña", "password": "contraseña",
            "url": "url",
            "notas": "notas", "notes": "notas",
        }
        # Nombre interno -> clave real del DictReader (tal cual viene del archivo)
        column = {}
        for name in reader.fieldnames:
            internal = aliases.get((name or "").strip().lower())
            if internal:
                column[internal] = name
        if "titulo" not in column:
            raise ValueError(
                "El CSV no tiene una columna de título reconocible "
                "('titulo' o 'title')."
            )

        def cell(row: dict, internal: str) -> str:
            name = column.get(internal)
            value = row.get(name) if name else None
            return value or ""

        count = 0
        for row in reader:
            title = cell(row, "titulo").strip()
            if not title:
                continue
            group_path = cell(row, "grupo").strip()
            group = None
            if group_path:
                group = self._resolve_group_path(group_path)
            group_id = group.id if group else None
            if group_id is None and self.groups:
                group_id = next(iter(self.groups))
            self.add_entry(
                group_id,
                title,
                username=cell(row, "usuario").strip(),
                password=cell(row, "contraseña"),
                url=cell(row, "url").strip(),
                notes=cell(row, "notas"),
            )
            count += 1
        return count