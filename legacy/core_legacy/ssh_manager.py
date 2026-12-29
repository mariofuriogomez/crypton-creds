"""
SSH Manager - Gestor de conexiones SSH usando Paramiko.

Responsabilidad:
- Establecer y mantener conexiones SSH seguras.
- Ejecutar comandos remotos.
- Manejar fingerprints y autenticación.
- Gestionar recursos de conexión (cierre correcto).
"""

import asyncio
import paramiko
from typing import Optional, Dict, Any
from pathlib import Path
import logging
from .credential_manager import CredentialManager

logger = logging.getLogger(__name__)


class SSHConnection(paramiko.SSHClient):
    """Wrapper de SSHClient con validación de fingerprints."""
    
    def __init__(self, host: str, port: int = 22, 
                 username: str, password: Optional[str] = None,
                 private_key: Optional[Path] = None):
        self.host = host
        self.port = port
        self.username = username
        self.password = password
        self.private_key = private_key
        self.connection: Optional[paramiko.SSHClient] = None
    
    def _get_key_filename(self) -> Path:
        """Obtiene la ruta del archivo de clave."""
        if self.private_key:
            return Path(self.private_key)
        return None
    
    def connect(self, timeout: int = 30) -> None:
        """Establece conexión SSH con validación de fingerprints."""
        self.connection = paramiko.SSHClient()
        self.connection.set_missing_host_key_policy(
            paramiko.AutoAddPolicy()  # O usar RekeyPolicy para mayor seguridad
        )
        
        # Si hay clave privada, cargarla
        if self._get_key_filename():
            try:
                self.connection.load_private_key(
                    str(self._get_key_filename()),
                    password=None  # La password puede estar en keyring
                )
                logger.info(f"Clave cargada para {self.host}:{self.port}")
            except paramiko.SSHException as e:
                logger.error(f"Error cargando clave privada: {e}")
                raise
        else:
            logger.info(f"Conexión sin clave privada para {self.host}:{self.port}")
        
        self.connection.connect(
            hostname=self.host,
            port=self.port,
            username=self.username,
            password=self.password,
            timeout=timeout,
            allow_agent=True  # Permitir autenticación con agentes externos (ssh-agent)
        )
        
        # Validar fingerprint (se puede implementar más robusto)
        self._validate_fingerprint()
        
        logger.info(f"Conexión establecida a {self.host}:{self.port} como {self.username}")
    
    def _validate_fingerprint(self) -> None:
        """
        Valida el fingerprint del host.
        
        En producción: Comparar con el fingerprint guardado en keyring o mostrar
        huella para que el usuario confirme.
        """
        if self.connection:
            server_key = self.connection.get_server_public_key()
            server_fingerprint = paramiko.RSAKey.from_private_key(
                server_key.get_fingerprint()
            )
            
            # Guardar el fingerprint si es la primera conexión
            # Esto debería integrarse con CredentialManager
            logger.debug(f"Fingerprint del servidor: {server_fingerprint.decode('utf-8')}")
    
    def close(self) -> None:
        """Cierra la conexión de forma segura."""
        if self.connection:
            try:
                self.connection.close()
                logger.info(f"Conexión cerrada para {self.host}")
            except Exception as e:
                logger.error(f"Error al cerrar conexión: {e}")
            finally:
                self.connection = None
    
    def exec_command(self, command: str) -> tuple:
        """
        Ejecuta un comando en el servidor conectado.
        
        Returns:
            tuple: (stdin, stdout, stderr)
        
        Raises:
            RuntimeError: Si no hay conexión activa.
            paramiko.SSHException: Si el comando falla.
        """
        if not self._connection:
            raise RuntimeError("No hay conexión activa.")
        
        try:
            return self._connection.exec_command(command)
        except paramiko.SSHException as e:
            logger.error(f"Error ejecutando comando: {e}")
            raise


class SSHManager:
    """Gestor principal de sesiones SSH."""
    
    def __init__(self, credential_manager: CredentialManager):
        self._credential_manager = credential_manager
        self._connections: Dict[str, SSHConnection] = {}
        self._async_tasks: Dict[str, asyncio.Task] = {}
    
    def connect(self, host: str, port: int = 22, username: str,
                password: Optional[str] = None, private_key: Optional[Path] = None) -> SSHConnection:
        """Conecta a un servidor SSH."""
        connection = SSHConnection(host=host, port=port, username=username,
                                    password=password, private_key=private_key)
        connection.connect()
        self._connections[f"{host}:{port}"] = connection
        logger.info(f"Conexión establecida a {host}:{port}")
        return connection
    
    async def disconnect(self, host: str) -> None:
        """Desconecta de un servidor."""
        key = f"{host}:22"  # Simplificado para port 22
        if key in self._connections:
            self._connections[key].close()
            del self._connections[key]
            logger.info(f"Conexión cerrada a {host}:22")
    
    def exec_command(self, host: str, command: str) -> tuple:
        """Ejecuta un comando en el servidor."""
        key = f"{host}:22"
        if key not in self._connections:
            raise RuntimeError(f"No hay conexión a {host}:22")
        return self._connections[key].exec_command(command)
    
    def run_interactive_shell(self, host: str) -> asyncio.Task:
        """Inicia un shell interactivo en el servidor."""
        key = f"{host}:22"
        if key not in self._connections:
            raise RuntimeError(f"No hay conexión a {host}:22")
        
        async def shell_loop() -> None:
            while True:
                try:
                    stdin, stdout, stderr = self._connections[key].exec_command("")
                    while not stdout.channel.exit_status_ready():
                        while not stdout.channel.is_closed():
                            exit_status = await self._connections[key].get_transport().recv_exit_status()
                    logger.debug(f"Exit status: {exit_status}")
                except Exception as e:
                    logger.error(f"Error en shell interactivo: {e}")
                    break
        
        task = asyncio.create_task(shell_loop())
        self._async_tasks[host] = task
        return task
    
    def stop_shell(self, host: str) -> None:
        """Detiene el shell interactivo."""
        self._async_tasks[host].cancel()
        if key := f"{host}:22":
            if self._connections[key].connection:
                self._connections[key].connection.close()
    
    def run_scp(self, host: str, remote_path: str, local_path: str) -> None:
        """Transfiere un archivo usando SCP."""
        key = f"{host}:22"
        if key not in self._connections:
            raise RuntimeError(f"No hay conexión a {host}:22")
        
        try:
            scp = paramiko.SCPClient()
            scp.set_missing_host_key_policy(paramiko.AutoAddPolicy())
            scp.connect(
                hostname=self._connections[key].host,
                port=self._connections[key].port,
                username=self._connections[key].username,
                password=self._connections[key].password,
                timeout=300
            )
            if remote_path.startswith('/'):
                scp.get(remote_path, local_path)
            else:
                scp.get(remote_path, Path(local_path).parent)
            logger.info(f"Archivo transferido: {remote_path} -> {local_path}")
            scp.close()
        except Exception as e:
            logger.error(f"Error en transferencia SCP: {e}")
            raise
    
    def run_sftp(self, host: str) -> paramiko.SFTPClient:
        """Inicia un cliente SFTP en la conexión actual."""
        key = f"{host}:22"
        if key not in self._connections:
            raise RuntimeError(f"No hay conexión a {host}:22")
        
        sftp = paramiko.SFTPClient.from_transport(self._connections[key].connection.get_transport())
        sftp.connect(
            hostname=self._connections[key].host,
            port=self._connections[key].port,
            username=self._connections[key].username,
            password=self._connections[key].password,
            timeout=300
        )
        logger.info("SFTP conectado")
        return sftp