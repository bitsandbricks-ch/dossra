from .local_folder import LocalFolderProvider
from .smb import SmbShareProvider

BUILTIN = (SmbShareProvider, LocalFolderProvider)
