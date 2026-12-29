"""Credential Manager - Gestor de credenciales seguro usando keyring."""

import keyring
import keyring.backends.lib
from pathlib import Path
import logging
import json
from typing import Optional, Dict, Any

logger = logging.getLogger(__name__)


class SimpleKeyringBackend(keyring.core.KeyringBase):
    """Backend de keyring simplificado para pruebas."""  
    
    def __init__(self, config_path: Path):
        self.config_path = config_path
        self._init_config()
    
    def _init_config(self) -> None:
        """Inicializa el archivo de configuración si no existe."""  
        if not self.config_path.exists():
            self.config_path.parent.mkdir(parents=True, exist_ok=True)
            self.config_path.write_text("""{
    "service": "KeepassClone",
    "version": "1.0"
}''")
    
    def get_password(self, service_name: str, username: str) -> Optional[str]:
        """Obtiene una credencial guardada."""
        try:
            config = json.loads(self.config_path.read_text())
            credentials = config.get("credentials", {})
            if username in credentials:
                return credentials[username]
            logger.warning(f"Credencial no encontrada: {username}")
            return None
        except Exception as e:
            logger.error(f"Error leyendo credenciales: {e}")
            return None
    
    def set_password(self, service_name: str, username: str, password: str) -> None:
        """Guarda una credencial."""  
        try:
            config = json.loads(self.config_path.read_text())
            credentials = config.get("credentials", {})
            credentials[username] = password
            config["credentials"] = credentials
            self.config_path.write_text(json.dumps(config, indent=4))
            logger.info(f"Credencial guardada: {username}")
        except Exception as e:
            logger.error(f"Error guardando credencial: {e}")
    
    def delete_password(self, service_name: str, username: str) -> None:
        """Elimina una credencial."""
        try:
            config = json.loads(self.config_path.read_text())
            credentials = config.get("credentials", {})
            if username in credentials:
                del credentials[username]
                config["credentials"] = credentials
                self.config_path.write_text(json.dumps(config, indent=4))
                logger.info(f"Credencial eliminada: {username}")
        except Exception as e:
            logger.error(f"Error eliminando credencial: {e}")
    
    def supports_password_deletion(self) -> bool:
        return True



class CredentialManager:
    """Gestor de credenciales para SSH, passwords y keys."""
    
    def __init__(self, config_path: Path = None):
        self._config_path = config_path or Path.home() / ".keepassclone_creds"
        self._keyring = SimpleKeyringBackend(self._config_path)
        logger.info(f"CredentialManager inicializado en {self._config_path}")
    
    def get_ssh_credentials(self, host: str, port: int = 22) -> Dict[str, Any]:
        """Obtiene credenciales SSH para un host específico."""
        username = self.get_username(host)
        password = self.get_password(host)
        private_key = self.get_private_key(host)
        
        return {
            "username": username,
            "password": password,
            "private_key": private_key,
            "host": host,
            "port": port
        }
    
    def save_ssh_credentials(self, host: str, port: int = 22,
                            username: str, password: Optional[str] = None,
                            private_key: Optional[Path] = None) -> None:
        """Guarda credenciales SSH."""
        self.set_username(host, username)
        if password:
            self.set_password(host, password)
        if private_key:
            self.set_private_key(host, private_key)
        logger.info(f"Credenciales guardadas para {host}:{port}")
    
    def get_username(self, host: str) -> Optional[str]:
        """Obtiene el username guardado para un host."""
        return self._keyring.get_password("KeepassClone", host)
    
    def set_username(self, host: str, username: str) -> None:
        """Guarda el username para un host."""
        self._keyring.set_password("KeepassClone-User", host, username)
    
    def get_password(self, host: str) -> Optional[str]:
        """Obtiene la password guardada para un host."""
        return self._keyring.get_password("KeepassClone", host)
    
    def set_password(self, password: str) -> None:
        """Guarda la password para un host."""
        self._keyring.set_password("KeepassClone-Pass", host, password)
    
    def get_private_key(self, host: str) -> Optional[Path]:
        """Obtiene la ruta de la clave privada guardada."""
        return self._keyring.get_password("KeepassClone-Key", host)
    
    def set_private_key(self, path: Path) -> None:
        """Guarda la ruta de la clave privada."""
        self._keyring.set_password("KeepassClone-Key", host, str(path))
    
    def get_all_hosts(self) -> list:
        """Obtiene todos los hosts con credenciales guardadas."""
        config = json.loads(self._config_path.read_text())
        return list(config.get("credentials", {}).keys())
    
    def delete_credentials(self, host: str) -> None:
        """Elimina todas las credenciales de un host."""
        self.delete_username(host)
        self.delete_password(host)
        self.delete_private_key(host)
        logger.info(f"Todas las credenciales eliminadas para {host}")
    
    def delete_username(self, host: str) -> None:
        self._keyring.delete_password("KeepassClone-User", host)
    
    def delete_password(self, host: str) -> None:
        self._keyring.delete_password("KeepassClone-Pass", host)
    
    def delete_private_key(self, host: str) -> None:
        self._keyring.delete_password("KeepassClone-Key", host)

